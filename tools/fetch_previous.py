"""Download the previous publication from the published site (docs/PLAN.md §6 WP6).

    python3 tools/fetch_previous.py --repo OWNER/NAME --out previous
    python3 tools/fetch_previous.py --base-url https://example.org/mapa/ --out previous --files meta.json

The files are taken from `<site URL>/data/` (stations.json, dynamic.json,
meta.json, quality.json by default) and saved to --out for
`python3 -m importer.main --previous-dir`.

- Site URL: --base-url if given and not empty (repository variable PAGES_URL,
  e.g. for a custom domain), otherwise GitHub Pages of --repo:
  https://<owner>.github.io/<name>/ (https://<owner>.github.io/ for <owner>.github.io).
- HTTP 404 = the file was never published (first publication): skipped, not an error.
- Any other failure (network, HTTP 5xx after retries, invalid JSON, too large)
  is an error: exit code 1, so the workflow does not compare the new import with
  nothing and silently skip the "number of locations dropped" check.

Exit code: 0 OK (also when nothing was published yet), 1 download error, 2 usage error.
Standard library only. Prints a summary line; never prints anything secret
(the site is public).
"""

import argparse
import json
import os
import sys
import tempfile
import time
import urllib.error
import urllib.request

DEFAULT_FILES = ("stations.json", "dynamic.json", "meta.json", "quality.json")
MAX_BYTES = 100 * 1024 * 1024
TIMEOUT_S = 60
RETRY_DELAYS_S = (5, 20)
USER_AGENT = "mapa-ladowarek-publish (+GitHub Actions)"


class FetchError(Exception):
    pass


def pages_base_url(repo):
    """'Owner/name' -> GitHub Pages URL of the repository (with a trailing slash)."""
    if not repo or repo.count("/") != 1:
        raise ValueError(f"--repo: oczekiwano OWNER/NAZWA, jest {repo!r}")
    owner, name = repo.split("/")
    owner = owner.lower()
    if not owner or not name:
        raise ValueError(f"--repo: oczekiwano OWNER/NAZWA, jest {repo!r}")
    if name.lower() == f"{owner}.github.io":
        return f"https://{owner}.github.io/"
    return f"https://{owner}.github.io/{name}/"


def data_url(base_url):
    base = base_url if base_url.endswith("/") else base_url + "/"
    if not base.startswith("https://"):
        raise ValueError(f"adres strony musi zaczynać się od https:// ({base_url!r})")
    return base + "data/"


def _get(url, timeout):
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": "application/json"})
    with urllib.request.urlopen(request, timeout=timeout) as response:  # noqa: S310 — https only (data_url)
        body = response.read(MAX_BYTES + 1)
    if len(body) > MAX_BYTES:
        raise FetchError(f"{url}: plik większy niż {MAX_BYTES // (1024 * 1024)} MB")
    return body


def fetch(url, timeout=TIMEOUT_S, delays=RETRY_DELAYS_S, sleep=time.sleep):
    """Body of url, None for HTTP 404; retries on network errors and HTTP 5xx."""
    attempt = 0
    while True:
        try:
            return _get(url, timeout)
        except urllib.error.HTTPError as exc:
            if exc.code == 404:
                return None
            if exc.code < 500 or attempt >= len(delays):
                raise FetchError(f"{url}: HTTP {exc.code}") from exc
            reason = f"HTTP {exc.code}"
        except (urllib.error.URLError, TimeoutError, ConnectionError, OSError) as exc:
            if attempt >= len(delays):
                raise FetchError(f"{url}: {exc}") from exc
            reason = str(exc)
        print(f"fetch_previous: {url}: {reason} — ponawiam za {delays[attempt]} s", file=sys.stderr)
        sleep(delays[attempt])
        attempt += 1


def write_atomic(path, body):
    directory = os.path.dirname(path) or "."
    fd, tmp = tempfile.mkstemp(prefix=".tmp-", dir=directory)
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(body)
        os.chmod(tmp, 0o644)
        os.replace(tmp, path)
    except BaseException:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise


def fetch_previous(base_url, out_dir, files=DEFAULT_FILES, **fetch_kwargs):
    """Download files; returns (saved, missing). Raises FetchError."""
    url = data_url(base_url)
    os.makedirs(out_dir, exist_ok=True)
    saved, missing = [], []
    for name in files:
        if "/" in name or name.startswith("."):
            raise ValueError(f"niedozwolona nazwa pliku: {name!r}")
        body = fetch(url + name, **fetch_kwargs)
        if body is None:
            missing.append(name)
            continue
        try:
            json.loads(body.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise FetchError(f"{url}{name}: niepoprawny JSON ({exc})") from exc
        write_atomic(os.path.join(out_dir, name), body)
        saved.append(name)
    return saved, missing


def main(argv=None):
    parser = argparse.ArgumentParser(description="Pobiera poprzednią publikację (site/data) z opublikowanej strony.")
    parser.add_argument("--repo", help="OWNER/NAZWA repozytorium (adres GitHub Pages)")
    parser.add_argument("--base-url", default="", help="adres strony (nadpisuje --repo, np. własna domena)")
    parser.add_argument("--out", required=True, help="katalog docelowy (np. previous)")
    parser.add_argument("--files", nargs="+", default=list(DEFAULT_FILES), help="pliki z data/")
    args = parser.parse_args(argv)
    try:
        base = args.base_url.strip() or pages_base_url(args.repo)
        url = data_url(base)
    except ValueError as exc:
        print(f"fetch_previous: BŁĄD: {exc}", file=sys.stderr)
        return 2
    try:
        saved, missing = fetch_previous(base, args.out, args.files)
    except FetchError as exc:
        print(f"fetch_previous: BŁĄD pobierania poprzedniej publikacji: {exc}", file=sys.stderr)
        return 1
    print(f"fetch_previous: {url} → {args.out}: pobrano {', '.join(saved) or '—'}; "
          f"brak (404) {', '.join(missing) or '—'}")
    if not saved:
        print("fetch_previous: brak poprzedniej publikacji — pierwsza publikacja (importer zgłosi no_previous)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
