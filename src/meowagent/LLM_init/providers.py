"""Provider-independent model selection and per-run inference policy."""
from contextvars import ContextVar
from dataclasses import dataclass, field
from threading import Event, Lock
from typing import Literal
import os
import re

from langchain_core.callbacks import BaseCallbackHandler
from pydantic import BaseModel, Field, SecretStr
from .model_catalog import ModelLimits

Protocol = Literal["responses", "chat", "anthropic"]
Effort = Literal["auto", "none", "minimal", "low", "medium", "high", "xhigh", "max"]
ORDER = ("none", "minimal", "low", "medium", "high", "xhigh", "max")
DEEPSEEK_LEVELS = ["none", "low", "high", "max"]


class Selection(BaseModel):
    provider_id: str = Field(default="env", max_length=64)
    model_id: str = Field(default="", max_length=256)
    reasoning_effort: Effort = "high"
    multi_agent: bool = False
    child_effort: Effort | None = None
    max_calls: int = Field(default=100, ge=1, le=1000)
    max_children: int = Field(default=8, ge=1, le=64)
    token_limit: int | None = Field(default=None, ge=1, le=100_000_000)

    def validate_levels(self, levels):
        main = self.reasoning_effort
        child = (self.child_effort or main) if self.multi_agent else main
        if main not in levels or child not in levels:
            raise ValueError("该模型不支持选择的思考档位，请重新选择。")
        if levels.index(child) > levels.index(main):
            raise ValueError("子智能体思考强度不能高于主智能体。")
        return child


@dataclass(frozen=True)
class Endpoint:
    protocol: Protocol
    base_url: str
    model: str
    key: SecretStr = field(repr=False)
    limits: ModelLimits | None = None
    native_tool_search: bool = False

    def __post_init__(self):
        if self.native_tool_search and self.protocol == "chat":
            raise ValueError("Chat Completions 不支持原生工具按需加载。")

    def build(self, effort):
        opts = dict(api_key=self.key.get_secret_value(), base_url=self.base_url,
                    model=self.model, timeout=120, max_retries=0)
        if effort != "auto":
            opts["reasoning_effort"] = effort
        if self.protocol == "chat" and self.base_url in ("https://api.deepseek.com", "https://api.deepseek.com/v1"):
            from .deepseek_init import AgentChatDeepSeek
            return AgentChatDeepSeek(**opts, use_responses_api=False, stream_usage=True)
        if self.protocol == "anthropic":
            from langchain_anthropic import ChatAnthropic
            if effort == "none":
                opts.pop("reasoning_effort")
                opts["thinking"] = {"type": "disabled"}
            return ChatAnthropic(**opts)
        from langchain_openai import ChatOpenAI
        return ChatOpenAI(**opts, use_responses_api=self.protocol == "responses", stream_usage=True)


def environment():
    if not os.getenv("MEOW_MODEL"):
        return None
    protocol = os.getenv("MEOW_PROTOCOL", "responses")
    if protocol not in ("chat", "responses", "anthropic"):
        raise ValueError("MEOW_PROTOCOL 需要为 chat、responses 或 anthropic。")
    if not os.getenv("MEOW_BASE_URL") or not os.getenv("MEOW_API_KEY"):
        raise ValueError("请填写 MEOW_BASE_URL 和 MEOW_API_KEY。")
    return Endpoint(protocol, os.environ["MEOW_BASE_URL"].rstrip("/"), os.environ["MEOW_MODEL"],
                    SecretStr(os.environ["MEOW_API_KEY"]),
                    native_tool_search=os.getenv("MEOW_NATIVE_TOOL_SEARCH", "").lower() in {"1", "true"})


def profile(model, protocol):
    # Optional LangChain metadata. Unknown custom IDs must still work.
    try:
        if protocol == "anthropic":
            from langchain_anthropic.data._profiles import _PROFILES
        else:
            from langchain_openai.data._profiles import _PROFILES
        return _PROFILES.get(model, {})
    except ImportError:
        return {}


