import io
import json
import os
import unittest
import urllib.error
from unittest.mock import patch

import app
import lakeshark


EVENT = {"name": "Supplies", "description": "A caravan arrives.", "food": 2, "wood": 0, "severity": "low"}


def response_body(**updates):
    return {"answer_type": "json", "actions": [], "answer_value": EVENT,
            "run_id": "c4af1f08-dab3-49cd-859b-5d40592d4c01", "source": "known",
            "provider_calls": 0, "scoring_version": "7",
            "learning": {"status": "approved", "reason": "automatic_approval_threshold_met", "confidence": 0.9},
            **updates}


class AdapterTests(unittest.TestCase):
    def invoke(self, body=None, error=None):
        raw = body if isinstance(body, bytes) else json.dumps(body or response_body()).encode()
        response = io.BytesIO(raw)
        with patch.dict(os.environ, {"LAKESHARK_EVENTS_KEY": "private-test-token", "LAKESHARK_API_URL": lakeshark.API}), \
             patch("lakeshark.reserve", return_value=True), \
             patch("lakeshark.urllib.request.build_opener") as opener:
            opener.return_value.open.side_effect = error
            opener.return_value.open.return_value = response
            value = lakeshark.request_event(app.initial(), "forage", lambda: None)
            if error is None:
                self.assertGreaterEqual(opener.return_value.open.call_args.kwargs["timeout"], 45)
            return value

    def test_known_answer_preserves_reuse_and_learning_evidence(self):
        event, evidence = self.invoke()
        self.assertEqual(event, EVENT)
        self.assertEqual(evidence["source"], "known")
        self.assertEqual(evidence["provider_calls"], 0)
        self.assertEqual(evidence["learning"]["status"], "approved")
        self.assertEqual(evidence["scoring_version"], "7")

    def test_timeout_has_specific_safe_reason(self):
        event, evidence = self.invoke(error=TimeoutError("private-test-token"))
        self.assertIsNone(event)
        self.assertEqual(evidence["reason"], "upstream_timeout")
        self.assertNotIn("private-test-token", json.dumps(evidence))

    def test_http_error_preserves_only_known_error_code(self):
        error = urllib.error.HTTPError(lakeshark.API, 424, "secret response", {},
                                      io.BytesIO(b'{"detail":"provider_response_invalid"}'))
        with self.assertLogs("atrium.lakeshark", level="WARNING") as logs:
            event, evidence = self.invoke(error=error)
        self.assertIsNone(event)
        self.assertEqual(evidence["http_status"], 424)
        self.assertEqual(evidence["upstream_code"], "provider_response_invalid")
        self.assertNotIn("secret response", " ".join(logs.output))

    def test_raw_error_body_is_never_exposed(self):
        error = urllib.error.HTTPError(lakeshark.API, 502, "bad gateway", {},
                                      io.BytesIO(b'{"detail":"Bearer private-test-token"}'))
        _, evidence = self.invoke(error=error)
        self.assertNotIn("upstream_code", evidence)
        self.assertNotIn("private-test-token", json.dumps(evidence))

    def test_answers_error_header_and_run_id_are_preserved(self):
        headers={"X-LakeShark-Provider-Error": "provider_response_invalid",
                 "X-LakeShark-Run-Id": "c4af1f08-dab3-49cd-859b-5d40592d4c01"}
        error = urllib.error.HTTPError(lakeshark.API, 424, "failed", headers,
                                      io.BytesIO(b'{"detail":"selected provider could not answer"}'))
        _, evidence = self.invoke(error=error)
        self.assertEqual(evidence["upstream_code"], "provider_response_invalid")
        self.assertEqual(evidence["run_id"], headers["X-LakeShark-Run-Id"])

    def test_invalid_event_and_contract_have_distinct_reasons(self):
        for body, reason in [(response_body(actions=[{"type": "unsafe"}]), "unexpected_response_contract"),
                             (response_body(answer_value={**EVENT, "food": 99}), "invalid_event"),
                             (response_body(run_id="invalid"), "invalid_run_id"),
                             (b'not json', "invalid_json"),
                             (b'x' * (lakeshark.MAX_RESPONSE + 1), "response_too_large")]:
            with self.subTest(reason=reason):
                event, evidence = self.invoke(body=body)
                self.assertIsNone(event)
                self.assertEqual(evidence["reason"], reason)

    def test_configured_timeout_is_bounded(self):
        for value, expected in [("45", 45), ("nan", 90), ("999999", 90), ("bad", 90)]:
            with patch.dict(os.environ, {"FRONTIER_AI_TIMEOUT_SECONDS": value}):
                self.assertEqual(lakeshark.request_timeout(), expected)

    def test_learning_metadata_is_filtered(self):
        _, evidence = self.invoke(body=response_body(learning={"status": "approved", "reason": "secret response!", "private": "token"}))
        self.assertEqual(evidence["learning"], {"status": "approved"})
