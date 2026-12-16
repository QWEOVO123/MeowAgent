"""Direct public-web lookup from the workspace."""

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from ...Tools.web_tools import _fetch_payload, web_fetch, web_search
from ..dependencies import authorized_write

router = APIRouter(prefix="/web", tags=["web"], dependencies=[Depends(authorized_write)])


class SearchInput(BaseModel):
    query: str = Field(min_length=1, max_length=128)
    count: int = Field(default=10, ge=1, le=10)


class FetchInput(BaseModel):
    url: str = Field(min_length=1, max_length=8192)


@router.post("/search")
async def search(payload: SearchInput):
    query = payload.query.strip()
    if not query:
        raise HTTPException(422, "请输入搜索词。")
    result = await web_search.ainvoke({"query": query, "count": payload.count})
    if not result["ok"]:
        raise HTTPException(502, result["error"])
    return result


@router.post("/fetch")
async def fetch(payload: FetchInput):
    try:
        target = _fetch_payload(payload.url)
    except ValueError as exc:
        raise HTTPException(422, "请输入可公开访问的 HTTP(S) 网址，网址中不能包含登录凭据。") from exc
    result = await web_fetch.ainvoke(target)
    if not result["ok"]:
        raise HTTPException(502, result["error"])
    return result
