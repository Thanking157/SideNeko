"""Tests for the single-IPA installer, including the shell entry point."""

import http.client
import io
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import helpers

import build
from sideneko import VERSION, app, catalog, state, update, web


class ReleaseTests(unittest.TestCase):
    def setUp(self):
        self.url = catalog.RELEASES + "v1.0.4/SideNeko.ipa"
        self.manifest = {"available": True, "version": "v1.0.4", "downloadURL": self.url,
                         "sha256": "a" * 64}

    def test_only_pinned_sideneko_asset_is_accepted(self):
        self.assertEqual(catalog.release_asset(self.manifest), (self.url, "a" * 64))
        for rejected in (
            {"downloadURL": self.url.replace("SideNeko.ipa", "Other.ipa")},
            {"downloadURL": self.url.replace("v1.0.4", "latest")},
            {"downloadURL": "https://example.invalid/SideNeko.ipa"},
            {"sha256": None}, {"available": False}, {"version": "../v1.0.4"},
        ):
            with self.subTest(rejected=rejected), self.assertRaises(catalog.CatalogError):
                catalog.release_asset(dict(self.manifest, **rejected))

    def test_bad_hash_leaves_previous_download_intact(self):
        class Response(io.BytesIO):
            ok = True
            chunk = io.BytesIO.read
            def content_length(self):
                return len(self.getvalue())

        class Connection:
            def get(self, url):
                return Response(b"incorrect")

        with tempfile.TemporaryDirectory() as folder, patch.dict(os.environ, {"SIDENEKO_HOME": folder}):
            target = Path(state.path("SideNeko.ipa"))
            target.write_bytes(b"previous")
            with patch.object(catalog, "client", return_value=Connection()), \
                 patch.object(catalog, "read_small", return_value=json.dumps(self.manifest)):
                with self.assertRaisesRegex(catalog.CatalogError, "SHA-256"):
                    catalog.download(lambda *_: None, lambda: None)
            self.assertEqual(target.read_bytes(), b"previous")
            self.assertEqual(list(Path(folder).iterdir()), [target])


