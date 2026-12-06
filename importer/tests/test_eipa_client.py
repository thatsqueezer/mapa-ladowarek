"""EIPA client without network: replaced transport (PLAN §6 WP2, docs/EIPA_ACCESS.md)."""

import gzip
import io
import json
import os
import socket
import tempfile
import unittest
import urllib.error
from contextlib import redirect_stderr
from unittest import mock

from importer import config, eipa_client
from importer import main as cli
from importer.eipa_client import EipaClient, EipaConfigError, EipaError, EipaRateLimitError, HttpResponse
from importer.tests import helpers as h

KEY = "0123456789abcdef0123456789abcdef"
ENV = {"EIPA_HASH": KEY}


def ok_body(resource):
    if resource == "dictionary":
        return json.dumps({"charging_mode": [], "connector_interface": []}).encode()
    return json.dumps({"data": [], "generated": "2026-12-06T10:35:06+01:00"}).encode()


class FakeTransport:
    """Returns queued responses per resource; records every requested URL."""

    def __init__(self, responses=None, default=None):
        self.responses = {k: list(v) for k, v in (responses or {}).items()}
        self.default = default
        self.calls = []

    def __call__(self, url, timeout):
        self.calls.append((url, timeout))
        resource = url.rstrip("/").split("/")[-2]
        queue = self.responses.get(resource)
        item = queue.pop(0) if queue else (self.default(resource) if self.default else HttpResponse(200, {}, ok_body(resource)))
        if isinstance(item, Exception):
            raise item
        return item


class ClientTestCase(unittest.TestCase):
    def make(self, transport, logs=None):
        self.sleeps = []
        self.logs = [] if logs is None else logs
        return EipaClient(environ=ENV, transport=transport, sleep=self.sleeps.append, log=self.logs.append)

    def assert_no_key(self, *texts):
        for text in texts:
            self.assertNotIn(KEY, str(text))


class KeyAndUrlTest(ClientTestCase):
    def test_key_only_from_environment(self):
        with self.assertRaises(EipaConfigError) as ctx:
            EipaClient(environ={}, transport=FakeTransport())
        self.assertIn("EIPA_HASH", str(ctx.exception))
        with self.assertRaises(EipaConfigError):
            EipaClient(environ={"EIPA_HASH": "   "}, transport=FakeTransport())
        with self.assertRaises(EipaConfigError) as ctx:
            EipaClient(environ={"EIPA_HASH": "abc/../def?x=1"}, transport=FakeTransport())
        self.assertNotIn("abc/../def", str(ctx.exception))

    def test_reads_os_environ_by_default(self):
        with mock.patch.dict(os.environ, {"EIPA_HASH": KEY}):
            transport = FakeTransport()
            EipaClient(transport=transport, log=lambda m: None).fetch("point")
        self.assertEqual(transport.calls[0][0], f"https://eipa.udt.gov.pl/reader/export-data/point/{KEY}")

    def test_url_and_masking(self):
        transport = FakeTransport()
        client = self.make(transport)
        data, info = client.fetch("pool")
        self.assertEqual(data["data"], [])
        self.assertEqual(transport.calls[0], (f"https://eipa.udt.gov.pl/reader/export-data/pool/{KEY}", config.TIMEOUT_S))
        self.assertEqual(info["url"], "https://eipa.udt.gov.pl/reader/export-data/pool/***")
        self.assert_no_key(info, client.downloads, *self.logs)
        self.assertTrue(any("export-data/pool/***" in line for line in self.logs))

    def test_mask_url_function(self):
        text = f"GET https://eipa.udt.gov.pl/reader/export-data/point/{KEY} failed; also export-data/dynamic/{KEY}?x"
        masked = eipa_client.mask_url(text)
        self.assert_no_key(masked)
        self.assertIn("export-data/point/***", masked)
        self.assertIn("export-data/dynamic/***?x", masked)

    def test_unknown_resource(self):
        with self.assertRaises(EipaError):
            self.make(FakeTransport()).fetch("tariffs")


