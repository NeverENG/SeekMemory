"""Read-only private return cues, built from personal plans and recent explicit feelings."""

from __future__ import annotations

from collections.abc import Iterator
from datetime import datetime, timedelta
import re
from typing import Protocol, TYPE_CHECKING

from .life_goals import GOALS, GoalStep, goal_hint, goal_step
from .life_progress import Stage, progress_hint, progress_stage
from .life_projects import Project, supersedes_project, unrelated_update
from .life_threads import THREADS
from .relationship_expression import Expression, TurnExpression

if "." in __package__:  # AstrBot plugin namespace
    from ..core.domain.social.turn_boundary import DECLINED_ADVICE, TEMPORARY_PAUSE, wants_listening
    from ..recall.intent import is_continuity_return
else:  # Standalone services package
    from core.domain.social.turn_boundary import DECLINED_ADVICE, TEMPORARY_PAUSE, wants_listening
    from recall.intent import is_continuity_return

if TYPE_CHECKING:
    from ..core.domain.memory.source import Source


class ContinuityReader(Protocol):
    def session_sources(self, session: str, *, since: str, limit: int) -> list[Source]: ...
    def session_user_pages(self, session: str, *, since: str, page_size: int,
                           max_rows: int) -> Iterator[list[Source]]: ...
    def evidence_entities(self, source_id: str) -> list[str]: ...


