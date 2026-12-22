import asyncio
import tempfile
from pathlib import Path
import os
import unittest
from unittest.mock import Mock

import httpx
from fastapi.testclient import TestClient
from langchain.tools import ToolRuntime
from pydantic import SecretStr

from meowagent.elevation.broker import create_broker
from meowagent.elevation.daemon import administer
from meowagent.web.security import AuthService
from meowagent.web.database import Database
from meowagent.elevation.operations import execute, prepare
from meowagent.web.config import Settings
from meowagent.web.services.elevation import ElevationClient
from meowagent.web.services.realtime import RealtimeHub


ORIGIN = "http://localhost:8765"
PASSWORD = "fixture-meowagent-password"
FORM = {"username": "tiger", "password": PASSWORD, "decision": "approve"}


def identity(test):
    folder = tempfile.TemporaryDirectory()
    test.addCleanup(folder.cleanup)
    settings = Settings(_env_file=None, data_dir=Path(folder.name))
    database = Database(settings.database_url)
    test.addCleanup(database.engine.dispose)
    database.initialize()
    auth = AuthService(database, settings)
    auth.set_password("tiger", PASSWORD, create=True)
    owner = auth.login("tiger", PASSWORD, "local")[1]["id"]
    administer(auth, "grant", "tiger")
    return auth, owner



WORKER = {"Authorization": "Bearer worker-fixture"}
ROOT = Path(os.environ["SystemRoot"]) if os.name == "nt" else Path("/")


class ElevationTests(unittest.TestCase):
    def test_remote_identity_and_revocation(self):
        from fastapi import HTTPException
        from meowagent.web.models import User
        from meowagent.web.remote_auth import RemoteAuth
        from sqlalchemy import select
        import pyotp
        auth, owner = identity(self)
        executor = Mock()
        app = create_broker("worker-fixture", auth, ORIGIN, executor)
        with tempfile.TemporaryDirectory() as directory, TestClient(
            app, base_url=ORIGIN + "/internal/auth/", headers=WORKER,
        ) as client:
            settings = Settings(_env_file=None, data_dir=Path(directory), elevation_socket="/test",
                                elevation_worker_key=SecretStr("worker-fixture"))
            db = Database(settings.database_url)
            db.initialize()
            try:
                AuthService(db, settings).set_password("tiger", "previous-password", create=True)
                remote = RemoteAuth(db, settings)
                remote.client.close()
                remote.client = client
                with self.assertRaises(HTTPException):
                    remote.login("tiger", "previous-password", "local")
                token, user = remote.login("tiger", PASSWORD, "local")
                context = remote.authenticate(token)
                self.assertEqual(context.user_id, owner)
                with db.session() as session:
                    self.assertEqual(session.get(User, owner).password_hash, "!")
                setup = remote.manage_totp(context, PASSWORD, "setup")
                remote.manage_totp(context, PASSWORD, "enable", pyotp.TOTP(setup["secret"]).now(), setup["enrollment"])
                self.assertTrue(remote.authenticate(token).totp_enabled)
                self.assertFalse((Path(directory) / "totp.key").exists())
                remote.logout(context)
                with self.assertRaises(HTTPException):
                    remote.authenticate(token)
            finally:
                db.engine.dispose()
        with TestClient(app, base_url=ORIGIN) as client:
            request = {"tool": "read_file", "arguments": {"path": str(ROOT / "fixture.txt")},
                       "reason": "test", "requester": owner}
            self.assertEqual(client.post("/internal/auth/login", json={"username": "tiger", "password": PASSWORD}).status_code, 403)
            item = client.post("/internal/requests", headers=WORKER, json=request).json()
            administer(auth, "revoke", "tiger")
            self.assertEqual(client.post("/approve/" + item["id"], data=FORM, headers={"Origin": ORIGIN}).status_code, 403)
            self.assertEqual(client.post("/internal/requests", headers=WORKER, json=request).status_code, 403)
            executor.assert_not_called()

    def test_worker_can_propose_but_only_the_approver_can_execute_once(self):
        executor = Mock(return_value={"ok": True, "content": "fixture"})
        auth, owner = identity(self)
        app = create_broker("worker-fixture", auth, ORIGIN, executor)
        proposal = {
            "tool": "read_file", "arguments": {"path": str(ROOT / "fixture.txt")},
            "reason": "<check>", "requester": owner,
        }
        with TestClient(app, base_url=ORIGIN) as client:
            self.assertEqual(client.post("/internal/requests", json=proposal).status_code, 403)
            response = client.post("/internal/requests", json=proposal, headers=WORKER)
            self.assertEqual(response.status_code, 201, response.text)
            item = response.json()
            path = "/approve/" + item["id"]
            preview = client.get(path)
            self.assertIn("&lt;check&gt;", preview.text)
            self.assertEqual(preview.headers["x-frame-options"], "DENY")
            response = client.post(path, data={**FORM, "password": "wrong"},
                                   headers={**WORKER, "Origin": ORIGIN})
            self.assertEqual(response.status_code, 403)
            executor.assert_not_called()
            self.assertEqual(client.post(path, data=FORM,
                                         headers={"Origin": "https://wrong.example"}).status_code, 403)
            approved = client.post(path, data=FORM, headers={"Origin": ORIGIN})
            self.assertEqual(approved.status_code, 200, approved.text)
            executor.assert_called_once_with("read_file", item["arguments"], item["id"])
            self.assertEqual(client.post(path, data=FORM,
                                         headers={"Origin": ORIGIN}).status_code, 409)
            result = client.get("/internal/requests/" + item["id"], headers=WORKER).json()
            self.assertEqual(result, {"status": "completed", "result": {"ok": True, "content": "fixture"}})

    def test_regular_tool_schema_is_used_for_elevated_operations(self):
        self.assertEqual(prepare("execute_shell", {"command": "echo fixture", "workdir": str(ROOT)})["timeout_seconds"], 30)
        with self.assertRaises(ValueError):
            prepare("read_file", {"path": "relative.txt"})
        with self.assertRaises(ValueError):
            prepare("edit_file", {"path": str(ROOT / "fixture.txt"), "old_text": "one", "new_text": "two"})
        with self.assertRaises(ValueError):
            prepare("execute_python", {"code": "print(1)", "workdir": str(ROOT), "background": True})

    def test_workflow_uses_fixed_steps_and_stops_on_failure(self):
        steps = [
            {"tool": "list_directory", "arguments": {"path": str(ROOT), "limit": 1}},
            {"tool": "read_file", "arguments": {"path": str(ROOT / "nonexistent-elevation-fixture.txt")}},
            {"tool": "list_directory", "arguments": {"path": str(ROOT)}},
        ]
        result = execute("workflow", {"steps": steps}, "fixture-request")
        self.assertFalse(result["ok"])
        self.assertEqual([step["ok"] for step in result["results"]], [True, False])


