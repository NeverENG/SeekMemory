"""Read-only fields with a single answer in a bounded question context."""

import re

_DOCUMENT = r"(?:身份证|户口本|证件|护照)上的?"
_DOCUMENT_NAME = re.compile(rf"我(?:的)?{_DOCUMENT}(?:名字|姓名|本名)")
_BIRTHDAY = re.compile(r"我(?:的)?生日(?:是|在|哪|几|什么|啥|你|还|来着|到底)")
_RECIPIENT = re.compile(
    r"(?:快递|包裹|邮件|收件)[^，。？?]{0,10}(?:收件人|谁的名|谁的姓|写谁|填谁)"
    r"|收件人(?:是谁|叫什么|填谁|写谁)"
)
_DAY = r"(?:周|星期|礼拜)[一二三四五六日天1-7]"
_AGENDA = re.compile(
    r"^(?:我(?:们)?的?)?([\u4e00-\u9fff]{2,12}?)(?:最后|最终|到底)?"
    r"(?:定在|安排在|约在|改到|改在|推迟到|提前到)(?:哪天|星期几|周几|几号)"
)
_APPOINTMENT = re.compile(
    rf"([\u4e00-\u9fff]{{2,12}}?)(?:定在|安排在|约在|改到|改在|推迟到|提前到)({_DAY})"
)
_LABELS = (
    ("name", re.compile(rf"的?{_DOCUMENT}(?:名字|姓名|本名)(?:是|为|叫|[：:])([\w·]{{1,16}})")),
    ("birthday", re.compile(r"的?生日(?:是|在|为|改为|[：:])((?:农历|公历|阳历|阴历)?[一二三四五六七八九十零〇正冬腊初廿年月日号0-9./-]{2,16})")),
    ("recipient", re.compile(r"的?(?:快递|包裹|邮件)?收件人(?:姓名|名字)?(?:是|为|叫|改为|改成|换成|[：:])([\w·]{1,16})")),
)


def requested_attributes(text: str) -> set[str]:
    fields = set()
    if _DOCUMENT_NAME.search(text):
        fields.add("name")
    if _BIRTHDAY.search(text):
        fields.add("birthday")
    if _RECIPIENT.search(text):
        fields.add("recipient")
    if match := _AGENDA.search(text):
        fields.add("schedule:" + match[1])
    return fields


def attribute_value(clause: str) -> dict[str, str]:
    """Accept only an entire assertion after the caller removes self prefixes."""
    for field, pattern in _LABELS:
        if match := pattern.fullmatch(clause):
            return {field: match[1]}
    if match := _APPOINTMENT.fullmatch(clause.removeprefix("们").removeprefix("的")):
        return {"schedule:" + match[1]: match[2]}
    return {}
