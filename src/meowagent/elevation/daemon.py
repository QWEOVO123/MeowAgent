"""Root-owned Linux identity store and service entry point."""
import argparse
import getpass
import json
import os
from pathlib import Path
import sys
from types import SimpleNamespace

from sqlalchemy import delete, select
from sqlalchemy.dialects.sqlite import insert

from .operations import trusted_path
from ..web.database import Database
from ..web.models import ElevationGrant, User
from ..web.security import AuthService

CONFIG = Path("/etc/meowagent")
STATE = Path("/var/lib/meowagent")
DEFAULTS = {
    "worker_user": "agent-worker", "workspace": "/srv/agent-workspace",
    "approval_url": "https://approval.example.invalid", "session_hours": 24,
}


def initialize():
    if sys.platform != "linux" or os.geteuid() != 0:
        raise SystemExit("请在 Linux 上以 root 运行。")
    os.umask(0o077)
    for directory in (CONFIG, STATE):
        trusted_path(directory)
        directory.mkdir(mode=0o700, exist_ok=True)
        directory.chmod(0o700)
    path = CONFIG / "daemon.json"
    trusted_path(path)
    if not path.exists():
        with path.open("x", encoding="utf8") as stream:
            json.dump(DEFAULTS, stream, indent=2)
    path.chmod(0o600)
    return json.loads(path.read_text(encoding="utf8"))


def identity(hours):
    if not isinstance(hours, int) or not 1 <= hours <= 168:
        raise SystemExit("session_hours 必须为 1–168。")
    database = Database("sqlite:///" + str(STATE / "identity.sqlite3"))
    database.initialize()
    return AuthService(database, SimpleNamespace(data_dir=STATE, session_hours=hours))


def administer(auth, action, username):
    if action in ("create", "reset-password"):
        password = getpass.getpass("MeowAgent 密码（至少 12 位）: ")
        if password != getpass.getpass("再次输入密码: "):
            raise ValueError("两次密码不一致。")
        auth.set_password(username, password, create=action == "create")
        return
    if action == "reset-totp":
        return auth.reset_totp(username)
    with auth.database.session() as db:
        user = db.scalar(select(User).where(User.username == username))
        if not user:
            raise ValueError("账户不存在。")
        if action == "grant":
            db.execute(insert(ElevationGrant).values(user_id=user.id).on_conflict_do_nothing())
        elif action == "revoke":
            db.execute(delete(ElevationGrant).where(ElevationGrant.user_id == user.id))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=["init", "serve", "create", "reset-password", "grant", "revoke", "reset-totp"])
    parser.add_argument("--username")
    args = parser.parse_args()
    config = initialize()
    auth = identity(config["session_hours"])
    if args.action == "init":
        print(CONFIG / "daemon.json")
        return
    if args.action == "serve":
        from .launcher import main as launch
        if config["approval_url"] == DEFAULTS["approval_url"]:
            parser.error("请先在 /etc/meowagent/daemon.json 设置独立的 approval_url。")
        launch(["--worker-user", config["worker_user"], "--approval-url", config["approval_url"],
                "--approval-socket", "/run/meowagent/identity.sock", "--workspace", config["workspace"]], auth)
        return
    if not args.username:
        parser.error("需要 --username")
    try:
        administer(auth, args.action, args.username)
    except ValueError as error:
        parser.error(str(error))
    print("已完成", args.action, args.username)


if __name__ == "__main__":
    main()
