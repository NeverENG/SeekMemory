"""Generate reproducible synthetic traffic around the manually authored cases.

在人工场景周围铺入可复现的合成聊天。
"""
from __future__ import annotations

from dataclasses import asdict, dataclass
import datetime as dt
from itertools import groupby
import json

from core.domain.memory.source import Source, make_source_id

from .spec import Case, PROFILES, Profile, Probe, SCENES

START = dt.datetime(2025, 1, 6)
OWNER = SCENES["owner"][0]
DREAM_AT = dt.time(3, 30)
AFTER_AT = dt.time(3, 45)
BEFORE_AT = dt.time(23, 30)

_TOPIC = (
    ("项目交接", "上线日期", "周二午后", "周四傍晚", "星期一九点", "6月第一个周末"),
    ("采集器笔记", "最终采用的方案", "双路校验", "按周归档", "纯前缀匹配", "只比文件头"),
    ("晨跑小分队", "集合点", "白帆桥北口", "城西坡道", "花坛边的邮筒", "图书楼侧门"),
    ("周末餐桌", "点单偏好", "不要加糖", "只喝热的", "两份小碟", "汤和面分开"),
    ("群里的外号", "内部叫法", "纸飞机续航", "灰猫点卯", "水壶亮灯", "空杯打卡"),
    ("资料读书会", "记笔记方法", "按论证拆段", "每页只写疑问", "先梳理反例", "把推导画成树"),
    ("猫砂研究", "家里那只的习惯", "不踩亮色垫", "喜欢蹲窗台", "讨厌响纸袋", "躲在沙发下"),
    ("通勤复盘", "工作路线", "西站口进", "绕停车楼走", "从西桥下穿", "走老邮局旁边"),
    ("团建安排", "负责的人", "小岑负责对接", "何静收材料", "许帆整理清单", "小严联系场地方"),
    ("饮水角数据", "记录口径", "只记自然日", "缺失留空", "单位用毫升", "只记醒着的时段"),
    ("社区花圃", "保留的植物", "橙花茉莉", "矮脚薄荷", "霜叶水仙", "蓝云藤"),
    ("手作工坊", "这次固定的材料", "亚麻混纺", "灰白陶土", "手抄纸", "可熔玻璃珠"),
)
_CHAT = (
    ("这周又在聊{label}。{point}我记在便签了。", "{label}那张便签我看明白了。"),
    ("关于{label}的{point}，我把那页换成了备忘。", "好的，{label}还用那一页。"),
    ("{label}里提到的{point}，回头我还要和他们对一遍。", "{label}等你们对过再继续。"),
    ("今天聊{label}的时候，便签背面那行{point}差点被我漏掉。", "{label}那页背面先折起来就好。"),
    ("{label}那页还留着，{point}没变，我只是挪了位置。", "那这次去新的位置找{label}。"),
    ("说完{label}又跑题了。{point}我今天先不展开。", "嗯，{label}先说到这儿。"),
    ("又翻了翻{label}那份纸，{point}旁边留了个空格。", "{label}那页留一点空白也好。"),
)
_CODES = "松竹苔杉栀汀岚柚芦梢蓬栎藕莓藤坪雪雾舟灯石盒瓷槐"
_AREAS = ("泊桥", "水栈", "枫湾", "石坡", "柳堤", "长埠", "河口", "榆巷", "草甸", "榕岗", "书街", "荷塘", "新渡", "旧仓", "兰圃", "水亭", "白井", "堤口", "柳湾", "柳台", "连桥", "窗坪", "蒲湖", "麦田", "杉岛", "砾港", "双溪", "苇原", "风汀", "鹭坪", "青澳", "南渠", "安埠", "砂湾", "桐岗", "月屿")


@dataclass(frozen=True)
class TimedProbe:
    """Resolved local evidence aliases at one read-only issue point / 将局部证据别名绑定到只读提问点。"""

    case: Case
    probe: Probe
    at: dt.datetime
    ids: dict[str, str]

    @property
    def key(self) -> str:
        return f"{self.case.key}/{self.probe.key}"


@dataclass(frozen=True)
class Day:
    """One simulated day, including probes on either side of maintenance / 一个模拟日及整理前后的问题。"""

    date: dt.date
    sources: tuple[Source, ...]
    after: tuple[TimedProbe, ...]
    before: tuple[TimedProbe, ...]


def _source(key: str, scene: str, speaker: str, role: str, text: str,
            at: dt.datetime, parent: str | None = None) -> Source:
    stamp = at.isoformat(timespec="seconds")
    identity = make_source_id(event_id=key, session_id=scene, speaker_id=speaker, role=role, text=text, at=stamp)
    return Source(identity, key, scene, speaker, role, text, stamp, parent)


