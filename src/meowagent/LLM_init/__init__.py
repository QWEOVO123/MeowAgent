from dotenv import load_dotenv

from .deepseek_init import legacy_model
from .providers import CURRENT, environment


def LLM_init(*, check_connection=True, reasoning_effort="high"):
    load_dotenv()
    policy = CURRENT.get()
    endpoint = policy.endpoint if policy else environment()
    if not endpoint:
        return legacy_model(check_connection=check_connection, reasoning_effort=reasoning_effort)
    return endpoint.build(reasoning_effort if policy else "auto")


__all__ = ["LLM_init"]
