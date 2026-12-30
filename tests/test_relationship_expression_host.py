"""AstrBot request preparation through SQLite, runtime and a fake SDK event."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from importlib import import_module
from pathlib import Path
from types import SimpleNamespace
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT.parent))


def module(name):
    return import_module(f"{ROOT.name}.{name}")


with patch.dict(sys.modules, {
    "astrbot.api": SimpleNamespace(logger=SimpleNamespace(error=lambda *_: None)),
    "astrbot.api.event": SimpleNamespace(AstrMessageEvent=object, filter=None),
}):
    Hooks = module("adapters.astrbot.hooks").AstrBotHooks
    Adapter = module("adapters.astrbot.context").SeekMemoryContextAdapter
    runtime = module("app.runtime")
    Budget = module("app.budget").ContextBudget
    make = module("core.artifact").make
    Graph = module("core.graph").Graph
    Source = module("core.source").Source
    rules = module("core.relationship_rules")
    consolidate = module("maintain.relationship").consolidate_relationships
    open_store = module("store").open_store
    Cache = module("store.cache").Cache
    Recall = module("services.recall_service").RecallService
    Expression = module("services.relationship_expression").RelationshipExpressionService


ASK = "请根据我们的熟悉程度调整这次聊天的语气"
SESSION = "bot:FriendMessage:u1"
NOW = datetime(2026, 12, 30, tzinfo=timezone.utc)


class RelationshipHostTest(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.db = open_store(":memory:")
        self.addCleanup(self.db.close)
        self.cache = Cache(self.db.artifacts)
        self.config = {}
        self.trace = []
        self.recorded = []
        recall = Recall(cache=self.cache, graph=Graph(self.db.artifacts), artifacts=self.db.artifacts,
                        sources=self.db.sources, budget=Budget(), config=self.config.get,
                        owner_umo=lambda: SESSION)

        def context(request):
            return runtime.MemoryContext(*recall.query(request.query, request.session_id,
                                                       request.private, request.speaker_id))

        adapter = Adapter(context, self.recorded.append)
        agent = runtime.AgentRuntime(runtime.InMemoryStateStore(), memory_context=adapter,
                                     context_recorder=adapter)
        self.host = SimpleNamespace(
            clock=NOW.timestamp, ready=True, cache=self.cache, budget=Budget(),
            relationship_expression=Expression(self.db.artifacts, self.db.sources, self.db.relationship_events),
            services=SimpleNamespace(runtime=agent, access_service=SimpleNamespace(may_recall=lambda *_: True),
                                     capacity_service=SimpleNamespace(degrade_recall=False,
                                                                      set_context_chars=lambda _: None)),
            journal=SimpleNamespace(record=lambda *a, **kw: None),
            run_tracer=SimpleNamespace(request=lambda _, info, status: self.trace.append((info, status))),
            _c=self.config.get, _calls_path=lambda: str(Path(folder.name) / "calls.jsonl"),
        )
        self.hooks = Hooks(self.host)

    def seed(self, *, other_session=False, fixed=False, text="交流自然。"):
        persona = make("persona", {"origin": "seed", "seed_id": "demo", "text": text,
                                  "boundaries": ["不得改变语气"] if fixed else []},
                       subject_id="bot:self", scope="shared", shareable="public", said_by="seed")
        self.db.artifacts.commit(persona, expected_revision=0, op="create", source_ids=())
        self.cache.put(persona)
        for i in range(6):
            key = f"evidence-{i}"
            session = "other:FriendMessage:u1" if other_session and not i else SESSION
            at = (NOW - timedelta(days=i + 1)).isoformat()
            self.db.sources.append_sources([Source(key, key, session, "u1", "user", "RAW_PRIVATE", at)])
            candidate = rules.RelationshipCandidate(
                "u1", rules.RelationshipReason.CARE, rules.RelationshipStrength.STRONG, key,
                (key,), session, rules.ConversationScope.PRIVATE,
            )
            identity = rules.relationship_event_id(candidate)
            self.db.relationship_events.record_pending({
                "event_id": identity, "verifier_version": rules.VERIFIER_VERSION,
                "subject_id": "u1", "reason": "care", "strength": "strong", "scope": "private",
                "event_at": at, "primary_source_id": key, "source_ids": (key,),
            })
            self.db.relationship_events.decide(identity, rules.VERIFIER_VERSION, "verified")
        self.assertEqual(consolidate(self.db.artifacts, self.db.sources, self.db.relationship_events,
                                    self.cache, as_of=NOW), 1)

    async def ask(self, text=ASK, private=True):
        event = SimpleNamespace(unified_msg_origin=SESSION, message_str=text, get_sender_id=lambda: "u1",
                                is_private_chat=lambda: private, set_extra=lambda *_: None)
        request = SimpleNamespace(system_prompt="base")
        await self.hooks.inject_memory(event, request)
        self.assertEqual(self.trace[-1][1], "ok")
        return request.system_prompt

    async def test_private_persona_only_keeps_disclosed_text_and_skips_unrelated_recall_advice(self):
        self.seed(text="你是聊天伙伴。")
        prompt = await self.ask("我想安静一会儿")
        self.assertIn("【聊天方式】", prompt)
        self.assertNotIn("自然带出来", prompt)
        self.assertTrue(prompt.startswith("base\n\n【你的记忆】\n" + self.recorded[-1].text + "\n"))
        self.assertNotIn("RAW_PRIVATE", prompt)
        self.assertNotIn("【聊天方式】", await self.ask("你好"))
        self.assertNotIn("【聊天方式】", await self.ask("我的职业是什么？"))
        self.assertNotIn("【聊天方式】", await self.ask("今天好累", private=False))
        self.host.budget = Budget(injection_chars=10)
        self.assertNotIn("【聊天方式】", await self.ask("今天好累"))
        self.host.budget = Budget()
        self.config["relationship_mode"] = " Observe "
        self.assertIn("【聊天方式】", await self.ask("我想安静一会儿"))
        self.config["relationship_mode"] = "off"
        self.assertNotIn("【聊天方式】", await self.ask("今天好累"))

    async def test_listening_boundary_only_follows_a_standalone_private_request(self):
        self.seed(text="你是聊天伙伴。")
        cue = "【本轮边界】"
        for turn in ("先别问了。", "我想安静一会儿", "你听着就好",
                     "请不要追问。我们先到这吧", "今天先这样，先听我说",
                     "我今天有点烦，先别问了", "我只想说说，不用给我建议"):
            with self.subTest(turn=turn):
                prompt = await self.ask(turn)
                self.assertIn("【聊天方式】", prompt)
                self.assertEqual(prompt.count(cue), 1)
                self.assertLess(prompt.index("【聊天方式】"), prompt.index(cue))
                self.assertNotIn(cue, self.recorded[-1].text)
                self.assertNotIn("RAW_PRIVATE", prompt)
        for turn in ("你问我吧", "他说先别问了。", "帮我改写‘你听着就好’", "先别问了，帮我写封信",
                     "我想安静一会儿，然后你问我一道题", "今天好累",
                     "先别问了，明早提醒我，今天先这样", "今天先这样"):
            with self.subTest(turn=turn):
                self.assertNotIn(cue, await self.ask(turn))
        self.assertNotIn(cue, await self.ask("先别问了。", private=False))
        self.config["relationship_mode"] = "off"
        self.assertNotIn(cue, await self.ask("先别问了。"))
        self.config.clear()
        self.host.budget = Budget(injection_chars=10)
        self.assertNotIn(cue, await self.ask("先别问了。"))

    async def test_listening_after_a_personal_story_stays_in_the_current_private_prompt(self):
        self.seed(text="你是聊天伙伴。")
        story = (
            "我今天在公司开了一整天的会，原本准备了好几天的方案又被临时搁置了。"
            "我回家的路上一直在想这件事，到了家连晚饭也没顾上吃。"
            "我坐在沙发上发了好一会儿呆，心里还是有点委屈。"
        )
        turn = story + "你听我说就好。"
        cue = "【本轮边界】"
        prompt = await self.ask(turn)
        self.assertEqual(prompt.count(cue), 1)
        self.assertNotIn("临时搁置", prompt)
        self.assertNotIn(cue, self.recorded[-1].text)
        self.assertNotIn(cue, await self.ask(story))
        self.assertNotIn(cue, await self.ask(turn, private=False))
        self.assertNotIn(cue, await self.ask(turn + "帮我写封邮件。"))

    async def test_fixed_persona_keeps_original_frame(self):
        self.seed(fixed=True, text="你是聊天伙伴。")
        prompt = await self.ask("我想安静一会儿")
        self.assertIn("自然带出来", prompt)
        self.assertNotIn("【聊天方式】", prompt)
        self.assertNotIn("【本轮边界】", prompt)

    async def test_private_fact_questions_with_no_answer_keep_memory_empty(self):
        for text in ("我的职业是什么？", "我以前做什么工作？", "你还记得我的大学专业吗？"):
            prompt = await self.ask(text)
            self.assertIn("记不清", prompt)
            self.assertNotIn("【你的记忆】", prompt)
        self.assertFalse(self.recorded)
        for text in ("你好", "你还记得圆周率吗？", "我以前是教师", "我不记得了", "我今天想聊聊工作",
                     "帮我翻译：我的职业是什么？", "你还记得我吗？", "我的职业是医生。"):
            self.assertEqual(await self.ask(text), "base")
        self.assertEqual(await self.ask("我的职业是什么？", private=False), "base")
        self.host.budget = Budget(injection_chars=10)
        self.assertEqual(await self.ask("我的职业是什么？"), "base")
        self.host.budget = Budget(system_chars=10)
        self.assertEqual(await self.ask("我的职业是什么？"), "base")

    async def test_nested_private_questions_and_uncertain_facts_keep_the_speakers_distinct(self):
        for text in ("请问你还记得我的老家在哪儿吗？", "你知道还记得我以前是做什么工作的吗？"):
            with self.subTest(text=text):
                self.assertIn("记不清", await self.ask(text))
        prompt = await self.ask("咱靠什么谋生呢？")
        self.assertIn("泛泛", prompt)
        self.assertNotIn("【你的记忆】", prompt)
        for text in ("请问你还记得今天星期几吗？", "你知道我的名字是小满。", "请问你还记得我吗？",
                     "你还记得我以前是做什么工作的？帮我写份简历"):
            self.assertEqual(await self.ask(text), "base")

    async def test_private_fact_hint_depends_only_on_disclosed_evidence(self):
        question = "我现在是做什么工作的？"
        empty = await self.ask(question)
        at = NOW.isoformat()
        self.db.sources.append_sources([Source("e", "e", "other", "u1", "user", "我是电工", at)])
        art = make("memory", {"level": "fact", "text": "我是电工"}, subject_id="u1", scope="private",
                   lineage=module("core.artifact").Lineage(sources=("e",)), time={"created": at})
        self.db.artifacts.commit(art, expected_revision=0, op="create", source_ids=("e",))
        self.cache.put(art)
        protected = await self.ask(question)
        self.assertNotIn("电工", protected)
        self.assertTrue(protected.endswith(empty.removeprefix("base")))
        self.config["owner_private_full_enabled"] = True
        quoted = await self.ask(question)
        self.assertIn("电工", quoted)
        self.assertIn("第二人称", quoted)
        self.assertNotIn("第二人称", self.recorded[-1].text)
        nested = await self.ask("请问你还记得我靠什么谋生吗？")
        self.assertIn("电工", nested)
        self.assertIn("第二人称", nested)
        self.assertIn("个人资料", nested)
        self.assertNotIn("个人资料", await self.ask("你还记得上次的安排吗？"))

    async def test_explicit_private_request_only_changes_bounded_style(self):
        self.seed()
        ledger = list(self.db.ledger.entries())
        prompt = await self.ask()
        self.assertIn("【本轮语气】", prompt)
        self.assertIn("温和", prompt)
        self.assertNotIn("【本轮语气】", self.recorded[0].text)
        self.assertNotIn("RAW_PRIVATE", prompt)
        self.assertNotIn("evidence-", prompt)
        self.assertNotIn("温和", str(self.trace))
        self.assertEqual(list(self.db.ledger.entries()), ledger)
        for text in ("你好，我叫谁？", "别按我们的关系调整语气", ASK + "，我叫什么？", "我很难受，" + ASK):
            self.assertNotIn("【本轮语气】", await self.ask(text))
        self.assertNotIn("【本轮语气】", await self.ask(private=False))
        self.config["relationship_mode"] = "enforce"
        self.assertIn("【本轮语气】", await self.ask("你好"))
        self.config["relationship_mode"] = "off"
        self.assertNotIn("【本轮语气】", await self.ask())

    async def test_social_turns_are_scoped_to_one_reply(self):
        self.seed()
        ledger = list(self.db.ledger.entries())
        for text in ("最近怎么样？", "我回来了！", "晚安", "陪我聊两句吧"):
            with self.subTest(text=text):
                prompt = await self.ask(text)
                self.assertEqual(prompt.count("【本轮语气】"), 1)
                self.assertNotIn("RAW_PRIVATE", prompt)
                self.assertNotIn("【本轮语气】", self.recorded[-1].text)
        self.assertEqual(list(self.db.ledger.entries()), ledger)
        self.assertNotIn("温和", str(self.trace))
        self.assertNotIn("【本轮语气】", await self.ask("下班的路上我碰到了谁？"))
        self.assertNotIn("【本轮语气】", await self.ask("你好", private=False))
        self.config["relationship_mode"] = "off"
        self.assertNotIn("【本轮语气】", await self.ask("你好"))

    async def test_no_social_directive_for_mixed_turns_or_tight_system_budget(self):
        self.seed()
        for text in ("早安，请问今天几号？", "晚安，我有点难过", "谢谢你，别换语气", "“我回来了”是什么意思"):
            self.assertNotIn("【本轮语气】", await self.ask(text))
        prompt = await self.ask("你好呀")
        self.assertIn("【本轮语气】", prompt)
        self.host.budget = Budget(system_chars=len(prompt) - 1)
        self.assertEqual(await self.ask("你好呀"), prompt.split("【本轮语气】")[0])

    async def test_tight_budget_and_unavailable_evidence_leave_recall_untouched(self):
        self.seed()
        self.host.budget = Budget(injection_chars=10)
        prompt = await self.ask()
        self.assertNotIn("【本轮语气】", prompt)
        self.assertIn("交流自然", prompt)
        self.host.budget = Budget()
        with patch.object(self.db.relationship_events, "by_subject", side_effect=OSError("private")):
            self.assertEqual(await self.ask(), prompt)

    async def test_cross_session_evidence_never_modulates_the_private_turn(self):
        self.seed(other_session=True)
        self.assertNotIn("【本轮语气】", await self.ask("我回来了"))
        self.assertNotIn("【本轮语气】", await self.ask())

    async def test_fixed_persona_blocks_modulation(self):
        self.seed(fixed=True)
        self.assertNotIn("【本轮语气】", await self.ask("早安"))
        self.assertNotIn("【本轮语气】", await self.ask())

    async def test_thanks_for_company_does_not_script_a_service_reply(self):
        self.seed()
        for text in ("谢谢你听我说", "谢谢你一直陪着我", "谢谢你陪我聊天", "辛苦你了"):
            with self.subTest(text=text):
                prompt = await self.ask(text)
                self.assertIn("谢意", prompt)
                self.assertIn("不追问", prompt)
                self.assertNotIn("能帮上忙就好", prompt)
                self.assertNotIn("RAW_PRIVATE", prompt)

    async def test_farewell_cue_closes_without_dictating_the_reply(self):
        self.seed()
        for text in ("明天见", "拜拜！", "再见", "回头聊", "我先睡了，晚安"):
            with self.subTest(text=text):
                prompt = await self.ask(text)
                self.assertIn("简短道别", prompt)
                self.assertIn("不追问或另起话题", prompt)
                self.assertNotIn("好，回见", prompt)
                self.assertNotIn("RAW_PRIVATE", prompt)
        for text in ("帮我把再见翻成英文", "明天见面之前要带什么？", "别说拜拜"):
            self.assertNotIn("【本轮语气】", await self.ask(text))

    async def test_signoff_thanks_and_rest_do_not_restart_the_conversation(self):
        self.seed()
        for text, cue in (("晚安", "道别"), ("明天见", "道别"), ("谢谢你听我说", "谢意"),
                          ("我下班啦", "陈述句"), ("我到家了", "陈述句")):
            with self.subTest(text=text):
                prompt = await self.ask(text)
                self.assertIn(cue, prompt)
                self.assertIn("不追问", prompt)
                self.assertNotIn("RAW_PRIVATE", prompt)
                self.assertNotIn("不追问", self.recorded[-1].text)
        self.assertIn("省去自我介绍", await self.ask("早安"))
        self.assertIn("省去自我介绍", await self.ask("我回来了！"))
        self.assertNotIn("省去自我介绍", await self.ask("好久不见，最近怎么样？"))
        self.assertNotIn("不追问", await self.ask("陪我聊两句"))
        self.assertNotIn("【本轮语气】", await self.ask("我到家了，怎么解这道题？"))

    async def test_explicit_numeric_output_keeps_existing_memory_and_skips_small_talk(self):
        self.seed()
        ledger = list(self.db.ledger.entries())
        for text in ("你好，正方形的边数是多少？只输出数字。",
                     "计算 12×15，请只回复阿拉伯数字！", "一星期几天？仅回答数字"):
            with self.subTest(text=text):
                prompt = await self.ask(text)
                self.assertIn("【本轮格式】", prompt)
                self.assertIn("交流自然", prompt)
                self.assertNotIn("【本轮语气】", prompt)
                self.assertNotIn("【本轮格式】", self.recorded[-1].text)
                hint = prompt.split("【本轮格式】")[1]
                self.assertNotIn(text, hint)
                self.assertNotRegex(hint, r"[0-9]")
        self.assertEqual(list(self.db.ledger.entries()), ledger)

    async def test_calculations_and_fact_lookups_keep_separate_format_hints(self):
        hint = module("services.relationship_expression").task_format_hint
        fact = hint("你好，一年有几个月？只回答数字。")
        calculation = hint("早上好，二十减三等于几？只回答数字。")
        self.assertTrue(fact and calculation)
        self.assertNotEqual(fact, calculation)
        self.assertEqual(calculation, hint("9 × 15等于几？仅输出数字"))
        self.assertEqual(fact, hint("五边形有几个角？只回答数字。"))

    async def test_format_hint_ignores_critiques_quotes_and_other_output_requests(self):
        self.seed()
        for text in ("你好，今天几号？", "今天几号？不要只回答数字", "“一星期几天？只回答数字”",
                     "帮我翻译：一星期几天？只回答数字", "帮我算三加五，解释过程",
                     "早安，我只回答数字", "他说，一星期几天？只回答数字", "你好，只回答数字",
                     "一星期几天？只回答数字\n谢谢", "只回答数字。", "我不喜欢你这样，只回答数字"):
            with self.subTest(text=text):
                self.assertNotIn("【本轮格式】", await self.ask(text))
        task = "一星期几天？只回答数字"
        self.assertNotIn("【本轮格式】", await self.ask(task, private=False))
        self.host.budget = Budget(injection_chars=10)
        self.assertNotIn("【本轮格式】", await self.ask(task))

    async def test_simple_homecoming_never_invites_more_questions(self):
        self.seed()
        for text in ("到家啦！", "我刚下班", "终于到家了", "我又下班了"):
            with self.subTest(text=text):
                prompt = await self.ask(text)
                self.assertIn("不追问", prompt)
                self.assertIn("陈述句", prompt)
                self.assertNotIn("先歇歇吧", prompt)
        for text in ("我刚到家，请查下明天天气", "妈妈终于下班了", "我刚下班，真的很难过"):
            self.assertNotIn("【本轮语气】", await self.ask(text))
