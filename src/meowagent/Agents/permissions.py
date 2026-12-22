"""Classify Web tool calls before dispatch, including nested workflow steps."""

from pathlib import Path

from ..LLM_init.providers import CURRENT
from ..Tools.workspace import workspace_path


# MCP connections and elevation have their own independent approval channels.
DIRECT = frozenset("""
    read_file find_files search_text list_directory read_image skill load_workspace_dependencies lsp
    get_current_time get_system_info multiply math_compute sleep http_request
    job_output job_list job_cancel terminal_read terminal_list terminal_close terminal_signal
    user_terminal_list user_terminal_read context_search context_read cordis_inspect present
    todo_write create_goal get_goal update_goal team_task_create team_task_get team_task_list
    team_task_update ask_user_question exit_plan_mode schedule_create schedule_list schedule_view
    schedule_edit reminder_notify reminder_create reminder_list reminder_cancel list_session
    list_workspace session_search session_event_trace session_trace subagent subagent_fork
    list_subagent_models list_agents send_message wait_agent interrupt_agent ralph workflow
    mcp_connect mcp_connections mcp_list mcp_read_resource mcp_call elevated_tool_request
    elevated_job_output stagehand_navigate stagehand_observe stagehand_extract stagehand_act
    stagehand_screenshot stagehand_tabs
""".split())
WRITES = {"write_file", "edit_file", "str_replace_editor", "apply_patch"}


def approval_for(key, name, args):
    policy = CURRENT.get()
    mode = policy.access_mode if policy else "view"
    if mode == "full" or name in DIRECT:
        return None
    if name == "plugin_manager" and args.get("action") == "list":
        return None
    if name == "str_replace_editor" and args.get("command") == "view":
        return None

    root = Path(policy.workspace).resolve() if policy and policy.workspace else None
    target = None
    if name in WRITES:
        # apply_patch independently validates every target against its base directory.
        path = args.get("path", ".")
        if isinstance(path, str):
            target = workspace_path(path)
            if mode == "workspace" and root and target.is_relative_to(root):
                return None

    workdir = args.get("workdir", ".")
    return {
        "tool": name, "arguments": args, "mode": mode,
        "directory": str(workspace_path(workdir if isinstance(workdir, str) else ".")),
        "target": str(target) if target else None,
        "agent": key.partition(":agent-")[2] or None,
    }
