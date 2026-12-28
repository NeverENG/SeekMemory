"""Narrow assertion grammar for writes. Recall can group related but distinct fields.

写入只认明确的同一属性，召回时相关的字段未必可互相修改。
"""
from __future__ import annotations

import re


_ACTOR = r"(?:用户|主人|本人|我|他|她)(?:自己)?"
_CURRENT = r"(?:(?:目前|现在|如今|当前)的?)?"
_LABEL = r"(?:是|为|[：:])"
_PREFIXES = {
    "occupation": rf"{_ACTOR}{_CURRENT}(?:的?职业{_LABEL}|是|从事|担任|现任)(?:一名|一位|一个)?",
    "origin": rf"{_ACTOR}(?:的?籍贯(?:是|为|在|[：:])|来自)",
    "name": rf"{_ACTOR}{_CURRENT}(?:的?(?:姓名|名字|本名|真名){_LABEL}|叫做?|名叫|名为)",
}
_NAME = re.compile(r"(?:[\u4e00-\u9fff]{1,16}|[A-Za-z]{1,16}|[\u4e00-\u9fffA-Za-z]+(?:·[\u4e00-\u9fffA-Za-z]+)+)")
# In “我叫…”, a two-character addressee followed by an activity is
# indistinguishable from many four-character names. Ask for a labelled name.
# A bare call can name a public service, family member or vehicle. The
# explicit name form remains available for uncommon surnames and nicknames.
_CALL = re.compile(
    r"[王李张刘陈杨黄赵吴周徐孙马朱胡郭何林高罗郑梁谢宋唐许韩冯邓曹彭曾肖田董袁潘于蒋蔡余杜叶程"
    r"魏苏吕丁任沈姚卢姜崔钟谭陆汪范金石廖贾夏韦付方白邹孟熊秦邱江尹薛闫段雷侯龙史陶黎贺顾毛"
    r"郝龚邵万钱严覃武戴莫孔向常汤易赖文康兰乔安颜纪阮齐傅辛萧季宁温柳][\u4e00-\u9fff]{1,2}"
)
_COMPOUND_CALL = re.compile(r"(?:欧阳|司马|上官|诸葛|夏侯|东方|皇甫|慕容|令狐|司徒|尉迟|公孙)[\u4e00-\u9fff]{1,2}")
# “我是…人” also describes age groups or duties. Require an explicit 籍贯
# for place names outside the conservative set recognised in that shortcut.
_PLACES = frozenset((
    "北京 上海 天津 重庆 香港 澳门 河北 山西 辽宁 吉林 黑龙江 江苏 浙江 安徽 福建 江西 山东 河南 湖北 "
    "湖南 广东 海南 四川 贵州 云南 陕西 甘肃 青海 台湾 内蒙古 广西 西藏 宁夏 新疆 石家庄 太原 沈阳 "
    "长春 哈尔滨 南京 杭州 合肥 福州 南昌 济南 郑州 武汉 长沙 广州 海口 成都 贵阳 昆明 西安 兰州 西宁 "
    "台北 呼和浩特 南宁 拉萨 银川 乌鲁木齐 深圳 厦门 苏州 青岛 大连 宁波 无锡 泉州 东莞 佛山 温州"
).split())
_ACTION = re.compile(
    r"[来去帮给送拿接喊买找带吃喝做陪等看了他她你我]|联系|出门|说话|走开|"
    r"(?:教授|导师|师[兄姐弟妹父]|同事|先生|女士|小姐|总监|总裁|总|工|董|哥|姐|叔|姨|爷|点|一下)$|"
    r"车$|警察|保安|医生|护士|律师|师傅|司机|经理|老板|记者|助理|主任|秘书|阿姨|叔叔|哥哥|姐姐|弟弟|妹妹|"
    r"^..[跑走读唱跳坐站睡说回打停写下上开关]|爸爸|妈妈|爸妈|老师|同学|快递|奶茶|辆车"
)
_TASK = re.compile(r"帮忙|送餐|开门|关门|唱歌|跑步|读书|买菜|接人|上班|回家|起床|下楼|打车|吃饭|起立|坐下|停车|出去|进来")


def safe_value(field: str, value: str, *, bare_call: bool = False, paired_call: bool = False) -> bool:
    """Keep explicit labels separate from the ambiguous verb in “我叫…”."""
    if field == "occupation" and re.match(r"前(?!端|台|线)|原(?!画)|退休|离职|曾是", value):
        return False
    if field in ("occupation", "origin"):
        return not re.search(r"以前|原来|曾经|之前|过去|出生|生于|曾任|前任|^位|^一位", value)
    if field != "name":
        return True
    if not _NAME.fullmatch(value) or _TASK.search(value):
        return False
    if (bare_call or paired_call) and re.fullmatch(r"[\u4e00-\u9fff]+", value):
        name = _CALL.fullmatch(value) or (paired_call and _COMPOUND_CALL.fullmatch(value))
        return bool(name and not _ACTION.search(value))
    return True


def asserts_current(text: str, field: str, value: str) -> bool:
    """Require a complete current fact, excluding old jobs, aliases and birthplace."""
    line = text.strip().rstrip("。！!")
    if not safe_value(field, value, bare_call=line.startswith("我叫")):
        return False
    if field == "origin" and re.fullmatch(_ACTOR + "是" + re.escape(value) + "人", line):
        return value in _PLACES
    return bool(re.fullmatch(_PREFIXES[field] + re.escape(value), line))
