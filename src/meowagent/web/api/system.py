import platform
from pathlib import Path

from fastapi import APIRouter, Depends, Request

from ...Agents.context_archive import context_tools
from ...Tools import TOOLS
from ..dependencies import authenticated
from .providers import providers

router = APIRouter(tags=["system"])


@router.get("/health")
def health():
    return {"status": "ok"}


@router.get("/system")
def system(request: Request, context=Depends(authenticated)):
    runtime = request.app.state.runtime
    configured = providers(request, context)
    tools = [*TOOLS, *context_tools(runtime.archive)]
    tools.extend(runtime.harness.available_tools(context.user_id, runtime.harness.tools))
    return {
        "platform": f"{platform.system()} {platform.release()}",
        "python": platform.python_version(), "workspace": str(Path.cwd()),
        "model": configured[0]["models"][0]["model"] if configured else "未配置",
        "model_configured": bool(configured),
        "transport": "HTTP / SSE / WebSocket", "elevation_enabled": request.app.state.elevation is not None,
        "tools": [{"name": item.name, "description": item.description.splitlines()[0]} for item in tools],
    }