class ElevationClientTests(unittest.IsolatedAsyncioTestCase):
    async def test_approval_updates_the_requesting_web_account_and_returns_tool_result(self):
        auth, owner = identity(self)
        app = create_broker("worker-fixture", auth, ORIGIN, execute)
        realtime = RealtimeHub()
        subscriber = realtime.connect(owner, "login")
        client = ElevationClient(Settings(
            _env_file=None, elevation_broker=ORIGIN, elevation_origin=ORIGIN,
            elevation_worker_key=SecretStr("worker-fixture"),
        ), realtime)
        await client.close()
        client.client = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url=ORIGIN, headers=WORKER)
        self.addAsyncCleanup(client.close)
        started = await client.run(owner, "execute_python", {
            "code": "print('fixture-elevated-result')", "workdir": str(ROOT),
        }, "验证批准后回传命令结果", background_scope=owner + ":conversation")
        event = await asyncio.wait_for(subscriber.queue.get(), 3)
        self.assertEqual(event["type"], "tool_access.changed")
        self.assertEqual(client.requests("other"), [])
        [pending] = client.requests(owner)

        def runtime(thread):
            return ToolRuntime(state={}, context=None, config={"configurable": {"thread_id": thread}},
                               stream_writer=lambda _: None, store=None, tool_call_id="fixture")

        retrieve = client.tools()[1].coroutine
        self.assertFalse((await retrieve(started["job_id"], runtime(owner + ":other")))["ok"])
        self.assertEqual((await retrieve(started["job_id"], runtime(owner + ":conversation")))["status"], "pending")
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app)) as approver:
            approved = await approver.post(
                pending["approval_url"], headers={"Origin": ORIGIN},
                data=FORM,
            )
            self.assertEqual(approved.status_code, 200)
        result = await retrieve(started["job_id"], runtime(owner + ":conversation"), 3)
        self.assertIn("fixture-elevated-result", result["stdout"]["text"])
        self.assertEqual(client.requests(owner), [])
