"""Exact private command aliases. Preserve the user's original text in Source."""

_NAMES = {
    "help": "记忆帮助",
    "status": "查看陪伴状态",
    "affinity": "查看我的好感度",
    "usage": "查看我的使用情况",
    "list": "查看我的记忆",
    "platforms": "查看平台状态",
    "bind": "绑定主人",
    "check": "收发验收",
    "quality": "记忆体检",
    "timeline": "记忆变迁",
}
_ALIASES = {
    "/sm": "记忆帮助",
    "陪伴状态": "查看陪伴状态",
    "好感度": "查看我的好感度",
    "使用情况": "查看我的使用情况",
    "我的记忆": "查看我的记忆",
    "平台状态": "查看平台状态",
    **{f"/sm{sep}{key}": name for sep in (" ", "_") for key, name in _NAMES.items()},
}


def command_name(text: str) -> str:
    """Do not consume mentions, suffixes, quoted commands or arbitrary parameters."""
    return _ALIASES.get(text, text)