class StaticFilesTest(ClientTestCase):
    def test_no_retry_for_static_files(self):
        for failure in (HttpResponse(500, {}, b"Internal error"), eipa_client.TransportError("timed out"),
                        HttpResponse(200, {}, b'{"data": [1, 2')):
            with self.subTest(failure=failure):
                transport = FakeTransport({"point": [failure]})
                client = self.make(transport)
                with self.assertRaises(EipaError) as ctx:
                    client.fetch("point")
                self.assertNotIsInstance(ctx.exception, EipaRateLimitError)
                self.assertEqual(len(transport.calls), 1)
                self.assertEqual(self.sleeps, [])
                self.assert_no_key(ctx.exception, *self.logs)
                self.assertIn("export-data/point/***", str(ctx.exception))

    def test_each_static_file_downloaded_at_most_once_per_run(self):
        transport = FakeTransport({"station": [HttpResponse(503, {}, b"")]})
        client = self.make(transport)
        client.fetch("operator")
        with self.assertRaises(EipaError):
            client.fetch("operator")
        with self.assertRaises(EipaError):
            client.fetch("station")
        with self.assertRaises(EipaError) as ctx:
            client.fetch("station")  # a failed attempt also used the limit
        self.assertIn("już pobierany", str(ctx.exception))
        self.assertEqual(len(transport.calls), 2)

    def test_http_404_is_not_retried_and_masked(self):
        transport = FakeTransport({"dynamic": [HttpResponse(404, {}, f"no such key {KEY}".encode())]})
        client = self.make(transport)
        with self.assertRaises(EipaError) as ctx:
            client.fetch("dynamic")
        self.assertEqual(len(transport.calls), 1)
        self.assertIn("HTTP 404", str(ctx.exception))
        self.assert_no_key(ctx.exception)

    def test_dictionary_without_data_wrapper(self):
        data, _ = self.make(FakeTransport()).fetch("dictionary")
        self.assertIn("charging_mode", data)

    def test_unexpected_shape(self):
        bad = HttpResponse(200, {}, json.dumps({"items": []}).encode())
        with self.assertRaises(EipaError) as ctx:
            self.make(FakeTransport({"operator": [bad]})).fetch("operator")
        self.assertIn("zmiana formatu", str(ctx.exception))
        with self.assertRaises(EipaError):
            self.make(FakeTransport({"dictionary": [HttpResponse(200, {}, b'{"data": []}')]})).fetch("dictionary")

    def test_gzip_body_is_decoded(self):
        body = gzip.compress(ok_body("station"))
        data, _ = self.make(FakeTransport({"station": [HttpResponse(200, {"content-encoding": "gzip"}, body)]})).fetch("station")
        self.assertEqual(data["data"], [])


class DynamicRetryTest(ClientTestCase):
    def test_two_retries_then_success(self):
        transport = FakeTransport({"dynamic": [HttpResponse(502, {}, b""), eipa_client.TransportError("timed out"),
                                               HttpResponse(200, {}, ok_body("dynamic"))]})
        client = self.make(transport)
        data, info = client.fetch("dynamic")
        self.assertEqual(data["data"], [])
        self.assertEqual(len(transport.calls), 3)
        self.assertEqual(info["attempt"], 3)
        self.assertEqual(self.sleeps, list(config.RETRY_DELAYS_S[:2]))

    def test_gives_up_after_two_retries(self):
        transport = FakeTransport({"dynamic": [HttpResponse(500, {}, b"")] * 5})
        client = self.make(transport)
        with self.assertRaises(EipaError) as ctx:
            client.fetch("dynamic")
        self.assertEqual(len(transport.calls), 1 + config.DYNAMIC_MAX_RETRIES)
        self.assertIn("prób: 3", str(ctx.exception))

    def test_truncated_json_is_retried(self):
        transport = FakeTransport({"dynamic": [HttpResponse(200, {}, b'{"data": ['), HttpResponse(200, {}, ok_body("dynamic"))]})
        self.make(transport).fetch("dynamic")
        self.assertEqual(len(transport.calls), 2)

    def test_unexpected_transport_exception_is_masked(self):
        transport = FakeTransport({"dynamic": [RuntimeError(f"boom https://x/export-data/dynamic/{KEY}")] * 3})
        client = self.make(transport)
        with self.assertRaises(EipaError) as ctx:
            client.fetch("dynamic")
        self.assert_no_key(ctx.exception, *self.logs)


class RateLimitTest(ClientTestCase):
    CASES = (
        HttpResponse(429, {}, b""),
        HttpResponse(403, {}, "Przekroczono limit pobrań. Spróbuj ponownie za godzinę.".encode()),
        HttpResponse(503, {}, b"Too Many Requests"),
        HttpResponse(200, {"content-type": "text/html"}, "<html>Dostęp zablokowany do końca godziny</html>".encode()),
        HttpResponse(200, {}, json.dumps({"error": "Download limit exceeded"}).encode()),
    )

    def test_limit_block_raises_without_retry(self):
        for resource in ("point", "dynamic"):
            for response in self.CASES:
                with self.subTest(resource=resource, status=response.status, body=response.body[:30]):
                    transport = FakeTransport({resource: [response, HttpResponse(200, {}, ok_body(resource))]})
                    client = self.make(transport)
                    with self.assertRaises(EipaRateLimitError) as ctx:
                        client.fetch(resource)
                    self.assertEqual(len(transport.calls), 1, "blokada limitu nie może być ponawiana")
                    self.assertEqual(self.sleeps, [])
                    self.assert_no_key(ctx.exception)


