"""Coordinate host event callbacks over explicit bindings; own no memory algorithms or resource lifetimes.

通过明确依赖协调宿主事件回调，不拥有记忆算法或资源生命周期。
"""

from __future__ import annotations

from datetime import datetime, timezone

from astrbot.api import logger
from astrbot.api.event import AstrMessageEvent

from ...app.runtime.contracts import ActionKind, ActionRequest, ActionStatus, RunDecision, RuntimeInput, WakeAction
from ...app.runtime.tools import tool_result_failed
from ...app.runtime.policy.followup import closed_topics, followup_delay, requested_followup
from ...perceive.calls import log_call
from ...recall.profile import asks_personal_fact, is_specific_profile
from ...services.private_commands import command_name
from ...services.self_management import recognizes as manages_memory
from ...services.continuity import continuity_hint
from ...services.relationship_expression import TurnExpression, persona_chat_frame, task_format_hint
from .time import UTC8
from .turns import PendingReply, PrivateTurns
from .streaming import PrivateStreams
from .attention import AttentionHooks
from .runtime import AstrBotRuntimeAdapter
from .owner_binding import setup_guide
from .platform_checks import PlatformChecks, check_command
from .platform_status import ActivityMonitor, PLATFORMS, command_executor, recognizes as checks_status
from .ports import HookHost
from .platforms import private_route, supported_platform, supports_followups, valid_route


