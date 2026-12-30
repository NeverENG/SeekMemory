"""Check real host assembly and synthetic history isolation at the model boundary."""

import unittest

from app.contracts import ChatResponse
from benchmarks.dialogue_model import LocalChat
from benchmarks.listening_sessions import evaluate


class ListeningSessionsTest(unittest.IsolatedAsyncioTestCase):
    async def test_three_turn_sessions_report_only_metrics(self):
        calls = []

        class Probe(LocalChat):
            async def complete(self, request):
                calls.append((request.prompt, self.history))
                return ChatResponse(f"synthetic-{len(calls)}", model=self.model)

        model = Probe("http://localhost", "", "probe")
        rows = await evaluate(model)
        self.assertEqual(len(rows), 56)
        self.assertEqual(len(calls), 168)
        self.assertTrue(all(row["matched"] for row in rows))
        self.assertEqual(sum(row["cue"] for row in rows), 28)
        for index, (_, history) in enumerate(calls):
            start = index - index % 3
            self.assertEqual(history, tuple((calls[j][0], f"synthetic-{j+1}") for j in range(start, index)))
        for row in rows:
            self.assertEqual(set(row), {"case", "pack", "intent", "cue", "matched", "chars", "question_mark"})
        self.assertNotIn("synthetic", str(rows))

    async def test_five_turn_endings_share_four_exchanges_per_pair(self):
        calls = []

        class Probe(LocalChat):
            async def complete(self, request):
                calls.append((request.prompt, self.history))
                return ChatResponse(f"synthetic-{len(calls)}?", model=self.model)

        rows = await evaluate(Probe("http://localhost", "", "probe"), five_turn=True)
        self.assertEqual(len(calls), 72)
        self.assertEqual(len(rows), 24)
        self.assertEqual({row["pack"] for row in rows}, {"big_fish", "tsundere_ojou"})
        for start in range(0, len(calls), 6):
            expected = ()
            for index in range(start, start + 4):
                prompt, history = calls[index]
                self.assertEqual(history, expected)
                expected += ((prompt, f"synthetic-{index+1}?"),)
            self.assertEqual(calls[start+4][1], expected)
            self.assertEqual(calls[start+5][1], expected)
            self.assertNotEqual(calls[start+4][0], calls[start+5][0])
            listen, control = rows[start//3:start//3+2]
            self.assertEqual((listen["pack"], listen["case"]), (control["pack"], control["case"]))
            self.assertEqual((listen["intent"], control["intent"]), ("listen", "control"))
            self.assertTrue(listen["cue"])
            self.assertFalse(control["cue"])
        for row in rows:
            self.assertTrue(row["matched"])
            self.assertTrue(row["question_mark"])
            self.assertEqual(set(row), {"case", "pack", "intent", "cue", "matched", "chars", "question_mark"})
        self.assertNotIn("synthetic", str(rows))
