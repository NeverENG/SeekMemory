"""Only completed receipts expire, and only after a successful rotation."""
import io
import unittest
from unittest.mock import patch

from app.runtime.replay_index import ReceiptWindow


class ReceiptWindowTest(unittest.TestCase):
    def test_filter_collision_still_checks_full_key(self):
        class Lane(str):
            def __hash__(self):
                return -17

        window = ReceiptWindow(str, str, capacity=1, max_bytes=84)
        self.addCleanup(window.close)
        for key in "abcd":
            window[Lane(key)] = key
        self.assertIsNone(window.get(Lane("x")))
        for key in "abcd":
            self.assertEqual(window.get(Lane(key)), key)

    def test_rotation_is_atomic_and_lookup_prefers_latest(self):
        # 21 bytes per record. Each generation holds exactly one entry.
        window = ReceiptWindow(str, str, capacity=1, max_bytes=84)
        self.addCleanup(window.close)
        for key in "abcd":
            window[key] = key
        with patch("tempfile.TemporaryFile", side_effect=OSError("no space")):
            window["e"] = "e"
            for key in "abcde":
                self.assertEqual(window.get(key), key)
        window["f"] = "f"
        self.assertIsNone(window.get("a"))
        for key in "cdef":
            self.assertEqual(window.get(key), key)
        window["e"] = "x"
        window["g"] = "g"
        self.assertEqual(window.get("e"), "x")
        window.close()
        with self.assertRaises(RuntimeError):
            window.get("e")

    def test_bad_new_segment_cannot_expire_history(self):
        class Partial(io.BytesIO):
            def write(self, data):
                return super().write(data[:1])

        window = ReceiptWindow(str, str, capacity=1, max_bytes=84)
        self.addCleanup(window.close)
        for key in "abcd":
            window[key] = key
        with patch("tempfile.TemporaryFile", return_value=Partial()) as create:
            window["e"] = "e"
            self.assertTrue(create.return_value.closed)
        for key in "abcde":
            self.assertEqual(window.get(key), key)

    def test_corruption_in_retained_history_never_becomes_a_miss(self):
        oldest = io.BytesIO()
        with patch("tempfile.TemporaryFile", return_value=oldest):
            window = ReceiptWindow(str, str, capacity=1, max_bytes=84)
            self.addCleanup(window.close)
            window["a"] = "a"
            window["b"] = "b"
        window["c"] = "c"
        oldest.truncate(0)
        with self.assertRaises(OSError):
            window.get("a")
