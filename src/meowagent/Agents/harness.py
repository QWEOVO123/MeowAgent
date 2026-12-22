"""Compose built-in tools and manage their per-host resources."""

from pathlib import Path

from langchain.agents.middleware import AgentMiddleware
from langchain.tools import ToolRuntime, tool
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
from langgraph.config import get_config
from sqlalchemy import select

from ..LLM_init.providers import CURRENT
from ..Tools.browser_tools import BrowserSessions, browser_tools
from ..Tools.delegation import Delegation, delegation_tools
from ..Tools.integration_tools import lsp_tool, plugin_tools
from ..Tools.jobs import JOBS
from ..Tools.local_harness import LOCAL_HARNESS_TOOLS
from ..Tools.mcp_tools import mcp_tools
from ..Tools.planning_tools import Questions, planning_tools
from ..Tools.reminder_tools import reminder_tools
from ..Tools.session_tools import session_tools
from ..Tools.terminal_tools import Terminals, terminal_tools
from ..Tools.workflow_tools import workflow_tools
from ..Tools.workspace import WORKSPACE
from ..Tools.workspace_tools import Downloads, workspace_tools
from ..web.models import HarnessRecord
from .permissions import approval_for
from .harness_store import HarnessStore, thread_key


MCP_ACTIONS = {"mcp_connections", "mcp_list", "mcp_read_resource", "mcp_call"}
PRIMARY_TOOLS = {
    "subagent", "subagent_fork", "ralph", "session_send_message", "schedule_create", "schedule_edit",
    "reminder_notify", "reminder_create", "reminder_cancel", "mcp_connect",
    "elevated_tool_request", "elevated_job_output", *MCP_ACTIONS,
}


class ToolWorkspace(AgentMiddleware):
    def __init__(self, harness):
        self.harness = harness

    def _cwd(self, request):
        current = self.harness.store.read(thread_key(request.runtime), "worktree")
        return Path(current["path"]) if current else WORKSPACE.get()

    def _model_tools(self, request):
        key = get_config().get("configurable", {}).get("thread_id", "")
        # Provider-specific response IDs, thinking signatures and tool blocks cannot
        # be replayed to another API. Keep the current tool loop intact.
        messages = list(request.messages)
        boundary = next((i for i in reversed(range(len(messages)))
                         if isinstance(messages[i], HumanMessage)), 0)
        policy = CURRENT.get()
        for i in range(boundary):
            msg = messages[i]
            if isinstance(msg, AIMessage) and (isinstance(msg.content, list) or (policy and policy.endpoint)):
                messages[i] = AIMessage(content=msg.text, tool_calls=msg.tool_calls, id=msg.id)
        return request.override(messages=messages, tools=self.harness.available_tools(key, request.tools))

    def wrap_model_call(self, request, handler):
        return handler(self._model_tools(request))

    async def awrap_model_call(self, request, handler):
        return await handler(self._model_tools(request))

    def _check_call(self, request):
        name = request.tool_call["name"]
        key = thread_key(request.runtime)
        if not self.harness.tool_access:
            return
        disabled = self.harness.tool_access.disabled(key.split(":", 1)[0])
        target = request.tool_call.get("args", {}).get("tool_name") if name == "elevated_tool_request" else None
        if name in disabled or (isinstance(target, str) and target in disabled):
            return ToolMessage(
                content='{"ok":false,"error":"该工具已在网页设置中关闭。"}',
                tool_call_id=request.tool_call["id"], name=name, status="error",
            )

    def _approval(self, request):
        if self.harness.tool_access:
            call = request.tool_call
            return approval_for(thread_key(request.runtime), call["name"], call.get("args", {}))

    @staticmethod
    def _denied(request):
        call = request.tool_call
        return ToolMessage(content='{"ok":false,"error":"未获得用户批准，操作未执行。请勿自动重试。"}',
                           tool_call_id=call["id"], name=call["name"], status="error")

    def wrap_tool_call(self, request, handler):
        if blocked := self._check_call(request):
            return blocked
        token = WORKSPACE.set(self._cwd(request))
        try:
            if operation := self._approval(request):
                if not self.harness.tool_access.authorize_sync(thread_key(request.runtime), operation):
                    return self._denied(request)
                if blocked := self._check_call(request):
                    return blocked
            return handler(request)
        finally:
            WORKSPACE.reset(token)

    async def awrap_tool_call(self, request, handler):
        if blocked := self._check_call(request):
            return blocked
        token = WORKSPACE.set(self._cwd(request))
        try:
            if operation := self._approval(request):
                if not await self.harness.tool_access.authorize(thread_key(request.runtime), operation):
                    return self._denied(request)
                if blocked := self._check_call(request):
                    return blocked
            return await handler(request)
        finally:
            WORKSPACE.reset(token)


