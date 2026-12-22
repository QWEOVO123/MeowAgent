"""Authenticated controls for MCP approvals and tool preferences."""

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field, StrictBool

from ...Agents.context_archive import context_tools
from ...Tools import TOOLS
from ..dependencies import authenticated, authorized_write


router = APIRouter(prefix="/tool-access", tags=["tool-access"])


class ConnectInput(BaseModel):
    url: str | None = Field(default=None, max_length=2048)
    configured_server: str | None = Field(default=None, max_length=120)


class ApprovalInput(BaseModel):
    approve: StrictBool


class SwitchInput(BaseModel):
    enabled: StrictBool


def connection_response(result):
    if not result["ok"]:
        raise HTTPException(422, result["error"])
    return result


def catalog(request):
    runtime = request.app.state.runtime
    return [*TOOLS, *context_tools(runtime.archive), *runtime.harness.tools]


@router.get("")
async def snapshot(request: Request, context=Depends(authenticated)):
    settings = request.app.state.tool_access.snapshot(context.user_id)
    settings["tools"] = [{"name": t.name, "description": t.description.splitlines()[0]} for t in catalog(request)]
    elevation = request.app.state.elevation
    return {**settings, "elevation_requests": elevation.requests(context.user_id) if elevation else []}


@router.post("/connections")
async def connect(payload: ConnectInput, request: Request, context=Depends(authorized_write)):
    access = request.app.state.tool_access
    try:
        endpoint = access.endpoint(payload.url, payload.configured_server)
    except ValueError as error:
        raise HTTPException(422, str(error)) from error
    return connection_response(await access.connect(context.user_id, endpoint))


@router.delete("/connections/{server_id}")
async def disconnect(server_id: str, request: Request, context=Depends(authorized_write)):
    if not request.app.state.tool_access.disconnect(context.user_id, server_id):
        raise HTTPException(404, "没有找到该 MCP 连接。")
    return {"ok": True}


@router.post("/approvals/{request_id}")
async def decide(request_id: str, payload: ApprovalInput, request: Request, context=Depends(authorized_write)):
    result = await request.app.state.tool_access.decide(context.user_id, request_id, payload.approve)
    if result is None:
        raise HTTPException(404, "该操作申请已处理或已过期。")
    return connection_response(result)


@router.put("/tools/{name}")
async def switch_tool(name: str, payload: SwitchInput, request: Request, context=Depends(authorized_write)):
    if not any(tool.name == name for tool in catalog(request)):
        raise HTTPException(404, "没有找到该工具。")
    request.app.state.tool_access.set_tool(context.user_id, name, payload.enabled)
    return {"ok": True}


@router.put("/connections/{server_id}")
async def switch_server(server_id: str, payload: SwitchInput, request: Request, context=Depends(authorized_write)):
    if not request.app.state.tool_access.set_server(context.user_id, server_id, payload.enabled):
        raise HTTPException(404, "没有找到该 MCP 连接。")
    return {"ok": True}