class AstrBotHooks:
    """Map host callbacks to declared services, runtime and diagnostic capabilities / 将宿主回调映射到声明的服务、运行时及诊断能力。"""

    def __init__(self, host: HookHost | None = None) -> None:
        self.host = host
        self.clock = getattr(host, "clock", None) or (lambda: 0.0)
        self.turns = PrivateTurns()
        self.streams = PrivateStreams()
        self._action_attempts: dict = {}
        self._activity = ActivityMonitor()
        self._checks = PlatformChecks()
        self._management_receipts: dict[str, None] = {}
        self._accepted_inputs: dict[str, None] = {}
        self._stopped_inputs: dict[str, None] = {}

    @property
    def _bindings(self) -> HookHost:
        """Read only the declared host view; detached legacy tests bind fields locally.

        仅读取已声明宿主视图，独立的旧测试可在本地绑定字段；不转发任意属性。
        """
        return self.host if self.host is not None else self

    def reset(self) -> None:
        """Clear process-local callback correlations after host work has stopped.

        在宿主工作停止后清理进程内回调关联，避免重启使用上次运行的工具尝试。
        """
        self.turns = PrivateTurns()
        self.streams = PrivateStreams()
        self._action_attempts.clear()
        self._management_receipts.clear()
        self._accepted_inputs.clear()
        self._stopped_inputs.clear()
        self._activity = ActivityMonitor()
        self._checks = PlatformChecks()

    def platform_checks(self) -> list[dict]:
        """Aggregate only explicit receipt attempts made in the past five minutes."""
        return self._checks.overview(self.clock())

    def owner_check(self) -> dict | None:
        """Show only the newest check made in the currently configured owner chat."""
        return self._checks.owner(self._bindings.owner_umo, self.clock())

    def platform_activity(self) -> list[dict]:
        """Return only platform labels and aggregate counters for the admin view."""
        return [{"name": name, "received": row.received, "commands": row.commands,
                 "failed": row.failed, "lastSeen": row.last_seen}
                for name, row in sorted(self._activity.rows.items())]

    def _maybe_prune_runtime_episodes(self) -> None:
        """Run bounded audit cleanup at the existing minimum interval / 按既有最小间隔执行有数量上限的审计清理。"""
        if self._bindings.store is None:
            return
        now = self.clock()
        if now - self._bindings._last_runtime_prune_at < 60:
            return
        try:
            self._bindings.store.runtime_episodes.prune(
                retention_days=int(self._bindings._c("runtime_episode_retention_days", 30)),
                max_rows=int(self._bindings._c("runtime_episode_max_rows", 5000)),
            )
            self._bindings._last_runtime_prune_at = now
        except Exception:
            pass

    def _may_observe(self, event: AstrMessageEvent) -> bool:
        """Read existing observation permission; unavailable host state denies it / 读取既有观察权限，宿主状态不可用时拒绝。"""
        if (not self._bindings.ready or self._bindings.services is None
                or not valid_route(event) or check_command(event)):
            return False
        return self._bindings.services.access_service.may_observe(
            str(getattr(event, "unified_msg_origin", "") or ""),
            str(event.get_sender_id()),
        )

    def _may_recall(self, event: AstrMessageEvent) -> bool:
        """Read existing recall permission after readiness checks / 检查就绪状态后读取既有召回权限。"""
        if (not self._bindings.ready or self._bindings.services is None
                or not valid_route(event) or check_command(event)):
            return False
        return self._bindings.services.access_service.may_recall(
            str(getattr(event, "unified_msg_origin", "") or ""),
            str(event.get_sender_id()),
        )

    def _expression(self, event: RuntimeInput, final_ids: tuple[str, ...], framed: str,
                    base: str) -> TurnExpression:
        """Attach only a complete optional directive within both host budgets."""
        service = getattr(self._bindings, "relationship_expression", None)
        if service is None or not event.private:
            return TurnExpression()
        try:
            mode = str(self._bindings._c("relationship_mode", "observe")).strip().lower()
            if mode not in ("observe", "enforce") or self._bindings.services.capacity_service.degrade_recall:
                return TurnExpression()
            hint = task_format_hint(event.text)
            expression = TurnExpression(hint) if hint else service.suggest(
                text=event.text, speaker_id=event.speaker_id, session_id=event.session_id,
                private=event.private, final_ids=final_ids,
                as_of=datetime.fromtimestamp(self.clock(), timezone.utc),
            )
            note = expression.text
            budget = self._bindings.budget
            if (not note or len(framed) + len(note) + 1 > budget.injection_chars
                    or len(base) + len(framed) + len(note) + 1 > budget.system_chars):
                return TurnExpression()
            return expression
        except Exception:  # A missing host capability never interrupts ordinary recall.
            return TurnExpression()

    def _persona_prompt(self, ids: tuple[str, ...], block: str, base: str, text: str) -> str:
        """Keep the original frame if an optional chat cue cannot be verified or fitted."""
        host = self._bindings
        try:
            if (len(ids) != 1 or host.services.capacity_service.degrade_recall
                    or str(host._c("relationship_mode", "observe")).strip().lower() not in ("observe", "enforce")):
                return ""
            frame = persona_chat_frame(host.cache.get(ids[0]), block, text)
            if (frame and len(frame) <= host.budget.injection_chars
                    and len(base) + len(frame) <= host.budget.system_chars):
                return base + frame
        except Exception:
            return ""
        return ""

    def _continuity(self, event: AstrMessageEvent, turn: RuntimeInput, info: dict,
                    prompt: str, used: int, expression: TurnExpression) -> str:
        """Optional same-chat cue, bounded separately from ordinary context assembly."""
        try:
            host = self._bindings
            if (not turn.private or host.store is None or host.services.capacity_service.degrade_recall
                    or not host._c("source_recall_enabled", True) or not AstrBotRuntimeAdapter.matches_input(event)
                    or not host.services.access_service.may_remember(turn.session_id, turn.speaker_id)):
                return ""
            disclosed = {key for key in info.get("final_ids", ())
                         if info.get("disclosure", {}).get(key) == "full"
                         and (art := host.cache.get(key)) is not None and art.header.family == "memory"
                         and art.header.state == "active" and art.header.revision == 1}
            note = continuity_hint(
                host.store.sources, session=turn.session_id, speaker=turn.speaker_id,
                source_id=AstrBotRuntimeAdapter.user_source_id(event), text=turn.text,
                now=datetime.fromtimestamp(self.clock(), UTC8), disclosed=disclosed,
                limit=int(host._c("source_recall_max_candidates", 80)), expression=expression,
            )
            if (not note or len(prompt) + len(note) + 1 > host.budget.system_chars
                    or used + len(note) + 1 > host.budget.injection_chars):
                return ""
            return "\n" + note
        except Exception:
            return ""

    async def inject_memory(self, event: AstrMessageEvent, req) -> None:
        """Build disclosed context, attach it to the request, then explicitly record inclusion / 构造已披露上下文，附到请求后明确记录包含情况。"""
        trace_allowed = False
        trace_info = None
        trace_status = "unknown"
        try:
            if not self._may_recall(event):
                return
            trace_allowed = True
            if not self._bindings.ready or self._bindings.cache is None:
                return
            text = (event.message_str or "").strip()
            if not text:
                return

            umo = str(getattr(event, "unified_msg_origin", "") or "")
            policy = getattr(self._bindings, "tool_policy", None)
            removed_tools = ()
            if bool(self._bindings._c("runtime_tool_filter_enabled", False)) and policy is not None:
                removed_tools = policy.filter_tool_set(
                    getattr(req, "func_tool", None)
                )
            if removed_tools:
                self._bindings.trace.record(
                    "tool", "guard_removed",
                    {"count": len(removed_tools), "enforced": True},
                )
                self._bindings.journal.record(
                    "tool", "info", "runtime tool guard removed tools",
                    context={"removed": len(removed_tools), "enforced": True},
                )
            runtime_input = AstrBotRuntimeAdapter.from_event(
                event, text, umo, str(event.get_sender_id()),
                owner_id=getattr(self._bindings, "_owner_id", lambda: "")(),
                names=getattr(self._bindings, "_address_names", lambda: ())(),
                clock=self.clock,
            )
            self.turns.attach(event, runtime_input, req)
            status = AstrBotRuntimeAdapter.get_extra(event, "_seekmemory_correction", "")
            if status == "unconfirmed" and runtime_input.private and AstrBotRuntimeAdapter.matches_input(event):
                # Never use a disputed profile or unrelated derived details to clarify a failed edit.
                AstrBotRuntimeAdapter.set_recall_ids(event, ())
                note = "不声称已修改或记下。请根据对方这句话简短核对意思，不猜测未说的信息。"
                if "我叫" in text:
                    note += ("区分称谓、姓名和叫人办事。称谓只确认叫法，如“你想让我称呼你为陈老师，对吗？”"
                             "不当成真名。委托只核对谁让谁做什么，不代办，不声称已经完成。")
                elif "职业" in text or "我是" in text:
                    note += ("保留时间和意向，简短复述用户说的具体经历或打算，如“你说的是以前做过会计，对吧？”"
                             "不要改成现职。若同时有多重身份就并列核对。不要追问用户已经说过的事。")
                elif "籍贯" in text:
                    note += ("按原话区分籍贯、出生地、居住地。已有明确区分就带上原地名简短复述核对，"
                             "例如“籍贯是泉州，现在住在杭州，对吧？”只有说了备选才请对方选择。")
                note = "\n【本轮资料处理结果】未能确认资料更正。" + note
                base = req.system_prompt or ""
                budget = self._bindings.budget
                if len(base) + len(note) <= budget.system_chars and len(note) <= budget.injection_chars:
                    req.system_prompt = base + note
                return
            context = self._bindings.services.runtime.build_context(runtime_input)
            block, info = context.text, context.info
            self._bindings.services.capacity_service.set_context_chars(len(block))
            log_call(self._bindings._calls_path(), umo, info)
            AstrBotRuntimeAdapter.set_recall_ids(
                event, info.get("final_ids", ())
            )
            self._bindings.journal.record(
                "recall",
                "info",
                "召回文本已组装",
                stage="assemble",
                context={key: info[key] for key in ("mode", "picked", "chars")},
            )

            used = 0
            expression = TurnExpression()
            if block:
                # Preserve the existing memory frame in the model request.
                # 在模型请求中保留既有记忆文本框架。
                framed = (
                    "\n\n【你的记忆】\n"
                    "下面是你自己记得的事，来自你的记忆库。自然带出来，别逐条复述，"
                    "也别说「根据记忆」。没有这一段，就说明你此刻没想起来。\n"
                    + block
                    + "\n"
                )
                base = req.system_prompt or ""
                expression = self._expression(runtime_input, info.get("final_ids", ()), framed, base)
                note = expression.text + "\n" if expression.text else ""
                used = len(framed) + len(note)
                req.system_prompt = base + framed + note
                self._bindings.services.runtime.record_context_injection(context)
                if self._bindings._c("debug_log", False):
                    logger.info(f"[seekmemory] 注入 {len(block)} 字")
            cue = self._continuity(event, runtime_input, info, req.system_prompt or "", used, expression)
            if cue:
                req.system_prompt = (req.system_prompt or "") + cue
            if status and runtime_input.private and AstrBotRuntimeAdapter.matches_input(event):
                note = {
                    "corrected": "已保存本次资料更正，简短确认即可。",
                    "restored": "已恢复上一次更正前的资料，简短确认即可。",
                }.get(status)
                if note:
                    note = "\n【本轮资料处理结果】" + note
                    base = req.system_prompt or ""
                    budget = self._bindings.budget
                    if (len(base) + len(note) <= budget.system_chars
                            and len(block) + len(note) <= budget.injection_chars):
                        req.system_prompt = base + note
            elif (not cue and runtime_input.private and asks_personal_fact(text)
                  and not self._bindings.services.capacity_service.degrade_recall):
                # Only consult the disclosed result, never search for withheld facts.
                # 只使用已经披露的结果，不查询被隐藏的事实。
                full = any(info.get("disclosure", {}).get(key) == "full"
                           and (art := self._bindings.cache.get(key)) is not None
                           and art.header.family == "memory"
                           for key in info.get("final_ids", ()))
                if not full:
                    note = "\n对方想核对个人事实，不是在征求建议。没有明确依据就简短说“这点我记不清了”，不要猜测或泛泛而谈。"
                elif is_specific_profile(text):
                    note = "\n以上个人资料属于正在提问的用户。请用第二人称，以“你”开头直接说出有依据的答案。缺乏依据时才说记不清。"
                else:
                    note = "\n用第二人称回答对方的问题。只用明确事实，把对方称为“你”。没有确切答案就说记不清，不要猜。"
                base = req.system_prompt or ""
                budget = self._bindings.budget
                if len(base) + len(note) <= budget.system_chars and used + len(note) <= budget.injection_chars:
                    req.system_prompt = base + note
            elif block and runtime_input.private and not status and not cue and not expression.text:
                # Preserve higher-priority instructions and the original disclosed block.
                # 保留高优先级指令和已披露的原文。
                prompt = self._persona_prompt(info.get("final_ids", ()), block, base, text)
                if prompt:
                    req.system_prompt = prompt
            trace_info, trace_status = info, "ok"
        except Exception as e:  # noqa: BLE001
            trace_status = "error"
            self._bindings.journal.record("recall", "failed", "召回失败", error=e)
            logger.error(f"[seekmemory] 注入失败（不影响回复）：{type(e).__name__}")
        finally:
            if trace_allowed:
                self._bindings.run_tracer.request(event, trace_info, trace_status)

    def remember_stopped_input(self, event, turn: RuntimeInput) -> None:
        """Remember an applied interruption even if the host skips buffering.

        宿主可能跳过缓冲，单独记录已生效的中断标识，不假定证据已写入。
        """
        key = AstrBotRuntimeAdapter.input_identity(event, turn)
        if key:
            AstrBotRuntimeAdapter.set_extra(event, "_seekmemory_stopped_input", key)
            self._stopped_inputs[key] = None
            if len(self._stopped_inputs) > 512:
                self._stopped_inputs.pop(next(iter(self._stopped_inputs)))

    def reject_recreated_input(self, event, turn: RuntimeInput, *, at_gate: bool = False) -> bool:
        """Reject a new envelope for an accepted Source without copying its cursor.

        同一原始消息被包装为新事件时，不重复接纳，也不转移旧事件的游标。
        """
        source_id = AstrBotRuntimeAdapter.input_identity(event, turn)
        stopped = AstrBotRuntimeAdapter.get_extra(event, "_seekmemory_stopped_input")
        if stopped and stopped != source_id:
            # The host reused the envelope for a new message / 宿主复用事件时清除旧中断决策。
            AstrBotRuntimeAdapter.set_extra(event, "_seekmemory_stopped_input", None)
            AstrBotRuntimeAdapter.set_extra(event, "_seekmemory_attention_decision", None)
        if stopped == source_id and source_id in self._stopped_inputs:
            # Only the original callback may still capture its evidence.
            # 原事件可继续首次写入，但重复进入注意力入口不能再次撤销新任务。
            return at_gate
        if AstrBotRuntimeAdapter.user_source_id(event):
            return False
        if source_id in self._accepted_inputs:
            AstrBotRuntimeAdapter.bind_source(event, source_id)
        elif source_id not in self._stopped_inputs:
            return False
        decision = RunDecision(WakeAction.IGNORE, "replayed_event")
        AstrBotRuntimeAdapter.set_extra(event, "_seekmemory_attention_decision", decision)
        AstrBotRuntimeAdapter.apply_decision(event, decision)
        AstrBotRuntimeAdapter.apply_llm_gate(event, decision, bool(self._bindings._c("runtime_gate_enabled", False)))
        return True

    async def buffer_message(self, event: AstrMessageEvent) -> None:
        """Map accepted input, save immutable evidence and bind the runtime receipt / 映射已接纳输入，保存不可变证据并绑定运行时回执。"""
        try:
            text = (event.message_str or "").strip()
            if check_command(event):
                await self._checks.reply(self._bindings, event, self.clock())
                return
            command = command_name(text)
            if supported_platform(event) and (command == "绑定主人" or (
                    command == "记忆帮助" and event.is_private_chat()
                    and not self._bindings.owner_umo and not self._may_observe(event))):
                if event.is_private_chat():
                    await self._bindings.owner_binding.reply(self._bindings, event, command)
                else:
                    event.stop_event()
                return
            if not self._may_observe(event):
                return
            if not text or self._bindings.buffer is None:
                return
            umo = str(getattr(event, "unified_msg_origin", "") or "")
            sender = str(event.get_sender_id())
            runtime_input = AstrBotRuntimeAdapter.from_event(
                event,
                text,
                umo,
                sender,
                owner_id=getattr(self._bindings, "_owner_id", lambda: "")(),
                names=getattr(self._bindings, "_address_names", lambda: ())(),
                clock=self.clock,
            )
            management = runtime_input.private and (
                manages_memory(command) or checks_status(command) or command == PLATFORMS
            )
            if (AstrBotRuntimeAdapter.repeats_input(event, runtime_input)
                    or self.reject_recreated_input(event, runtime_input)):
                if management:
                    event.stop_event()
                return
            # A cached decision preceding the first capture is valid only for that input.
            # 首次捕获前的注意力判断只属于那条输入，不能用于复用事件上的新消息。
            decision = AstrBotRuntimeAdapter.cached_attention(event, runtime_input)
            receipt = self._bindings.services.runtime.accept_user(
                runtime_input,
                event_id=AstrBotRuntimeAdapter.event_id(event),
                deferred=self._bindings._admit_deferred(),
                decision=decision,
            )
            AstrBotRuntimeAdapter.bind_attention(event, runtime_input, receipt)
            AstrBotRuntimeAdapter.set_extra(
                event, "_seekmemory_attention_decision", receipt.decision
            )
            if self._bindings.buffer.save_error:
                self._bindings.journal.record(
                    "capacity",
                    "warning",
                    "pending save failed",
                    context={"error": self._bindings.buffer.save_error},
                )
            try:
                self._bindings._self_id = str(event.get_self_id())
            except Exception:
                pass
            AstrBotRuntimeAdapter.bind_user(event, receipt)
            AstrBotRuntimeAdapter.apply_decision(event, receipt.decision)
            if receipt.source_id and receipt.decision.reason not in ("stale_event", "replayed_event"):
                if runtime_input.private and receipt.decision.reason == "unfinished_turn":
                    self.turns.capture_wait(umo, receipt.read_through_seq, receipt.source_id)
                if AstrBotRuntimeAdapter.event_id(event):
                    self._accepted_inputs[receipt.source_id] = None
                    if len(self._accepted_inputs) > 512:
                        self._accepted_inputs.pop(next(iter(self._accepted_inputs)))
                self._activity.receive(event, self.clock())
                if runtime_input.private and self._bindings._c("runtime_gate_enabled", False) is True:
                    self.streams.observe(event, receipt)
                    if not management:
                        self.streams.arm(event, self)
            if management:
                await self._manage_memory(event, runtime_input, receipt)
                return
            if receipt.decision.reason not in ("stale_event", "replayed_event"):
                self._correct_profile(event, runtime_input, receipt.source_id)
                if receipt.decision.reason != "reply_cancelled" and supports_followups(event):
                    self._schedule_proactive(umo, text, sender, private=runtime_input.private, source_id=receipt.source_id)
            AstrBotRuntimeAdapter.apply_llm_gate(
                event,
                receipt.decision,
                bool(self._bindings._c("runtime_gate_enabled", False)),
            )
        except Exception:
            logger.error("[seekmemory] input callback failed, capture not confirmed")

    async def _manage_memory(self, event, turn: RuntimeInput, receipt) -> None:
        """Handle explicit commands without model generation or re-ingesting list contents."""
        event.stop_event()
        decision = receipt.decision
        session, speaker = turn.session_id, turn.speaker_id
        services = self._bindings.services
        if (not receipt.source_id or decision.reason in ("stale_event", "replayed_event")
                or not (decision.must_reply or decision.action.value == "reply")
                or not AstrBotRuntimeAdapter.matches_input(event)
                or not private_route(event, session, speaker)
                or not services.access_service.may_recall(session, speaker)
                or not services.access_service.may_remember(session, speaker)
                or self._bindings.action_executor is None):
            return
        # Without run admission the ordinary recorder can return an already
        # captured Source. Suppress duplicate host sends even for read commands.
        if receipt.source_id in self._management_receipts:
            return
        self._management_receipts[receipt.source_id] = None
        if len(self._management_receipts) > 512:
            self._management_receipts.pop(next(iter(self._management_receipts)))
        try:
            reply = self._activity.reply(self._bindings, turn, receipt.source_id, event, self.clock())
        except Exception:
            reply = "未能确认操作结果，请重新查看记忆。"
        if not reply:
            return
        if (command_name(turn.text) == "记忆帮助" and supported_platform(event)
                and not self._bindings.owner_umo):
            reply = setup_guide(self._bindings, event) + "\n\n" + reply
        executor = command_executor(self._bindings.action_executor, event)
        result = await executor.execute(
            ActionRequest(session_id=session, kind=ActionKind.SEND_TEXT, text=reply),
            run_id=self._bindings.run_tracer.run_id(event),
            callback_key=f"memory:{receipt.turn_id}", at=self.clock(),
        )
        self._activity.result(event, result.ok, receipt.source_id)
        if result.ok:
            services.runtime.mark_delivered(session, now=self.clock(), read_through_seq=receipt.read_through_seq)

    def _correct_profile(self, event, turn, source_id: str) -> None:
        """Keep correction failures isolated from normal host ingestion and gating."""
        if not turn.private or not source_id:
            return
        try:
            services = self._bindings.services
            if not services.access_service.may_remember(turn.session_id, turn.speaker_id):
                return
            status = services.ingest_service.correct_profile(
                turn.text, session=turn.session_id, speaker=turn.speaker_id,
                source_id=source_id, private=turn.private,
            )
            if status:
                AstrBotRuntimeAdapter.set_extra(event, "_seekmemory_correction", status)
        except Exception:
            return

    def _schedule_proactive(self, session_id: str, text: str = "", sender: str = "",
                            *, private: bool = False, source_id: str = "") -> None:
        """Delegate enabled proactive scheduling to runtime / 将已启用主动调度委托给运行时。"""
        try:
            enabled = bool(self._bindings._c("proactive_enabled", False))
            runtime = self._bindings.services.runtime
            idle = float(self._bindings._c("proactive_idle_seconds", 1800))
            if private:
                # Opt-outs still apply if delivery has temporarily been switched off.
                if not (enabled and self._bindings._c("runtime_gate_enabled", False)):
                    if closed_topics(text) == set():
                        return
                if not source_id or not self._bindings.services.access_service.may_remember(session_id, sender):
                    runtime.clear_proactive(session_id)
                    return
                runtime.update_followups(session_id, text=text, speaker=sender, source_id=source_id,
                                         idle=idle, now=self.clock())
                return
            if not enabled:
                return
            delay = followup_delay(text, idle_seconds=idle)
            if delay is None or requested_followup(text) is not None:
                runtime.clear_proactive(session_id)
                return
            schedule = getattr(self._bindings.services.runtime, "schedule_proactive", None)
            if callable(schedule):
                schedule(session_id, delay, now=self.clock())
        except Exception:  # noqa: BLE001 - Isolate optional scheduling / 隔离可选调度。
            pass

    def _begin_send_action(self, event, session_id: str, run_id: str, turn_id: str) -> None:
        """Record a send attempt without including message text in audit / 记录发送尝试，不在审计中包含消息正文。"""
        executor = getattr(self._bindings, "action_executor", None)
        if executor is None:
            return
        try:
            record = executor.begin(
                ActionRequest(
                    session_id=session_id,
                    kind=ActionKind.SEND_TEXT,
                    text="",
                ),
                run_id=run_id,
                callback_key=f"send:{turn_id or run_id}",
                at=self.clock(),
            )
            AstrBotRuntimeAdapter.set_extra(
                event, "_seekmemory_send_action", record
            )
        except Exception:  # noqa: BLE001 - Audit cannot block replies / 审计不能阻塞回复。
            pass

    def _finish_send_action(self, event, status: ActionStatus, reason: str = "") -> None:
        """Record the observed send terminal status using its existing action receipt / 使用既有动作回执记录观察到的发送终态。"""
        executor = getattr(self._bindings, "action_executor", None)
        if executor is None:
            return
        try:
            record = AstrBotRuntimeAdapter.get_extra(
                event, "_seekmemory_send_action", None
            )
            if record is None:
                return
            executor.finish(record, status, at=self.clock(), reason=reason)
            AstrBotRuntimeAdapter.set_extra(event, "_seekmemory_send_action", None)
        except Exception:  # noqa: BLE001
            pass

    async def capture_reply(self, event: AstrMessageEvent, response) -> None:
        """Record a successful assistant response and correlate its pending send attempt / 记录成功助手响应，并关联其待发送尝试。"""
        try:
            if not self._may_observe(event):
                return
            run_id = self._bindings.run_tracer.run_id(event)
            if (AstrBotRuntimeAdapter.get_extra(event, "_seekmemory_pending_reply") is not None
                    or not AstrBotRuntimeAdapter.accepts_reply_callback(event, run_id, new_response=True)):
                return
            try:
                self._bindings.run_tracer.response(
                    event,
                    "error" if getattr(response, "role", "") == "err" else "ok",
                )
            except Exception:  # Trace failure must not suppress reply capture.
                pass
            if self._bindings.store is None:
                return
            if str(getattr(response, "role", "assistant")) == "err":
                return
            text = str(getattr(response, "completion_text", "") or "").strip()
            if not text:
                return
            if self._bindings._c("runtime_gate_enabled", False) is True:
                pending = PendingReply.capture(event, run_id, text, self.turns.generation)
                if pending:
                    AstrBotRuntimeAdapter.set_extra(event, "_seekmemory_pending_reply", pending)
                    self._begin_send_action(event, pending.session_id, run_id, pending.turn_id)
                    if AstrBotRuntimeAdapter.get_extra(event, "_seekmemory_stream_receipt") is not None:
                        await self.record_delivery(event)
                    return
            reply = self._bindings.services.runtime.record_reply(
                run_id=run_id,
                session_id=str(getattr(event, "unified_msg_origin", "") or ""),
                text=text,
                speaker_id=str(event.get_self_id()),
                turn_id=AstrBotRuntimeAdapter.reply_turn_id(event, text),
                reply_to=AstrBotRuntimeAdapter.user_source_id(event),
                recall_ids=AstrBotRuntimeAdapter.recall_ids(event),
            )
            if reply is not None:
                AstrBotRuntimeAdapter.bind_reply(event, reply)
                self._begin_send_action(
                    event,
                    str(getattr(event, "unified_msg_origin", "") or ""),
                    run_id,
                    reply.turn_id,
                )
        except Exception:
            logger.error("[seekmemory] reply callback failed, capture not confirmed")

    def interrupt_stream(self, event, binding: PendingReply, *, failed: bool = False) -> None:
        """Discard an unconfirmed full reply without claiming to undo any delivered prefix."""
        host = AstrBotRuntimeAdapter
        try:
            run = self._bindings.run_tracer.run_id(event)
            if (not binding.matches(event, run, self.turns.generation)
                    or not host.accepts_reply_callback(event, run, new_response=True)):
                return
            host.set_extra(event, "_seekmemory_failed_run", run)
            host.set_extra(event, "_seekmemory_pending_reply", None)
            reason = "stream_unconfirmed" if failed else "stream_interrupted"
            self._finish_send_action(event, ActionStatus.FAILED if failed else ActionStatus.CANCELLED, reason)
            self._bindings.services.runtime.record_error(
                run_id=run, session_id=binding.session_id, decision=host.runtime_action(event),
                reason=host.runtime_reason(event), error=reason,
                user_source_id=binding.user_source_id,
            )
            self._maybe_prune_runtime_episodes()
        except Exception:
            logger.warning("[seekmemory] could not record stream interruption")

    async def guard_reply(self, event: AstrMessageEvent) -> None:
        """Veto a superseded private result once, before host decoration finishes.

        只在装饰阶段拦截一次已被新输入取代的私聊结果，不接管后续发送。
        """
        host = AstrBotRuntimeAdapter
        try:
            if (self._bindings._c("runtime_gate_enabled", False) is not True
                    or not self._may_observe(event) or not event.is_private_chat()
                    or getattr(event, "_has_send_oper", False)):
                return
            result = event.get_result()
            if not result or not result.chain or not result.is_llm_result():
                return
            run_id = self._bindings.run_tracer.run_id(event)
            if (not run_id or not host.accepts_reply_callback(event, run_id)
                    or host.get_extra(event, "_seekmemory_checked_run") == run_id):
                return
            pending = host.get_extra(event, "_seekmemory_pending_reply")
            if (not isinstance(pending, PendingReply) or not pending.matches(event, run_id, self.turns.generation)
                    or host.get_extra(event, "_streaming_finished", False)
                    or result.get_plain_text().strip() != pending.text):
                return
            host.set_extra(event, "_seekmemory_checked_run", run_id)
            state = self._bindings.services.runtime.store.get(pending.session_id)
            if state.last_unread_seq <= pending.cursor:
                return
            # stop_event alone leaves a sendable chain in some SDK stages.
            # 仅调用 stop_event 仍可能在后续宿主阶段留下可发送的消息链。
            event.stop_event()
            result.chain.clear()
            host.set_extra(event, "_seekmemory_failed_run", run_id)
            host.set_extra(event, "_seekmemory_pending_reply", None)
            self._finish_send_action(event, ActionStatus.CANCELLED, "superseded")
            self._bindings.services.runtime.record_error(
                run_id=run_id, session_id=pending.session_id,
                decision=host.runtime_action(event), reason=host.runtime_reason(event),
                error="superseded", user_source_id=pending.user_source_id,
            )
            self._maybe_prune_runtime_episodes()
        except Exception:
            logger.warning("[seekmemory] could not verify private reply supersession")

    async def record_delivery(self, event) -> None:
        """Acknowledge only confirmed host delivery and delegate runtime writeback / 仅确认宿主已证实交付，并委托运行时写回。"""
        if not self._may_observe(event):
            return
        run_id = self._bindings.run_tracer.run_id(event)
        if (not AstrBotRuntimeAdapter.accepts_reply_callback(event, run_id)
                or AstrBotRuntimeAdapter.get_extra(event, "_seekmemory_open_stream") == run_id):
            return
        pending = AstrBotRuntimeAdapter.get_extra(event, "_seekmemory_pending_reply")
        if pending is not None:
            if not pending.matches(event, run_id, self.turns.generation):
                return
            proof = AstrBotRuntimeAdapter.get_extra(event, "_seekmemory_stream_receipt")
            if proof is not None and not proof.matches(pending):
                self.interrupt_stream(event, pending, failed=True)
                return
            reply = self._bindings.services.runtime.record_reply(
                run_id=run_id, session_id=pending.session_id, text=pending.text,
                speaker_id=pending.speaker_id, turn_id=pending.turn_id,
                reply_to=pending.user_source_id, recall_ids=pending.recall_ids,
            )
            if reply is None:
                return
            AstrBotRuntimeAdapter.bind_reply(event, reply)
            AstrBotRuntimeAdapter.set_extra(event, "_seekmemory_pending_reply", None)
        binding = None
        if AstrBotRuntimeAdapter.assistant_source_id(event):
            binding = AstrBotRuntimeAdapter.delivery(event, run_id)
            if binding is None:
                return
        try:
            self._bindings.run_tracer.delivered(event)
        except Exception:  # Diagnostics must not suppress a confirmed host delivery.
            pass
        if binding is None or self._bindings.store is None:
            return
        reply = binding.reply
        self._bindings.services.runtime.record_delivery(
            run_id=reply.run_id,
            session_id=reply.session_id,
            decision=AstrBotRuntimeAdapter.runtime_action(event),
            reason=AstrBotRuntimeAdapter.runtime_reason(event),
            response_chars=reply.response_chars,
            tool_calls=AstrBotRuntimeAdapter.tool_calls(event),
            user_source_id=binding.user_source_id,
            assistant_source_id=reply.assistant_source_id,
            read_through_seq=binding.read_through_seq,
        )
        self._finish_send_action(event, ActionStatus.SUCCEEDED)
        AstrBotRuntimeAdapter.mark_episode_recorded(event)
        self._maybe_prune_runtime_episodes()

    async def observe_agent_begin(self, event, run_context) -> None:
        """Record bounded run-begin diagnostics for observable events / 为允许观察的事件记录有界运行开始诊断。"""
        if not self._may_observe(event):
            return
        self._bindings.run_tracer.begin(event)
        self._bindings.trace.record(
            "runtime",
            "agent_begin",
            {
                "decision": AstrBotRuntimeAdapter.runtime_action(event),
                "reason": AstrBotRuntimeAdapter.runtime_reason(event),
            },
        )

    async def observe_agent_done(self, event, run_context, response) -> None:
        """Record completion and delegate failed-agent outcomes without response bodies / 记录结束并委托失败智能体结果，不保存响应正文。"""
        if not self._may_observe(event):
            return
        role = str(getattr(response, "role", "") or "")
        run_id = self._bindings.run_tracer.run_id(event)
        pending = AstrBotRuntimeAdapter.get_extra(event, "_seekmemory_pending_reply")
        if role == "err" and pending is not None and not pending.matches(event, run_id, self.turns.generation):
            return
        if role == "err" and not AstrBotRuntimeAdapter.accepts_reply_callback(event, run_id):
            return
        try:
            self._bindings.run_tracer.done(event, "error" if role == "err" else "ok")
            self._bindings.trace.record("runtime", "agent_done", {"role": role})
        except Exception:  # Diagnostics must not suppress a failed send.
            pass
        if role != "err":
            return
        # Close the send before fallible audit I/O. RunRecorder owns pending writes.
        # 先结束发送，再写审计。待补写记录由 RunRecorder 管理。
        AstrBotRuntimeAdapter.set_extra(event, "_seekmemory_failed_run", run_id)
        AstrBotRuntimeAdapter.set_extra(event, "_seekmemory_pending_reply", None)
        AstrBotRuntimeAdapter.set_extra(event, "_seekmemory_delivery", None)
        self._finish_send_action(event, ActionStatus.FAILED, "agent_error")
        self._bindings.services.runtime.record_error(
            run_id=run_id,
            session_id=str(getattr(event, "unified_msg_origin", "") or ""),
            decision=AstrBotRuntimeAdapter.runtime_action(event),
            reason=AstrBotRuntimeAdapter.runtime_reason(event),
            error="agent_error",
            user_source_id=AstrBotRuntimeAdapter.user_source_id(event),
        )
        self._maybe_prune_runtime_episodes()

    def _tool_action_key(self, event, tool) -> str:
        """Build existing event/tool call correlation identity / 构造既有事件及工具调用关联身份。"""
        event_id = AstrBotRuntimeAdapter.event_id(event)
        tool_name = str(getattr(tool, "name", tool) or "tool")
        tool_id = str(
            getattr(tool, "id", "")
            or getattr(tool, "call_id", "")
            or ""
        )
        return f"{event_id}:{tool_name}:{tool_id}"

    def _begin_tool_action(self, event, tool, tool_args) -> None:
        """Record a tool attempt with name/correlation only, never argument values / 仅以名称及关联记录工具尝试，不保存参数值。"""
        executor = getattr(self._bindings, "action_executor", None)
        if executor is None:
            return
        try:
            attempts = getattr(self, "_action_attempts", None)
            if attempts is None:
                attempts = {}
                self._action_attempts = attempts
            key = self._tool_action_key(event, tool)
            record = executor.begin(
                ActionRequest(
                    session_id=str(getattr(event, "unified_msg_origin", "") or ""),
                    kind=ActionKind.TOOL_CALL,
                    text=str(getattr(tool, "name", tool) or ""),
                ),
                run_id=self._bindings.run_tracer.run_id(event),
                callback_key=key,
                at=self.clock(),
            )
            attempts[key] = record
        except Exception:  # noqa: BLE001 - Isolate audit failures / 隔离审计失败。
            pass

    def _finish_tool_action(self, event, tool, tool_result) -> None:
        """Record the matched tool terminal outcome, without tool result bodies / 记录匹配工具终态，不保存工具结果正文。"""
        executor = getattr(self._bindings, "action_executor", None)
        attempts = getattr(self, "_action_attempts", {})
        if executor is None:
            return
        try:
            key = self._tool_action_key(event, tool)
            record = attempts.pop(key, None)
            if record is None:
                return
            status = (
                ActionStatus.FAILED
                if tool_result_failed(tool_result)
                else ActionStatus.SUCCEEDED
            )
            executor.finish(record, status, at=self.clock())
        except Exception:  # noqa: BLE001
            pass

    async def observe_tool(self, event, tool, tool_args) -> None:
        """Observe tool policy metadata and audit its attempt; do not enforce after invocation / 观察工具规则元数据并审计尝试，不在调用后执行拦截。"""
        if not self._may_observe(event):
            return
        self._bindings.run_tracer.tool_begin(event, tool)
        self._begin_tool_action(event, tool, tool_args)
        call = AstrBotRuntimeAdapter.observe_tool(
            event, tool, tool_args, self._bindings.tool_policy
        )
        self._bindings.trace.record(
            "tool",
            "allowed" if call.allowed else "advisory_denied",
            {
                "tool": call.name,
                "argKeys": len(call.args_keys),
                "enforced": False,
            },
        )

    async def observe_tool_result(self, event, tool, tool_args, tool_result) -> None:
        """Observe completion and correlate audit without persisting result contents / 观察结束并关联审计，不持久保存结果正文。"""
        if not self._may_observe(event):
            return
        self._bindings.run_tracer.tool_end(event, tool)
        self._finish_tool_action(event, tool, tool_result)
        name = str(getattr(tool, "name", tool) or "")
        self._bindings.trace.record(
            "tool",
            "result",
            {"tool": name, "ok": bool(tool_result)},
        )

    async def start_jobs(self) -> None:
        """Start host resources, then one background task set after loaded callback / 启动宿主资源，并在加载回调后启动一组后台任务。"""
        await self._bindings.start()
        if (
            not self._bindings.ready
            or self._bindings.services is None
            or self._bindings.services.background_service.jobs.closed
            or self._bindings.services.background_service.tasks
        ):
            return
        self._bindings.services.background_service.start()


# Compatible registration paths / 兼容注册导入路径。
from .registration import _register, build_astrbot_hooks