class Harness:
    def __init__(self, database, settings, archive, *, web=False, dispatch=None, model_catalog=None, reminders=None, tool_access=None, elevation=None):
        self.settings = settings
        self.archive = archive
        self.model_catalog = model_catalog
        self.store = HarnessStore(database, web=web)
        self.tool_access = tool_access
        self.middleware = ToolWorkspace(self)
        self.questions = Questions(web=web)
        self.downloads = Downloads(self.store, settings.data_dir)
        self.terminals = Terminals()
        self.browser = BrowserSessions(channel=settings.browser_channel, allow_local=settings.browser_allow_local)
        self.delegation = Delegation(self._child)
        self.base_tools = []
        delegates = delegation_tools(self.delegation)
        self.delegation_names = {item.name for item in delegates}
        self.tools = [
            *LOCAL_HARNESS_TOOLS,
            *planning_tools(self.store, self.questions, enable_schedule=web),
            *(reminder_tools(reminders) if reminders is not None else ()),
            *workspace_tools(self.store, self.downloads),
            *session_tools(self.store, archive, dispatch),
            *delegates,
            *terminal_tools(self.terminals),
            *browser_tools(self.browser),
            lsp_tool(settings.lsp_servers),
            *(mcp_tools(tool_access) if tool_access else ()),
            *(plugin_tools(self.store, settings.plugin_modules) if tool_access else ()),
            *(elevation.tools() if elevation else ()),
            *workflow_tools(self.catalog, self.approve_step),
            self.inspect_tool(),
        ]

    def available_tools(self, key, items):
        policy = CURRENT.get()
        if policy and not policy.budget.selection.multi_agent:
            items = [t for t in items if t.name not in self.delegation_names]
        names = {item.name for item in items}
        owner = key.split(":", 1)[0]
        disabled = self.tool_access.disabled(owner) if self.tool_access else set()
        connected = bool(self.tool_access and names & MCP_ACTIONS and
                         any(row["available"] and row["enabled"] for row in self.tool_access.connections(owner)))
        return [
            item for item in items
            if item.name not in disabled
            and (connected or item.name not in MCP_ACTIONS)
            and (":agent-" not in key or item.name not in PRIMARY_TOOLS)
        ]

    def approve_step(self, runtime, name, arguments):
        key = thread_key(runtime)
        if self.tool_access and (operation := approval_for(key, name, arguments)):
            if not self.tool_access.authorize_sync(key, operation):
                raise ValueError("该步骤未获得批准，操作未执行。")

    def catalog(self, runtime):
        return self.available_tools(thread_key(runtime), [*self.base_tools, *self.tools])

    def _child(self, effort, checkpointer):
        from .core import init_agent
        return init_agent(
            probe=False, reasoning_effort=effort, checkpointer=checkpointer, archive=self.archive, harness=self,
            context_token_budget=self.settings.context_token_budget, context_keep_tokens=self.settings.context_keep_tokens,
            model_catalog=self.model_catalog, delegated=True,
        )

    def inspect_tool(self):
        @tool
        def cordis_inspect(runtime: ToolRuntime, tool_name: str | None = None) -> dict:
            """列出当前会话可用的工具。指定 tool_name 时返回该工具的说明和参数定义。"""
            items = self.catalog(runtime)
            if tool_name is None:
                return {"ok": True, "tools": [item.name for item in items]}
            for item in items:
                if item.name == tool_name:
                    return {"ok": True, "name": item.name, "description": item.description, "schema": item.tool_call_schema.model_json_schema()}
            return {"ok": False, "error": "找不到工具。"}
        return cordis_inspect

    def schedules(self):
        # Each user may have multiple sessions, so scan across scoped rows in the scheduler only.
        import json
        with self.store.database.session() as db:
            items = db.scalars(select(HarnessRecord).where(HarnessRecord.kind == "schedule"))
            return [(row.thread_id, json.loads(row.data)) for row in items]

    def close(self, owner=None):
        self.delegation.stop(owner)
        if owner is not None:
            self.questions.cancel(owner)
        self.terminals.close(owner, include_owned=True)
        self.browser.close(owner)
        if owner is None:
            JOBS.close()
