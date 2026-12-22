"""Request cancellation boundaries; HTTP transport is always mocked, no provider calls."""
import json
import os
from pathlib import Path
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch

_data = tempfile.TemporaryDirectory(prefix="pc-ai-cancel-")
os.environ.update(PEAKCUT_DATA=_data.name, DATABASE_URL="")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from studio import ai, brain, config, editor_render


class Cancellation(unittest.TestCase):
    def response(self, provider, status=200):
        text = json.dumps({"title": "Suggestion", "description": "Grounded", "hashtags": []})
        data = {
            "gemini": {"candidates": [{"content": {"parts": [{"text": text}]}}],
                       "usageMetadata": {"promptTokenCount": 10, "totalTokenCount": 30}},
            "openai": {"choices": [{"message": {"content": text}}],
                       "usage": {"prompt_tokens": 10, "completion_tokens": 20}},
            "anthropic": {"content": [{"type": "text", "text": text}],
                          "usage": {"input_tokens": 10, "output_tokens": 20}},
        }[provider] if status == 200 else {"error": "unsupported option"}
        import httpx
        return httpx.Response(status, json=data)

    def test_cancel_before_initial_http_request_for_every_adapter(self):
        for provider in ("gemini", "openai", "anthropic"):
            with self.subTest(provider=provider), patch.object(ai, "provider", return_value=provider), \
                    patch.object(ai.httpx, "post") as post:
                event = threading.Event()
                event.set()
                with self.assertRaises(editor_render.Cancelled):
                    ai.call("model", "prompt", brain.SCHEMA,
                            check_cancel=lambda: editor_render._check(event))
                post.assert_not_called()

    def test_cancel_prevents_every_compatibility_renegotiation_request(self):
        for provider, rejected_count in (("gemini", 1), ("openai", 1), ("openai", 2)):
            for status in (400, 422):
                with self.subTest(provider=provider, status=status, rejected_count=rejected_count):
                    event, requests = threading.Event(), []
                    def post(*args, **kwargs):
                        requests.append(kwargs["json"])
                        if len(requests) == rejected_count:
                            event.set()
                        return self.response(provider, status if len(requests) <= rejected_count else 200)
                    with patch.object(ai, "provider", return_value=provider), \
                            patch.object(ai.httpx, "post", side_effect=post):
                        with self.assertRaises(editor_render.Cancelled):
                            ai.call("model", "prompt", brain.SCHEMA,
                                    check_cancel=lambda: editor_render._check(event))
                    self.assertEqual(len(requests), rejected_count)

    def test_compatibility_negotiation_still_works_without_cancellation(self):
        for provider, statuses in (("gemini", [422, 200]), ("openai", [400, 422, 200])):
            with self.subTest(provider=provider), patch.object(ai, "provider", return_value=provider), \
                    patch.object(ai.httpx, "post", side_effect=[self.response(provider, s) for s in statuses]) as post:
                answer, sent, wrote = ai.call("model", "prompt", brain.SCHEMA)
                self.assertEqual(answer["title"], "Suggestion")
                self.assertEqual((sent, wrote), (10, 20))
                self.assertEqual(post.call_count, len(statuses))

    def test_legacy_unreadable_retries_and_falls_back_with_usage_preserved(self):
        with patch.object(config, "ai_ready", return_value=True), \
                patch.object(ai, "models", return_value=["first", "fallback"]), \
                patch.object(ai, "call", side_effect=[ai.Unreadable("unusable", 10, 20)] * 3 + [({"title": "ok"}, 3, 4)]) as provider, \
                patch.object(brain.usage, "record") as record:
            answer, model, tokens = brain.ask_ai("prompt")
        self.assertEqual((answer, model, tokens), ({"title": "ok"}, "fallback", 7))
        self.assertEqual([call.args[0] for call in provider.call_args_list], ["first", "first", "first", "fallback"])
        self.assertEqual([call.args[:2] for call in record.call_args_list], [(10, 20)] * 3 + [(3, 4)])

    def test_bounded_request_sends_the_output_limit_without_http_negotiation(self):
        for provider, token_field in (("gemini", "maxOutputTokens"), ("openai", "max_completion_tokens"),
                                      ("anthropic", "max_tokens")):
            with self.subTest(provider=provider), patch.object(ai, "provider", return_value=provider), \
                    patch.object(ai.httpx, "post", return_value=self.response(provider, 422)) as post:
                with self.assertRaises(ai.AIError):
                    ai.call("model", "prompt", brain.SCHEMA, max_output_tokens=640)
                self.assertEqual(post.call_count, 1)
                body = post.call_args.kwargs["json"]
                self.assertEqual(body.get("generationConfig", body)[token_field], 640)


if __name__ == "__main__":
    unittest.main()
