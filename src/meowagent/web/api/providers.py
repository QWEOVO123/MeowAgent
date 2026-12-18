"""Account-scoped API connections. Never serialize stored credentials."""
import json
import os
import time
from threading import Lock
from urllib.parse import urlsplit

from cryptography.fernet import Fernet, InvalidToken
from fastapi import APIRouter, Depends, HTTPException, Request
import httpx
from pydantic import BaseModel, Field, SecretStr
from sqlalchemy import select

from ...LLM_init.model_catalog import ModelLimits
from ...LLM_init.providers import (
    DEEPSEEK_LEVELS, Endpoint, Protocol, RunBudget, RunPolicy, catalog, environment, model_info,
)
from ..dependencies import authenticated, authorized_write
from ..models import ModelProvider

router = APIRouter(prefix="/providers", tags=["providers"])
_key_lock = Lock()


def cipher(settings):
    path = settings.data_dir / "providers.key"
    with _key_lock:
        if not path.exists():
            with os.fdopen(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "wb") as file:
                file.write(Fernet.generate_key())
        return Fernet(path.read_bytes())


def secret(settings, row):
    try:
        return SecretStr(cipher(settings).decrypt(row.encrypted_key.encode()).decode())
    except InvalidToken:
        raise HTTPException(409, "无法读取供应商密钥，请重新填写。") from None


class Draft(BaseModel):
    id: str | None = None
    name: str = Field(min_length=1, max_length=80)
    protocol: Protocol
    base_url: str = Field(max_length=1024)
    api_key: SecretStr = Field(default=SecretStr(""), max_length=4096)
    manual: list[str] = Field(default_factory=list, max_length=128)
    manual_only: bool = False
    native_tool_search: bool = False


def owned(db, user, provider):
    row = db.get(ModelProvider, provider)
    if not row or row.user_id != user:
        raise HTTPException(404, "供应商不存在，请重新选择。")
    return row


def public(row):
    return dict(id=row.id, name=row.name, protocol=row.protocol, base_url=row.base_url,
                native_tool_search=row.native_tool_search,
                models=json.loads(row.models), manual=json.loads(row.manual))


def fetch(base, protocol, key):
    headers = {"Authorization": f"Bearer {key}"}
    if protocol == "anthropic":
        headers = {"x-api-key": key, "anthropic-version": "2023-06-01"}
        if not base.endswith("/v1"):
            base += "/v1"
    rows, params = [], {}
    try:
        with httpx.Client(timeout=8, follow_redirects=False) as client:
            for _ in range(10):
                response = client.get(base + "/models", headers=headers, params=params)
                if response.status_code == 401:
                    raise HTTPException(422, "供应商拒绝了 API Key，请核对密钥和地址。")
                response.raise_for_status()
                data = response.json()
                if not isinstance(data, dict) or not isinstance(data.get("data"), list):
                    raise ValueError
                rows.extend(data["data"])
                if protocol != "anthropic" or not data.get("has_more") or not data.get("last_id"):
                    break
                params = {"after_id": data["last_id"]}
    except (httpx.HTTPError, ValueError, UnicodeError, httpx.InvalidURL):
        raise HTTPException(424, "无法获取模型列表，请检查地址、权限或手动输入模型 ID。") from None
    return rows


def refresh(db, settings, row, *, background=False):
    try:
        models = catalog(fetch(row.base_url, row.protocol, secret(settings, row).get_secret_value()),
                         row.protocol, json.loads(row.manual))
        if not models:
            raise HTTPException(424, "未发现可用模型，请手动输入模型 ID。")
        row.models = json.dumps(models)
    except HTTPException:
        if not background:
            raise
    row.refreshed = time.time()


@router.get("")
def providers(request: Request, context=Depends(authenticated)):
    items = []
    try:
        env = environment()
    except ValueError:
        env = None
    if env or (not os.getenv("MEOW_MODEL") and os.getenv("DEEPSEEK_API_KEY")):
        model = env.model if env else os.getenv("DEEPSEEK_MODEL", "deepseek-flash")
        protocol = env.protocol if env else "chat"
        info = model_info({"id": model}, protocol)
        if not env:
            info["levels"] = DEEPSEEK_LEVELS
        info["attachments"] = not env and model == "deepseek-flash"
        items.append(dict(id="env", name="服务器配置", protocol=protocol, base_url="", models=[info], manual=[],
                          native_tool_search=bool(env and env.native_tool_search)))
    with request.app.state.database.session() as db:
        items.extend(public(row) for row in db.scalars(select(ModelProvider).where(
            ModelProvider.user_id == context.user_id)))
    return items


