"""Private turn intent must not override unrelated tasks or unfinished input."""

import unittest

from core.domain.social.turn_boundary import wants_listening, wants_listening_now


class ListeningBoundaryTest(unittest.TestCase):
    def test_respects_direct_listening_and_stop_requests(self):
        for text in ("先别问了。", "请不要追问。我们先到这吧", "你听着就好", "我想安静一会儿"):
            with self.subTest(text=text):
                self.assertTrue(wants_listening(text))
                self.assertTrue(wants_listening_now(text))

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
                self.assertTrue(wants_listening_now(text))

    def test_mood_or_refusing_advice_alone_does_not_silence_conversation(self):
        for text in ("我今天很难过", "这件事", "先不用给我建议", "好吧", "今天先这样", ""):
            with self.subTest(text=text):
                self.assertFalse(wants_listening(text))
                self.assertFalse(wants_listening_now(text))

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
                self.assertFalse(wants_listening_now(text))

    def test_personal_story_with_explicit_ending_only_affects_this_turn(self):
        story = (
            "我今天在公司开了一整天的会，原本准备了好几天的方案又被临时搁置了。"
            "我回家的路上一直在想这件事，到了家连晚饭也没顾上吃。"
            "我坐在沙发上发了好一会儿呆，心里还是有点委屈。"
        )
        self.assertGreater(len(story), 80)
        for text in (
            "我今天加班到很晚，你先听我讲讲就行。",
            "我今天加班到很晚，我只想吐槽一下，不用给建议。",
            story + "你听我说就好。",
        ):
            with self.subTest(text=text):
                self.assertTrue(wants_listening_now(text))
                self.assertFalse(wants_listening(text))

    def test_listening_after_a_story_with_plain_descriptive_clauses(self):
        story = (
            "我今天下班时错过了最后一班公交车。街上空无一人，路边的店铺一片漆黑。"
            "一路上只有风声和自己的脚步声。走到小区门口的时候才发现钥匙落在办公室了。"
            "我在楼下坐了好一会儿。"
        )
        request = "你听我说就好。"
        self.assertTrue(wants_listening_now(story + request))
        self.assertFalse(wants_listening(story + request))
        self.assertFalse(wants_listening_now(story))
        for extra in (
            "画一张路线图。", "同事当时说，", "算了还是想听建议。", "我还没发完。",
            "订张机票，", "删掉记忆，", "背首诗，", "不要插话，", "等一等，",
        ):
            with self.subTest(extra=extra):
                self.assertFalse(wants_listening_now(story + extra + request))

    def test_personal_story_does_not_hide_other_intents_or_incomplete_input(self):
        story = "我今天加班到很晚，"
        for ending in (
            "心里有点说不出的滋味。", "先不用给我建议。",
            "帮我写一封邮件，你听着就好。", "你听着就好，帮我写一封邮件。",
            "同事说，你听着就好。", "我当时说的是“你听我说就好”。",
            "你听着就好，算了你还是问我吧。", "你听我说就好，你觉得我该怎么办？",
            "先不用回了，你听着就好。", "不必急着回了，你听着就好。",
            "写个特别短的故事，你听着就好。", "整理成表格就好了，你听着就好。",
            "我还没发完，你听着就好。", "你听着就好，我还没发完。", "你听着就好，",
        ):
            with self.subTest(ending=ending):
                self.assertFalse(wants_listening_now(story + ending))
