"""Adapt authenticated management requests to AstrBot; this instance owns its routes.

将经过认证的管理请求适配到 AstrBot，当前实例拥有其注册路由。
"""

from __future__ import annotations

from collections import Counter
from datetime import datetime
import re
from typing import TYPE_CHECKING

from ...app.management_limits import request_body_limit
from ...services.trace_query import query_traces
from ...services.private_status import PrivateStatus
from ...services.self_management import memory_code
from .time import UTC8

if TYPE_CHECKING:
    from ...main import Main


class WebRoutes:
    """Own routes registered for one plugin instance; preserve replacement routes.

    管理一个插件实例注册的路由，保留后续替代路由。
    """

    def __init__(self, plugin: Main) -> None:
        self.plugin = plugin
        self.registered = False

    def register(self) -> None:
        """Register native routes when the host supports plugin Web APIs / 宿主支持插件 Web API 时注册原生路由。"""
        try:
            import astrbot.api.web  # noqa: F401
        except ImportError:
            self.plugin.journal.record("webui", "warning", "宿主不支持插件 Web API")
            return
        self.plugin.context.register_web_api(
            "/astrbot_plugin_seekmemory/manage/<action>",
            self.handle,
            ["GET", "POST"],
            "SeekMemory 记忆管理",
        )
        self.registered = True

    def close(self) -> None:
        """Remove only routes still owned by this instance, preserving later replacements.

        仅移除仍归当前实例所有的路由，保留后续替代。
        """
        self.registered = False
        routes = self.plugin.context.registered_web_apis
        routes[:] = [route for route in routes if route[1] != self.handle]

    def _companion(self) -> dict | None:
        """No client-supplied identity. An unavailable optional view never breaks status."""
        plugin = self.plugin
        owner = getattr(plugin, "owner_umo", "")
        if not owner or not plugin.ready or plugin.store is None:
            return None
        try:
            db = plugin.store
            view = PrivateStatus(db.artifacts, db.sources, db.relationship_events, owner)
            summary = view.owner_summary(
                plugin.services.access_service,
                now=datetime.fromtimestamp(plugin.clock(), UTC8),
                enabled=str(plugin._c("relationship_mode", "observe")).lower() in ("observe", "enforce"),
            )
            if summary is not None:
                activity = getattr(getattr(plugin, "hooks", None), "platform_activity", None)
                summary["platforms"] = activity() if callable(activity) else []
            return summary
        except Exception:
            return None

    def _records(self) -> dict:
        """Keep the catalog usable if the optional owner-only review is unavailable."""
        services = self.plugin.services
        records = services.management_service.catalog()
        result = {"records": records}
        session = getattr(self.plugin, "owner_umo", "")
        if not session:
            return result
        try:
            if session != services.recall_service.owner_umo():
                return result
        except Exception:
            return result
        for name in ("quality", "lifecycle"):
            try:
                manager = services.management_service
                report = (manager.memory_quality(services.access_service) if name == "quality"
                          else manager.memory_lifecycle(services.access_service))
                if report is None:
                    continue
                if name == "quality":
                    codes = {code for row in report["issues"] if row["kind"] != "evidence"
                             for code in row["codes"]}
                else:
                    codes = {point["code"] for row in report["issues"] if row["kind"] != "expired"
                             for point in row["timeline"] if point["code"]}
                result[name] = {**report, "targets": self._review_targets(records, session, codes)}
            except Exception:
                # A failed optional check must not disable the other report or the catalog.
                continue
        return result

    @staticmethod
    def _review_targets(records: list, session: str, codes: set[str]) -> list[dict]:
        if not codes:
            return []
        matches = {}
        speaker = session.rsplit(":", 1)[-1]
        for record in records:
            if (record["state"] != "active" or record["scope"] != "private"
                    or record["category"] != "fact" or record["session"] != session):
                continue
            revision = record["versions"][0]["revision"]
            code = memory_code(session, speaker, record["id"], revision)
            if code in codes:
                matches[code] = None if code in matches else {
                    "id": record["id"], "revision": revision, "code": code,
                }
        return [item for item in matches.values() if item]

    def _platform_checks(self) -> dict:
        """Expose only short-lived check results for the authenticated status page."""
        hooks = getattr(self.plugin, "hooks", None)
        if not self.plugin.ready or not getattr(self.plugin, "owner_umo", "") or not hooks:
            return {}
        try:
            rows = hooks.platform_checks()
            owner = hooks.owner_check()
            return {"platformChecks": rows, **({"ownerCheck": owner} if owner else {})}
        except Exception:
            return {}

    def _can_bind_owner(self) -> bool:
        plugin = self.plugin
        available = getattr(plugin, "can_bind_owner", None)
        return bool(plugin.ready and not getattr(plugin, "owner_umo", "")
                    and callable(available) and available())

    async def _bind_owner(self, request, json_response, error_response):
        """Keep credentials out of query strings, diagnostics and reflected errors."""
        if request.query:
            return error_response("绑定只能通过请求正文提交", status_code=400)
        try:
            if not self._can_bind_owner():
                return error_response("主人已配置或当前宿主不支持绑定", status_code=409)
            if len(await request.body()) > 256:
                return error_response("请求内容过大", status_code=413)
            body = await request.json()
            if (not isinstance(body, dict) or set(body) != {"code"}
                    or not isinstance(body["code"], str) or not re.fullmatch(r"[0-9]{8}", body["code"])):
                return error_response("请输入 8 位数字绑定码", status_code=400)
            result = self.plugin.bind_owner(body["code"])
            if result["bound"] is not True or type(result["reloadRequired"]) is not bool:
                raise TypeError("invalid binding result")
            return json_response({"bound": True, "reloadRequired": result["reloadRequired"]})
        except ValueError:
            return error_response("绑定码无效或已过期，请在本人私聊中重新领取", status_code=400)
        except RuntimeError:
            return error_response("暂时无法绑定，请刷新页面并检查插件配置", status_code=409)
        except Exception:
            return error_response("未能确认绑定结果，请刷新页面核对", status_code=500)

    async def _status(self) -> dict:
        """Summarize engine, provider, task and configuration state without model calls; provider lookup failures affect only their checks.

        汇总引擎、提供方、任务及配置状态，不调用模型，提供方查询失败仅影响对应检查项。
        """
        plugin = self.plugin

        checks = [
            {"name": "engine", "ok": plugin.ready, "detail": "记忆引擎"},
            {
                "name": "journal",
                "ok": not plugin.journal.persistence_error,
                "detail": "生命周期日志持久化",
            },
        ]
        if plugin.store is not None:
            checks.append(
                {
                    "name": "ledger",
                    "ok": plugin.services.status_service.ledger_valid(),
                    "detail": "账本哈希链",
                }
            )
        try:
            owner = getattr(plugin, "owner_umo", "")
            lookup = plugin.context.get_using_provider_async
            provider = await lookup(owner) if owner else await lookup()
            scope = "主人私聊" if owner else "默认"
            provider_detail = f"检查{scope}模型配置，未发送模型请求"
            if owner != getattr(plugin, "owner_umo", ""):
                provider = None
                provider_detail = "主人配置已变化，请刷新检查模型"
        except Exception as exc:
            provider = None
            provider_detail = f"查询模型服务失败： {type(exc).__name__}"
        checks.append(
            {
                "name": "provider",
                "ok": provider is not None,
                "detail": provider_detail,
            }
        )
        pending = (
            Counter(turn.session_id for turn in plugin.buffer.items)
            if plugin.buffer is not None
            else Counter()
        )
        topics = []
        if plugin.buffer is not None:
            for session, topic_id, turns in plugin.buffer.topics():
                timestamps = []
                for turn in turns:
                    try:
                        timestamps.append(datetime.fromisoformat(turn.at).astimezone())
                    except (TypeError, ValueError):
                        continue
                topics.append(
                    {
                        "id": topic_id,
                        "session": session,
                        "count": len(turns),
                        "oldestAt": min(timestamps).isoformat() if timestamps else None,
                    }
                )
        active = plugin.jobs.task is not None and not plugin.jobs.task.done()
        companion = self._companion()
        return {
            **({"companion": companion} if companion is not None else {}),
            **self._platform_checks(),
            "ownerBindingAvailable": self._can_bind_owner(),
            "ready": plugin.ready,
            "checks": checks,
            "activeTask": {
                "id": plugin.jobs.task_id,
                "kind": plugin.jobs.kind,
            }
            if active
            else None,
            "pending": [
                {"session": key, "count": value} for key, value in pending.items()
            ],
            "pendingTopics": topics,
            "extractionPolicy": {
                "backlogThreshold": plugin._c("backlog_flush_at", 30),
                "topicTtlSeconds": plugin._c("topic_ttl_seconds", 86400.0),
                "maxTopicsPerBatch": max(1, plugin._c("max_sessions_per_flush", 6)),
            },
            "capacity": plugin.services.capacity_service.status(),
            "persona": plugin.services.status_service.persona(),
            "dream": plugin.dream.status() if getattr(plugin, "dream", None) else None,
            "budget": plugin.budget.as_dict() if getattr(plugin, "budget", None) else None,
            "checkpointPending": plugin.checkpoint.pending()
            if plugin.checkpoint
            else None,
            "schedulerCount": sum(not task.done() for task in plugin.services.background_service.tasks),
            "config": {
                key: plugin.cfg.get(key)
                for key in (
                    "owner_umo",
                    "open_to",
                    "observe_groups",
                    "summary_time",
                    "dream_time",
                    "dream_enabled",
                    "weekly_day",
                    "idle_flush_seconds",
                    "checkpoint_seconds",
                    "max_sessions_per_flush",
                    "budget_chars",
                    "recall_k",
                    "trusted",
                    "explore_rate",
                    "recall_min_ev_abs",
                    "recall_min_ev_rel",
                    "min_pending",
                    "backlog_flush_at",
                    "topic_ttl_seconds",
                    "max_flushes_per_day",
                    "enable_reflect",
                    "max_episodes",
                )
            },
        }

    async def handle(self, action: str):
        """Dispatch an explicitly supported authenticated operation and return native JSON with bounded diagnostics or an error.

        分发明确支持的已认证操作，返回包含有界诊断或错误的宿主原生 JSON。
        """
        from astrbot.api.web import error_response, json_response, request

        plugin = self.plugin
        if not request.username:
            return error_response("需要管理员登录", status_code=401)
        read_actions = {"status", "records", "detail", "events", "traces", "graph", "impressions", "dream", "packs", "pack", "packArtwork", "packExport", "packLookup"}
        write_actions = {"bindOwner", "update", "rollbackPersona", "diagnose", "task", "cancel", "persona"}
        if action not in read_actions | write_actions:
            return error_response("未知操作", status_code=404)
        if request.method != ("GET" if action in read_actions else "POST"):
            return error_response("请求方法不支持", status_code=405)
        try:
            if action == "traces":
                return json_response(query_traces(plugin.run_traces.snapshot, request.query))
            if action == "events":
                kind = request.query.get("kind", "")
                status = request.query.get("status", "")
                search = request.query.get("search", "").casefold()
                events = [
                    row
                    for row in reversed(plugin.journal.events)
                    if (not kind or row["kind"] == kind)
                    and (not status or row["status"] == status)
                    and (
                        not search
                        or search in (row["message"] + row["taskId"]).casefold()
                    )
                ]
                return json_response({"events": events, "capacity": 500})
            if action == "status":
                if request.query:
                    return error_response("状态查询不接受参数", status_code=400)
                return json_response(await self._status())
            if (
                not plugin.ready
                or plugin.store is None
                or plugin.cache is None
                or plugin.graph is None
            ):
                return error_response(
                    "记忆引擎不可用，请检查运行检测与日志", status_code=503
                )
            if action == "bindOwner":
                return await self._bind_owner(request, json_response, error_response)
            service = plugin.services.management_service
            if action == "graph":
                return json_response(service.graph())
            if action == "impressions":
                return json_response(service.impressions(offset=int(request.query.get("offset", "0"))))
            if action == "dream":
                return json_response(service.dream_journal())
            if action == "packs":
                return json_response(service.pack_catalog(request.query.get("collection", "official"), int(request.query.get("offset", "0"))))
            if action == "packLookup":
                return json_response(service.pack_lookup(request.query.get("reference", "")))
            if action == "packArtwork":
                return json_response(service.pack_artwork(request.query.get("reference", ""), request.query.get("expectedDigest")))
            if action == "packExport":
                return json_response(service.pack_export(request.query.get("reference", "")))
            if action == "pack":
                return json_response(service.pack_detail(request.query.get("reference", "")))
            if action == "records":
                return json_response(self._records())
            if action == "detail":
                return json_response(service.detail(request.query.get("id", "")))
            if len(await request.body()) > request_body_limit(action):
                return error_response("请求内容过大", status_code=413)
            body = await request.json()
            if not isinstance(body, dict):
                raise ValueError("请求体必须为 JSON 对象")
            if action == "persona":
                if plugin.jobs.task is not None and not plugin.jobs.task.done():
                    return error_response("维护任务运行中，请稍后操作", status_code=409)
                result = service.persona_action(body)
                plugin.journal.record("persona", "succeeded", "人格包操作已完成")
                return json_response(result)
            if action == "diagnose":
                with plugin.journal.span("diagnose", "recall.preview") as metrics:
                    result = service.diagnose(body)
                    metrics.update(
                        visible=len(result["visible"]),
                        excluded=len(result["excluded"]),
                        chars=len(result["block"]),
                    )
                return json_response(result)
            if action == "update":
                if plugin.jobs.task is not None and not plugin.jobs.task.done():
                    return error_response("维护任务运行中，请稍后编辑", status_code=409)
                with plugin.journal.span("edit", "artifact.revise") as metrics:
                    node_id = service.update(body)
                    metrics.update(
                        artifactId=node_id, revision=body["expectedRevision"] + 1
                    )
                return json_response({"id": node_id})
            if action == "rollbackPersona":
                if plugin.jobs.task is not None and not plugin.jobs.task.done():
                    return error_response("维护任务运行中，请稍后回滚", status_code=409)
                with plugin.journal.span("edit", "persona.rollback") as metrics:
                    result = service.rollback_persona(body)
                    metrics.update(
                        artifactId=result["id"], revision=result["revision"],
                        restoredRevision=result["restoredRevision"],
                    )
                return json_response(result)
            if body.get("confirmed") is not True:
                raise ValueError("请先确认操作")
            if action == "cancel":
                if (
                    body.get("id") != plugin.jobs.task_id
                    or plugin.jobs.task is None
                    or plugin.jobs.task.done()
                ):
                    return error_response("任务已结束或不存在", status_code=409)
                plugin.jobs.task.cancel()
                return json_response({"id": plugin.jobs.task_id})
            kind = body.get("kind")
            if not isinstance(kind, str) or kind not in {"extract", "weekly"}:
                raise ValueError("未知任务类型")
            operation = plugin.services.background_service.nightly if kind == "extract" else plugin.services.background_service.weekly
            return json_response({"id": plugin.jobs.submit(kind, operation)})
        except LookupError:
            return error_response("记忆不存在，请刷新列表", status_code=404)
        except ValueError as exc:
            if str(exc) == "pack_changed":
                return error_response("人格包内容已更新，请重新打开预览后确认安装", status_code=409)
            if str(exc) == "revision_conflict":
                return error_response(
                    "记忆已被修改，请重新加载后再保存", status_code=409
                )
            return error_response(f"校验失败：{exc}", status_code=400)
        except RuntimeError:
            return error_response("任务正在运行或插件正在停止", status_code=409)
        except Exception as exc:
            plugin.journal.record(
                "webui",
                "failed",
                "管理请求失败",
                error=exc,
                context={"action": action},
            )
            return error_response("操作失败，请查看插件日志", status_code=500)
