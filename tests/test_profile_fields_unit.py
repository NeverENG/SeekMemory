"""Fact extraction for conflict handling, independent of query ranking."""
from __future__ import annotations

import unittest

from recall.profile import fact_values, requested_fields


class ProfileFieldsTest(unittest.TestCase):
    def test_corrections_and_time_modifiers_are_not_part_of_the_value(self) -> None:
        cases = {
            "更正： 我其实叫周宁": {"name": "周宁"},
            "我改名为周宁了": {"name": "周宁"},
            "你可以叫我周宁就好": {"name": "周宁"},
            "他现在是一名地质工程师": {"occupation": "地质工程师"},
            "他以前是老师，现在改做翻译": {"occupation": "翻译"},
            "用户目前从事水文观测工作": {"occupation": "水文观测"},
            "其实他是无锡人": {"origin": "无锡"},
            "主人名叫刘云，家乡在北海": {"name": "刘云", "origin": "北海"},
        }
        for text, expected in cases.items():
            with self.subTest(text=text):
                self.assertEqual(fact_values(text), expected)

    def test_no_assertion_for_declarations_about_non_people_or_tentative_roles(self) -> None:
        for text in ("用户的猫，叫团团", "名字叫谁来着", "他想当兽医", "他的理想职业是建筑师",
                     "他的目标是工程师", "他来自哪个城市", "我是想成为医生", "用户叫我去看看",
                     "他是个好人", "我可能是厦门人", "他的职业尚不明确"):
            with self.subTest(text=text):
                self.assertEqual(fact_values(text), {})

    def test_shared_topics_are_not_explicit_self_profile_requests(self) -> None:
        for question in ("我的职业规划是什么", "我老家的旅游攻略", "我工作是几点开始",
                         "你怎么称呼我妹妹", "我叫什么车合适", "他们叫什么名字"):
            with self.subTest(question=question):
                self.assertFalse(requested_fields(question))

    def test_naming_requires_person_being_addressed_not_the_name_of_a_friend(self) -> None:
        for text in ("他的朋友们都叫他小牧", "同事平时管我叫小牧", "大家习惯称呼她为小牧",
                     "用户被朋友称作“小牧”", "朋友都喊主人小牧", "主人惯用的昵称是小牧"):
            with self.subTest(text=text):
                self.assertEqual(fact_values(text), {"name": "小牧"})
        for text in ("他的朋友叫小牧", "同事叫我的猫小牧", "大家叫我去开会",
                     "我的朋友喊他小牧", "同事喊他妹妹回家", "朋友都不叫他小牧", "同学怎么称呼她"):
            with self.subTest(text=text):
                self.assertEqual(fact_values(text), {})

    def test_occupation_changes_and_sector_have_an_affirmative_object(self) -> None:
        cases = {
            "他已经改行当了木匠": "木匠", "我转职为配音演员": "配音演员",
            "现在她转岗做数据分析": "数据分析", "用户已换岗到财务部": "财务部",
            "目前他在医药行业工作": "医药行业", "最近转行去做了物流调度": "物流调度",
            "他以前是采购，现在做机械制图工作": "机械制图", "我的主业是律师": "律师",
            "她目前从事培训行业": "培训行业", "他转行了，现在是水电工": "水电工",
        }
        for text, expected in cases.items():
            with self.subTest(text=text):
                self.assertEqual(fact_values(text), {"occupation": expected})
        for text in ("她想换岗当会计", "他尚未转职为医生", "主人并未转行做建筑", "他转行了",
                     "他在图书馆做作业", "他换了工作服", "他是摄影师的朋友"):
            with self.subTest(text=text):
                self.assertEqual(fact_values(text), {})

    def test_schedule_topic_and_recipient_are_distinct_from_personal_name(self) -> None:
        self.assertEqual(requested_fields("我们的团建最后定在哪天？"), {"schedule:团建"})
        self.assertEqual(fact_values("我们的团建改到周五了"), {"schedule:团建": "周五"})
        self.assertEqual(fact_values("快递收件人换成张静了"), {"recipient": "张静"})
        self.assertEqual(fact_values("我的身份证上的名字是许云"), {"name": "许云"})
        for text in ("姐姐生日是九月初三", "我可能是店长", "快递收件人是未知", "团建改到周五吗"):
            with self.subTest(text=text):
                self.assertEqual(fact_values(text), {})
