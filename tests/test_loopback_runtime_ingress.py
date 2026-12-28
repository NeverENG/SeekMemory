"""Real loopback runtime ingress preserves legacy Source evidence and subject isolation."""

from __future__ import annotations

import datetime
import tempfile
import unittest
from dataclasses import asdict
from pathlib import Path
from unittest.mock import patch

from adapters.loopback.runtime import MemoryService
from adapters.loopback.session_window import SessionWindow
from adapters.loopback.runtime_ingress import RuntimeIngress
from app.runtime import InMemoryStateStore, SessionState


class SessionCapacityTest(unittest.TestCase):
    def test_window_restores_cold_cursors_after_multiple_rotations(self) -> None:
        store = SessionWindow(capacity=3)
        self.addCleanup(store._cold.close)
        for lap in range(3):
            for key in map(str, range(1200)):
                self.assertTrue(store.prepare(key))
                state = store.get(key)
                self.assertEqual((state.revision, state.read_through_seq), (lap, lap))
                state.last_unread_seq = state.read_through_seq = state.revision = lap + 1
                store.put(state)
        self.assertEqual(store.session_count, 3)

    def test_pending_work_and_storage_errors_block_rotation(self) -> None:
        store = SessionWindow(capacity=1)
        self.addCleanup(store._cold.close)
        for fields in (dict(unread_count=1), dict(proactive_due_at=10), dict(wait_until=1e12),
                       dict(next_retry_at=30), dict(followup_due={"a": 1})):
            store.put(SessionState("busy", **fields))
            self.assertFalse(store.prepare("other"))
        store.put(SessionState("busy", revision=99))
        for method in ("get", "__setitem__"):
            with patch.object(type(store._cold), method, side_effect=OSError()):
                self.assertFalse(store.prepare("other"))
                self.assertEqual(store.get("busy").revision, 99)

    def test_store_refuses_both_allocation_paths_but_allows_existing_updates(self) -> None:
        store = InMemoryStateStore(capacity=1)
        store.get("old")
        with self.assertRaises(OverflowError):
            store.get("extra")
        with self.assertRaises(OverflowError):
            store.put(SessionState("extra"))
        store.put(SessionState("old", last_unread_seq=7))
        self.assertEqual(store.session_count, 1)
        self.assertEqual(store.get("old").last_unread_seq, 7)


