"""Gateway snapshots survive reuse, collisions, write failures and tampering."""
import io
import unittest
from unittest.mock import patch

from app.runtime.session_index import SessionIndex


class SessionIndexTest(unittest.TestCase):
    def test_bounded_overwrites_preserve_colliding_identities(self):
        class Lane(str):
            def __hash__(self):
                return 1

        file = io.BytesIO()
        with patch("tempfile.TemporaryFile", return_value=file):
            store = SessionIndex(capacity=1, max_bytes=512)
            self.addCleanup(store.close)
            for i in range(4000):
                store[Lane(str(i % 3))] = {"cursor": i}
            for i in range(3997, 4000):
                self.assertEqual(store.get(Lane(str(i % 3))), {"cursor": i})
            self.assertLessEqual(len(file.getvalue()), 512)

    def test_torn_reuse_never_replaces_live_snapshot(self):
        class Fault(io.BytesIO):
            broken = False

            def write(self, data):
                return super().write(data[:3] if self.broken else data)

        file = Fault()
        with patch("tempfile.TemporaryFile", return_value=file):
            index = SessionIndex(capacity=1)
            self.addCleanup(index.close)
            for key in ("a", "b", "a", "b"):
                index[key] = {"cursor": 2}
            file.broken = True
            index["c"] = {"cursor": 3}
            self.assertEqual(index.get("a"), {"cursor": 2})
            self.assertEqual(index.get("b"), {"cursor": 2})
            file.broken = False
            index["d"] = {"cursor": 4}
            self.assertEqual(index.get("c"), {"cursor": 3})
            file.truncate(0)
            with self.assertRaises(OSError):
                index.get("b")
