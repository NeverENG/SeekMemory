"""Replay lookup through cold storage must never turn I/O errors into new work."""

import gc
import io
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.runtime import RunRecorder
from app.runtime.replay_index import ReplayIndex, ReplaySet


class ReplayIndexTest(unittest.TestCase):
    def test_binary_source_roundtrip_in_keys_and_values(self):
        index = ReplayIndex(list, list, capacity=1)
        self.addCleanup(index.close)
        # Includes newline, a marker byte, quotes and backslashes in the packed form.
        source = "s_000aff225cffffffffffffff"
        pair = (source + source, "标识\x00" + source + "0")
        index[pair] = [source, *pair]
        index[("x", "y")] = []
        self.assertEqual(index.get(pair), [source, *pair])
        self.assertIsNone(index.get(pair[::-1]))

    def test_cold_identity_overwrite_and_cleanup(self):
        stream = io.BytesIO()
        with patch("tempfile.TemporaryFile", return_value=stream):
            index = ReplayIndex(str, str, capacity=1)
            index["old"] = "first"
            self.assertEqual(stream.tell(), 0)
            index["new"] = "second"
            self.assertGreater(stream.tell(), 0)
            self.assertEqual(index.get("old"), "first")
            index["old"] = "updated"
            index["last"] = "third"
            self.assertEqual(index.get("old"), "updated")
            self.assertEqual(index.get("new"), "second")
            self.assertIsNone(index.get("missing"))
            del index
            gc.collect()
            self.assertTrue(stream.closed)

    def test_distinct_tuple_keys_and_explicit_close(self):
        index = ReplaySet(capacity=1)
        index.add(("a:b", "c"))
        index.add(("a", "b"))
        self.assertIn(("a:b", "c"), index)
        self.assertNotIn(("a", "b:c"), index)
        index.close()
        index.close()
        with self.assertRaises(RuntimeError):
            _ = ("a:b", "c") in index

    def test_no_temp_space_preserves_receipts_until_writes_resume(self):
        index = ReplaySet(capacity=1)
        self.addCleanup(index.close)
        with patch("tempfile.TemporaryFile", side_effect=OSError("no space")):
            index.add("first")
            index.add("second")
            self.assertIn("first", index)
            self.assertIn("second", index)
        index.add("third")
        for key in ("first", "second", "third"):
            self.assertIn(key, index)

    def test_byte_limit_blocks_new_work_but_preserves_both_tiers(self):
        stream = io.BytesIO()
        with patch("tempfile.TemporaryFile", return_value=stream):
            index = ReplayIndex(str, str, capacity=1, max_bytes=40)
            self.addCleanup(index.close)
            for i in range(514):
                index[str(i)] = str(i)
            with self.assertRaisesRegex(OSError, "replay_capacity"):
                index["overflow"] = "not accepted"
            self.assertLessEqual(len(stream.getvalue()), 40)
            self.assertIsNone(index.get("overflow"))
            for i in range(514):
                self.assertEqual(index.get(str(i)), str(i))

    def test_no_space_overflow_is_bounded_and_can_recover(self):
        index = ReplaySet(capacity=1)
        self.addCleanup(index.close)
        with patch("tempfile.TemporaryFile", side_effect=OSError("no space")):
            for i in range(513):
                index.add(str(i))
            with self.assertRaisesRegex(OSError, "replay_capacity"):
                index.ensure_capacity()
            with self.assertRaisesRegex(OSError, "replay_capacity"):
                index.add("513")
        index.ensure_capacity()
        for i in range(513, 800):
            index.add(str(i))
        for i in range(800):
            self.assertIn(str(i), index)

    def test_truncated_index_prevents_reacceptance(self):
        stream = io.BytesIO()
        with patch("tempfile.TemporaryFile", return_value=stream):
            index = ReplaySet(capacity=1)
            self.addCleanup(index.close)
            index.add("old")
            index.add("current")
            stream.truncate(0)
            self.assertIn("current", index)
            with self.assertRaises(OSError):
                _ = "old" in index

    def test_collisions_compare_entire_key_and_detect_severed_chain(self):
        class Key(str):
            def __hash__(self):
                return 1

        stream = io.BytesIO()
        with patch("tempfile.TemporaryFile", return_value=stream):
            index = ReplaySet(capacity=1)
            self.addCleanup(index.close)
            index.add(Key("one"))
            index.add(Key("two"))
            offset = stream.tell()
            index.add(Key("three"))
            self.assertIn(Key("one"), index)
            self.assertNotIn(Key("four"), index)
            stream.seek(offset)
            stream.write(bytes(8))
            with self.assertRaises(OSError):
                _ = Key("one") in index

    def test_bad_length_refused_before_large_read(self):
        class LimitedRead(io.BytesIO):
            def read(self, size):
                if size > 1024:
                    raise AssertionError("oversized read")
                return super().read(size)

        stream = LimitedRead()
        with patch("tempfile.TemporaryFile", return_value=stream):
            index = ReplaySet(capacity=1)
            self.addCleanup(index.close)
            index.add("one")
            index.add("two")
            stream.seek(4)
            stream.write(b"\xff" * 4)
            with self.assertRaises(OSError):
                _ = "one" in index

    def test_partial_append_does_not_publish_incomplete_record(self):
        class ShortWrite(io.BytesIO):
            def write(self, data):
                if self.tell() == 0:
                    return super().write(data[:1])
                return super().write(data)

        with patch("tempfile.TemporaryFile", return_value=ShortWrite()):
            index = ReplaySet(capacity=1)
            self.addCleanup(index.close)
            index.add("first")
            index.add("second")
            self.assertIn("first", index)
            index.add("third")
            for key in ("first", "second", "third"):
                self.assertIn(key, index)

    def test_background_completion_preserves_first_receipt_after_spill(self):
        class Sink:
            busy = True

            def append_sources(self, sources):
                if self.busy:
                    raise OSError("busy")
                return len(sources)

        sink = Sink()
        recorder = RunRecorder(sources=sink, buffer=None, episodes=None, checkpoint=None)
        def record(i):
            return recorder.record_user(session_id="lane", speaker_id="speaker", event_id=str(i), text="test")
        with self.assertRaises(OSError):
            record(0)
        sink.busy = False
        self.assertEqual(recorder.retry_pending(), 1)
        for i in range(1, 1025):
            record(i)
        self.assertFalse(record(0).replayed)
        for i in range(1025, 2050):
            record(i)
        self.assertTrue(record(0).replayed)


if __name__ == "__main__":
    unittest.main()