class UrllibTransportTest(unittest.TestCase):
    """The default transport, with urlopen patched (no network)."""

    URL = f"https://eipa.udt.gov.pl/reader/export-data/point/{KEY}"

    def test_success(self):
        response = mock.MagicMock()
        response.__enter__.return_value = response
        response.status = 200
        response.headers.items.return_value = [("Content-Type", "application/json"), ("Last-Modified", "x")]
        response.read.return_value = b'{"data": []}'
        with mock.patch("urllib.request.urlopen", return_value=response) as urlopen:
            result = eipa_client.urllib_transport(self.URL, 5)
        self.assertEqual(result.status, 200)
        self.assertEqual(result.headers["last-modified"], "x")
        request = urlopen.call_args[0][0]
        self.assertEqual(urlopen.call_args[1]["timeout"], 5)
        self.assertIn("mapa-ladowarek", request.get_header("User-agent"))

    def test_http_error_is_returned(self):
        error = urllib.error.HTTPError(self.URL, 429, "Too Many Requests", {}, io.BytesIO(b"limit"))
        with mock.patch("urllib.request.urlopen", side_effect=error):
            result = eipa_client.urllib_transport(self.URL, 5)
        self.assertEqual((result.status, result.body), (429, b"limit"))

    def test_network_error_message_has_no_key(self):
        for error in (urllib.error.URLError(f"cannot reach {self.URL}"), socket.timeout("timed out")):
            with mock.patch("urllib.request.urlopen", side_effect=error):
                client = EipaClient(environ=ENV, sleep=lambda s: None, log=lambda m: None)
                with self.assertRaises(EipaError) as ctx:
                    client.fetch("point")
            self.assertNotIn(KEY, str(ctx.exception))
            self.assertIsNone(ctx.exception.__cause__)
            self.assertTrue(ctx.exception.__suppress_context__)


class NoNetworkGuard(unittest.TestCase):
    def test_tests_do_not_open_sockets(self):
        """Sanity: a full CLI run with --fixtures never touches the network."""
        with mock.patch("socket.socket", side_effect=AssertionError("dostęp do sieci w teście")), \
                tempfile.TemporaryDirectory() as tmp, redirect_stderr(io.StringIO()):
            code = cli.main(["--out", tmp, "--fixtures", h.SYNTHETIC, "--generated-at", "2026-12-06T09:50:00Z"])
        self.assertEqual(code, 0)


class CliDownloadTest(unittest.TestCase):
    """main.py with the client's transport replaced: synthetic files served as if from EIPA."""

    def serve_synthetic(self, resource):
        with open(os.path.join(h.SYNTHETIC, f"{resource}.json"), "rb") as handle:
            return HttpResponse(200, {"content-type": "application/json"}, handle.read())

    def run_cli(self, transport, extra=()):
        with mock.patch.dict(os.environ, ENV), \
                mock.patch.object(eipa_client, "urllib_transport", transport), \
                tempfile.TemporaryDirectory() as tmp, redirect_stderr(io.StringIO()) as err:
            out = os.path.join(tmp, "out")
            raw = os.path.join(tmp, "raw")
            code = cli.main(["--out", out, "--generated-at", "2026-12-06T09:50:00Z", "--save-raw", raw, *extra])
            written = sorted(os.listdir(out)) if os.path.isdir(out) else []
            saved = sorted(os.listdir(raw)) if os.path.isdir(raw) else []
            documents = {n: h.load(os.path.join(out, n)) for n in written}
        return code, written, saved, documents, err.getvalue()

    def test_download_and_import(self):
        transport = FakeTransport(default=self.serve_synthetic)
        code, written, saved, documents, log = self.run_cli(transport)
        self.assertEqual(code, cli.EXIT_OK, log)
        self.assertEqual(written, ["dynamic.json", "meta.json", "network_stats.json", "quality.json", "stations.json"])
        self.assertEqual(saved, ["dictionary.json", "dynamic.json", "operator.json", "point.json", "pool.json", "station.json"])
        self.assertEqual([c[0].split("/")[-2] for c in transport.calls], list(config.RESOURCES))
        self.assertEqual(documents["stations.json"], h.load(os.path.join(h.SITE, "stations.json")))
        self.assertNotIn(KEY, log)
        self.assertIn("export-data/dynamic/***", log)

    def test_rate_limit_stops_without_output(self):
        transport = FakeTransport({"pool": [HttpResponse(429, {}, b"")]}, default=self.serve_synthetic)
        code, written, _, _, log = self.run_cli(transport)
        self.assertEqual(code, cli.EXIT_RATE_LIMIT)
        self.assertEqual(written, [])
        self.assertIn("BLOKADA LIMITU", log)
        self.assertEqual([c[0].split("/")[-2] for c in transport.calls], ["dictionary", "operator", "pool"])
        self.assertNotIn(KEY, log)

    def test_download_error_exit_code(self):
        transport = FakeTransport({"dynamic": [HttpResponse(500, {}, b"")] * 3}, default=self.serve_synthetic)
        with mock.patch.object(config, "RETRY_DELAYS_S", (0, 0)), mock.patch("time.sleep"):
            code, written, _, _, log = self.run_cli(transport)
        self.assertEqual(code, cli.EXIT_DOWNLOAD)
        self.assertEqual(written, [])
        self.assertNotIn(KEY, log)

    def test_missing_key(self):
        with mock.patch.dict(os.environ, {}, clear=True), tempfile.TemporaryDirectory() as tmp, \
                redirect_stderr(io.StringIO()) as err:
            code = cli.main(["--out", tmp])
        self.assertEqual(code, cli.EXIT_DOWNLOAD)
        self.assertIn("EIPA_HASH", err.getvalue())


if __name__ == "__main__":
    unittest.main()