_GREETINGS = {"早安": "早安", "早": "早上好", "晚上": "晚上好", "你好": "你好", "好久": "好久不见"}
_QUESTIONS = {
    "面试": "面试那边还顺利吗？",
    "考试": "考试感觉怎么样？",
    "答辩": "答辩那边进展如何？",
    "比赛": "比赛那边怎么样了？",
    "搬家": "之前说的搬家怎么样了？",
    "入职": "入职的事还顺利吗？",
    "演出": "演出那边还顺利吗？",
}
_TOPICS = "|".join(_QUESTIONS)
_KNOWN = dict.fromkeys((*_QUESTIONS, *GOALS, *THREADS))
_NAMED_TOPICS = "|".join(_KNOWN) + r"|[\u4e00-\u9fffA-Za-z][\u4e00-\u9fffA-Za-z0-9]{1,15}?"
_RESUME = r"(?:我们|咱们|我想|我还想)?(?:(?:继续|接着)聊(?:聊)?|再?聊聊)"
_PERIOD = (
    r"(?:我)?(?:上周|上个?星期|上个?月)"
    r"(?:(?:我跟你|我和你|我们?|跟你|和你)?(?:说过|说|提到|提过|聊过)的?|(?:我跟你|我和你|我们?)?的?)"
    r"(?:那场|那次|那个)?"
)
_SUFFIX = r"(?:的事|那件事|的话题)?"
_NAMED = re.compile(
    rf"(?:(?:可以|能不能)?{_RESUME}{_PERIOD}(?P<after>{_NAMED_TOPICS}){_SUFFIX}|"
    rf"(?:(?:你)?还记得)?{_PERIOD}(?P<before>{_NAMED_TOPICS}){_SUFFIX}(?:吗[？?])?[，, ]*{_RESUME})"
    r"(?:吧|呀|好吗|吗)?[。！!？?～~]*"
)
_RECAP = re.compile(
    rf"{_PERIOD}(?P<topic>{_NAMED_TOPICS}){_SUFFIX}[，, ]*(?:你?还记得)?(?:我们)?聊到哪(?:里|儿)?了?(?:吗|么)?[？?。]*"
)
_LISTEN = re.compile(
    r"[，,。](?:(?:你)?(?:先听我(?:说说?|讲讲?)|听我说就好|让我先说|我只想说说)"
    r"|(?P<share>我想(?:分享一下|说说看))|我(?:现在)?(?:有点|有些|有一点)(?:紧张|忐忑))"
    r"(?:[，,](?:先)?(?:不用|不要|别)(?:给建议|追问|问我))?[。！!～~]*$"
)
# Accept only bounded scheduling and preparation details. Never interpolate them into cues.
_DAYPART = r"(?:上午|下午|晚上|早上)"
_HOUR = r"(?:[01]?[0-9]|2[0-3])"
_SHORT_HOUR = r"(?:0?[1-9]|1[0-2])"
_HAN_HOUR = r"(?:[零一二两三四五六七八九]|十[一二三四五六七八九]?|二十[一二三]?)"
_CLOCK = (
    rf"(?:{_DAYPART}(?:{_SHORT_HOUR}[:：][0-5][0-9]|(?:{_SHORT_HOUR}|[一二两三四五六七八九]|十[一二]?)点半?)|"
    rf"{_HOUR}[:：][0-5][0-9]|(?:{_HOUR}|{_HAN_HOUR})点半?)"
)
_READY = r"(?:(?:材料|资料|东西|行李)?(?:都)?(?:已经)?准备好了|(?:行李|东西)(?:都)?(?:已经)?收拾好了)"
# Bounded, complete preparation clauses only. A free suffix could contain
# a different speaker, a cancellation or a request for privacy.
_ITEM = r"(?:材料|资料|证件|简历|准考证|文具|行李|东西|箱子|衣服|道具|设备|文件|背包)"
_ITEM_READY = (
    rf"{_ITEM}(?:[、和跟]{_ITEM}){{0,2}}(?:都已经|已经都|已经|都|也都|也)?"
    r"(?:整理好|打包好|收拾好|装好|备好|备齐|准备好|准备齐|带齐|放进包里|装进包里)了"
)
_PLAN = re.compile(
    rf"我(?P<day>今天|明天|后天|下周)(?:(?P<clock>{_CLOCK})|(?P<period>{_DAYPART}))?"
    r"(?:有一场|有个|有|要去|要参加|要|去|准备参加|参加|得去)?"
    rf"(?P<topic>{_TOPICS})(?:了|啦)?"
    rf"(?:[，,](?:(?P<start>{_CLOCK})(?:开始|开场|开考)?|(?P<ready>{_READY})|(?P<item_ready>{_ITEM_READY})))?"
    r"(?:[，,](?:我)?(?:心里)?(?:有一点|有点|有些|挺|很|特别)(?P<feeling>紧张|担心|忐忑|期待)(?:的)?)?[。！!]*"
)
_FEELING = re.compile(
    r"我(?:今天|现在)?(?:(?:有一点|有点|有些|挺|很|特别)(?:(?P<listen>累|难过|紧张|失落)|开心|高兴|兴奋)(?:的)?"
    r"|松了(?:一)?口气)[。！!]*"
)
_STOP = re.compile(
    # A stop request can specify when or to whom it applies. Keep the
    # negation and action in the same clause without enumerating audiences.
    r"(?:停止|不准|禁止|请勿|切勿|不允许|不可以|不能|勿)[^，,。！!？?；;\n]{0,18}"
    r"(?:提|问|追问|聊|谈|说|讨论|记|保存|打听|提醒)|"
    r"(?:清空|清除|抹去|抹掉|移除|擦除|清理).{0,24}(?:记忆|记录|消息|内容|话题|对话|聊天|这件事|刚才|刚刚|前面|上次|以上)|"
    r"(?:记忆|记录|对话|话题|这件事|刚才|刚刚|前面|上次|以上).{0,24}(?:清空|清除|抹去|抹掉|移除|擦除)|"
    r"(?<![特区分识类])别|别再|不许|不必|不希望|不用|不要|无需|不想|取消|撤销|改期|延期|推迟|提前|忘掉|忘记|遗忘|删除|删掉|算了|保密|"
    r"(?:刚才|刚刚|前面|上条|上次|那条|这条|那段|这段|这件事|那件事|记忆|记录|话题|计划|安排).{0,24}(?:删了|作废)|"
    r"(?:删了|作废)(?:刚才|刚刚|前面|上条|上次|那条|这条|那段|这段)|"
    r"(?:^|[，,。！!])(?:请|麻烦)?(?:帮我|你)?(?:删了|作废)(?:吧|[。！!]|$)|"
    r"撤回|收回|当(?:作|成)?我没(?:有)?(?:说|提)|忘了吧|(?:请|你|麻烦|把[^，,。！!？?；;\n]{1,24})忘了|"
    r"忘了(?:刚才|刚刚|前面|这件事|那件事|这段|那段)|"
    r"翻篇|到此为止|到这里|到这儿|先聊到这|就到这|就这样吧|换个话题|聊点别的|告一段落|尘埃落定|到此结束|打住|不谈|不方便说|"
    r"不提|别提|隐私|不再|不聊|不问|不说|结束|完了|已完成|搞定|通过了|没过|记错|更正|纠正"
)
# Only a single narrative clause can disambiguate a place from a sign-off.
_ARRIVAL = re.compile(
    r"[\u4e00-\u9fff0-9]{0,20}(?:走|跑|骑|赶|抵|搬|开|送)(?P<place>到这[里儿])"
    r"(?:才|的时候|时|已经|以后|(?<=开到这[里儿])就停了|要[半一二三四五六七八九十0-9])"
    r"[\u4e00-\u9fff0-9]{0,30}[。！!]?"
)
_RESULT = re.compile(r"(?:结果|成绩|分数)(?:已经|都)?(?:出来|公布|出了)|出分了|收到(?:了)?(?:录取|拒绝)通知|被录取了|落选了")
_OTHER_CLOSED = re.compile(rf"(?:{_TOPICS})(?:的事)?(?:已经|已)?(?:结束|完成|搞定|翻篇)了?[。！!]*")
_ASKED = re.compile(r"[?？]|怎么|如何|想聊|想说|想分享|愿意听|我在听")
_OFFSETS = {"今天": 0, "明天": 1, "后天": 2}