def model_info(row, protocol):
    model = row["id"]
    info = profile(model, protocol)
    levels = row.get("reasoning_effort_levels") or row.get("supported_reasoning_efforts")
    capabilities = row.get("capabilities")
    effort = capabilities.get("effort") if isinstance(capabilities, dict) else None
    if isinstance(effort, dict):
        levels = [k for k, v in effort.items() if isinstance(v, dict) and v.get("supported")]
    elif isinstance(row.get("effort"), dict):
        supported = row["effort"].get("supported_levels")
        if isinstance(supported, list):
            levels = ["none", *supported]
    if not isinstance(levels, (list, tuple)):
        levels = info.get("reasoning_effort_levels")
        if not levels and model.startswith("deepseek-flash"):
            levels = DEEPSEEK_LEVELS
    allowed = [level for level in ORDER if level in (levels or [])]
    if protocol == "anthropic" and not model.startswith("deepseek"):
        allowed = [v for v in allowed if v not in ("none", "minimal")]
    window = row.get("context_window") or row.get("max_input_tokens") or info.get("max_input_tokens")
    output = row.get("max_output_tokens") or info.get("max_output_tokens")
    return {"id": model, "model": model, "levels": allowed or ["auto"],
            "window": window if type(window) is int and window > 0 else None,
            "output": output if type(output) is int and output > 0 else None}


def catalog(rows, protocol, manual=()):
    models, latest = {}, {}
    for row in rows:
        if not isinstance(row, dict):
            continue
        name = row.get("id")
        if not isinstance(name, str) or not name.strip() or len(name) > 256:
            continue
        if profile(name, protocol).get("tool_calling") is False:
            continue
        if row.get("lifecycle") in ("deprecated", "retired") or re.search(
            r"embedding|transcribe|tts|realtime|moderation|image-|dall-e|audio|whisper", name
        ):
            continue
        models[name] = model_info(row, protocol)
        # Only resolve known, versioned families. Never sort arbitrary provider IDs.
        match = re.fullmatch(r"(claude-(?:sonnet|opus|haiku))-(\d+)(?:-(\d+))?(?:-(\d{8}))?", name)
        if match:
            family = match[1]
            version = tuple(int(v or 0) for v in match.groups()[1:])
        elif match := re.fullmatch(r"gpt-(\d+)(?:\.(\d+))?(-mini|-astra|-sol|-luna|-terra)?", name):
            family = "gpt" + (match[3] or "")
            version = (int(match[1]), int(match[2] or 0))
        else:
            continue
        if family not in latest or version > latest[family][0]:
            latest[family] = (version, name)
    for name in manual:
        models.setdefault(name, model_info({"id": name}, protocol))
    aliases = [dict(models[name], id=f"@{family}-latest") for family, (_, name) in latest.items()]
    rolling = [models.pop(name) for name in ("chat-latest", "deepseek-flash") if name in models]
    return rolling + sorted(aliases, key=lambda m: m["id"]) + list(models.values())


class RunBudget(BaseCallbackHandler):
    """Shared by all model calls in a turn. Usage is reported after each call."""
    raise_error = True
    run_inline = True

    def __init__(self, selection):
        self.lock = Lock()
        self.selection = selection
        self.calls = self.children = self.tokens = 0
        self.usage = {}

    def reserve_child(self):
        with self.lock:
            if not self.selection.multi_agent or self.children >= self.selection.max_children:
                raise ValueError("未开启多智能体或本轮子智能体数量已达上限。")
            self.children += 1

    def on_chat_model_start(self, serialized, messages, **kwargs):
        with self.lock:
            if self.calls >= self.selection.max_calls or (
                self.selection.token_limit and self.tokens >= self.selection.token_limit
            ):
                raise ValueError("本轮模型请求或 Token 预算已用完。")
            self.calls += 1

    def on_llm_end(self, response, *, run_id, **kwargs):
        for group in response.generations:
            for item in group:
                usage = getattr(getattr(item, "message", None), "usage_metadata", None)
                if usage:
                    with self.lock:
                        self.usage[str(run_id)] = usage
                        self.tokens += usage["input_tokens"] + usage["output_tokens"]


@dataclass(frozen=True)
class RunPolicy:
    endpoint: Endpoint | None
    child_effort: Effort
    budget: RunBudget
    cancelled: Event = field(default_factory=Event, compare=False)
    access_mode: str = "workspace"
    workspace: str | None = None


CURRENT: ContextVar[RunPolicy | None] = ContextVar("model_policy", default=None)
