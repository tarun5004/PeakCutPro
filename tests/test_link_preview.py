"""Public storyboard previews with fake metadata and a simulated image CDN."""
import base64
from io import BytesIO
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, ".")
DATA = tempfile.TemporaryDirectory(prefix="pc-link-preview-")
os.environ.update(PEAKCUT_DATA=DATA.name, DATABASE_URL="", PEAKCUT_ACCOUNTS="1",
                  PEAKCUT_PUBLIC_URL="http://127.0.0.1:8765", PEAKCUT_FETCH_MODEL="0", PEAKCUT_UPDATE_CHECK="0",
                  PEAKCUT_AZURE_STORAGE_ACCOUNT="", PEAKCUT_STORAGE_FILE=str(Path(DATA.name) / "storage.json"))

import httpx
from fastapi.testclient import TestClient
from PIL import Image
from studio import auth, config, db, link_preview, media, server


class LinkPreviewTest(unittest.TestCase):
    VIDEO = "Ab1cD2eF3g4"
    WATCH = f"https://www.youtube.com/watch?v={VIDEO}"
    BASE = f"https://i.ytimg.com/sb/{VIDEO}/storyboard3_L1/"

    def info(self):
        return {"duration": 12, "availability": "public", "formats": [{"format_note": "storyboard", "width": 120,
                "height": 68, "rows": 1, "columns": 2, "fps": 1,
                "fragments": [{"url": f"{self.BASE}M{i}.jpg?sigh=fixture", "duration": 2} for i in range(6)]}]}

    def test_public_endpoint_uses_only_bounded_static_images(self):
        db.init()
        user, _ = auth._create("preview-owner@example.test", "Owner", google_sub="preview-owner")
        headers = {"Cookie": f"{auth.COOKIE}={auth.start_session(user.id)}"}
        api = TestClient(server.app, base_url=config.PUBLIC_URL, client=("127.0.0.1", 50000))
        self.addCleanup(api.close)
        link_preview._preview.cache_clear()
        self.addCleanup(link_preview._preview.cache_clear)
        sheet = Image.new("RGB", (240, 68), "red")
        sheet.paste("blue", (120, 0, 240, 68))
        with BytesIO() as buf:
            sheet.save(buf, "JPEG")
            jpeg = buf.getvalue()
        extractor = Mock()
        extractor.__enter__ = Mock(return_value=extractor)
        extractor.__exit__ = Mock(return_value=None)
        extractor.extract_info.return_value = self.info()
        with patch.object(media, "_ydl", return_value=extractor) as ydl:
            metadata = link_preview._probe_in_worker(self.VIDEO)
        opts = ydl.call_args.args[0]
        self.assertEqual(opts["proxy"], "")
        self.assertEqual(opts["extractor_args"]["youtube"]["player_client"], ["web"])
        extractor.extract_info.assert_called_once_with(self.WATCH, download=False, process=False, ie_key="Youtube")
        self.assertEqual(len(metadata["samples"]), 12)

        original_client = httpx.Client
        requested = []

        def good_cdn(request):
            requested.append(str(request.url))
            self.assertTrue(str(request.url).startswith(self.BASE), request.url)
            return httpx.Response(200, headers={"content-type": "image/jpeg"}, stream=httpx.ByteStream(jpeg))

        def fake_client(**kwargs):
            self.assertFalse(kwargs["follow_redirects"])
            self.assertFalse(kwargs["trust_env"])
            return original_client(transport=httpx.MockTransport(good_cdn), **kwargs)

        route = "/api/preview/frames"
        with patch.object(link_preview, "_read_metadata", return_value=metadata) as read, patch.object(httpx, "Client", fake_client):
            self.assertEqual(api.get(route, params={"url": self.WATCH}).status_code, 401)
            response = api.get(route, params={"url": self.WATCH}, headers=headers)
            self.assertEqual(response.status_code, 200, response.text)
            result = response.json()
            self.assertEqual(result["duration"], 12)
            self.assertEqual(len(result["frames"]), 12)
            for at, channel in ((0, 0), (1, 2)):
                encoded = result["frames"][at].removeprefix("data:image/jpeg;base64,")
                with Image.open(BytesIO(base64.b64decode(encoded))) as image:
                    self.assertGreater(image.getpixel((60, 34))[channel], 225)
            alias = "https://youtu.be/" + self.VIDEO
            self.assertEqual(api.get(route, params={"url": alias}, headers=headers).json(), result)
            self.assertEqual(api.get(route, params={"url": "https://www.twitch.tv/videos/123"}, headers=headers).json(),
                             {"duration": 0, "frames": []})
            self.assertEqual(api.get(route, params={"url": "https://example.invalid/v"}, headers=headers).status_code, 400)
            self.assertEqual(api.get(route, params={"url": self.WATCH + "&x=" + "x" * 500}, headers=headers).status_code, 400)
            read.assert_called_once_with(self.VIDEO)
        self.assertEqual(len(requested), 6)

        redirect_requests = []

        def redirected(request):
            redirect_requests.append(str(request.url))
            return httpx.Response(302, headers={"location": "https://example.invalid/image.jpg"})

        self.assertEqual(link_preview._select({**self.info(), "availability": "needs_auth"}, self.VIDEO)["samples"], [])
        with patch.object(httpx, "Client", lambda **kwargs: original_client(transport=httpx.MockTransport(redirected), **kwargs)):
            self.assertEqual(link_preview._frames(self.VIDEO, metadata), [])
        self.assertTrue(redirect_requests)
        self.assertTrue(all(url.startswith(self.BASE) for url in redirect_requests))
        self.assertFalse(link_preview._sheet_url(self.BASE.replace("i.ytimg.com", "example.invalid") + "M0.jpg", self.VIDEO))
        with original_client(transport=httpx.MockTransport(lambda _: httpx.Response(200, headers={
                "content-type": "image/jpeg", "content-length": str(link_preview._MAX_SHEET_BYTES + 1)}))) as client:
            self.assertEqual(link_preview._get_sheet(client, self.BASE + "M0.jpg", float("inf")), b"")


if __name__ == "__main__":
    try:
        unittest.main()
    finally:
        db.engine.dispose()
        DATA.cleanup()
