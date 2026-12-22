from __future__ import annotations

import asyncio
import time
import unittest
from unittest.mock import patch

from core.errors import (
    GatewayError,
    INVALID_ARGUMENT,
    PROVIDER_REJECTED,
    PROVIDER_TIMEOUT,
    PROVIDER_UNAVAILABLE,
    RATE_LIMITED,
    UNSUPPORTED_MEDIA_TYPE,
)
from core.limits import InMemoryRateLimiter, RequestQuota
from core.policy import CallerIdentity
from tests.fake_upstream import HANGING_IMAGE, OK_IMAGE, PNG_BYTES, ScriptedUpstream, json_reply
from tests.helpers import fresh_image_gateway, fresh_localimage_gateway, fresh_phase4_gateway, fresh_phase5_gateway

HOST = "Bearer test-host-token"


class LimiterRefundTests(unittest.TestCase):
    def test_refund_is_ignored_after_the_window_was_reset(self) -> None:
        limiter = InMemoryRateLimiter()
        with patch("core.limits.monotonic", return_value=100):
            charge = limiter.check("image", limit=1, window_seconds=10)
        with patch("core.limits.monotonic", return_value=111):
            limiter.check("image", limit=1, window_seconds=10)
            self.assertFalse(limiter.refund(charge))
            with self.assertRaises(GatewayError):
                limiter.check("image", limit=1, window_seconds=10)

    def test_repeated_refunds_never_create_extra_quota(self) -> None:
        limiter = InMemoryRateLimiter()
        charge = limiter.check("image", limit=1, window_seconds=10)
        self.assertTrue(limiter.refund(charge))
        self.assertFalse(limiter.refund(charge))
        limiter.check("image", limit=1, window_seconds=10)
        with self.assertRaises(GatewayError):
            limiter.check("image", limit=1, window_seconds=10)

    def test_request_quota_refunds_its_own_charge_once(self) -> None:
        limiter = InMemoryRateLimiter()
        limiter.check("image", limit=2, window_seconds=10)
        quota = RequestQuota(limiter)
        quota.check("image", limit=2, window_seconds=10)
        quota.refund()
        quota.refund()
        limiter.check("image", limit=2, window_seconds=10)
        with self.assertRaises(GatewayError) as full:
            limiter.check("image", limit=2, window_seconds=10)
        self.assertEqual(full.exception.code, RATE_LIMITED)

    def test_unlimited_and_non_refundable_charges(self) -> None:
        limiter = InMemoryRateLimiter()
        quota = RequestQuota(limiter)
        self.assertIsNone(quota.check("unlimited", limit=0, window_seconds=10))
        quota.check("room", limit=1, window_seconds=10, refundable=False)
        quota.refund()
        with self.assertRaises(GatewayError):
            quota.check("room", limit=1, window_seconds=10)