def _match_plan(line: str, *, explicit: bool = False) -> re.Match[str] | None:
    plan = _PLAN.fullmatch(line)
    if plan and plan["item_ready"] and not explicit:
        return None
    if plan and plan["start"] and (plan["period"] or plan["clock"]):
        return None  # Do not reconcile multiple time references.
    return plan


def _pauses_greeting(line: str) -> bool:
    """Allow conversational courtesies around a pause, never arbitrary reported speech."""
    if len(line) <= 80:
        line = re.sub(r"^(?:嗯+|好[的吧啦]?|谢谢你?|谢啦)[，,。！!]+ *", "", line)
        while True:
            shorter = re.sub(r"[，,。！!]+ *(?:晚安|明天见|回头聊|谢谢你?|谢啦)[。！!～~]*$", "", line)
            if shorter == line:
                break
            line = shorter
    return bool(TEMPORARY_PAUSE.fullmatch(line)) or wants_listening(line)


def _resume_boundary(line: str) -> str:
    """A refusal of advice alone does not veto an explicit request to resume."""
    if not wants_listening(line):
        return line
    return DECLINED_ADVICE.sub("", line)


def _stops_return(line: str) -> bool:
    stop = _STOP.search(line)
    if not stop:
        return False
    arrival = _ARRIVAL.fullmatch(line)
    # Ignore only the location itself. A separate veto anywhere still wins.
    if not arrival or stop.span() != arrival.span("place"):
        return True
    return bool(_STOP.search(line, stop.end()) or TEMPORARY_PAUSE.search(line, stop.end()))


def _time(source: Source, now: datetime) -> datetime:
    at = datetime.fromisoformat(source.at.replace("Z", "+00:00"))
    if at.tzinfo is None:
        raise ValueError("missing source offset")
    return at.astimezone(now.tzinfo)


