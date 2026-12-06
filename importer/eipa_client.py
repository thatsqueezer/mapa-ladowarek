"""EIPA download client (docs/PLAN.md §6 WP2, docs/EIPA_ACCESS.md).

* URL: https://eipa.udt.gov.pl/reader/export-data/{resource}/{EIPA_HASH};
  the key is read ONLY from the EIPA_HASH environment variable.
* Every URL that reaches a log line or an exception is masked
  (…/export-data/point/***); the key itself is scrubbed from any message.
* Static files (dictionary, operator, pool, station, point; 10 downloads/h,
  assumed shared): one attempt, no automatic retry, and at most one download
  of each file per client (= per importer run).
* Dynamic file (240 downloads/h): at most DYNAMIC_MAX_RETRIES retries after
  transient errors (network, timeout, HTTP 5xx, truncated JSON).
* A response that looks like the hourly limit block (HTTP 429, or an error /
  non-JSON body mentioning a limit) raises EipaRateLimitError immediately —
  never retried; the importer stops without publishing.
* No compression is served by EIPA (F0), but gzip/deflate are decoded if a
  `Content-Encoding` header ever appears. Prices are strings and `dictionary`
  has no `data` wrapper — the shape check below allows exactly that.

The network layer is a replaceable `transport(url, timeout) -> HttpResponse`
so tests run without network access. Standard library only.
"""

import gzip
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request
import zlib
from collections import namedtuple

from importer import config

HttpResponse = namedtuple("HttpResponse", "status headers body")

_KEY_RE = re.compile(r"^[A-Za-z0-9_-]{8,128}$")
_URL_KEY_RE = re.compile(r"(export-data/[^/\s\"'<>]+/)[^/\s\"'<>?#]+")
_LIMIT_RE = re.compile(r"\blimit|przekrocz|too many requests|zablokowan|blokad", re.IGNORECASE)


class EipaError(Exception):
    """Download failed; the message never contains the key."""


class EipaConfigError(EipaError):
    """EIPA_HASH missing or malformed."""


class EipaRateLimitError(EipaError):
    """EIPA reported (or very likely reported) the hourly download limit."""


class TransportError(Exception):
    """Network-level failure (DNS, connection, timeout) — transient."""


def mask_url(text):
    """Replace the key segment of every EIPA export URL in `text` with ***."""
    return _URL_KEY_RE.sub(r"\1***", str(text))


def urllib_transport(url, timeout, max_bytes=config.MAX_RESPONSE_BYTES):
    """Default transport: GET with urllib. HTTP errors are returned, not raised."""
    request = urllib.request.Request(url, headers={
        "User-Agent": config.USER_AGENT,
        "Accept": "application/json",
        "Accept-Encoding": "gzip, deflate, identity",
    })
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:  # noqa: S310 — fixed https URL
            body = response.read(max_bytes + 1)
            return HttpResponse(response.status, {k.lower(): v for k, v in response.headers.items()}, body)
    except urllib.error.HTTPError as exc:
        try:
            body = exc.read(64 * 1024)
        except Exception:  # noqa: BLE001 — body of an error page is optional
            body = b""
        headers = {k.lower(): v for k, v in (exc.headers or {}).items()}
        return HttpResponse(exc.code, headers, body)
    except (urllib.error.URLError, OSError, ValueError) as exc:
        # str(URLError) holds the reason, not the URL; masked anyway by the caller.
        raise TransportError(f"{type(exc).__name__}: {getattr(exc, 'reason', exc)}") from None


def _decode(response):
    encoding = (response.headers.get("content-encoding") or "").lower()
    body = response.body
    if "gzip" in encoding:
        body = gzip.decompress(body)
    elif "deflate" in encoding:
        body = zlib.decompress(body)
    return body


def _looks_like_limit(text):
    return bool(_LIMIT_RE.search(text or ""))


def check_shape(resource, data):
    """Return an error message when the parsed document has an unexpected shape."""
    if resource == "dictionary":
        if not isinstance(data, dict) or not isinstance(data.get("charging_mode"), list) \
                or not isinstance(data.get("connector_interface"), list):
            return "dictionary: oczekiwano obiektu ze słownikami charging_mode i connector_interface"
        return None
    if not isinstance(data, dict) or not isinstance(data.get("data"), list):
        return f"{resource}: oczekiwano obiektu z listą \"data\""
    return None