class QuotaRefundTests(unittest.TestCase):
    def finish(self, services, dispatcher, tool_name, arguments):
        """Dispatch one call and wait for its job; returns the error code, or None on success."""
        result = asyncio.run(dispatcher.dispatch(tool_name, arguments, authorization=HOST))
        if not result["ok"]:
            return result["error"]["code"]
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline:
            job = services.jobs.get(result["job_id"], CallerIdentity("host_assistant", "admin", True))
            if job.status in {"succeeded", "failed"}:
                return job.error_code
            time.sleep(0.01)
        self.fail("job did not finish")

    def image_gateway(self, replies, *, quota: int, total_timeout: float = 5):
        upstream = ScriptedUpstream(self, replies)
        services, _, dispatcher = fresh_image_gateway()
        self.addCleanup(services.close)
        services.config.raw["limits"]["image_jobs_per_caller_per_day"] = quota
        services.config.raw["modules"]["image"]["total_timeout_seconds"] = total_timeout
        services.config.raw["modules"]["image"]["openai_compatible"]["base_url"] = upstream.url
        artifact = services.artifacts.create_from_bytes(
            kind="image", mime_type="image/png", extension="png", data=PNG_BYTES, owner="host_assistant", source_tool="test"
        )
        return services, dispatcher, {"prompt": "edit", "image_artifact_id": artifact.id}

    def test_image_edit_refunds_timeouts_and_upstream_errors(self) -> None:
        replies = [HANGING_IMAGE, json_reply(500, {}), json_reply(429, {}), json_reply(400, {}), OK_IMAGE, OK_IMAGE]
        services, dispatcher, arguments = self.image_gateway(replies, quota=2, total_timeout=0.3)
        codes = [self.finish(services, dispatcher, "image_edit", arguments) for _ in range(4)]
        self.assertEqual(codes, [PROVIDER_TIMEOUT, PROVIDER_UNAVAILABLE, RATE_LIMITED, PROVIDER_REJECTED])

        services.config.raw["modules"]["image"]["total_timeout_seconds"] = 5
        self.assertIsNone(self.finish(services, dispatcher, "image_edit", arguments))
        self.assertIsNone(self.finish(services, dispatcher, "image_edit", arguments))
        self.assertEqual(self.finish(services, dispatcher, "image_edit", arguments), RATE_LIMITED)

    def test_image_generate_refunds_upstream_errors(self) -> None:
        services, dispatcher, _ = self.image_gateway([json_reply(500, {}), OK_IMAGE], quota=1)
        arguments = {"prompt": "draw"}
        self.assertEqual(self.finish(services, dispatcher, "image_generate", arguments), PROVIDER_UNAVAILABLE)
        self.assertIsNone(self.finish(services, dispatcher, "image_generate", arguments))
        self.assertEqual(self.finish(services, dispatcher, "image_generate", arguments), RATE_LIMITED)

    def test_internal_error_refunds(self) -> None:
        services, dispatcher, arguments = self.image_gateway([OK_IMAGE, OK_IMAGE], quota=1)
        with patch("modules.image.service._resolve_output", side_effect=RuntimeError("boom")):
            self.assertEqual(self.finish(services, dispatcher, "image_edit", arguments), "INTERNAL_ERROR")
        self.assertIsNone(self.finish(services, dispatcher, "image_edit", arguments))

    def test_caller_errors_neither_spend_nor_return_quota(self) -> None:
        services, dispatcher, arguments = self.image_gateway([OK_IMAGE], quota=1)
        self.assertIsNone(self.finish(services, dispatcher, "image_edit", arguments))
        self.assertEqual(self.finish(services, dispatcher, "image_edit", {"prompt": "edit"}), INVALID_ARGUMENT)
        self.assertEqual(self.finish(services, dispatcher, "image_edit", arguments), RATE_LIMITED)

    def test_local_image_generate_refunds(self) -> None:
        upstream = ScriptedUpstream(self, [json_reply(500, {}), json_reply(500, {})])
        services, _, dispatcher = fresh_localimage_gateway()
        self.addCleanup(services.close)
        services.config.raw["limits"]["image_jobs_per_caller_per_day"] = 1
        services.config.raw["modules"]["localimage"]["comfyui"]["base_url"] = upstream.url
        codes = [self.finish(services, dispatcher, "local_image_generate", {"prompt": "draw"}) for _ in range(2)]
        self.assertEqual(codes, [PROVIDER_UNAVAILABLE, PROVIDER_UNAVAILABLE])

    def test_tts_refunds_including_unusable_audio(self) -> None:
        upstream = ScriptedUpstream(self, [json_reply(500, {}), (200, "audio/flac", b"flac"), (200, "audio/wav", b"wav")])
        services, _, dispatcher = fresh_phase4_gateway()
        self.addCleanup(services.close)
        services.config.raw["limits"]["tts_jobs_per_caller_per_day"] = 1
        services.config.raw["modules"]["tts"]["provider"] = "local_http"
        services.config.raw["modules"]["tts"]["local_http"]["url"] = upstream.url
        codes = [self.finish(services, dispatcher, "tts_synthesize", {"text": "hello"}) for _ in range(4)]
        self.assertEqual(codes, [PROVIDER_UNAVAILABLE, UNSUPPORTED_MEDIA_TYPE, None, RATE_LIMITED])

    def test_printing_refunds(self) -> None:
        upstream = ScriptedUpstream(self, [json_reply(500, {}), json_reply(200, {"job_id": "bridge-1"})])
        services, _, dispatcher = fresh_phase5_gateway()
        self.addCleanup(services.close)
        services.config.raw["limits"]["print_jobs_per_caller_per_day"] = 1
        services.config.raw["modules"]["printer"]["bridge_http"]["url"] = upstream.url
        artifact = services.artifacts.create_from_bytes(
            kind="document", mime_type="application/pdf", extension="pdf", data=b"%PDF", owner="host_assistant", source_tool="test"
        )
        arguments = {"printer_id": "office_pdf", "artifact_id": artifact.id}
        codes = [self.finish(services, dispatcher, "printer_print_file", arguments) for _ in range(3)]
        self.assertEqual(codes, [PROVIDER_UNAVAILABLE, None, RATE_LIMITED])


if __name__ == "__main__":
    unittest.main()
