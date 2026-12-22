"""The approval channel and privileged executor live outside the Agent process."""

import asyncio
from dataclasses import dataclass
from html import escape
import hmac
import json
import time
from typing import Annotated
from uuid import uuid4
from urllib.parse import urlsplit

from fastapi import FastAPI, Form, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import HTMLResponse, JSONResponse
from pydantic import BaseModel, Field
from starlette.middleware.trustedhost import TrustedHostMiddleware

from .operations import prepare


class Proposal(BaseModel):
    tool: str = Field(max_length=64)
    arguments: dict
    reason: str = Field(min_length=1, max_length=500)
    requester: str = Field(max_length=80)


@dataclass
class Approval:
    proposal: Proposal
    expires: float
    status: str = "pending"
    result: dict | None = None


def create_broker(worker_key, auth, origin, executor, *, require_grant=True):
    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=list({"localhost", "127.0.0.1", urlsplit(origin).hostname}))
    requests: dict[str, Approval] = {}

    @app.exception_handler(RequestValidationError)
    async def invalid_request(request, error):
        return JSONResponse({"detail": "请求格式无效。"}, status_code=422)

    def staff_only(request: Request):
        if not hmac.compare_digest(request.headers.get("Authorization", ""), "Bearer " + worker_key):
            raise HTTPException(403, "未授权的执行进程。")

    if require_grant:
        from .identity import install_identity
        install_identity(app, auth, staff_only)

    def lookup(request_id):
        item = requests.get(request_id)
        if item is None:
            raise HTTPException(404, "申请不存在。")
        if item.status == "pending" and item.expires <= time.monotonic():
            item.status = "expired"
        return item

    @app.middleware("http")
    async def protect(request, call_next):
        response = await call_next(request)
        response.headers.update({
            "Cache-Control": "no-store", "X-Frame-Options": "DENY",
            "Referrer-Policy": "same-origin", "X-Content-Type-Options": "nosniff",
            "Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'; form-action 'self'; frame-ancestors 'none'; base-uri 'none'",
        })
        return response

    @app.post("/internal/requests", status_code=201)
    async def submit(payload: Proposal, request: Request):
        staff_only(request)
        if require_grant and not auth.can_elevate(payload.requester):
            raise HTTPException(403, "当前账户没有提权资格。")
        if len(json.dumps(payload.arguments, ensure_ascii=False)) > 48000:
            raise HTTPException(422, "提权参数超过长度限制。")
        try:
            arguments = prepare(payload.tool, payload.arguments)
        except ValueError:
            raise HTTPException(422, "提权参数无效。请检查工具、绝对路径和版本或超时参数。") from None
        for key in list(requests):
            item = requests[key]
            if item.status != "running" and item.expires + 300 < time.monotonic():
                del requests[key]
        if len(requests) >= 64:
            raise HTTPException(429, "提权申请过多。")
        request_id = uuid4().hex
        requests[request_id] = Approval(payload.model_copy(update={"arguments": arguments}), time.monotonic() + 120)
        return {"id": request_id, "arguments": arguments}

    @app.get("/internal/requests/{request_id}")
    async def status(request_id: str, request: Request):
        staff_only(request)
        item = lookup(request_id)
        return {"status": item.status, "result": item.result}

    @app.delete("/internal/requests/{request_id}")
    async def cancel(request_id: str, request: Request):
        staff_only(request)
        item = lookup(request_id)
        if item.status == "pending":
            item.status = "cancelled"
        return {"status": item.status}

    # This page is served from the isolated approval origin, without workbench assets.
    styles = """
    :root {color-scheme:light;--base:#f7f5ef;--ink:#1a1915;--panel:#fffdf9cc;--line:#17171a24;
           --field:#ffffff85;--accent:#af4814;--on-accent:white;--glow:#e9ad823d}
    @media(prefers-color-scheme:dark){
      :root {color-scheme:dark;--base:#121214;--ink:#f2f2f3;--panel:#222226b8;--line:#ffffff24;
             --field:#10101480;--accent:#ed9964;--on-accent:#111113;--glow:#d9875529}
    }
    * {box-sizing:border-box}
    body {margin:0;min-height:100vh;padding:clamp(1rem,5vw,4rem);display:grid;place-items:center;
          font:15px/1.6 system-ui,sans-serif;color:var(--ink);
          background:radial-gradient(ellipse at 23% 20%,var(--glow),transparent 52%),
                     radial-gradient(ellipse at 85% 80%,#6582ba28,transparent 48%),var(--base)}
    main {width:min(100%,44rem);min-width:0;border:1px solid var(--line);border-radius:18px;
          padding:clamp(1rem,4vw,2rem);background:var(--panel);backdrop-filter:blur(26px) saturate(145%);
          box-shadow:inset 0 1px #ffffff20,0 16px 48px #0002}
    small {font:600 13px monospace;color:var(--accent)}
    h1 {font-size:1.25rem;margin:.5rem 0}
    pre,input,button {border:1px solid var(--line);border-radius:10px;background:var(--field);color:inherit}
    pre {padding:1rem;white-space:pre-wrap;overflow-wrap:anywhere;max-height:44vh;overflow:auto}
    button,input {font:inherit;padding:.55rem .9rem}
    input {display:block;width:100%;margin:.4rem 0 1.2rem}
    button {cursor:pointer}
    button[value=approve] {float:right;background:var(--accent);color:var(--on-accent)}
    """
    def page(title, content, status_code=200):
        return HTMLResponse(f"""<!doctype html><html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>{title}</title>
<style>{styles}</style></head><body><main><small>MeowAgent</small>
<h1>{title}</h1>{content}</main></body></html>""", status_code=status_code)

    @app.get("/approve/{request_id}", response_class=HTMLResponse)
    async def review(request_id: str):
        item = lookup(request_id)
        if item.status != "pending":
            return page("申请已处理", "<p>请回到工作台查看进度。</p>")
        details = escape(json.dumps(item.proposal.model_dump(), ensure_ascii=False, indent=2))
        return page("批准一次提权操作", f"""
<pre>{details}</pre>
<form method="post">
<label>MeowAgent 用户名<input name="username" autocomplete="username" maxlength="32" required></label>
<label>MeowAgent 密码<input name="password" type="password" autocomplete="current-password" maxlength="128" required></label>
<button name="decision" value="deny">拒绝</button>
<button name="decision" value="approve">批准并执行</button>
</form>""")

    @app.post("/approve/{request_id}", response_class=HTMLResponse)
    async def decide(
        request_id: str, request: Request, username: Annotated[str, Form(max_length=32)],
        password: Annotated[str, Form(max_length=128)],
        decision: Annotated[str, Form(max_length=8)],
    ):
        if request.headers.get("Origin") != origin:
            return page("审批来源无效", "", status_code=403)
        item = lookup(request_id)
        if item.status != "pending":
            return page("申请已处理或过期。", "<p>请回到工作台查看进度。</p>", status_code=409)
        try:
            valid = await asyncio.to_thread(auth.verify_approver, item.proposal.requester, username, password, require_grant)
        except HTTPException as exc:
            return page("尝试过于频繁", "<p>请稍后重试。</p>", status_code=exc.status_code)
        if not valid:
            return page("身份验证失败", "<p>请使用发起申请的 MeowAgent 账户。</p>", status_code=403)
        item = lookup(request_id)
        if item.status != "pending":
            return page("申请已处理或过期。", "<p>请回到工作台查看进度。</p>", status_code=409)
        if decision == "deny":
            item.status = "denied"
            return page("已拒绝申请", "<p>可以关闭此页。</p>")
        if decision != "approve":
            raise HTTPException(422, "无效的审批决定。")
        item.status = "running"
        try:
            item.result = await asyncio.to_thread(
                executor, item.proposal.tool, item.proposal.arguments, request_id,
            )
            item.status = "completed"
        except Exception:
            item.status = "failed"
            item.result = {"ok": False, "error": "提权助手执行失败。"}
        return page("申请执行完毕", "<p>请回到工作台查看结果。</p>")

    return app
