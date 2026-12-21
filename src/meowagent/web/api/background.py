from io import BytesIO

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.concurrency import run_in_threadpool
from PIL import Image
from sqlalchemy.dialects.sqlite import insert

from ..dependencies import authenticated, authorized_write
from ..models import Wallpaper

router = APIRouter(prefix="/background", tags=["appearance"])
MAX_SIZE = 6 * 1024 * 1024


@router.get("")
def get_background(request: Request, context=Depends(authenticated)):
    with request.app.state.database.session() as db:
        row = db.get(Wallpaper, context.user_id)
        if row is None:
            return Response(status_code=204)
        return Response(row.image, media_type="image/jpeg")


def save_background(database, owner, data):
    try:
        with Image.open(BytesIO(data), formats=["JPEG"]) as image:
            if max(image.size) > 1920:
                raise HTTPException(422, "背景图长边不能超过 1920 像素。")
            output = BytesIO()
            image.convert("RGB").save(output, format="JPEG", quality=90)
    except (OSError, ValueError, Image.DecompressionBombError):
        raise HTTPException(422, "无法读取背景图片。") from None
    encoded = output.getvalue()
    with database.session() as db:
        statement = insert(Wallpaper).values(user_id=owner, image=encoded)
        db.execute(statement.on_conflict_do_update(index_elements=["user_id"], set_={"image": statement.excluded.image}))
    return Response(encoded, media_type="image/jpeg")


@router.put("")
async def upload_background(request: Request, context=Depends(authorized_write)):
    data = bytearray()
    async for chunk in request.stream():
        if len(data) + len(chunk) > MAX_SIZE:
            raise HTTPException(413, "背景图过大。")
        data.extend(chunk)
    return await run_in_threadpool(save_background, request.app.state.database, context.user_id, data)


@router.delete("")
def remove_background(request: Request, context=Depends(authorized_write)):
    with request.app.state.database.session() as db:
        row = db.get(Wallpaper, context.user_id)
        if row is not None:
            db.delete(row)
    return Response(status_code=204)