def _named_hint(reader: ContinuityReader, *, session: str, speaker: str, source_id: str,
                text: str, now: datetime, since: datetime, until: datetime, target: str,
                period: str, limit: int, disclosed: set[str], listen: re.Match[str] | None,
                recap: bool = False) -> str:
    """Inspect a complete named window newest first. Keep only authorized stage labels."""
    # Respect installations that explicitly narrowed the original history budget.
    max_rows = limit - 1 if limit <= 48 else 8192
    pages = reader.session_user_pages(session, since=since.isoformat(), page_size=min(48, limit),
                                      max_rows=max_rows)
    current_at = None
    newer = previous_mention = now
    found = False
    stages: list[Stage] = []
    steps: list[GoalStep] = []
    thread = THREADS.get(target) if target in _KNOWN else Project(target)
    updates: list[int] = []
    avoid_repeat = False
    for page in pages:
        for row in page:
            when = _time(row, now)
            if row.session_id != session or not since <= when <= newer:
                return ""
            newer = when
            if current_at is None:
                if (row.id != source_id or row.text.strip() != text or row.role != "user"
                        or row.speaker_id != speaker or now - when > timedelta(minutes=5)):
                    return ""
                current_at = when
                continue
            if when >= current_at:
                return ""
            if row.role != "user" or row.speaker_id != speaker:
                return ""
            line = row.text.strip()
            if target not in line and isinstance(thread, Project) and unrelated_update(line):
                # Never bypass an explicit stop embedded in a third-party update.
                boundary = re.sub(r"^别的|要不要|取消|结束", "", line)
                if not _STOP.search(boundary):
                    # A denial after the latest milestone is enough to avoid
                    # another status question. It cannot prove a new milestone.
                    if not updates and not found and thread.denies_result(line):
                        avoid_repeat = True
                    continue
            if target not in line and not (thread and thread.mentions.search(line)):
                if not found and isinstance(thread, Project) and supersedes_project(line):
                    return ""
                if (not found and (_STOP.search(_resume_boundary(line)) or _RESULT.search(line))
                        and not _OTHER_CLOSED.fullmatch(line)):
                    return ""
                continue
            # Even an older mention can make the reference ambiguous.
            if found or when >= previous_mention or len(stages) + len(steps) + len(updates) + 2 > limit:
                return ""
            previous_mention = when
            if not set(reader.evidence_entities(row.id)).issubset(disclosed):
                return ""
            if target in GOALS:
                step = goal_step(line, target)
                if step is None:
                    return ""
                steps.append(step)
                continue
            if thread:
                milestone = thread.step(line)
                if milestone:
                    # A recap describes the requested calendar window. Validate
                    # later evidence and boundaries but never backdate progress.
                    # A live continuation still uses the latest verified stage.
                    if recap and when >= until:
                        continue
                    updates.append(milestone)
                    continue
                if milestone == 0 and updates:
                    if when >= until or now - when < timedelta(hours=8):
                        return ""
                    found = True
                    continue
            if stage := progress_stage(line, target):
                stages.append(stage)
                continue
            plan = _match_plan(line)
            if (not plan or plan["topic"] != target or when >= until or now - when < timedelta(hours=8)
                    or not _due(plan["day"], when, now)):
                return ""
            found = True
    if thread and updates:
        if not found or stages:
            return ""
        if isinstance(thread, Project):
            progress = thread.hint(target, period, updates, recap=recap, avoid_repeat=avoid_repeat)
        else:
            progress = thread.hint(target, period, updates)
    elif steps:
        if previous_mention >= until or now - previous_mention < timedelta(hours=8):
            return ""
        progress = goal_hint(target, period, steps)
    elif found:
        progress = progress_hint(target, period, stages) if stages else ""
    else:
        return ""
    if (stages or steps or updates) and not progress:
        return ""
    if target not in _KNOWN:
        target = "这件事"
    if target in ("和朋友", "跟朋友"):
        target = "朋友"
    if listen and listen["share"]:
        return (f"【跨天续聊】对方想自己讲{period}的{target}。只表达你愿意听对方讲{target}的事，"
                "让对方慢慢说。用口语陈述句，不追问、不给建议、不复述细节，不猜测结果。")
    if listen:
        return (f"【跨天续聊】对方想自己讲{period}的{target}。简短回应你在听，让对方慢慢讲。"
                "不追问、不给建议、不复述细节，不猜测结果。")
    if progress:
        return progress
    return (f"【跨天续聊】对方想接着聊{period}的{target}。请用一句话提到“{target}”并问近况，"
            f"不猜测结果。例如“上次说的{target}，后来怎么样了？”")