def fingerprint_row(source: Source) -> bytes:
    """Encode Source consistently across replay modes / 为不同重放模式一致编码原话。"""
    return json.dumps(asdict(source), ensure_ascii=False, sort_keys=True).encode("utf-8") + b"\n"


def _author(cases: tuple[Case, ...]) -> tuple[dict[int, list[Source]], tuple[TimedProbe, ...]]:
    events: dict[int, list[Source]] = {}
    probes = []
    for position, case in enumerate(cases):
        ids = {}
        previous: Source | None = None
        for index, msg in enumerate(case.messages):
            day = case.day + msg.day
            session, speaker, _ = SCENES[msg.scene]
            at = START + dt.timedelta(days=day, hours=21, minutes=position, seconds=index)
            parent = previous.id if (msg.role == "assistant" and previous is not None
                                      and previous.session_id == session and previous.role == "user") else None
            row = _source(f"{case.key}/{msg.key}", session, speaker if msg.role == "user" else "bot",
                          msg.role, msg.text, at, parent)
            previous = row
            events.setdefault(day, []).append(row)
            ids[msg.key] = row.id
        for probe in case.probes:
            moment = AFTER_AT if probe.phase == "after" else BEFORE_AT
            at = dt.datetime.combine((START + dt.timedelta(days=case.day + probe.day)).date(), moment)
            probes.append(TimedProbe(case, probe, at, ids))
    return events, tuple(probes)


def _traffic(day: int, size: int) -> list[Source]:
    # Preserve production topics by keeping natural continuations close in one session.
    # 让同一会话中的自然接话相邻，由生产规则决定话题。
    rows: list[Source] = []
    blocks = min(size, 10)
    for block in range(blocks):
        lane = (block + day) % 10
        session, speaker = ((OWNER, "owner") if lane < 8 else
                            SCENES["group"][:2] if lane == 8 else
                            SCENES["other"][:2] if day % 3 == 0 else
                            (f"bench:FriendMessage:guest{day % 13}", f"guest{day % 13}"))
        topic, point, *values = _TOPIC[(day * 5 + block) % len(_TOPIC)]
        place = _AREAS[day // len(_CODES)] + _CODES[day % len(_CODES)] + _CODES[block]
        label = f"{place}的{topic}"
        count = (size * (block + 1)) // blocks - (size * block) // blocks
        at = START + dt.timedelta(days=day, hours=6, minutes=block * 95)
        parent = None
        for offset in range(count):
            pair = offset // 2
            user = offset % 2 == 0
            if user and pair in {0, 2, 4, 6, 8, 10}:
                j = (day + pair // 2 + block) % len(values)
                note = ("社团", "值班", "家里", "小组", "训练营", "备忘录")[(pair // 2 + day) % 6]
                text = f"{label}给我记一下：我长期用在{note}那边的{point}是{values[j]}，这个约定下次也一样。"
            else:
                line = _CHAT[(pair + block * 3 + day) % len(_CHAT)][0 if user else 1]
                text = line.format(label=label, point=point)
            row = _source(f"bg/{day}/{block}/{offset}", session, speaker if user else "bot",
                          "user" if user else "assistant", text, at + dt.timedelta(seconds=offset),
                          None if user else parent)
            rows.append(row)
            parent = row.id
    return rows


def lookup_probe(cases: tuple[Case, ...], identity: str) -> TimedProbe | None:
    """Resolve one frozen probe without generating any background / 不生成背景，定位一道冻结题。"""
    _, questions = _author(cases)
    return next((question for question in questions if question.key == identity), None)


def timeline(cases: tuple[Case, ...], profile: Profile):
    """Stream a fixed-size history without preloading future messages into either arm.

    逐日读取指定大小的历史，不提前把未来消息交给任何一组。
    """
    authored, questions = _author(cases)
    by_day = {day: list(rows) for day, rows in groupby(sorted(questions, key=lambda p: (p.at, p.key)),
                                                      key=lambda p: (p.at.date() - START.date()).days)}
    remaining = profile.messages - sum(map(len, authored.values()))
    if remaining < 0:
        raise ValueError("profile is smaller than the authored history")
    trial = PROFILES["trial"]
    prefix = trial.messages - sum(len(rows) for day, rows in authored.items() if day < trial.days)
    for day in range(profile.days):
        if profile == PROFILES["full"]:
            start, period, count = ((0, trial.days, prefix) if day < trial.days else
                                    (trial.days, profile.days - trial.days, remaining - prefix))
        else:
            start, period, count = 0, profile.days, remaining
        i = day - start
        size = (count * (i + 1)) // period - (count * i) // period
        sources = tuple(sorted(authored.get(day, []) + _traffic(day, size), key=lambda row: (row.at, row.id)))
        yield Day((START + dt.timedelta(days=day)).date(), sources,
                  tuple(p for p in by_day.get(day, ()) if p.probe.phase == "after"),
                  tuple(p for p in by_day.get(day, ()) if p.probe.phase == "before"))
