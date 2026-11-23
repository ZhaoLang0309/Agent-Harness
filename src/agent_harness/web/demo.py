"""Explicit offline UI demonstration, never a production provider fallback."""

import asyncio
import json
from uuid import uuid4

from openai.types.chat import ChatCompletion
from agent_harness.cases import explicit_case_save
from agent_harness.service_routing import ROUTER_INSTRUCTIONS
from agent_harness.web.preference_context import explicit_preference_request


class DemoModel:
    async def generate(self, messages, *, tools=None):
        message = messages[-1]
        if messages[0]["content"].startswith("Extract one recovery experience"):
            output = {"role": "assistant", "content": json.dumps({
                "title": "Recover an edit conflict while preserving concurrent changes",
                "source_id": "edit-conflict-2026-11-23", "trigger": "file_changed",
                "steps": ["read_current", "check_goal", "edit_target", "verify_result"],
                "stop_conditions": ["denied", "uncertain_outcome", "ambiguous_goal", "budget_exhausted"],
            })}
            return ChatCompletion(id=uuid4().hex, object="chat.completion", created=0, model="offline-demo",
                                  choices=[{"index": 0, "message": output, "finish_reason": "stop"}])
        names = {tool["function"]["name"] for tool in tools or []}
        user = next(item for item in reversed(messages) if item["role"] == "user")
        prompt = user.get("content", "")
        if "knowledge_lookup" in names:
            prompt = json.loads(prompt)["user_question"]
        preference = "propose_preference" in names and explicit_preference_request(prompt)
        if messages[0]["content"] == ROUTER_INSTRUCTIONS:
            output = {"role": "assistant", "content": json.dumps(self._route(json.loads(prompt)), ensure_ascii=False)}
        elif preference:
            if message["role"] == "tool":
                content = "Offline preference result: " + message["content"]
                if "knowledge_lookup" in names:
                    content = json.dumps({"basis": "general", "status": "answered", "answer": content,
                                          "citations": [], "missing_information": []})
                output = {"role": "assistant", "content": content}
            else:
                value = "short_paragraphs" if "段落" in prompt or "paragraph" in prompt else "numbered_steps"
                output = {"role": "assistant", "tool_calls": [{
                    "id": uuid4().hex, "type": "function", "function": {
                        "name": "propose_preference", "arguments": json.dumps({"procedure_format": value})},
                }]}
        elif "knowledge_lookup" in names:
            output = await self._knowledge(messages)
        elif prompt == "demo procedure":
            numbered = '"procedure_format":"numbered_steps"' in messages[0]["content"]
            output = {"role": "assistant", "content":
                      "1. Open settings.\n2. Review the result." if numbered
                      else "Open settings and review the result."}
        elif message["role"] == "tool":
            observation = json.loads(message["content"])
            content = observation.get("result", {}).get("content")
            output = {"role": "assistant", "content": "Offline demo tool observation:\n" + (content or json.dumps(observation))}
        else:
            prompt = message.get("content", "")
            if prompt.strip().lower() == "wait":
                await asyncio.sleep(30)
                output = {"role": "assistant", "content": "Offline wait completed."}
            elif prompt.lower().startswith("read "):
                output = {"role": "assistant", "tool_calls": [{
                    "id": uuid4().hex, "type": "function", "function": {
                        "name": "read", "arguments": json.dumps({"path": prompt[5:].strip(), "limit": 30})},
                }]}
            else:
                output = {"role": "assistant", "content": "Offline demo only. Try: read README.md. Send wait to test cancellation. No model API is called."}
        return ChatCompletion(id=uuid4().hex, object="chat.completion", created=0, model="offline-demo",
                              choices=[{"index": 0, "message": output,
                                        "finish_reason": "tool_calls" if "tool_calls" in output else "stop"}])


    @staticmethod
    def _route(data):
        """Script the GDUT demo branches; live routing uses the configured model."""
        prompt, pending = data["prompt"], data["pending"]
        names = {service["name"]: service["id"] for service in data["catalog"]["services"]}
        vpn, hosting = names.get("VPN"), names.get("服务器托管")
        services = []
        query = question = None
        continues = False
        same_application = False
        intent = "plan" if "计划" in prompt else "answer"
        pending_hosting = bool(pending and pending["decision"]["reason"] == "procedure_detail"
                               and pending["decision"]["service_ids"] == [hosting])
        hosting_prompt = ("托管" in prompt or ("服务器" in prompt and "机房" in prompt))
        hosting_detail = pending_hosting and ("单位" in prompt or "教学" in prompt)
        hosting_goal = pending["prompt"] + "\n" + prompt if hosting_detail else prompt
        waiting_for_number = bool(pending_hosting and pending["decision"]["intent"] == "hosting_status")
        supplied_number = "HT-" in prompt.upper()
        command = prompt.strip().removeprefix("请").strip()
        vpn_number = "VPN-" in prompt.upper()
        vpn_named = "VPN" in prompt.upper().replace("VPN-", "")
        waiting_read = (pending["decision"] if pending and pending["decision"]["reason"] == "procedure_detail"
                        and (pending["decision"]["intent"] in {"business_status", "hosting_status"}
                             or pending["decision"]["intent"].startswith("case_")) else None)
        case_intent = None
        if hosting and data.get("hosting_status_available"):
            if explicit_case_save(prompt):
                case_intent = "case_save"
            elif command.startswith(("切换到", "切换事项")):
                case_intent = "case_switch"
            elif command.startswith(("继续服务器托管", "恢复服务器托管", "恢复事项", "继续托管")) or (
                command.startswith(("继续", "恢复")) and supplied_number
            ):
                case_intent = "case_resume"
            elif pending_hosting and pending["decision"]["intent"].startswith("case_") and supplied_number:
                case_intent = pending["decision"]["intent"]
                continues = True
        status_question = any(phrase in prompt for phrase in
                              ("审批过了", "审批了吗", "审批通过了吗", "批了吗", "进度", "状态", "到哪一步"))
        policy_question = any(phrase in prompt for phrase in ("工作日", "一般多久", "谁负责"))
        same_reference = any(phrase in prompt for phrase in ("这单", "这条申请", "该申请", "重试"))
        waiting_acceptance_number = bool(pending_hosting and pending["decision"]["intent"] == "hosting_acceptance")
        acceptance_question = any(phrase in prompt for phrase in
                                  ("办结了吗", "办结了没", "是否办结", "验收了吗", "验收通过了吗",
                                   "是否通过验收", "验收结果", "验收状态", "验收结论"))
        acceptance_policy = any(phrase in prompt for phrase in
                                ("如何验收", "怎么验收", "验收标准", "验收流程", "谁来验收"))
        wants_lookup = (waiting_for_number or
                        ((hosting_prompt or supplied_number) and status_question) or
                        (data.get("has_active_hosting_lookup") and same_reference))
        writes = intent != "plan" and any(phrase in prompt for phrase in ("帮我提交", "帮我撤回", "帮我催办"))
        vpn_operation = None
        if vpn in data.get("read_service_ids", ()):
            vpn_context = (not hosting_prompt and (vpn_named or not supplied_number and
                           (vpn_number or data.get("active_read_service") == vpn)))
            if waiting_read and waiting_read["service_ids"] == [vpn] and (vpn_number or supplied_number) and not (
                explicit_case_save(prompt) or command.startswith(("继续", "恢复", "切换"))
            ):
                vpn_operation, continues = waiting_read["intent"], True
            elif vpn_context and explicit_case_save(prompt):
                vpn_operation = "case_save"
            elif vpn_context and command.startswith(("继续", "恢复", "切换")):
                vpn_operation = "case_switch" if command.startswith("切换") else "case_resume"
            elif vpn_context and not any(word in prompt for word in
                                         ("怎么报障", "如何报障", "如何查询", "在哪查询", "查询入口", "工作日", "一般多久")) and (
                (status_question or "处理了吗" in prompt) or same_reference
            ):
                vpn_operation = "business_status"
        if vpn and hosting and vpn_named and "托管" in prompt:
            status, reason, services = "needs_clarification", "priority", [vpn, hosting]
        elif vpn in data.get("read_service_ids", ()) and writes and (
            vpn_named or vpn_number or (same_reference and data.get("active_read_service") == vpn)
        ):
            status, reason, services = "out_of_scope", "unsupported_operation", [vpn]
        elif data.get("pending_case_service") in data.get("read_service_ids", ()) and command.startswith(
            ("重试", "重新查询")
        ) and not writes:
            status, reason, services, query = "matched", "match", [data["pending_case_service"]], prompt
            intent, continues = "case_retry", False
        elif vpn_operation:
            status, reason, services, query = "matched", "match", [vpn], prompt
            intent = vpn_operation
            same_application = intent == "business_status" and same_reference and "另一" not in prompt
        elif hosting and data.get("hosting_handoff_available") and (
            prompt.strip().startswith(("交接", "请交接")) or ("交给" in prompt and supplied_number)
        ):
            intent = "handoff_preview"
            status, reason, services, query = "matched", "match", [hosting], prompt
        elif hosting and data.get("hosting_handoff_available") and (
            (waiting_acceptance_number and supplied_number) or
            (acceptance_question and (hosting_prompt or supplied_number or same_reference)
             and not policy_question and not acceptance_policy)
        ):
            intent = "hosting_acceptance"
            status, reason, services, query = "matched", "match", [hosting], prompt
            continues = waiting_acceptance_number and supplied_number
            same_application = same_reference and "另一" not in prompt
        elif hosting and data.get("hosting_submission_available") and prompt.strip().startswith(
            ("提交草稿", "提交服务器托管", "查询提交回执", "查看提交回执", "核对提交回执")
        ):
            intent = "submission_preview" if prompt.strip().startswith("提交") else "submission_receipt"
            status, reason, services, query = "matched", "match", [hosting], prompt
        elif hosting and writes and (hosting_prompt or supplied_number or same_reference):
            status, reason, services = "out_of_scope", "unsupported_operation", [hosting]
        elif case_intent and not vpn_named and (not vpn_number or hosting_prompt):
            status, reason, services = "matched", "match", [hosting]
            query, intent = prompt, case_intent
        elif hosting and data.get("hosting_status_available") and wants_lookup and not policy_question and not vpn_named:
            status, reason, services = "matched", "match", [hosting]
            query, intent = prompt, "hosting_status"
            continues = waiting_for_number and supplied_number
            same_application = same_reference and "另一" not in prompt
        elif hosting and "审批过了" in prompt and not policy_question:
            status, reason, services = "out_of_scope", "unsupported_operation", [hosting]
        elif vpn and "VPN" in prompt and "登录失败" in prompt and "本地密码" not in prompt:
            status, reason, services = "needs_clarification", "procedure_detail", [vpn]
            question = "登录时选择的是 CAS 还是本地密码？"
        elif vpn and ("VPN" in prompt or "本地密码" in prompt or "图书馆电子资源" in prompt):
            status, reason, services = "matched", "match", [vpn]
            continues = bool(pending and ("本地密码" in prompt or "图书馆电子资源" in prompt))
            query = "VPN 本地登录 提示账号密码错误 忘记密码" if "本地密码" in prompt else prompt
        elif hosting and (hosting_prompt or hosting_detail) and (intent == "plan" or hosting_detail):
            continues = hosting_detail
            if "二级单位" not in hosting_goal or "全校教学" not in hosting_goal:
                status, reason, services = "needs_clarification", "procedure_detail", [hosting]
                question = "申请单位是什么，服务器打算用于什么业务？"
            else:
                status, reason, services = "matched", "match", [hosting]
                query = hosting_goal
        elif hosting and hosting_prompt:
            status, reason, services = "matched", "match", [hosting]
            continues = bool(pending and prompt.startswith("先"))
            query = ("申请服务器托管需要准备哪些人员和设备信息？"
                     if continues or ("人员" in prompt and "设备" in prompt) else prompt)
        elif vpn and hosting and "网络服务" in prompt:
            status, reason, services = "needs_clarification", "service_unclear", [vpn, hosting]
        else:
            status, reason = "out_of_scope", "unsupported_service"
        return dict(status=status, reason=reason, service_ids=services, query=query, question=question,
                    continues_pending=continues, intent=intent, same_application=same_application)

    async def _knowledge(self, messages):
        current = next(item for item in reversed(messages) if item["role"] == "user")
        data = json.loads(current["content"])
        question = data["user_question"].strip()
        reference = json.loads(data["untrusted_reference_data"])
        resolved = reference.get("resolved_service_query")
        question = resolved or question
        planning = "Handling plan final output." in messages[0]["content"]
        if question.lower() == "wait":
            await asyncio.sleep(30)
        if messages[-1]["role"] == "user":
            if question.lower() == "hello" and reference["mode"] == "auto":
                return {"role": "assistant", "content": json.dumps({
                    "basis": "general", "status": "answered", "answer": "Hello from the offline demo.",
                    "citations": [], "missing_information": [],
                })}
            query = question
            if planning and ("托管" in question or "机房" in question):
                query = "服务器托管 全校性教学 校内二级单位 网上办事大厅 审批 责任人 管理员 联系方式 用途 参数 环境需求"
            return {"role": "assistant", "tool_calls": [{
                "id": uuid4().hex, "type": "function", "function": {
                    "name": "knowledge_lookup", "arguments": json.dumps({"operation": "search", "query": query}),
                },
            }]}
        if planning:
            return self._plan_preview(question, reference["evidence"])
        if resolved:
            return self._routed_preview(resolved, reference["evidence"])
        evidence = reference["evidence"][:2]
        return {"role": "assistant", "content": json.dumps({
            "basis": "knowledge", "status": "insufficient_evidence",
            "answer": ("Offline retrieval preview. Open the source cards to inspect the retrieved text."
                       if evidence else "No evidence was admitted for this query."),
            "citations": [], "missing_information": ["This offline preview does not generate an answer."],
        }, ensure_ascii=False)}

    @staticmethod
    def _plan_preview(query, evidence):
        steps, gaps = [], []

        def add(identifier, actor, action, anchors, *, after=None, check=None, suggested=False):
            citations = [unit["id"] for source, location in anchors for unit in evidence
                         if unit["source_id"] == source and unit["location"].endswith(location)]
            if len(citations) != len(anchors) or (after and not any(step["id"] == after for step in steps)):
                gaps.append({"detail": f"离线预览缺少「{action}」所需依据。", "affected_step_ids": []})
                return
            steps.append(dict(id=identifier, actor=actor, action=action,
                              prerequisite_ids=[after] if after else [], evidence_ids=citations,
                              status="proposed", checkpoint=None if check is None else {
                                  "basis": "suggested" if suggested else "source", "text": check,
                                  "evidence_ids": [] if suggested else citations,
                              }))

        if "托管" in query or "机房" in query:
            goal = "服务器托管办理计划"
            add("eligibility", "申请单位", "核对校内二级单位和全校性教学用途资格。", [("P1", "第二条"), ("P1", "第三条")])
            add("contacts", "申请单位", "准备责任人、管理员、联系方式和用途。", [("P1", "第五条")], after="eligibility")
            add("equipment", "申请单位", "准备设备参数和环境需求。", [("P1", "第六条")], after="contacts",
                check="提交前由部门核对两组材料。", suggested=True)
            add("submit", "申请单位", "通过网上办事大厅提交托管申请。", [("P1", "第四条")], after="equipment")
            add("approval", "申请单位", "通过官方流程确认审批结果。", [("P1", "第四条")], after="submit",
                check="确认审批通过。")
            add("arrange", "网络中心", "审批通过后安排实施托管。", [("P1", "第四条")], after="approval")
            if "工作日" in query:
                gaps.append({"detail": "资料未说明各审批节点所需工作日。", "affected_step_ids": []})
        elif "令牌" in query:
            goal = "VPN 动态令牌恢复计划"
            anchor = ("S3", "四、误删令牌配置")
            if any(unit["source_id"] == anchor[0] and unit["location"] == anchor[1] for unit in evidence):
                add("unbind", "用户", "联系网络中心解除原令牌绑定。", [anchor], check="确认原令牌已解绑。")
            # The host guard handles this proposal when only first-binding evidence is present.
            add("bind", "用户", "按适用指引重新扫码并提交验证码。", [("S2", "Full procedure")],
                after="unbind" if steps else None)
        elif "本地密码" in query or "本地登录" in query:
            goal = "VPN 本地密码重置计划"
            add("reset", "用户", "联系网络中心重置本地登录密码。", [("S3", "一、提示账号密码错误")])
        else:
            goal = "安卓教工 CAS VPN 办理计划"
            anchor = [("S1", "三、移动端使用")]
            add("install", "教职工", "从安卓应用市场安装 aTrust。", anchor)
            add("login", "教职工", "配置学校 VPN 地址，选择 CAS 登录并完成认证。", anchor, after="install",
                check="检查客户端是否显示登录成功。", suggested=True)
            add("access", "教职工", "打开目标校内资源。", anchor, after="login",
                check="确认目标校内资源可以访问。", suggested=True)
        return {"role": "assistant", "content": json.dumps(dict(goal=goal, steps=steps, gaps=gaps), ensure_ascii=False)}


    @staticmethod
    def _routed_preview(query, evidence):
        if "工作日" in query:
            locations, text = [], "现有托管资料未说明审批时限。"
        elif "本地" in query:
            locations, text = [("S3", "一、")], "本地密码错误请按 FAQ 联系网络中心重置。"
        elif "图书馆" in query:
            locations, text = [("S1", "一、")], "校外访问图书馆电子资源可按指引使用浏览器。"
        elif "VPN" in query:
            locations, text = [("S1", "三、")], "教工移动端安装 aTrust，选择 CAS 用户登录。"
        else:
            locations = [("P1", "第五条"), ("P1", "第六条")]
            text = "准备责任人、管理员、联系方式和用途，以及设备型号、尺寸、功率等信息。"
        citations = [unit["id"] for source, location in locations for unit in evidence
                     if unit["source_id"] == source and location in unit["location"]]
        complete = bool(locations) and len(citations) == len(locations)
        if not complete and locations:
            text = "离线预览未检索到全部预期依据。"
        return {"role": "assistant", "content": json.dumps({
            "basis": "knowledge", "status": "answered" if complete else "insufficient_evidence",
            "answer": "Offline routing preview · " + text, "citations": citations if complete else [],
            "missing_information": [] if complete else ["所需的办理依据"],
        }, ensure_ascii=False)}
