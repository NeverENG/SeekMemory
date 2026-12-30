"""Private turn intent must not override unrelated tasks or unfinished input."""

import unittest

from core.domain.social.turn_boundary import wants_listening


class ListeningBoundaryTest(unittest.TestCase):
    def test_respects_direct_listening_and_stop_requests(self):
        for text in ("先别问了。", "请不要追问。我们先到这吧", "你听着就好", "我想安静一会儿"):
            with self.subTest(text=text):
                self.assertTrue(wants_listening(text))

    def test_combines_listening_with_mood_or_declined_advice(self):
        for text in (
            "我今天有些失落，想自己静静。",
            "我有点烦，先别再问我了。",
            "我只是想吐槽一下，不用给建议。",
            "你先听我讲讲就行，好吗？",
            "我现在只想说两句，先不用安慰我",
            "我心里挺难受的。你听我说就好。",
            "这件事，我暂时不想聊了。",
        ):
            with self.subTest(text=text):
                self.assertTrue(wants_listening(text))

    def test_mood_or_refusing_advice_alone_does_not_silence_conversation(self):
        for text in ("我今天很难过", "这件事", "先不用给我建议", "好吧", "今天先这样", ""):
            with self.subTest(text=text):
                self.assertFalse(wants_listening(text))

    def test_other_intents_take_precedence_over_listening(self):
        for text in (
            "她说，别再问了", "我说过“先别问了”吗？", "听我说就好，翻译成英文",
            "我只是想吐槽，帮我写条回复", "先别问我，帮我算一下总数",
            "先听我讲，等会你再问我两个问题", "先别问了，你觉得我该怎么办？",
            "我只是想说说，你问我吧", "别问了，我还没发完", "我今天很累，先别回",
            "先别问了，", "我想静静……", "我想静静，还是想聊聊？",
        ):
            with self.subTest(text=text):
                self.assertFalse(wants_listening(text))