class EipaClient:
    """Downloads EIPA export files. One instance = one importer run."""

    def __init__(self, environ=None, transport=None, sleep=None, log=None, timeout=None, retry_delays=None):
        env = os.environ if environ is None else environ
        key = (env.get(config.EIPA_KEY_ENV) or "").strip()
        if not key:
            raise EipaConfigError(f"brak zmiennej środowiskowej {config.EIPA_KEY_ENV} (klucz dostępu do EIPA)")
        if not _KEY_RE.match(key):
            raise EipaConfigError(f"{config.EIPA_KEY_ENV} ma niepoprawny format (dozwolone znaki: A–Z, a–z, 0–9, _ i -)")
        self._key = key
        self._transport = transport or urllib_transport
        self._sleep = sleep or time.sleep
        self._log = log or (lambda message: print(message, file=sys.stderr, flush=True))
        self._timeout = config.TIMEOUT_S if timeout is None else timeout
        self._retry_delays = tuple(config.RETRY_DELAYS_S if retry_delays is None else retry_delays)
        self._static_done = set()
        self.downloads = []  # info dicts of every attempt (masked), for reports/tests

    # -- helpers ------------------------------------------------------------

    def _url(self, resource):
        return config.EIPA_URL.format(resource=resource, key=self._key)

    @staticmethod
    def masked_url(resource):
        return config.EIPA_URL.format(resource=resource, key="***")

    def _scrub(self, text):
        return mask_url(str(text)).replace(self._key, "***")

    # -- public -------------------------------------------------------------

    def fetch(self, resource):
        """Download and parse one resource. Returns (document, info)."""
        if resource not in config.RESOURCES:
            raise EipaError(f"nieznany zasób EIPA: {resource!r}")
        static = resource in config.STATIC_RESOURCES
        if static and resource in self._static_done:
            raise EipaError(f"{resource}: plik statyczny był już pobierany w tym uruchomieniu "
                            "— ponowne pobranie zablokowane (limit 10 pobrań/h)")
        retries = config.STATIC_MAX_RETRIES if static else config.DYNAMIC_MAX_RETRIES
        attempt = 0
        while True:
            if static:
                self._static_done.add(resource)  # an attempt counts against the limit, even if it fails
            try:
                return self._attempt(resource, attempt)
            except EipaRateLimitError:
                raise
            except _Transient as exc:
                if attempt >= retries:
                    raise EipaError(f"{resource}: {exc} (adres {self.masked_url(resource)}; "
                                    f"prób: {attempt + 1}, bez dalszych ponowień)") from None
                delay = self._retry_delays[min(attempt, len(self._retry_delays) - 1)] if self._retry_delays else 0
                self._log(f"EIPA: {resource}: {exc} — ponowienie {attempt + 1}/{retries} za {delay} s")
                self._sleep(delay)
                attempt += 1

    def _attempt(self, resource, attempt):
        masked = self.masked_url(resource)
        started = time.monotonic()
        try:
            response = self._transport(self._url(resource), self._timeout)
        except TransportError as exc:
            raise _Transient(f"błąd sieci: {self._scrub(exc)}") from None
        except Exception as exc:  # noqa: BLE001 — unknown transport failure, masked
            raise _Transient(f"błąd pobierania: {type(exc).__name__}: {self._scrub(exc)}") from None
        seconds = round(time.monotonic() - started, 2)
        info = {"resource": resource, "url": masked, "status": response.status, "attempt": attempt + 1,
                "bytes": len(response.body or b""), "seconds": seconds,
                "last_modified": response.headers.get("last-modified")}
        self.downloads.append(info)
        body = response.body or b""
        text_preview = body[:2000].decode("utf-8", "replace")
        if response.status == 429:
            raise EipaRateLimitError(f"{resource}: HTTP 429 — limit pobrań EIPA ({masked}); "
                                     "dostęp zablokowany do końca godziny, import przerwany bez publikacji")
        if response.status != 200:
            if _looks_like_limit(text_preview):
                raise EipaRateLimitError(f"{resource}: HTTP {response.status}, treść wskazuje na limit pobrań "
                                         f"({masked}): {self._scrub(text_preview[:200])!r}")
            if response.status >= 500:
                raise _Transient(f"HTTP {response.status}")
            raise EipaError(f"{resource}: HTTP {response.status} ({masked}) — sprawdź klucz EIPA_HASH i adres; "
                            f"treść: {self._scrub(text_preview[:200])!r}")
        if len(body) > config.MAX_RESPONSE_BYTES:
            raise EipaError(f"{resource}: odpowiedź większa niż {config.MAX_RESPONSE_BYTES} B ({masked})")
        try:
            data = json.loads(_decode(response))
        except (ValueError, OSError, EOFError, zlib.error) as exc:
            if _looks_like_limit(text_preview):
                raise EipaRateLimitError(f"{resource}: odpowiedź nie jest JSON-em i wskazuje na limit pobrań "
                                         f"({masked}): {self._scrub(text_preview[:200])!r}") from None
            raise _Transient(f"niepoprawny JSON ({type(exc).__name__})") from None
        problem = check_shape(resource, data)
        if problem:
            if _looks_like_limit(json.dumps(data, ensure_ascii=False)[:2000]):
                raise EipaRateLimitError(f"{resource}: odpowiedź wskazuje na limit pobrań ({masked})")
            raise EipaError(f"{problem} ({masked}) — zmiana formatu EIPA?")
        self._log(f"EIPA: pobrano {resource} ({info['bytes'] / 1e6:.1f} MB, {seconds} s) z {masked}")
        return data, info


class _Transient(Exception):
    """Internal: an attempt failed in a way that may succeed on retry."""