def _due(day: str, when: datetime, now: datetime) -> bool:
    offset = 7 - when.weekday() if day == "下周" else _OFFSETS[day]
    return (now.date() - when.date()).days >= offset


def continuity_hint(reader: ContinuityReader, *, session: str, speaker: str, source_id: str,
                    text: str, now: datetime, disclosed: set[str], limit: int,
                    expression: TurnExpression = TurnExpression()) -> str:
    """Suggest at most one topic for the first return. Never quote evidence or assert an outcome."""
    if (not speaker or not source_id or not session or session.startswith(":")
            or session.split(":")[1:] != ["FriendMessage", speaker]
            or now.tzinfo is None or limit < 2 or len(text) > 40):
        return ""
    listen = _LISTEN.search(text)
    phrase = text[:listen.start()] if listen else text
    named = None if is_continuity_return(phrase) else _NAMED.fullmatch(phrase)
    target = (named["after"] or named["before"]) if named else ""
    recap = _RECAP.fullmatch(phrase) if not target else None
    if recap and recap["topic"] not in _KNOWN:
        target = recap["topic"]
    explicit = "聊" in text
    if not target and not is_continuity_return(text):
        return ""
    if not explicit and expression.tone == Expression.RESERVED:
        return ""
    # Only an explicit request may reach past the normal 72-hour horizon.
    period = re.search(r"上周|上个?星期|上个?月", phrase)
    month = bool(target and period and period[0].endswith("月"))
    midnight = now.replace(hour=0, minute=0, second=0, microsecond=0)
    until = now
    since = now - timedelta(hours=72)
    if month:
        until = midnight.replace(day=1)
        since = (until - timedelta(days=1)).replace(day=1)
    elif target or "上周" in text:
        until = midnight - timedelta(days=now.weekday())
        since = until - timedelta(days=7)
    if target:
        note = _named_hint(reader, session=session, speaker=speaker, source_id=source_id, text=text,
                           now=now, since=since, until=until, target=target,
                           period="上个月" if month else "上周", limit=limit, disclosed=disclosed,
                           listen=listen, recap=bool(recap))
        if note or target in _KNOWN:
            return note
        if recap and not listen:
            return "无法确定上次聊到哪里。请明确说记不清具体进度，邀请对方提醒你。不要编造任何细节。"
        # No historical facts, including when the topic never existed. Keep
        # this instruction identical for withheld, conflicting and absent data.
        return ("只表示愿意听，不提往事，不追问。" if listen else
                "不要假装记得或亲历这件事，不评价、不猜对方的角色或进度。只邀请对方接着讲，例如“想从哪儿接着聊？”")
    bound = min(limit, 48)
    rows = reader.session_sources(session, since=since.isoformat(), limit=bound)
    if not rows or rows[0].id != source_id or rows[0].text.strip() != text:
        return ""
    current = rows[0]
    current_at = _time(current, now)
    if (current.role != "user" or current.speaker_id != speaker or current.session_id != session
            or not 0 <= (now - current_at).total_seconds() <= 300):
        return ""
    # Do not pick one arbitrarily, even when the two plans share a deadline.
    plans = {plan["topic"] for row in rows[1:] if row.role == "user"
             and (plan := _match_plan(row.text.strip(), explicit=explicit))}
    if len(plans) > 1:
        return ""
    last_contact: dict[str, datetime] = {}
    latest = True
    greeting = _GREETINGS.get(text[:2], _GREETINGS.get(text[:1], "欢迎回来"))
    for row in rows[1:]:
        when = _time(row, now)
        if row.session_id != session or when < since or when >= current_at:
            return ""
        if row.role == "assistant":
            if not explicit and (when.date() == now.date() or _ASKED.search(row.text)):
                for topic in re.findall(_TOPICS, row.text):
                    last_contact.setdefault(topic, when)
            continue
        if row.role != "user" or row.speaker_id != speaker:
            return ""
        line = row.text.strip()
        feeling = _FEELING.fullmatch(line)
        plan = _match_plan(line, explicit=explicit)
        if not plan and not feeling:
            if not explicit and _pauses_greeting(line):
                return ""
            boundary = _resume_boundary(line) if explicit else line
            if _stops_return(boundary) or _RESULT.search(line) or re.search(_TOPICS, line) or is_continuity_return(line):
                return ""
            latest = False
            continue
        age = now - when
        days = (now.date() - when.date()).days
        if days < 1 or age < timedelta(hours=8):
            return ""
        if not set(reader.evidence_entities(row.id)).issubset(disclosed):
            return ""
        # Only the most recent user turn may set a listening stance. Never
        # surface the feeling itself or carry it into explicit history requests.
        if feeling:
            if not latest or explicit or age > timedelta(hours=36):
                return ""
            offer = "想说什么我都愿意听。" if feeling["listen"] else "有想分享的事，随时跟我说。"
            return ("【跨天续聊】问候后用一句陈述句表示愿意倾听，不追问、不猜测心情。"
                    f"例如“{greeting}！{offer}”")
        if when >= until:
            return ""
        if not _due(plan["day"], when, now):
            return ""
        if "昨天" in text and days != 1:
            return ""
        # A due date does not establish that a scheduled event has started.
        if not explicit and (plan["clock"] or plan["start"]):
            return ""
        topic = plan["topic"]
        contact = last_contact.get(topic)
        if contact and (contact.date() > when.date() or contact - when >= timedelta(hours=8)):
            return ""
        if explicit and (plan["feeling"] or plan["item_ready"]):
            if "昨天" not in text or plan["day"] != "明天":
                return ""
        elif plan["feeling"]:
            if not latest or age > timedelta(hours=72):
                return ""
            offer = (f"想分享{topic}的事，随时跟我说。" if plan["feeling"] == "期待"
                     else f"想聊{topic}的话，我在听。")
            return (f"【跨天续聊】问候后只用一句陈述句提到“{topic}”，让对方决定是否聊。"
                    f"不追问、不猜心情或结果。例如“{greeting}！{offer}”")
        if explicit and (
            ("昨天" in text and plan["day"] == "明天")
            or plan["clock"] or plan["start"] or plan["ready"] or plan["feeling"] or plan["item_ready"]
        ):
            return (f"【跨天续聊】对方想接着聊“{topic}”。用一句简短的陈述句点出这个话题，"
                    "表示愿意听下去。不要提日期、猜进展或追问。")
        if explicit:
            return f"【跨天续聊】本轮只问一个问题。请在问句中明确说出“{topic}”并询问近况，不猜测结果。"
        if expression.tone == Expression.WARM:
            return (f"【跨天续聊】先回应问候，用陈述句提到“{topic}”，不追问或猜结果。"
                    f"例如“{greeting}！想聊{topic}的话，我在听。”")
        return (f"【跨天续聊】先简短回应对方的问候，再提到“{topic}”问一句近况，不猜测结果。"
                f"例如“{greeting}！{_QUESTIONS[topic]}”")
    return ""
