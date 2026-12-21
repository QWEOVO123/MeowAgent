import os
from pathlib import Path

from fastapi import HTTPException


def directory(path: str) -> Path:
    try:
        target = Path(path).expanduser()
        if not target.is_absolute() or (os.name == "nt" and not target.drive.endswith(":")):
            raise HTTPException(422, "请输入本机目录的绝对路径。")
        target = target.resolve(strict=True)
        with os.scandir(target):
            return target
    except PermissionError:
        raise HTTPException(403, "没有权限打开此目录。") from None
    except (OSError, ValueError, RuntimeError):
        raise HTTPException(422, "目录不存在或无法打开。") from None


def browse(path: str | None):
    if path is None:
        roots = os.listdrives() if os.name == "nt" else ["/"]
        return {"path": None, "parent": None, "directories": roots}
    target = directory(path)
    children = []
    try:
        with os.scandir(target) as entries:
            for entry in entries:
                try:
                    if entry.is_dir():
                        children.append(entry.name)
                except OSError:
                    continue
    except OSError:
        raise HTTPException(403, "无法读取此目录。") from None
    return {
        "path": str(target),
        "parent": str(target.parent) if target.parent != target else None,
        "directories": sorted(children, key=str.casefold),
    }
