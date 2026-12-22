"""Isolated compatibility contracts; no downloads or provider requests."""
import ast
import os
import hashlib
import io
import ssl
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch
sys.path.insert(0, ".")
from studio import ai, fetch_model, media


class Compatibility(unittest.TestCase):
    def test_asr_fixture_overrides_external_model_paths(self):
        # Run only the fixture prelude and real dotenv loader against a controlled file.
        # Never import a copied config module or read the checkout's .env.
        fixture = Path("tests/test_asr_worker.py").read_text(encoding="utf-8").split("sys.path.insert", 1)[0]
        tree = ast.parse(Path("studio/config.py").read_text(encoding="utf-8"))
        loader = next(node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name == "_load_dotenv")
        module = ast.Module(body=[loader], type_ignores=[])
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            external = root / "external-models"
            (root / ".env").write_text(f"PEAKCUT_MODELS={external}\n", encoding="utf-8")
            local = root / "fixture"
            with patch.dict(os.environ, {"PEAKCUT_MODELS": str(external)}), patch("tempfile.mkdtemp", return_value=str(local)):
                exec(compile(fixture, "fixture-prelude", "exec"), {})
                self.assertEqual(os.environ.get("PEAKCUT_MODELS"), str(local / "models"))
                namespace = {"ROOT": root, "Path": Path, "os": os}
                exec(compile(module, "controlled-dotenv-loader", "exec"), namespace)
                namespace["_load_dotenv"]()
                self.assertEqual(os.environ["PEAKCUT_MODELS"], str(local / "models"))
            self.assertFalse(external.exists())

    def test_ssl_bundle(self):
        ctx = Mock()
        with patch.object(fetch_model.ssl, "create_default_context", return_value=ctx), patch.dict(sys.modules, certifi=SimpleNamespace(where=lambda: "bundle.pem")):
            self.assertIs(fetch_model._ssl_context(), ctx)
        ctx.load_verify_locations.assert_called_once_with(cafile="bundle.pem")

    def test_verification_stays_enabled(self):
        for bundle in (None, SimpleNamespace(where=lambda: "missing-bundle.pem")):
            with patch.dict(sys.modules, certifi=bundle):
                ctx = fetch_model._ssl_context()
            self.assertTrue(ctx.check_hostname)
            self.assertEqual(ctx.verify_mode, ssl.CERT_REQUIRED)

    def test_ssl_optional_and_failures(self):
        ctx = Mock()
        with patch.object(fetch_model.ssl, "create_default_context", return_value=ctx), patch.dict(sys.modules, certifi=None):
            self.assertIs(fetch_model._ssl_context(), ctx)
        ctx.load_verify_locations.assert_not_called()
        ctx.load_verify_locations.side_effect = OSError("missing bundle")
        with patch.object(fetch_model.ssl, "create_default_context", return_value=ctx), patch.dict(sys.modules, certifi=SimpleNamespace(where=lambda: "gone")):
            self.assertIs(fetch_model._ssl_context(), ctx)
        with patch.object(fetch_model.ssl, "create_default_context", side_effect=OSError("roots")):
            with self.assertRaises(OSError):
                fetch_model._ssl_context()

    def test_save_context_bytes_digest(self):
        response = io.BytesIO(b"archive")
        response.headers = {"Content-Length": "7"}
        ctx = object()
        with tempfile.TemporaryDirectory() as directory, patch.object(fetch_model, "_ssl_context", return_value=ctx), patch.object(fetch_model.urllib.request, "urlopen", return_value=response) as opened:
            dest = Path(directory) / "download"
            self.assertEqual(fetch_model._save("en", dest), hashlib.sha256(b"archive").hexdigest())
            self.assertEqual(dest.read_bytes(), b"archive")
            opened.assert_called_once_with(fetch_model.MODELS["en"][2], timeout=fetch_model.WAIT, context=ctx)
            self.assertEqual(fetch_model.state["en"]["percent"], 99)

    def test_downloader_options(self):
        ctor = Mock()
        with patch.dict(sys.modules, yt_dlp=SimpleNamespace(YoutubeDL=ctor)):
            media._ydl({})
            opts = ctor.call_args.args[0]
            self.assertEqual((opts["file_access_retries"], opts["socket_timeout"], opts["noplaylist"], opts["concurrent_fragment_downloads"]), (10, 20, True, 4))
            media._ydl({"file_access_retries": 2})
            self.assertEqual(ctor.call_args.args[0]["file_access_retries"], 2)

    @patch.object(ai, "models", return_value=["example"])
    @patch.object(ai, "provider", return_value="openai")
    def test_diagnostics(self, *_):
        for setting in ("temperature", "top_p", "max_tokens", "response_format", "thinking"):
            with self.subTest(setting=setting):
                self.assertEqual(ai.explain(Exception(f"HTTP 400 `{setting}` is deprecated for this model")), "")
        self.assertEqual(ai.explain(Exception("HTTP 400 model X: temperature is deprecated")), "")
        for text in ("model foo.1 was retired; remove temperature", "model X retired", "deprecated model", "no longer available", "discontinued", "model X is retired; temperature unsupported", "deprecated model X; use response_format", "model example-1.2 is retired; temperature unsupported"):
            with self.subTest(text=text):
                self.assertIn("has retired", ai.explain(Exception(text)))
        for text, expected in (("HTTP 401 deprecated model", "refused the key"), ("HTTP 403 permission", "refused the key"), ("HTTP 404 model missing", "doesn't know"), ("HTTP 429 rate limit", "hit its limit"), ("HTTP 503 retired", "very busy"), ("connection timed out", "couldn't reach")):
            self.assertIn(expected, ai.explain(Exception(text)))


if __name__ == "__main__":
    unittest.main()
