import json
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from ..LLM_init.providers import Selection


class AppearanceInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    theme: Literal["light", "dark"]
    accent: str = Field(pattern=r"^#[0-9a-fA-F]{6}$")


class TotpSetup(BaseModel):
    password: str = Field(min_length=1, max_length=128)


class TotpChange(TotpSetup):
    code: str = Field(pattern=r"^[0-9]{6}$")
    enrollment: str | None = Field(default=None, max_length=1024)


class LoginInput(BaseModel):
    code: str | None = Field(default=None, pattern=r"^[0-9]{6}$")
    username: str = Field(min_length=1, max_length=32)
    password: str = Field(min_length=1, max_length=128)


class PasswordInput(BaseModel):
    current_password: str = Field(min_length=1, max_length=128)
    new_password: str = Field(min_length=12, max_length=128)


class CredentialsInput(BaseModel):
    current_username: str = Field(min_length=1, max_length=32)
    current_password: str = Field(min_length=1, max_length=128)
    new_username: str = Field(min_length=3, max_length=32, pattern=r"^[A-Za-z0-9_.-]+$")
    new_password: str | None = Field(default=None, min_length=12, max_length=128)


AccessMode = Literal["view", "workspace", "full"]


class AccessInput(BaseModel):
    access_mode: AccessMode = "workspace"


class CreateConversationInput(AccessInput):
    workspace: str | None = Field(default=None, min_length=1, max_length=32768)


class WorkspaceInput(BaseModel):
    workspace: str = Field(min_length=1, max_length=32768)


class TitleInput(BaseModel):
    title: str = Field(min_length=1, max_length=80)


class RunInput(Selection):
    content: str = Field(default="", max_length=8000)
    attachment_ids: list[UUID] = Field(default_factory=list, max_length=4)


class ConversationOutput(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    title: str
    access_mode: AccessMode = "workspace"
    workspace: str | None = None
    created_at: float
    updated_at: float


def message_output(message):
    return {
        "id": message.id, "role": message.role, "content": message.content,
        "status": message.status, "created_at": message.created_at,
        "tool_events": json.loads(message.tool_events),
    }


def attachment_output(item):
    return {"id": item.id, "name": item.name, "size": item.size, "media_type": item.media_type}


def usage_output(usage):
    return {
        "input_tokens": usage.input_tokens, "output_tokens": usage.output_tokens,
        "cache_read_tokens": usage.cache_read_tokens,
    }
