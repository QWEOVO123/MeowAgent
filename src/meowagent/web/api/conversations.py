import asyncio
from pathlib import Path

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Request

from ...Tools.jobs import JOBS
from ..dependencies import authenticated, authorized_write
from ..schemas import AccessInput, CreateConversationInput, ConversationOutput, TitleInput, WorkspaceInput
from ..services.workspaces import directory
from ..security import AuthContext

router = APIRouter(prefix="/conversations", tags=["conversations"])


@router.get("")
def list_conversations(request: Request, context: AuthContext = Depends(authenticated)):
    return request.app.state.conversations.list(context.user_id)


@router.post("", status_code=201)
async def create(request: Request, payload: CreateConversationInput | None = None, context: AuthContext = Depends(authorized_write)):
    workspace = await asyncio.to_thread(directory, payload.workspace) if payload and payload.workspace else Path.cwd()
    item = await asyncio.to_thread(request.app.state.conversations.create, context.user_id, str(workspace),
                                   payload.access_mode if payload else "workspace")
    request.app.state.realtime.publish(context.user_id, {"type": "conversation.changed", "conversation": item.model_dump()})
    return item


@router.put("/{conversation_id}/access")
async def change_access(conversation_id: str, payload: AccessInput, request: Request,
                        context: AuthContext = Depends(authorized_write)):
    state = request.app.state
    async with state.runtime.guard:
        with state.database.session() as db:
            conversation = state.conversations.owned(db, context.user_id, conversation_id)
            children = state.runtime.harness.delegation.list(f"{context.user_id}:{conversation_id}")
            if conversation_id in state.runtime.active or any(child["status"] == "running" for child in children):
                raise HTTPException(409, "请等任务结束后再切换权限。")
            conversation.access_mode = payload.access_mode
            item = ConversationOutput.model_validate(conversation)
        state.realtime.publish(context.user_id, {"type": "conversation.changed", "conversation": item.model_dump()})
    return item


@router.put("/{conversation_id}/workspace")
async def change_workspace(conversation_id: str, payload: WorkspaceInput, request: Request,
                           context: AuthContext = Depends(authorized_write)):
    state = request.app.state
    workspace = await asyncio.to_thread(directory, payload.workspace)
    async with state.runtime.guard:
        with state.database.session() as db:
            conversation = state.conversations.owned(db, context.user_id, conversation_id)
            if conversation_id in state.runtime.active:
                raise HTTPException(409, "请等任务结束后再切换工作区。")
            if state.runtime.harness.store.read(f"{context.user_id}:{conversation_id}", "worktree"):
                raise HTTPException(409, "请先让智能体退出当前 Git worktree。")
            conversation.workspace = str(workspace)
            item = ConversationOutput.model_validate(conversation)
        state.realtime.publish(context.user_id, {"type": "conversation.changed", "conversation": item.model_dump()})
    return item


@router.get("/{conversation_id}")
async def detail(conversation_id: str, request: Request, context: AuthContext = Depends(authenticated)):
    result = await asyncio.to_thread(request.app.state.conversations.detail, context.user_id, conversation_id)
    return request.app.state.runtime.live_detail(conversation_id, result)


@router.patch("/{conversation_id}")
async def rename(conversation_id: str, payload: TitleInput, request: Request, context: AuthContext = Depends(authorized_write)):
    item = await asyncio.to_thread(request.app.state.conversations.rename, context.user_id, conversation_id, payload.title)
    request.app.state.realtime.publish(context.user_id, {"type": "conversation.changed", "conversation": item.model_dump()})
    return item


@router.delete("/{conversation_id}")
async def delete(conversation_id: str, request: Request, background: BackgroundTasks, context: AuthContext = Depends(authorized_write)):
    runtime = request.app.state.runtime
    async with runtime.guard:
        with request.app.state.database.session() as db:
            request.app.state.conversations.owned(db, context.user_id, conversation_id)
        if conversation_id in runtime.active:
            raise HTTPException(409, "请先停止这个会话中的任务。")
        thread_id = f"{context.user_id}:{conversation_id}"
        if runtime.harness:
            await asyncio.to_thread(runtime.harness.close, thread_id)
            await asyncio.to_thread(runtime.harness.downloads.clean, thread_id)
        attachments = request.app.state.attachments
        remote_ids = await asyncio.to_thread(attachments.delete_conversation, context.user_id, conversation_id)
        background.add_task(attachments.delete_remote, remote_ids)
        await asyncio.to_thread(JOBS.close, thread_id)
        await runtime.checkpointer.adelete_thread(thread_id)
        request.app.state.realtime.publish(context.user_id, {"type": "conversation.deleted", "conversation_id": conversation_id})
    return {"ok": True}
