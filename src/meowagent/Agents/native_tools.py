"""Provider-hosted discovery. Local tool execution stays with LangChain."""
from langchain.agents.middleware import AgentMiddleware
from langchain_core.tools import BaseTool

# Keep the common repository editing loop usable without a search round trip.
CORE_TOOLS = frozenset({
    "list_directory", "find_files", "search_text", "read_file", "edit_file",
    "write_file", "execute_shell",
})


class NativeToolSearch(AgentMiddleware):
    def __init__(self, protocol):
        if protocol == "responses":
            self.search = {"type": "tool_search"}
        elif protocol == "anthropic":
            self.search = {"type": "tool_search_tool_bm25_20251119", "name": "tool_search_tool_bm25"}
        else:
            raise ValueError("当前协议不支持原生工具按需加载。")

    def definitions(self, tools):
        result = []
        deferred = False
        for tool in tools:
            if isinstance(tool, BaseTool) and tool.name not in CORE_TOOLS:
                # Never mutate tools shared by simultaneous runs or other accounts.
                extras = {**(tool.extras or {}), "defer_loading": True}
                tool = tool.model_copy(update={"extras": extras})
                deferred = True
            result.append(tool)
        if deferred:
            result.append(self.search.copy())
        return result

    def wrap_model_call(self, request, handler):
        return handler(request.override(tools=self.definitions(request.tools)))

    async def awrap_model_call(self, request, handler):
        return await handler(request.override(tools=self.definitions(request.tools)))