class LiveRuntimeIngressTest(unittest.TestCase):
    def setUp(self) -> None:
        self.root = tempfile.TemporaryDirectory(prefix="seekmemory-live-runtime-")
        self.addCleanup(self.root.cleanup)
        self.legacy = MemoryService(Path(self.root.name) / "legacy", {"owner_umo": "owner"}, quiet=True)
        self.live = MemoryService(Path(self.root.name) / "live", {"owner_umo": "owner"}, quiet=True)
        self.addCleanup(self.legacy.store.close)
        self.addCleanup(self.live.store.close)

    @staticmethod
    def _user() -> dict:
        at = "2026-11-05T00:00:00.000Z"
        return {
            "kind": "accept_user", "subject_key": "owner", "event_id": "u1",
            "input": {
                "session_id": "conv", "text": "hello?", "speaker_id": "owner",
                "event_time": datetime.datetime.fromisoformat(at.replace("Z", "+00:00")).timestamp(),
                "received_at": 1.0, "event_id": "u1", "mentioned": True, "scene": "group",
            },
        }

    def _source(self, service: MemoryService, source_id: str) -> dict:
        return asdict(service.store.sources.sources_by_ids([source_id])[source_id])

    def test_only_explicit_private_owner_events_keep_the_speaker(self) -> None:
        for i, (private, scene, speaker, expected) in enumerate((
            (True, "private", "owner", "owner"),
            (True, "private", "someone-else", ""),
            (False, "group", "owner", ""),
            (True, "group", "owner", ""),
            (False, "private", "owner", ""),
        )):
            request = self._user()
            request["event_id"] = f"msg-{i}"
            request["input"].update(private=private, scene=scene, speaker_id=speaker, event_id=f"msg-{i}")
            status, result = self.live.runtime_event(request)
            self.assertEqual(status, 200)
            self.assertEqual(self._source(self.live, result["source_id"])["speaker_id"], expected)
            self.assertEqual(self.live.buffer.items[-1].speaker_id, expected)

    def test_private_event_without_stable_id_keeps_legacy_identity(self) -> None:
        request = self._user()
        request.pop("event_id")
        request["input"].pop("event_id")
        request["input"].update(private=True, scene="private")
        _, legacy = self.legacy.capture({
            "subject_key": "owner", "role": "user", "text": "hello?", "at": "2026-11-05T00:00:00.000Z",
        })
        status, replay = self.live.runtime_event(request)
        self.assertEqual(status, 200)
        self.assertEqual(replay["source_id"], legacy["source_id"])
        delivery = dict(kind="record_delivery", session_id="conv", run_id="run",
                        read_through_seq=replay["read_through_seq"], user_source_id=replay["source_id"])
        self.assertEqual(self.live.runtime_event(dict(delivery, user_source_id="wrong"))[0], 409)
        self.assertEqual(self.live.runtime_event(delivery), (200, {"accepted": True}))
        self.assertTrue(self.live.runtime_event(delivery)[1]["replayed"])
        self.assertEqual(self.live.runtime_ingress.runtime.store.get("conv").unread_count, 0)

    def test_delayed_delivery_survives_input_replay_window(self) -> None:
        def capture(body):
            return 200, {"source_id": body["msg_id"]}

        ingress = RuntimeIngress(owner="owner", capture=capture, recall=self.live.recall)
        _, first = ingress.event(self._user())
        for i in range(4096):
            request = self._user()
            request["event_id"] = f"other-{i}"
            self.assertEqual(ingress.event(request)[0], 200)
        delivery = dict(kind="record_delivery", session_id="conv", run_id="first",
                        read_through_seq=first["read_through_seq"], user_source_id=first["source_id"])
        self.assertEqual(ingress.event(delivery), (200, {"accepted": True}))
        self.assertTrue(ingress.event(delivery)[1]["replayed"])
        self.assertEqual(ingress.runtime.store.get("conv").unread_count, 4096)
        newest = dict(delivery, run_id="newest", read_through_seq=4097, user_source_id="other-4095")
        self.assertEqual(ingress.event(newest)[0], 200)
        late = dict(delivery, run_id="late", read_through_seq=4096, user_source_id="other-4094")
        self.assertEqual(ingress.event(late)[0], 200)
        self.assertEqual(ingress.runtime.store.get("conv").unread_count, 0)

    def test_outstanding_cursor_pressure_precedes_capture_and_recovers(self) -> None:
        with patch("adapters.loopback.runtime_ingress._DELIVERY_CAPACITY", 2):
            ingress = RuntimeIngress(owner="owner", capture=self.live.capture, recall=self.live.recall)
            first = self._user()
            second = dict(first, event_id="u2")
            third = dict(first, event_id="u3")
            self.assertEqual(ingress.event(first)[0], 200)
            _, accepted = ingress.event(second)
            self.assertTrue(ingress.event(first)[1]["replayed"])
            self.assertEqual(ingress.event(third), (503, {"error": "delivery_capacity"}))
            self.assertEqual(len(self.live.buffer.items), 2)
            confirm = dict(kind="record_delivery", session_id="conv", run_id="run",
                           read_through_seq=accepted["read_through_seq"], user_source_id=accepted["source_id"])
            with patch.object(ingress.runtime.store, "put", side_effect=OSError):
                self.assertEqual(ingress.event(confirm)[0], 503)
                self.assertEqual(ingress.event(third)[0], 503)
            self.assertEqual(ingress.event(confirm)[0], 200)
            self.assertEqual(ingress.event(third)[0], 200)
            self.assertEqual(ingress.runtime.store.get("conv").unread_count, 1)

    def test_private_replay_preserves_existing_anonymous_source(self) -> None:
        request = self._user()
        request["input"].update(private=True, scene="private")
        _, original = self.live.capture({
            "subject_key": "owner", "role": "user", "text": "hello?", "msg_id": "u1",
            "at": "2026-11-05T00:00:00.000Z",
        })
        status, replay = self.live.runtime_event(request)
        self.assertEqual(status, 200)
        self.assertEqual(replay["source_id"], original["source_id"])
        self.assertEqual(self._source(self.live, original["source_id"])["speaker_id"], "")
        self.assertEqual(len(self.live.buffer.items), 1)

    def test_user_and_assistant_evidence_matches_legacy_capture(self) -> None:
        user = self._user()
        legacy_status, old = self.legacy.capture({
            "subject_key": "owner", "session": "conv", "role": "user", "text": "hello?",
            "at": "2026-11-05T00:00:00.000Z", "msg_id": "u1",
        })
        self.assertEqual(legacy_status, 200)
        status, accepted = self.live.runtime_event(user)
        self.assertEqual(status, 200)
        self.assertEqual(accepted["source_id"], old["source_id"])
        self.assertEqual(accepted["turn_id"], "u1")
        self.assertEqual(accepted["decision"]["action"], "reply")
        self.assertEqual(self._source(self.live, old["source_id"]), self._source(self.legacy, old["source_id"]))
        self.assertEqual(len(self.live.buffer.items), 1)
        repeat_status, repeated = self.live.runtime_event(user)
        self.assertEqual(repeat_status, 200)
        self.assertEqual(repeated["source_id"], old["source_id"])
        self.assertEqual(len(self.live.buffer.items), 1)

        reply = {
            "subject_key": "owner", "session": "conv", "role": "assistant", "speaker": "assistant",
            "text": "hi", "at": "2026-11-05T00:00:05.000Z", "msg_id": "a1",
            "reply_to": old["source_id"],
        }
        old_status, old_reply = self.legacy.capture(reply)
        self.assertEqual(old_status, 200)
        status, result = self.live.runtime_event({
            "kind": "record_reply", "subject_key": "owner", "session_id": "conv",
            "text": "hi", "speaker_id": "assistant", "turn_id": "a1", "at": reply["at"],
            "reply_to": old["source_id"], "recall_ids": [],
        })
        self.assertEqual(status, 200)
        self.assertEqual(result["assistant_source_id"], old_reply["source_id"])
        self.assertEqual(self._source(self.live, old_reply["source_id"]),
                         self._source(self.legacy, old_reply["source_id"]))
        self.assertEqual(len(self.live.buffer.items), 2)

    def test_subject_isolation_and_additive_fields(self) -> None:
        request = self._user()
        request["subject_key"] = "intruder"
        self.assertEqual(self.live.runtime_event(request), (403, {"error": "subject_mismatch"}))
        self.assertEqual(self.live.runtime_context({
            "subject_key": "intruder", "session_id": "conv", "query": "secret",
        }), (403, {"error": "subject_mismatch"}))
        request["subject_key"] = "owner"
        request["input"]["host_object"] = {}
        status, accepted = self.live.runtime_event(request)
        self.assertEqual(status, 200)
        self.assertTrue(accepted["source_id"])
        self.assertEqual(self.live.runtime_ingress.ignored_fields, {"host_object": 1})
        self.assertEqual(len(self.live.buffer.items), 1)

    def test_replay_does_not_repeat_reply_or_advance_another_turn(self) -> None:
        first = self._user()
        _, accepted = self.live.runtime_event(first)
        first["input"]["received_at"] = 8.0
        code, repeated = self.live.runtime_event(first)
        self.assertEqual(code, 200)
        self.assertEqual(repeated["source_id"], accepted["source_id"])
        self.assertEqual(repeated["decision"]["action"], "ignore")
        self.assertFalse(repeated["decision"]["must_reply"])
        self.assertIsNone(repeated["read_through_seq"])
        other = self._user()
        other["input"]["session_id"] = "another"
        self.assertEqual(self.live.runtime_event(other)[1]["read_through_seq"], 1)
        newer = self._user()
        newer.update(event_id="u2")
        newer["input"].update(event_id="u2", text="second")
        self.assertEqual(self.live.runtime_event(newer)[1]["read_through_seq"], 2)
        self.assertEqual(self.live.runtime_event(first)[1]["decision"]["action"], "ignore")

    def test_delivery_needs_stable_identity_and_a_matching_cursor(self) -> None:
        _, first = self.live.runtime_event(self._user())
        newer = self._user()
        newer.update(event_id="u2")
        newer["input"].update(event_id="u2", text="second")
        _, second = self.live.runtime_event(newer)
        confirm = dict(kind="record_delivery", session_id="conv", run_id="r1",
                       read_through_seq=1, user_source_id=first["source_id"])
        runtime = self.live.runtime_ingress.runtime
        for field in ("session_id", "run_id"):
            for value in (None, " ", 42, False):
                self.assertEqual(self.live.runtime_event({**confirm, field: value})[0], 400)
        for change in (dict(read_through_seq=2), dict(user_source_id=""), dict(session_id="wrong")):
            self.assertEqual(self.live.runtime_event({**confirm, **change})[0], 409)
        self.assertEqual(runtime.store.get("conv").unread_count, 2)
        self.assertEqual(self.live.runtime_event(confirm)[0], 200)
        self.assertEqual(self.live.runtime_event(confirm)[0], 200)
        self.assertEqual(runtime.store.get("conv").unread_count, 1)
        self.live.runtime_event({**confirm, "read_through_seq": 2, "user_source_id": second["source_id"]})
        self.assertEqual(runtime.store.get("conv").unread_count, 1)

    def test_full_gateway_keeps_cursors_and_rejects_new_sessions_before_capture(self) -> None:
        captures = 0

        def capture(body: dict) -> tuple[int, dict]:
            nonlocal captures
            captures += 1
            return 200, {"source_id": f"source-{captures}"}

        ingress = RuntimeIngress(owner="owner", capture=capture, recall=self.live.recall)
        limit = ingress.diagnostics()["session_capacity"]
        self.assertEqual(limit, 4096)
        for i in range(limit):
            request = self._user()
            request["input"]["session_id"] = f"lane-{i}"
            self.assertEqual(ingress.event(request)[0], 200)
        self.assertEqual(ingress.diagnostics()["session_count"], limit)
        self.assertTrue(ingress.event(request)[1]["replayed"])
        self.assertEqual(ingress.event(self._user()), (503, {"error": "session_capacity"}))
        self.assertEqual(captures, limit)
        delivery = dict(kind="record_delivery", run_id="r1", session_id="conv")
        self.assertEqual(ingress.event(delivery), (503, {"error": "session_capacity"}))
        self.assertFalse(ingress.runtime.delivery_completed("conv", "r1"))
        first = dict(delivery, session_id="lane-0", read_through_seq=1, user_source_id="source-1")
        self.assertEqual(ingress.event(first)[0], 200)
        # Even a fully read lane must retain its high-water mark after receipt eviction.
        status, parked = ingress.event(self._user())
        self.assertEqual(status, 200)
        self.assertEqual(ingress.event(first), (409, {"error": "delivery_cursor_mismatch"}))
        self.assertEqual(ingress.event(dict(delivery, read_through_seq=1,
                                            user_source_id=parked["source_id"]))[0], 200)
        newer = self._user()
        newer["input"]["session_id"] = "lane-0"
        newer["event_id"] = "new"
        self.assertEqual(ingress.event(newer)[1]["read_through_seq"], 2)
        self.assertEqual(ingress.event(first), (409, {"error": "delivery_cursor_mismatch"}))
        self.assertEqual(ingress.runtime.store.get("lane-0").unread_count, 1)
        self.assertEqual(ingress.runtime.store.get("lane-1").unread_count, 1)
        self.assertEqual(ingress.diagnostics()["session_count"], limit)

    def test_full_receipt_index_never_acknowledges_untracked_delivery(self):
        ingress = RuntimeIngress(owner="owner", capture=self.live.capture, recall=self.live.recall)
        delivery = dict(kind="record_delivery", run_id="r1", session_id="conv")
        with patch("app.runtime.replay_index.ReplayIndex.ensure_capacity", side_effect=OSError):
            self.assertEqual(ingress.event(delivery), (503, {"error": "delivery_unavailable"}))
            self.assertFalse(ingress.runtime.delivery_completed("conv", "r1"))
        self.assertEqual(ingress.event(delivery), (200, {"accepted": True}))
        self.assertTrue(ingress.event(delivery)[1]["replayed"])

    def test_delivery_without_cursor_uses_one_slot_and_replay_keeps_it(self) -> None:
        delivery = dict(kind="record_delivery", run_id="r1", session_id="conv")
        self.assertEqual(self.live.runtime_event(delivery)[0], 200)
        self.assertTrue(self.live.runtime_event(delivery)[1]["replayed"])
        report = self.live.status()[1]["runtime_ingress"]
        self.assertEqual((report["session_count"], report["session_capacity"]), (1, 4096))

    def test_unrecorded_errors_are_never_acknowledged(self) -> None:
        self.assertEqual(self.live.runtime_event(dict(kind="record_error", session_id="conv",
                                                       run_id="r", error="private")),
                         (501, {"error": "not_implemented"}))

    def test_unknown_field_diagnostics_are_bounded(self) -> None:
        event = self._user()
        event["input"].update({f"extra_{n}": 0 for n in range(200)})
        self.assertEqual(self.live.runtime_event(event)[0], 200)
        counts = self.live.runtime_ingress.ignored_fields
        self.assertLessEqual(len(counts), 65)
        self.assertEqual(sum(counts.values()), 200)

    def test_malformed_delivery_fields_are_client_errors(self) -> None:
        for extra in ({"response_chars": "abc"}, {"response_chars": -1},
                      {"response_chars": True}, {"tool_calls": "abc"},
                      {"tool_calls": [1]}, {"read_through_seq": "1"}):
            with self.subTest(extra=extra):
                self.assertEqual(self.live.runtime_event({
                    "kind": "record_delivery", "session_id": "conv", "run_id": "r", **extra,
                }), (400, {"error": "invalid_runtime_reply"}))

    def test_action_result_is_not_silently_accepted(self) -> None:
        self.assertEqual(self.live.runtime_event({
            "kind": "action_result", "action_id": "a1", "run_id": "r",
            "session_id": "conv", "result": {"ok": True, "reason": ""},
        }), (501, {"error": "not_implemented"}))

    def test_invalid_runtime_facts_are_rejected_before_capture(self) -> None:
        # A malformed host event must not leave evidence behind if runtime observation fails.
        for field, value in (("event_time", "not-a-time"), ("unread_seq", "bad-cursor"),
                             ("text", 123), ("kind", "tool_call")):
            with self.subTest(field=field):
                request = self._user()
                request["input"][field] = value
                status, result = self.live.runtime_event(request)
                self.assertEqual((status, result), (400, {"error": "invalid_runtime_input"}))
                self.assertEqual(self.live.buffer.items, [])

    def test_failed_capture_remains_retryable_without_duplicate_evidence(self) -> None:
        request = self._user()
        with patch.object(self.live.runtime_ingress, "capture", return_value=(503, {"error": "unavailable"})):
            self.assertEqual(self.live.runtime_event(request), (503, {"error": "unavailable"}))
        self.assertEqual(self.live.buffer.items, [])
        self.assertEqual(self.live.status()[1]["runtime_ingress"]["session_count"], 0)
        status, accepted = self.live.runtime_event(request)
        self.assertEqual(status, 200)
        self.assertEqual(len(self.live.buffer.items), 1)
        self.assertTrue(accepted["source_id"])

    def test_runtime_context_uses_existing_disclosed_recall_result(self) -> None:
        with patch.object(self.live.recall_service, "preview", return_value={
            "block": "<relevant-memories>safe</relevant-memories>",
            "info": {"final_ids": ["a1"]},
        }):
            status, context = self.live.runtime_context({
                "subject_key": "owner", "session_id": "conv", "query": "hello",
                "speaker_id": "owner", "private": True, "reason": "inbound",
            })
        self.assertEqual(status, 200)
        self.assertEqual(context["text"], "<relevant-memories>safe</relevant-memories>")
        self.assertEqual(context["info"]["final_ids"], ["a1"])

    def test_explicit_dsh_budget_is_not_bypassed_by_runtime_context(self) -> None:
        with patch.object(self.live.recall_service, "preview", return_value={
            "block": "too long", "info": {"final_ids": ["a1"], "chars": 8},
        }):
            status, context = self.live.runtime_context({
                "subject_key": "owner", "session_id": "conv", "query": "hello",
                "speaker_id": "owner", "private": True, "budget_chars": 2, "k": 1,
            })
        self.assertEqual(status, 200)
        self.assertEqual(context["text"], "")
        self.assertEqual(context["info"]["final_ids"], [])

    def test_private_flag_is_boolean_before_disclosure_on_both_routes(self) -> None:
        for route, omitted_default in ((self.live.recall, True), (self.live.runtime_context, False)):
            for value in ("false", "true", 0, None, []):
                with self.subTest(route=route.__name__, value=value):
                    with patch.object(self.live.recall_service, "preview") as preview:
                        self.assertEqual(route({
                            "subject_key": "owner", "session_id": "conv",
                            "query": "fixture", "private": value,
                        }), (400, {"error": "invalid_private_flag"}))
                        preview.assert_not_called()
            with patch.object(self.live.recall_service, "preview", side_effect=lambda *_args, **_kw: {
                "block": "fixture", "info": {"final_ids": []},
            }) as preview:
                for private in (False, True):
                    self.assertEqual(route({"subject_key": "owner", "session_id": "conv",
                                            "query": "fixture", "private": private})[0], 200)
                    self.assertIs(preview.call_args.args[2], private)
                self.assertEqual(route({"subject_key": "owner", "session_id": "conv",
                                        "query": "fixture"})[0], 200)
                self.assertIs(preview.call_args.args[2], omitted_default)
                self.assertEqual(route({"subject_key": "intruder", "private": "false"})[0], 403)

if __name__ == "__main__":
    unittest.main()