@router.post("")
def save_provider(draft: Draft, request: Request, context=Depends(authorized_write)):
    if draft.native_tool_search and draft.protocol == "chat":
        raise HTTPException(422, "Chat Completions 不支持原生工具按需加载。")
    base = draft.base_url.strip().rstrip("/")
    try:
        url = urlsplit(base)
        if (not url.hostname or url.username is not None or url.query or url.fragment
                or "\\" in base or (url.scheme != "https" and not (
                    url.scheme == "http" and url.hostname in ("localhost", "127.0.0.1", "::1")))):
            raise ValueError
        _ = url.port
    except ValueError:
        raise HTTPException(422, "请填写 HTTPS API 基础地址，本机服务可使用 HTTP。") from None
    if draft.protocol == "anthropic" and base.endswith("/v1"):
        base = base[:-3]
    manual = list(dict.fromkeys(m.strip() for m in draft.manual if m.strip()))
    if any(len(m) > 256 or m.startswith("@") for m in manual) or not draft.name.strip():
        raise HTTPException(422, "请检查名称和模型 ID。")
    settings = request.app.state.settings
    with request.app.state.database.session() as db:
        row = owned(db, context.user_id, draft.id) if draft.id else ModelProvider(user_id=context.user_id)
        token = draft.api_key.get_secret_value().strip()
        same = row.base_url == base and row.protocol == draft.protocol
        if not token:
            if not same:
                raise HTTPException(422, "新增或更改地址、协议时，请输入 API Key。")
            token = secret(settings, row).get_secret_value()
        row.native_tool_search = draft.native_tool_search
        if same and not draft.api_key.get_secret_value() and manual == json.loads(row.manual):
            row.name = draft.name.strip()
            return public(row)
        if draft.manual_only:
            models = catalog([], draft.protocol, manual)
            if same and not draft.api_key.get_secret_value():
                old = json.loads(row.manual)
                models.extend(m for m in json.loads(row.models) if m["id"] not in old + manual)
        else:
            models = catalog(fetch(base, draft.protocol, token), draft.protocol, manual)
        if not models:
            raise HTTPException(424, "模型列表为空，请手动输入模型 ID。")
        row.name, row.protocol, row.base_url = draft.name.strip(), draft.protocol, base
        row.models, row.manual = json.dumps(models), json.dumps(manual)
        row.encrypted_key = cipher(settings).encrypt(token.encode()).decode()
        row.refreshed = time.time()
        db.add(row)
        db.flush()
        return public(row)


@router.post("/{provider}/refresh")
def refresh_provider(provider: str, request: Request, context=Depends(authorized_write)):
    with request.app.state.database.session() as db:
        row = owned(db, context.user_id, provider)
        refresh(db, request.app.state.settings, row)
        return public(row)


@router.delete("/{provider}")
def remove_provider(provider: str, request: Request, context=Depends(authorized_write)):
    with request.app.state.database.session() as db:
        db.delete(owned(db, context.user_id, provider))
    return {"ok": True}


def resolve(database, settings, user, selection):
    endpoint = None
    if selection.provider_id == "env":
        try:
            endpoint = environment()
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from None
        name = endpoint.model if endpoint else os.getenv("DEEPSEEK_MODEL", "deepseek-flash")
        levels = model_info({"id": name}, endpoint.protocol)["levels"] if endpoint else DEEPSEEK_LEVELS
        if selection.model_id and selection.model_id != name:
            raise HTTPException(422, "服务器模型已变更，请重新选择。")
    else:
        with database.session() as db:
            row = owned(db, user, selection.provider_id)
            if time.time() - row.refreshed >= 86400 and selection.model_id.startswith("@"):
                refresh(db, settings, row, background=True)
            model = next((m for m in json.loads(row.models) if m["id"] == selection.model_id), None)
            if not model:
                raise HTTPException(422, "模型不可用，请重新选择。")
            limits = ModelLimits(model["window"], model["output"]) if model["window"] else None
            endpoint = Endpoint(row.protocol, row.base_url, model["model"], secret(settings, row), limits,
                                native_tool_search=row.native_tool_search)
            levels = model["levels"]
    try:
        child = selection.validate_levels(levels)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from None
    return RunPolicy(endpoint, child, RunBudget(selection))
