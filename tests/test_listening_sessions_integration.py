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
        self.assertEqual(len(rows), 40)
        self.assertEqual(len(calls), 120)
        self.assertTrue(all(row["matched"] for row in rows))
        self.assertEqual(sum(row["cue"] for row in rows), 20)
        for index, (_, history) in enumerate(calls):
            start = index - index % 3
            self.assertEqual(history, tuple((calls[j][0], f"synthetic-{j+1}") for j in range(start, index)))
        for row in rows:
            self.assertEqual(set(row), {"case", "pack", "intent", "cue", "matched", "chars", "question_mark"})
        self.assertNotIn("synthetic", str(rows))
