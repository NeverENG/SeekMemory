"""Follow a plan once after a private return without reviving private or forgotten memories."""

from importlib import import_module
from pathlib import Path
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import patch

with patch.dict(sys.modules):
    import test_proactive_followup_integration as fixture
    package = Path(__file__).resolve().parents[1].name
    artifact = import_module(f"{package}.core.artifact")
    Source = import_module(f"{package}.core.source").Source


class ContinuityTest(unittest.IsolatedAsyncioTestCase):
    session = fixture.FollowupTest.session

    async def asyncSetUp(self):
        await fixture.FollowupTest.asyncSetUp(self)
        self.plugin.cfg["proactive_enabled"] = False

    async def return_prompt(self, text: str = "我回来啦", *, seconds: int = 86400):
        self.now += seconds
        event = fixture.Event(str(self.now))
        event.created_at = self.now
        event.unified_msg_origin = self.session
        event.message_str = text
        await self.plugin.hooks.buffer_message(event)
        request = SimpleNamespace(system_prompt="BASE")
        before = list(self.plugin.store.ledger.entries())
        await self.plugin.hooks.inject_memory(event, request)
        self.assertEqual(list(self.plugin.store.ledger.entries()), before)
        self.assertFalse(self.sent)
        self.provider.assert_not_awaited()
        return request.system_prompt

    async def test_return_uses_a_due_plan_instead_of_an_unrelated_fact(self):
        from datetime import datetime, timezone
        at = datetime.fromtimestamp(self.now, timezone.utc).isoformat()
        db = self.plugin.store
        db.sources.append_sources([Source("coffee", "coffee", self.session, "speaker",
                                          "user", "我喜欢喝燕麦拿铁", at)])
        fact = artifact.make("memory", {"level": "fact", "text": "用户喜欢喝燕麦拿铁"},
                             subject_id="speaker", said_by="speaker", scope="private",
                             lineage=artifact.Lineage(sources=("coffee",)))
        db.artifacts.commit(fact, expected_revision=0, op="create", source_ids=("coffee",))
        self.plugin.cache.load()
        await fixture.FollowupTest.accept(self, "我明天要面试")
        prompt = await self.return_prompt("我回来了")
        self.assertIn("面试", prompt)
        self.assertNotIn("拿铁", prompt)
        again = await self.return_prompt("我回来了！", seconds=60)
        self.assertNotIn("【跨天续聊】", again)
        self.assertNotIn("拿铁", again)
        self.assertIn("拿铁", await self.return_prompt("我喜欢喝什么？", seconds=60))

    async def test_first_return_only_and_no_verbatim_input(self):
        await fixture.FollowupTest.accept(self, "我明天上午准备参加面试")
        prompt = await self.return_prompt()
        self.assertIn("【跨天续聊】", prompt)
        self.assertIn("面试", prompt)
        self.assertIn("问候", prompt)
        self.assertNotIn("上午准备参加", prompt)
        self.assertNotIn("【跨天续聊】", await self.return_prompt())

    async def test_plan_context_surfaces_only_the_topic(self):
        for plan, topic, detail in (
            ("我明天上午九点半要面试", "面试", "九点"),
            ("我明天要考试，14:30开始", "考试", "14:30"),
            ("我明天要答辩，材料都准备好了", "答辩", "材料"),
            ("我明天搬家，行李都收拾好了", "搬家", "行李"),
        ):
            with self.subTest(plan=plan):
                self.now += 4 * 86400
                await fixture.FollowupTest.accept(self, plan)
                prompt = await self.return_prompt("继续聊昨天的事")
                self.assertIn("【跨天续聊】", prompt)
                self.assertIn(topic, prompt)
                self.assertNotIn(detail, prompt)
                self.assertIn("不要提日期、猜进展或追问", prompt)

    async def test_plan_context_does_not_prompt_at_an_unknown_stage_of_a_timed_event(self):
        for plan in ("我明天上午九点半要面试", "我明天要考试，14:30开始"):
            with self.subTest(plan=plan):
                self.now += 4 * 86400
                await fixture.FollowupTest.accept(self, plan)
                self.assertNotIn("【跨天续聊】", await self.return_prompt("早安"))

    async def test_plan_context_respects_pause_and_explicit_resume(self):
        for pause, turn, expected in (
            ("晚安", "早安", True),
            ("我想静静", "早安", False),
            ("我想静静", "继续聊昨天的事", True),
            ("这件事保密", "继续聊昨天的事", False),
        ):
            with self.subTest(pause=pause, turn=turn):
                self.now += 4 * 86400
                await fixture.FollowupTest.accept(self, "我明天要答辩，材料都准备好了")
                self.now += 300
                await fixture.FollowupTest.accept(self, pause)
                prompt = await self.return_prompt(turn)
                self.assertEqual("答辩" in prompt, expected)
                self.assertNotIn("材料", prompt)

    async def test_plan_context_rejects_invalid_private_or_ambiguous_input(self):
        for plan in ("我明天上午23:00要面试", "我明天九点要考试，十点开始",
                     "我明天要考试，25:30开始", "我明天要考试，14:60开始", "我明天上午九点要面试，别提了",
                     "我明天搬家，行李都收拾好了，地址保密", "我明天要答辩，材料都准备好了，不过延期了",
                     "我明天要考试，14:30开始，晚上还有演出", "我朋友明天上午九点要面试"):
            with self.subTest(plan=plan):
                self.now += 4 * 86400
                await fixture.FollowupTest.accept(self, plan)
                self.assertNotIn("【跨天续聊】", await self.return_prompt("继续聊昨天的事"))

    async def test_plan_context_cannot_disambiguate_two_due_topics(self):
        for other in ("我明天要考试，14:30开始", "我明天要考试"):
            with self.subTest(other=other):
                self.now += 4 * 86400
                await fixture.FollowupTest.accept(self, "我明天上午九点半要面试")
                self.now += 300
                await fixture.FollowupTest.accept(self, other)
                self.assertNotIn("【跨天续聊】", await self.return_prompt("继续聊昨天的事"))

    async def test_plan_context_named_weekly_resume_excludes_private_details(self):
        for extra in ("", "，这件事保密", "，地点是星湖公寓，别提地址"):
            with self.subTest(extra=extra):
                self.now += 15 * 86400
                await fixture.FollowupTest.accept(self, "我明天上午九点半要面试" + extra)
                prompt = await self.return_prompt("接着聊上周的面试吧", seconds=7 * 86400)
                self.assertEqual("【跨天续聊】" in prompt, not extra)
                self.assertNotIn("九点", prompt)
                self.assertNotIn("星湖公寓", prompt)

    async def test_evening_greeting_keeps_the_plan_without_assuming_an_outcome(self):
        await fixture.FollowupTest.accept(self, "我明天上午要搬家")
        prompt = await self.return_prompt("晚上好呀！")
        self.assertIn("问候", prompt)
        self.assertIn("之前说的搬家怎么样了？", prompt)
        self.assertNotIn("上午要搬家", prompt)

    async def test_postponement_without_topic_stops_the_cue(self):
        await fixture.FollowupTest.accept(self, "我明天有演出")
        self.now += 5
        await fixture.FollowupTest.accept(self, "延期了")
        self.assertNotIn("【跨天续聊】", await self.return_prompt())

    async def test_explicit_resume_does_not_require_an_extra_greeting(self):
        await fixture.FollowupTest.accept(self, "我明天要搬家")
        prompt = await self.return_prompt("咱们接着聊昨天的话题吧")
        self.assertIn("搬家", prompt)
        self.assertNotIn("问候", prompt)

    async def test_yesterday_resume_does_not_assume_todays_plan_has_started(self):
        await fixture.FollowupTest.accept(self, "我明天有考试")
        prompt = await self.return_prompt("继续聊昨天的事")
        self.assertIn("考试", prompt)
        self.assertIn("不要提日期、猜进展或追问", prompt)
        self.assertNotIn("询问近况", prompt)

    async def test_spoken_yesterday_resume_discloses_only_the_unique_topic(self):
        for turn in ("接着聊昨天那件事吧", "我想继续聊昨天说的", "能不能接着聊昨天没聊完的话题？",
                     "昨天我们聊到的那件事，今天继续聊吧", "昨天说的，咱们可以继续聊聊吗？",
                     "我们接着聊昨天的事，好吗？"):
            with self.subTest(turn=turn):
                self.now += 4 * 86400
                await fixture.FollowupTest.accept(self, "我明天上午九点半要面试")
                prompt = await self.return_prompt(turn)
                self.assertIn("面试", prompt)
                self.assertIn("不要提日期、猜进展或追问", prompt)
                self.assertNotIn("九点", prompt)

    async def test_spoken_yesterday_resume_requires_an_unambiguous_request(self):
        for turn in ("我还想接着聊昨天的事吗？", "还想继续聊昨天那件事吗？", "昨天那件事，我想继续聊？",
                     "昨天那件事，再聊吧", "昨天那件事", "昨天说的，继续吧", "“继续聊昨天那件事”", "他说接着聊昨天说的",
                     "继续聊昨天他提到的事", "昨天那件事，别继续聊了", "继续聊昨天那件事，算了",
                     "继续聊昨天说的，帮我写个总结", "继续聊昨天说的地址", "你好？"):
            with self.subTest(turn=turn):
                self.now += 4 * 86400
                await fixture.FollowupTest.accept(self, "我明天有面试")
                self.assertNotIn("【跨天续聊】", await self.return_prompt(turn))

    async def test_spoken_yesterday_resume_respects_prior_veto_and_competing_plans(self):
        for other in ("这件事请保密", "我明天有考试", "请把刚才那条删了", "请当我没说"):
            with self.subTest(other=other):
                self.now += 4 * 86400
                await fixture.FollowupTest.accept(self, "我明天有面试")
                self.now += 300
                await fixture.FollowupTest.accept(self, other)
                self.assertNotIn("【跨天续聊】", await self.return_prompt("昨天那件事，继续聊吧"))

    async def test_forgotten_plan_cannot_reappear_from_immutable_evidence(self):
        await fixture.FollowupTest.accept(self, "我明天要答辩")
        db = self.plugin.store
        source = db.sources.latest_user_source(self.session)["id"]
        art = artifact.make("memory", {"level": "fact", "text": "用户明天答辩", "tags": []},
                            id="plan", subject_id="speaker", said_by="speaker", scope="private",
                            lineage=artifact.Lineage(sources=(source,)))
        db.artifacts.commit(art, expected_revision=0, op="create", source_ids=(source,))
        db.artifacts.commit(artifact.revise(art, state="forgotten"), expected_revision=1,
                            op="forget", source_ids=(source,))
        self.plugin.cache.load()
        self.assertNotIn("答辩", await self.return_prompt())

    async def test_wrong_speaker_and_other_private_session_never_supply_topic(self):
        from datetime import datetime, timezone
        at = datetime.fromtimestamp(self.now, timezone.utc).isoformat()
        self.plugin.store.sources.append_sources([
            Source("wrong", "wrong", self.session, "other", "user", "我明天比赛", at),
            Source("other", "other", "bot2:FriendMessage:speaker", "speaker", "user", "我明天考试", at),
        ])
        self.assertNotIn("【跨天续聊】", await self.return_prompt())

    async def test_unavailable_source_history_keeps_original_prompt(self):
        await fixture.FollowupTest.accept(self, "我明天要考试")
        with patch.object(self.plugin.store.sources, "session_sources", side_effect=RuntimeError):
            self.assertEqual(await self.return_prompt(), "BASE")

    async def test_short_feeling_survives_restart_once_without_quoting_it(self):
        await fixture.FollowupTest.accept(self, "我现在有些失落。")
        await self.plugin.stop()
        await self.plugin.start()
        prompt = await self.return_prompt("早安！")
        self.assertIn("【跨天续聊】", prompt)
        self.assertIn("不追问", prompt)
        self.assertNotIn("失落", prompt)
        self.assertNotIn("【跨天续聊】", await self.return_prompt())

    async def test_recent_feeling_takes_priority_over_a_previous_plan(self):
        await fixture.FollowupTest.accept(self, "我明天要考试")
        self.now += 120
        await fixture.FollowupTest.accept(self, "我今天有点难过")
        prompt = await self.return_prompt()
        self.assertIn("不追问", prompt)
        self.assertNotIn("考试", prompt)
        self.assertNotIn("难过", prompt)

    async def test_feeling_does_not_apply_to_a_history_request(self):
        await fixture.FollowupTest.accept(self, "我今天很开心")
        self.assertNotIn("【跨天续聊】", await self.return_prompt("继续聊昨天的事"))

    async def test_new_preparation_details_are_only_used_for_explicit_yesterday_requests(self):
        for background in ("行李和衣服都打包好了", "证件、资料、文件都装进包里了", "箱子整理好了"):
            for request, expected in (("继续聊昨天的事", True), ("我回来啦", False), ("我们接着聊吧", False)):
                with self.subTest(background=background, request=request):
                    self.now += 4 * 86400
                    await fixture.FollowupTest.accept(self, f"我明天搬家，{background}")
                    prompt = await self.return_prompt(request)
                    self.assertEqual("搬家" in prompt, expected)
                    self.assertNotRegex(prompt, "行李|衣服|资料|证件|文件|箱子|装进|打包|整理|询问近况")

    async def test_preparation_is_not_a_free_text_escape(self):
        for extra in ("证件、衣服、资料、文件都装好了", "行李装好了，别再提", "箱子收拾好了，改期了",
                      "证件和住址都准备好了", "行李备齐了，明天还要演出", "她的行李都打包好了"):
            with self.subTest(extra=extra):
                self.now += 4 * 86400
                await fixture.FollowupTest.accept(self, f"我明天搬家，{extra}")
                self.assertNotIn("【跨天续聊】", await self.return_prompt("继续聊昨天的事"))

    async def test_request_to_resume_does_not_override_a_retracted_plan(self):
        for plan in ("我明天面试，有点紧张", "我明天搬家，行李都打包好了"):
            for veto in ("刚才说的我撤回了", "把刚才那件事忘了吧", "请忘了刚刚说的事", "忘了吧"):
                with self.subTest(plan=plan, veto=veto):
                    self.now += 4 * 86400
                    await fixture.FollowupTest.accept(self, plan)
                    self.now += 360
                    await fixture.FollowupTest.accept(self, veto)
                    self.assertNotIn("【跨天续聊】", await self.return_prompt("继续聊昨天的事"))

    async def test_colloquial_withdrawals_block_the_next_explicit_return(self):
        for veto in ("请把刚才那条删了", "请把刚才的话作废", "刚刚那条请当我没说"):
            with self.subTest(veto=veto):
                self.now += 4 * 86400
                await fixture.FollowupTest.accept(self, "我明天去面试，有点紧张")
                self.now += 300
                await fixture.FollowupTest.accept(self, veto)
                self.assertNotIn("【跨天续聊】", await self.return_prompt("继续聊昨天的事"))

    async def test_deleting_an_unrelated_item_is_not_a_plan_retraction(self):
        await fixture.FollowupTest.accept(self, "我明天去考试")
        self.now += 360
        await fixture.FollowupTest.accept(self, "我把旧游戏删了")
        self.assertIn("考试", await self.return_prompt("继续聊昨天的事"))

    async def test_unrelated_lapse_is_not_a_request_to_forget(self):
        await fixture.FollowupTest.accept(self, "我明天去考试")
        self.now += 360
        await fixture.FollowupTest.accept(self, "我忘了带伞")
        self.assertIn("考试", await self.return_prompt("继续聊昨天的事"))

    async def test_yesterday_request_cannot_recover_a_forgotten_emotional_plan(self):
        await fixture.FollowupTest.accept(self, "我明天有比赛，有点紧张")
        db = self.plugin.store
        source = db.sources.latest_user_source(self.session)["id"]
        art = artifact.make("memory", {"level": "fact", "text": "用户明天比赛", "tags": []},
                            id="private-plan", subject_id="speaker", said_by="speaker", scope="private",
                            lineage=artifact.Lineage(sources=(source,)))
        db.artifacts.commit(art, expected_revision=0, op="create", source_ids=(source,))
        db.artifacts.commit(artifact.revise(art, state="forgotten"), expected_revision=1,
                            op="forget", source_ids=(source,))
        self.plugin.cache.load()
        self.assertNotIn("【跨天续聊】", await self.return_prompt("继续聊昨天的事"))

    async def test_yesterday_request_resumes_the_plan_without_carrying_over_the_feeling(self):
        for plan, topic in (
            ("我明天九点要面试，有点紧张", "面试"),
            ("我明天要演出，有些期待", "演出"),
            ("我明天答辩，材料都准备好了，心里挺忐忑的", "答辩"),
        ):
            with self.subTest(plan=plan):
                self.now += 4 * 86400
                await fixture.FollowupTest.accept(self, plan)
                self.now += 120
                await fixture.FollowupTest.accept(self, "晚安")
                prompt = await self.return_prompt("继续聊昨天的事")
                self.assertIn("【跨天续聊】", prompt)
                self.assertIn(topic, prompt)
                self.assertNotRegex(prompt, "九点|材料|紧张|期待|忐忑|询问近况")

    async def test_yesterday_request_respects_plan_suppression_and_time(self):
        for pause, elapsed in (
            ("晚安", 2 * 86400), ("晚安", 3600), ("延期了", 86400),
            ("这件事保密", 86400), ("我明天还要搬家", 86400),
        ):
            with self.subTest(pause=pause, elapsed=elapsed):
                self.now += 4 * 86400
                await fixture.FollowupTest.accept(self, "我明天有面试，有些紧张")
                self.now += 60
                await fixture.FollowupTest.accept(self, pause)
                self.assertNotIn("【跨天续聊】", await self.return_prompt("继续聊昨天的事", seconds=elapsed))

    async def test_intervening_turn_obsoletes_an_emotional_plan(self):
        await fixture.FollowupTest.accept(self, "我明天有面试，有些紧张")
        self.now += 120
        await fixture.FollowupTest.accept(self, "先去吃饭了")
        self.assertNotIn("【跨天续聊】", await self.return_prompt())

    async def test_suppressed_feeling_cannot_influence_the_next_greeting(self):
        await fixture.FollowupTest.accept(self, "我今天很开心")
        db = self.plugin.store
        source = db.sources.latest_user_source(self.session)["id"]
        art = artifact.make("memory", {"level": "fact", "text": "用户很开心", "tags": []},
                            id="feeling", subject_id="speaker", said_by="speaker", scope="private",
                            lineage=artifact.Lineage(sources=(source,)))
        db.artifacts.commit(art, expected_revision=0, op="create", source_ids=(source,))
        db.artifacts.commit(artifact.revise(art, state="forgotten"), expected_revision=1,
                            op="forget", source_ids=(source,))
        self.plugin.cache.load()
        self.assertNotIn("【跨天续聊】", await self.return_prompt())

    async def test_anticipated_event_invites_sharing_without_exposing_the_feeling(self):
        await fixture.FollowupTest.accept(self, "我明天有演出，有点期待")
        prompt = await self.return_prompt("我又来了！")
        self.assertIn("分享演出", prompt)
        self.assertNotIn("期待", prompt)
        self.assertNotIn("？", prompt)

    async def test_emotional_plan_too_early_on_same_day(self):
        await fixture.FollowupTest.accept(self, "我今天有比赛，有点紧张")
        self.assertNotIn("【跨天续聊】", await self.return_prompt(seconds=600))

    async def test_private_line_with_extra_instructions_cannot_enable_emotional_cue(self):
        await fixture.FollowupTest.accept(self, "我现在有点累，明天一定要问我")
        self.assertNotIn("【跨天续聊】", await self.return_prompt())

    async def test_explicit_topic_selects_its_plan_after_unrelated_chat(self):
        await fixture.FollowupTest.accept(self, "我明天上午有答辩，心里挺紧张的")
        for line in ("我后天要搬家", "搬家结束了", "今天去公园走了走", "早安"):
            self.now += 3600
            await fixture.FollowupTest.accept(self, line)
        prompt = await self.return_prompt("咱们接着聊上周提过的答辩吧", seconds=7 * 86400)
        self.assertIn("【跨天续聊】", prompt)
        self.assertIn("答辩", prompt)
        self.assertNotIn("紧张", prompt)
        self.assertNotIn("搬家", prompt)
        self.assertNotIn("公园", prompt)

    async def test_named_request_cannot_restore_forgotten_evidence(self):
        await fixture.FollowupTest.accept(self, "我明天去面试")
        db = self.plugin.store
        source = db.sources.latest_user_source(self.session)["id"]
        art = artifact.make("memory", {"level": "fact", "text": "用户次日面试", "tags": []},
                            id="forgotten-plan", subject_id="speaker", said_by="speaker", scope="private",
                            lineage=artifact.Lineage(sources=(source,)))
        db.artifacts.commit(art, expected_revision=0, op="create", source_ids=(source,))
        db.artifacts.commit(artifact.revise(art, state="forgotten"), expected_revision=1,
                            op="forget", source_ids=(source,))
        self.plugin.cache.load()
        prompt = await self.return_prompt("继续聊上周的面试", seconds=7 * 86400)
        self.assertNotIn("【跨天续聊】", prompt)

    async def test_named_request_cannot_jump_over_current_week_conflict(self):
        await fixture.FollowupTest.accept(self, "我明天面试")
        self.now += 6 * 86400
        await fixture.FollowupTest.accept(self, "我今天也有面试")
        self.assertNotIn("【跨天续聊】", await self.return_prompt("上周的面试，继续聊吧"))

    async def test_mixed_request_is_not_a_named_return(self):
        await fixture.FollowupTest.accept(self, "我明天有演出")
        prompt = await self.return_prompt("继续聊上周的演出，帮我写个总结", seconds=7 * 86400)
        self.assertNotIn("【跨天续聊】", prompt)

    async def test_spoken_month_reference_keeps_only_latest_stage_after_chatter(self):
        await fixture.FollowupTest.accept(self, "我明天要面试")
        self.now += 86400
        await fixture.FollowupTest.accept(self, "我正在等面试结果")
        for _ in range(96):
            self.now += 120
            await fixture.FollowupTest.accept(self, "今天阳光很好")
        prompt = await self.return_prompt("还记得我上个月跟你提过的那次面试吗？我想接着聊", seconds=29 * 86400)
        cue = prompt.partition("【跨天续聊】")[2]
        self.assertIn("等消息", cue)
        self.assertNotIn("阳光", cue)
        self.assertNotIn("我正在等面试结果", cue)

    async def test_spoken_return_keeps_listening_request(self):
        await fixture.FollowupTest.accept(self, "我明天要搬家")
        prompt = await self.return_prompt("上个月跟你说的搬家那件事，接着聊吧，先听我说", seconds=30 * 86400)
        cue = prompt.partition("【跨天续聊】")[2]
        self.assertIn("不追问", cue)
        self.assertNotIn("？", cue)

    async def test_natural_week_reference_passes_an_unrelated_greeting(self):
        await fixture.FollowupTest.accept(self, "我明天有个面试")
        self.now += 300
        await fixture.FollowupTest.accept(self, "今天外面特别暖和")
        self.now += 300
        await fixture.FollowupTest.accept(self, "你好")
        prompt = await self.return_prompt("聊聊上个星期那次面试吧", seconds=7 * 86400)
        self.assertIn("【跨天续聊】", prompt)
        self.assertIn("面试", prompt)

    async def test_ending_a_conversation_prevents_delayed_automatic_return(self):
        await fixture.FollowupTest.accept(self, "我明天有一场演出")
        self.now += 300
        await fixture.FollowupTest.accept(self, "今天先聊到这吧")
        self.assertNotIn("【跨天续聊】", await self.return_prompt())

    async def test_temporary_pause_blocks_an_unsolicited_return_only(self):
        for pause in ("今天先到这吧", "那咱们就先这样吧。", "先不往下聊了", "这个话题先放一放",
                      "这事以后再说", "今天先这样啦", "这事先搁一搁吧", "这件事，晚点再说。"):
            with self.subTest(pause=pause):
                self.now += 4 * 86400
                await fixture.FollowupTest.accept(self, "我明天要面试")
                self.now += 300
                await fixture.FollowupTest.accept(self, pause)
                prompt = await self.return_prompt("早安")
                self.assertNotIn("【跨天续聊】", prompt)
                self.assertNotIn("面试", prompt)

    async def test_listening_or_polite_pause_suppresses_the_next_plan_question(self):
        for line in ("我想静静", "你听着就好", "今天先到这吧，晚安", "谢谢你，这件事，晚点再说。",
                     "我想静静，谢谢你，晚安", "我只想吐槽一下，不用给我建议"):
            with self.subTest(line=line):
                self.now += 4 * 86400
                await fixture.FollowupTest.accept(self, "我明天要面试")
                self.now += 300
                await fixture.FollowupTest.accept(self, line)
                self.assertNotIn("【跨天续聊】", await self.return_prompt("早安"))

    async def test_temporary_quiet_allows_an_explicit_resume(self):
        await fixture.FollowupTest.accept(self, "我明天要面试")
        self.now += 300
        await fixture.FollowupTest.accept(self, "我想静静")
        self.assertIn("面试", await self.return_prompt("继续聊昨天的事"))

    async def test_declining_advice_allows_only_an_explicit_return_without_other_vetoes(self):
        for days, resume in ((1, "继续聊昨天的事"), (7, "继续聊上周的面试")):
            for extra in ("", "，别再问我了", "，这事保密", "，不要再提面试"):
                with self.subTest(days=days, extra=extra):
                    self.now += 15 * 86400
                    await fixture.FollowupTest.accept(self, "我明天要面试")
                    self.now += 300
                    await fixture.FollowupTest.accept(self, "我只想吐槽一下，不用给我建议" + extra)
                    prompt = await self.return_prompt(resume, seconds=days * 86400)
                    self.assertEqual("【跨天续聊】" in prompt, not extra)

    async def test_new_plan_after_temporary_quiet_can_still_surface(self):
        await fixture.FollowupTest.accept(self, "我想静静")
        self.now += 300
        await fixture.FollowupTest.accept(self, "我明天要考试")
        self.assertIn("考试", await self.return_prompt("早安"))

    async def test_temporary_pause_does_not_erase_a_plan_or_block_a_requested_return(self):
        await fixture.FollowupTest.accept(self, "我明天要考试")
        self.now += 300
        await fixture.FollowupTest.accept(self, "今天先到这吧")
        self.assertIn("考试", await self.return_prompt("继续聊昨天的事"))

    async def test_quoted_pause_or_unrelated_action_keeps_the_plan(self):
        for text in ("他说“今天先到这吧”", "我先到这一站", "咱们就先这样安排吧", "这本书先放一放",
                     "下雨的事以后再说", "晚安", "朋友说“今天先到这吧，晚安”", "老板说我想静静"):
            with self.subTest(text=text):
                self.now += 4 * 86400
                await fixture.FollowupTest.accept(self, "我明天要搬家")
                self.now += 300
                await fixture.FollowupTest.accept(self, text)
                self.assertIn("搬家", await self.return_prompt("早安"))

    async def test_arrival_in_a_narrative_is_not_an_instruction_to_stop(self):
        for line in ("昨天的会一直开到这里才散", "我走到这里才看到路标。", "骑到这儿的时候下雨了",
                     "快递送到这里已经很晚了", "从家跑到这儿要半小时", "我们搬到这里以后经常散步"):
            with self.subTest(line=line):
                self.now += 4 * 86400
                await fixture.FollowupTest.accept(self, "我明天要面试")
                self.now += 300
                await fixture.FollowupTest.accept(self, line)
                self.assertIn("面试", await self.return_prompt("早安"))

    async def test_arrival_does_not_override_closure_or_privacy(self):
        for line in ("聊到这里吧", "我们就走到这儿了", "先说到这里才合适",
                     "走到这里才发现不想聊了", "请保密我赶到这里时车刚走",
                     "走到这里才想起，今天先到这吧", "我跑到这儿才发现要删掉上次的记录",
                     "我们就走到这里就停了", "我走到这里才想起今天先到这吧"):
            with self.subTest(line=line):
                self.now += 4 * 86400
                await fixture.FollowupTest.accept(self, "我明天要面试")
                self.now += 300
                await fixture.FollowupTest.accept(self, line)
                self.assertNotIn("【跨天续聊】", await self.return_prompt("早安"))

    async def test_named_previous_month_crosses_year_and_never_replays_feeling(self):
        from datetime import datetime, timezone
        self.now = datetime(2025, 12, 1, 4, tzinfo=timezone.utc).timestamp()
        await fixture.FollowupTest.accept(self, "我后天搬家，有些担心")
        prompt = await self.return_prompt("上个月聊过的搬家，咱们接着聊吧", seconds=60 * 86400)
        self.assertIn("【跨天续聊】", prompt)
        self.assertIn("上个月的搬家", prompt)
        self.assertNotIn("担心", prompt)

    async def test_calendar_request_does_not_choose_between_similarly_named_plans(self):
        await fixture.FollowupTest.accept(self, "我明天去面试")
        self.now += 86400
        await fixture.FollowupTest.accept(self, "我后天有个面试")
        self.assertNotIn("【跨天续聊】", await self.return_prompt("接着聊上个月的面试", seconds=28 * 86400))

    async def test_incomplete_history_is_not_proof_of_a_unique_plan(self):
        self.plugin.cfg["source_recall_max_candidates"] = 2
        await fixture.FollowupTest.accept(self, "我明天比赛")
        self.assertNotIn("【跨天续聊】", await self.return_prompt("接着聊上个月的比赛", seconds=30 * 86400))

    async def test_named_listening_request_respects_the_speakers_pace(self):
        await fixture.FollowupTest.accept(self, "我明天要面试")
        self.now += 86400
        await fixture.FollowupTest.accept(self, "我还在等面试结果")
        prompt = await self.return_prompt("我想接着聊上个月我跟你说过的面试，先听我说，别追问", seconds=29 * 86400)
        cue = prompt.partition("【跨天续聊】")[2]
        self.assertIn("不追问", cue)
        self.assertNotIn("等消息", cue)
        self.assertNotIn("？", cue)

    async def test_paused_goal_does_not_prompt_for_a_restart(self):
        await fixture.FollowupTest.accept(self, "我开始练琴了")
        self.now += 86400
        await fixture.FollowupTest.accept(self, "我暂停练琴了")
        prompt = await self.return_prompt("接着聊上个月的练琴", seconds=29 * 86400)
        cue = prompt.partition("【跨天续聊】")[2]
        self.assertIn("当时暂停了", cue)
        self.assertIn("不催促恢复", cue)
        self.assertNotIn("？", cue)

    async def test_pause_remembers_effort_without_repeating_duration(self):
        for line in ("我开始跑步了", "我坚持跑步两天了", "我把跑步先放下了"):
            await fixture.FollowupTest.accept(self, line)
            self.now += 86400
        cue = (await self.return_prompt("接着聊上个月的跑步", seconds=27 * 86400)).partition("【跨天续聊】")[2]
        self.assertIn("当时暂停了", cue)
        self.assertIn("坚持", cue)
        self.assertNotIn("两天", cue)
        self.assertNotIn("重新", cue)
        self.assertNotIn("？", cue)

    async def test_pause_after_restart_uses_only_the_immediately_prior_stage(self):
        for line in ("我开始练琴了", "我一直在坚持练琴", "我暂停练琴了",
                     "我又把练琴捡起来了", "我把练琴先放下了"):
            await fixture.FollowupTest.accept(self, line)
            self.now += 86400
        cue = (await self.return_prompt("接着聊上个月的练琴", seconds=25 * 86400)).partition("【跨天续聊】")[2]
        self.assertIn("当时暂停了", cue)
        self.assertIn("重新", cue)
        self.assertNotIn("坚持", cue)
        self.assertNotIn("又停", cue)
        self.assertNotIn("？", cue)

    async def test_listening_request_omits_effort_and_pause(self):
        for line in ("我开始跑步了", "我最近一直在跑步", "我把跑步先放下了"):
            await fixture.FollowupTest.accept(self, line)
            self.now += 86400
        prompt = await self.return_prompt("继续聊上个月的跑步，先听我说", seconds=27 * 86400)
        cue = prompt.partition("【跨天续聊】")[2]
        self.assertIn("不追问", cue)
        self.assertNotIn("坚持", cue)
        self.assertNotIn("暂停", cue)

    async def test_putting_a_goal_down_without_temporary_qualifier_is_ambiguous(self):
        await fixture.FollowupTest.accept(self, "我开始练琴了")
        self.now += 86400
        await fixture.FollowupTest.accept(self, "我把练琴放下了")
        prompt = await self.return_prompt("接着聊上个月的练琴", seconds=29 * 86400)
        self.assertNotIn("【跨天续聊】", prompt)

    async def test_colloquial_restart_does_not_override_listening_request(self):
        for line in ("我开始跑步了", "我把跑步先放下了", "我又把跑步捡起来了"):
            await fixture.FollowupTest.accept(self, line)
            self.now += 86400
        prompt = await self.return_prompt("继续聊上个月的跑步，先听我说", seconds=27 * 86400)
        cue = prompt.partition("【跨天续聊】")[2]
        self.assertIn("不追问", cue)
        self.assertNotIn("重新开始", cue)
        self.assertNotIn("捡起来", cue)

    async def test_current_hesitation_takes_priority_over_goal_recap(self):
        await fixture.FollowupTest.accept(self, "我终于开始练琴了，挺开心的")
        prompt = await self.return_prompt("接着聊上个月的练琴吧，我有点紧张", seconds=30 * 86400)
        cue = prompt.partition("【跨天续聊】")[2]
        self.assertIn("不追问", cue)
        self.assertNotIn("开心", cue)
        self.assertNotIn("开始", cue)

    async def test_current_sharing_request_invites_speaker_without_a_question(self):
        await fixture.FollowupTest.accept(self, "我开始游泳了，有点紧张")
        prompt = await self.return_prompt("接着聊上个月的游泳，我想分享一下", seconds=30 * 86400)
        cue = prompt.partition("【跨天续聊】")[2]
        self.assertIn("不追问", cue)
        self.assertNotIn("紧张", cue)
        self.assertNotIn("？", cue)

    async def test_first_step_yields_to_listening_request(self):
        await fixture.FollowupTest.accept(self, "我终于开始练琴了")
        prompt = await self.return_prompt("接着聊上个月的练琴，先听我说", seconds=30 * 86400)
        cue = prompt.partition("【跨天续聊】")[2]
        self.assertIn("不追问", cue)
        self.assertNotIn("开始", cue)
        self.assertNotIn("？", cue)

    async def test_resumed_goal_yields_to_listening_request(self):
        for line in ("我开始跑步了", "我暂停了跑步", "我又开始跑步了"):
            await fixture.FollowupTest.accept(self, line)
            self.now += 86400
        prompt = await self.return_prompt("继续聊上个月的跑步，先听我说", seconds=27 * 86400)
        cue = prompt.partition("【跨天续聊】")[2]
        self.assertIn("不追问", cue)
        self.assertNotIn("重新开始", cue)
        self.assertNotIn("？", cue)

    async def test_named_listening_does_not_bypass_a_refusal(self):
        await fixture.FollowupTest.accept(self, "我明天要面试")
        self.now += 86400
        await fixture.FollowupTest.accept(self, "这个话题请保密")
        prompt = await self.return_prompt("继续聊上个月的面试，先听我说", seconds=29 * 86400)
        self.assertNotIn("【跨天续聊】", prompt)

    async def test_reported_outcome_blocks_obsolete_waiting_stage(self):
        await fixture.FollowupTest.accept(self, "我明天考试")
        self.now += 86400
        await fixture.FollowupTest.accept(self, "我还在等考试成绩")
        self.now += 86400
        await fixture.FollowupTest.accept(self, "已经出分了")
        self.assertNotIn("【跨天续聊】", await self.return_prompt("继续聊上个月的考试", seconds=28 * 86400))

    async def test_oversized_old_history_cannot_disappear_after_a_complete_first_page(self):
        await fixture.FollowupTest.accept(self, "a" * 8193 + "我明天去面试")
        for _ in range(50):
            self.now += 60
            await fixture.FollowupTest.accept(self, "我去散步了")
        self.now += 60
        await fixture.FollowupTest.accept(self, "我今天去面试")
        self.assertNotIn("【跨天续聊】", await self.return_prompt("继续聊上个月的面试", seconds=30 * 86400))

    async def test_legacy_timestamp_cannot_hide_a_confidentiality_request(self):
        await fixture.FollowupTest.accept(self, "我明天去面试")
        self.plugin.store.sources.append_sources([Source("legacy", "legacy", self.session, "speaker", "user",
                                                        "这件事请保密", " 2027-01-22T20:30:00+08:00")])
        self.assertNotIn("【跨天续聊】", await self.return_prompt("继续聊上个月的面试", seconds=30 * 86400))

    async def test_completed_result_suppresses_a_casual_followup(self):
        await fixture.FollowupTest.accept(self, "我今天有比赛")
        self.now += 3600
        await fixture.FollowupTest.accept(self, "结果出来了")
        self.assertNotIn("【跨天续聊】", await self.return_prompt("你好"))
