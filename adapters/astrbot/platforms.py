"""Normalize AstrBot adapter names and check a private route against SDK metadata."""

_QQ = {"qq_official", "qq_official_webhook", "qqofficial"}
_WECHAT = {"weixin_oc", "weixin_official_account", "weixin", "wechat"}
_SUPPORTED = {
    **dict.fromkeys(_QQ, "QQ 官方机器人"),
    **dict.fromkeys(_WECHAT, "微信"),
    "telegram": "Telegram",
}
SUPPORTED_NAMES = frozenset(_SUPPORTED.values())
_NAMES = {
    **_SUPPORTED,
    "aiocqhttp": "QQ / OneBot", "onebot": "QQ / OneBot", "qq": "QQ",
    "wecom": "企业微信", "discord": "Discord", "lark": "飞书", "feishu": "飞书",
    "dingtalk": "钉钉", "slack": "Slack", "webchat": "网页会话",
}


def adapter_name(event) -> str:
    try:
        return str(event.get_platform_name()).lower()
    except Exception:
        return ""


def platform_name(event) -> str:
    """Never echo configurable instance names, UMO strings or platform IDs."""
    return _NAMES.get(adapter_name(event), "其他平台")


def supported_platform(event) -> bool:
    return adapter_name(event) in _SUPPORTED


def supports_followups(event) -> bool:
    # Official accounts reject send_by_session even when their metadata advertises it.
    return adapter_name(event) != "weixin_official_account"


def _native_private(name, raw, speaker: str) -> bool:
    if name == "telegram":
        msg = getattr(raw, "message", None)
        chat = getattr(msg, "chat", None)
        if chat is not None:
            kind = getattr(chat.type, "value", chat.type)
            return (kind == "private" and str(chat.id) == speaker
                    and str(msg.from_user.id) == speaker and not msg.from_user.is_bot)
    if name in _QQ:
        author = getattr(raw, "author", None)
        sender = getattr(author, "user_openid", None) or getattr(author, "id", speaker)
        return not getattr(raw, "group_openid", None) and str(sender) == speaker
    if name == "weixin_oc" and isinstance(raw, dict):
        return raw.get("from_user_id", speaker) == speaker
    if name == "weixin_official_account":
        msg = raw.get("message") if isinstance(raw, dict) else raw
        return getattr(msg, "source", speaker) == speaker
    return True


def private_route(event, session: str, speaker: str) -> bool:
    """Compare the existing UMO with all available independent SDK routing fields."""
    try:
        instance, kind, peer = session.split(":")
        if (not instance or not speaker or any(c.isspace() for c in session)
                or peer != speaker or kind != "FriendMessage"
                or session != event.unified_msg_origin or event.is_private_chat() is not True
                or str(event.get_sender_id() or "") != speaker
                or str(getattr(event, "get_self_id", lambda: "")()) == speaker
                or getattr(event, "get_group_id", lambda: "")()):
            return False
        for getter, expected in (("get_platform_id", instance), ("get_session_id", peer),
                                 ("get_message_type", kind)):
            if hasattr(event, getter):
                value = getattr(event, getter)()
                if str(getattr(value, "value", value)) != expected:
                    return False
        obj = getattr(event, "message_obj", None)
        sender = getattr(obj, "sender", None)
        return (not getattr(obj, "group_id", None)
                and str(getattr(sender, "user_id", speaker)) == speaker
                and str(getattr(obj, "session_id", peer)) == peer
                and _native_private(adapter_name(event), getattr(obj, "raw_message", None), speaker))
    except Exception:
        return False


def valid_route(event) -> bool:
    """Leave groups and third-party adapters alone. Validate any claim to a private scope."""
    if not supported_platform(event):
        return True
    try:
        session = str(event.unified_msg_origin)
        if not event.is_private_chat() and ":FriendMessage:" not in session:
            return True
        return private_route(event, session, str(event.get_sender_id() or ""))
    except Exception:
        return False