class ShellTests(unittest.TestCase):
    def test_shell_checks_zip_and_installed_command_checks_it_again(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            docs = root / "Documents"
            docs.mkdir()
            shims = root / "shims"
            shims.mkdir()
            shim = shims / "python3"
            shim.write_text(f'#!/bin/sh\nif [ "$1" = "{docs}/bin/sideneko" ]; then\n'
                            f'  exec "{sys.executable}" "$1" --version\nfi\n'
                            f'exec "{sys.executable}" "$@"\n')
            shim.chmod(0o755)
            curl = shims / "curl"
            curl.write_text('#!/bin/sh\ncp "$TEST_ARCHIVE" "$7"\n')
            curl.chmod(0o755)
            source = Path(build.OUT)
            fake = root / "archive"
            fake.write_bytes(b"bad zip")
            env = dict(os.environ, HOME=temporary, TERM_PROGRAM="a-Shell",
                       PATH=str(shims) + os.pathsep + os.environ["PATH"], TEST_ARCHIVE=str(fake),
                       SIDENEKO_HOME=str(docs / ".sideneko"))
            script = Path(build.INSTALL).read_bytes()
            result = subprocess.run(["sh"], input=script, env=env, capture_output=True, check=True, timeout=15)
            self.assertIn(b"SHA-256 mismatch", result.stderr)
            self.assertFalse((docs / "bin/sideneko").exists())
            env["TEST_ARCHIVE"] = str(source)
            result = subprocess.run(["sh"], input=script, env=env, capture_output=True, check=True, timeout=15)
            self.assertIn(f"Installed SideNeko bootstrap {VERSION}".encode(), result.stdout)
            archive = docs / ".sideneko/app" / (docs / ".sideneko/app/current").read_text()
            archive.write_bytes(b"tampered")
            result = subprocess.run([sys.executable, str(docs / "bin/sideneko"), "--version"],
                                    env=env, capture_output=True, timeout=15)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn(b"Paste its install line again", result.stdout)

    def test_failed_update_keeps_current(self):
        with tempfile.TemporaryDirectory() as temporary, patch.dict(os.environ, {"SIDENEKO_HOME": temporary + "/.sideneko"}):
            root = Path(temporary)
            archive = root / "archive"
            archive.write_bytes(Path(build.OUT).read_bytes())
            digest = catalog.sha256_of(archive)
            update.place(archive, digest)
            previous = update.current()
            with patch.object(catalog, "read_small", side_effect=[b"SHA256=" + b"a" * 64, b"corrupt"]):
                with self.assertRaisesRegex(RuntimeError, "SHA-256"):
                    update.run(lambda _: None)
            self.assertEqual(update.current(), previous)
            self.assertEqual(catalog.sha256_of(previous), digest)


class LoopbackTests(unittest.TestCase):
    def test_loopback_guards_and_fixed_action(self):
        with socket.socket() as probe:
            probe.bind(("127.0.0.1", 0))
            port = probe.getsockname()[1]
        with patch.object(app.App, "check_network"), patch.object(app.App, "start_install") as install:
            instance = app.App()
            server = web.Web(instance, port, "a" * 32)
            server.start()
            self.addCleanup(server.stop)

            def request(path, body=None, **headers):
                connection = http.client.HTTPConnection("127.0.0.1", port)
                try:
                    connection.request("GET" if body is None else "POST", path, body, headers)
                    response = connection.getresponse()
                    return response.status, response.read(), response.headers
                finally:
                    connection.close()

            key = "/" + "a" * 32
            self.assertEqual(request("/api/state")[0], 404)
            self.assertEqual(request(key + "/api/state", Host="example.invalid")[0], 403)
            status, body, headers = request(key + "/api/state")
            self.assertEqual(status, 200)
            self.assertIn("frame-ancestors 'none'", headers["Content-Security-Policy"])
            self.assertEqual(headers["Cache-Control"], "no-store")
            self.assertNotIn("account", json.loads(body))
            action = key + "/api/action"
            self.assertEqual(request(action, b'{}')[0], 403)
            self.assertEqual(request(action, b'{}', Origin="https://example.invalid")[0], 403)
            origin = {"Origin": f"http://127.0.0.1:{port}", "Content-Type": "application/json"}
            _, body, _ = request(action, b'{"action":"custom_link","url":"https://example.invalid"}', **origin)
            self.assertFalse(json.loads(body)["ok"])
            install.assert_not_called()
            _, body, _ = request(action, b'{"action":"install","url":"https://example.invalid"}', **origin)
            self.assertTrue(json.loads(body)["ok"])
            install.assert_called_once_with()
            install.reset_mock()
            _, body, _ = request(action, b'{"action":"install-mobile"}', **origin)
            self.assertTrue(json.loads(body)["ok"])
            install.assert_called_once_with(mobile_data=True)


class MobileDataTests(unittest.TestCase):
    def test_mobile_route_checks_the_tunnel_without_requiring_wifi(self):
        session = app.session_mod
        with patch.object(session, "override_endpoint", return_value=None), \
             patch.object(session.netinfo, "wifi_joined", return_value=False), \
             patch.object(session, "udp_echo", return_value=True) as echo:
            self.assertEqual(session.route(), session.NO_WIFI)
            echo.assert_not_called()
            self.assertIsNone(session.route(allow_without_wifi=True))
            echo.assert_called_once()

    def test_mobile_reinstall_checks_the_tunnel_again_before_install(self):
        from unittest.mock import Mock
        with patch.object(app.App, "check_network"), patch.object(app.flow, "load_record"):
            instance = app.App()
            instance.local.mobile_data = True
            renewed_tunnel = Mock()
            instance.device = Mock(side_effect=[Mock(), renewed_tunnel])
            instance.mobile_prompt = Mock()
            instance.apple = Mock()
            instance.team = Mock()
            instance.context = Mock()
            with patch.object(app.catalog, "download"), patch.object(app.install, "shared"), \
                 patch.object(app.install, "sign"), patch.object(app.install, "install") as install, \
                 patch.object(app.install, "signed_path", return_value=""), \
                 patch.object(app.os, "remove", side_effect=FileNotFoundError):
                self.assertTrue(instance.install_run()["trust"])
            self.assertEqual(instance.device.call_count, 2)
            instance.mobile_prompt.assert_called_once()
            install.assert_called_once()
            self.assertIs(install.call_args.args[0], renewed_tunnel)


if __name__ == "__main__":
    unittest.main()
