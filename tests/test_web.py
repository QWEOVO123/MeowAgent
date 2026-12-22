import asyncio
from contextlib import ExitStack
import json
from io import BytesIO

from PIL import Image
from pathlib import Path
import tempfile
from threading import Thread
import time
import unittest
from unittest.mock import patch

import httpx2
from fastapi.testclient import TestClient
from langchain.agents import create_agent
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage, AIMessageChunk, HumanMessage
from langchain_core.outputs import ChatGeneration, ChatResult
from sqlalchemy import select

from meowagent.LLM_init.deepseek_init import AgentChatDeepSeek
from meowagent.Tools.workspace import workspace_path
from meowagent.web.api.runs import RunStreamResponse
from meowagent.web.app import create_app
from meowagent.web.config import Settings
from meowagent.web.models import User

PASSWORD = "testing-password-2026"


class FakeAgent:
    async def astream_events(self, inputs, config, version):
        if inputs["messages"][0]["content"] == "workspace":
            yield {"event": "on_chat_model_stream", "data": {"chunk": AIMessageChunk(content=str(workspace_path(".")))}}
            return
        if inputs["messages"][0]["content"] == "slow":
            await asyncio.sleep(3)
        if inputs["messages"][0]["content"] == "fail":
            raise RuntimeError("simulated provider failure")
        if inputs["messages"][0]["content"] == "flood":
            for _ in range(400):
                yield {"event": "on_chat_model_stream", "data": {"chunk": AIMessageChunk(content="x")}}
            return
        yield {"event": "on_tool_start", "run_id": "test-tool", "name": "list_directory", "data": {"input": {"path": "."}}}
        yield {"event": "on_tool_end", "run_id": "test-tool", "name": "list_directory", "data": {"output": {"ok": True, "entries": []}}}
        yield {"event": "on_chat_model_stream", "data": {"chunk": AIMessageChunk(content="你好，工作台。")}}


def events(response):
    return [json.loads(line[6:]) for line in response.text.splitlines() if line.startswith("data: ")]


class WebTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory(prefix="agent-web-tests-")
        self.addCleanup(self.directory.cleanup)
        self.settings = Settings(_env_file=None, data_dir=Path(self.directory.name), frontend_dist=Path(self.directory.name) / "frontend", cookie_secure=False)
        self.stack = ExitStack()
        self.addCleanup(self.stack.close)
        self.app = create_app(self.settings, agent_factory=lambda saver: FakeAgent())
        self.client = self.stack.enter_context(TestClient(self.app))
        self.app.state.auth.set_password("tester", PASSWORD, create=True)
        self.app.state.auth.set_password("another", PASSWORD, create=True)

    def login(self, username="tester"):
        response = self.client.post("/api/auth/login", json={"username": username, "password": PASSWORD})
        self.assertEqual(response.status_code, 200, response.text)
        self.headers = {"X-CSRF-Token": response.json()["csrf_token"]}
        return response

    def test_totp_enrollment_login_replay_and_disable(self):
        import pyotp
        import time
        from unittest.mock import patch
        self.login()
        base = "/api/auth/totp/"
        payload = {"password": PASSWORD}
        self.assertEqual(self.client.post(base + "setup", json=payload).status_code, 403)
        setup = self.client.post(base + "setup", headers=self.headers, json=payload).json()
        self.assertTrue(setup["qr"].startswith("data:image/png;base64,"))
        otp = pyotp.TOTP(setup["secret"])
        now = int(time.time())
        enable = dict(payload, enrollment=setup["enrollment"], code=otp.at(now))
        self.assertTrue(self.client.post(base + "enable", headers=self.headers, json=enable).json()["totp_enabled"])
        self.client.post("/api/auth/logout", headers=self.headers)
        login = "/api/auth/login"
        data = dict(payload, username="tester")
        self.assertEqual(self.client.post(login, json=data).status_code, 428)
        self.assertEqual(self.client.get("/api/auth/me").status_code, 401)
        self.assertEqual(self.client.post(login, json=dict(data, code=enable["code"])).status_code, 401)
        with patch("meowagent.web.security.time.time", return_value=now + 30):
            data["code"] = otp.at(now + 30)
            user = self.client.post(login, json=data).json()
            self.assertTrue(user["totp_enabled"])
            self.assertEqual(self.client.post(login, json=data).status_code, 401)
            self.assertNotIn(setup["secret"], self.client.get("/api/auth/me").text)
            response = self.client.post(base + "disable", headers={"X-CSRF-Token": user["csrf_token"]},
                                        json=dict(payload, code=otp.at(now + 60)))
            self.assertFalse(response.json()["totp_enabled"])
        self.assertFalse(self.login().json()["totp_enabled"])

    def test_account_appearance(self):
        defaults = self.login().json()["appearance"]
        path = "/api/auth/appearance"
        chosen = {"theme": "dark", "accent": "#0078d4"}
        self.assertEqual(self.client.put(path, json=chosen).status_code, 403)
        for invalid in ({"theme": "other"}, {"accent": "red"}, {"user_id": "another"}):
            self.assertEqual(self.client.put(path, headers=self.headers, json={**chosen, **invalid}).status_code, 422)
        for accent in ("#abcdef", "#0078D4"):
            response = self.client.put(path, headers=self.headers, json={**chosen, "accent": accent})
            self.assertEqual(response.json()["accent"], accent.lower())
        self.assertEqual(self.client.get("/api/auth/me").json()["appearance"], chosen)
        self.assertEqual(self.login("another").json()["appearance"], defaults)
        self.assertEqual(self.login().json()["appearance"], chosen)

    def conversation(self):
        response = self.client.post("/api/conversations", headers=self.headers)
        self.assertEqual(response.status_code, 201, response.text)
        return response.json()["id"]

    def test_authentication_cookie_csrf_and_origin(self):
        self.assertEqual(self.client.get("/api/system").status_code, 401)
        self.assertEqual(self.client.get("/api/conversations").status_code, 401)
        self.assertEqual(self.client.get("/api/health").json(), {"status": "ok"})
        self.assertEqual(self.client.post("/api/auth/login", json={"username": "tester", "password": PASSWORD}, headers={"Origin": "https://untrusted.example"}).status_code, 403)
        response = self.login()
        self.assertIn("HttpOnly", response.headers["set-cookie"])
        self.assertIn("SameSite=lax", response.headers["set-cookie"])
        self.assertNotIn("password", response.text)
        self.assertEqual(self.client.post("/api/conversations").status_code, 403)
        self.assertEqual(self.client.get("/api/auth/me").json()["username"], "tester")
        self.assertEqual(self.client.get("/api/system", headers={"Host": "untrusted.example"}).status_code, 400)
        tools = {item["name"] for item in self.client.get("/api/system").json()["tools"]}
        self.assertTrue({"job_start", "job_output", "job_cancel", "sleep", "math_compute", "execute_python"} <= tools)
        token = self.client.cookies.get("agent_session")
        self.assertEqual(self.client.post("/api/auth/logout", headers=self.headers).status_code, 200)
        self.client.cookies.set("agent_session", token)
        self.assertEqual(self.client.get("/api/auth/me").status_code, 401)

    def test_password_hash_rotation_and_validation_privacy(self):
        self.login()
        with self.app.state.database.session() as db:
            user = db.scalar(select(User).where(User.username == "tester"))
            self.assertTrue(user.password_hash.startswith("$argon2"))
            self.assertNotEqual(user.password_hash, PASSWORD)
        token = self.client.cookies.get("agent_session")
        invalid = self.client.post("/api/auth/password", headers=self.headers, json={"current_password": PASSWORD, "new_password": "short"})
        self.assertEqual(invalid.status_code, 422)
        self.assertNotIn(PASSWORD, invalid.text)
        self.assertNotIn('"input"', invalid.text)
        response = self.client.post("/api/auth/password", headers=self.headers, json={"current_password": PASSWORD, "new_password": PASSWORD + "-new"})
        self.assertEqual(response.status_code, 200)
        self.client.cookies.set("agent_session", token)
        self.assertEqual(self.client.get("/api/auth/me").status_code, 401)
        self.assertEqual(self.client.post("/api/auth/login", json={"username": "tester", "password": PASSWORD}).status_code, 401)
        self.assertEqual(self.client.post("/api/auth/login", json={"username": "tester", "password": PASSWORD + "-new"}).status_code, 200)

    def test_rename_keeps_current_session_and_conversations(self):
        original = self.login().json()
        conversation = self.conversation()
        path = "/api/auth/username"
        payload = {"current_username": "tester", "current_password": PASSWORD, "new_username": "renamed"}
        self.assertEqual(self.client.post(path, json=payload).status_code, 403)
        for change in ({"current_username": "another"}, {"current_password": "wrong"}):
            rejected = self.client.post(path, headers=self.headers, json={**payload, **change})
            self.assertEqual(rejected.status_code, 400)

        renamed = self.client.post(path, headers=self.headers, json=payload)
        self.assertEqual(renamed.status_code, 200, renamed.text)
        expected = {**original, "username": "renamed"}
        self.assertEqual(renamed.json(), expected)
        self.assertEqual(self.client.get("/api/auth/me").json(), expected)
        self.assertEqual(self.client.get(f"/api/conversations/{conversation}").status_code, 200)
        self.assertEqual(self.client.post("/api/auth/login", json={"username": "tester", "password": PASSWORD}).status_code, 401)
        self.assertEqual(self.login("renamed").json()["id"], original["id"])

    def test_rename_and_password_change_are_atomic(self):
        original = self.login().json()
        token = self.client.cookies.get("agent_session")
        path = "/api/auth/username"
        payload = {
            "current_username": "tester", "current_password": PASSWORD,
            "new_username": "another", "new_password": PASSWORD + "-new",
        }
        self.assertEqual(self.client.post(path, headers=self.headers, json=payload).status_code, 409)
        self.assertEqual(self.client.get("/api/auth/me").json(), original)

        response = self.client.post(path, headers=self.headers, json={**payload, "new_username": "renamed"})
        self.assertEqual(response.status_code, 200, response.text)
        self.client.cookies.set("agent_session", token)
        self.assertEqual(self.client.get("/api/auth/me").status_code, 401)
        self.assertEqual(self.client.post("/api/auth/login", json={"username": "renamed", "password": PASSWORD}).status_code, 401)
        login = self.client.post("/api/auth/login", json={"username": "renamed", "password": payload["new_password"]})
        self.assertEqual(login.status_code, 200, login.text)
        self.assertEqual(login.json()["id"], original["id"])

    def test_no_deepseek_search_or_media_endpoints(self):
        self.login()
        for endpoint in ("web/search", "web/fetch", "media/ocr", "media/transcribe", "media/speech"):
            response = self.client.post("/api/" + endpoint, headers=self.headers, json={})
            self.assertIn(response.status_code, (404, 405))
        names = {row["name"] for row in self.client.get("/api/system").json()["tools"]}
        self.assertFalse({"web_search", "web_fetch"} & names)
        self.assertIn("http_request", names)

    def test_rate_limiting(self):
        for _ in range(10):
            self.assertEqual(self.client.post("/api/auth/login", json={"username": "missing", "password": "bad"}).status_code, 401)
        self.assertEqual(self.client.post("/api/auth/login", json={"username": "missing", "password": "bad"}).status_code, 429)

    def test_user_isolation_and_conversation_crud(self):
        self.login()
        conversation = self.conversation()
        response = self.client.patch(f"/api/conversations/{conversation}", headers=self.headers, json={"title": "测试会话"})
        self.assertEqual(response.json()["title"], "测试会话")
        self.login("another")
        self.assertEqual(self.client.get("/api/conversations").json(), [])
        self.assertEqual(self.client.get(f"/api/conversations/{conversation}").status_code, 404)
        self.assertEqual(self.client.post(f"/api/conversations/{conversation}/runs", headers=self.headers, json={"content": "test"}).status_code, 404)
        self.assertEqual(self.client.post(f"/api/conversations/{conversation}/stop", headers=self.headers).status_code, 404)
        self.assertEqual(self.client.delete(f"/api/conversations/{conversation}", headers=self.headers).status_code, 404)
        self.login()
        self.assertEqual(self.client.delete(f"/api/conversations/{conversation}", headers=self.headers).status_code, 200)
        self.assertEqual(self.client.get(f"/api/conversations/{conversation}").status_code, 404)

    def test_account_wallpaper(self):
        url = "/api/background"
        self.assertEqual(self.client.get(url).status_code, 401)
        self.login()
        image = BytesIO()
        Image.new("RGB", (30, 20), "teal").save(image, "JPEG")
        self.assertEqual(self.client.put(url, content=image.getvalue()).status_code, 403)
        result = self.client.put(url, headers=self.headers, content=image.getvalue())
        self.assertEqual(result.status_code, 200)
        self.assertEqual(result.headers["content-type"], "image/jpeg")
        self.assertEqual(self.client.put(url, headers=self.headers, content=b"invalid").status_code, 422)
        self.login("another")
        self.assertEqual(self.client.get(url).status_code, 204)
        self.login()
        self.assertEqual(self.client.get(url).content, result.content)
        self.assertEqual(self.client.delete(url, headers=self.headers).status_code, 204)
        self.assertEqual(self.client.get(url).status_code, 204)

    def test_workspace_browser_and_conversation(self):
        self.assertEqual(self.client.get("/api/workspaces").status_code, 401)
        self.login()
        base = Path(self.directory.name).resolve()
        folder = base / "项目 A"
        folder.mkdir()
        (folder / "file").touch()
        (folder / "src").mkdir()
        listing = self.client.get("/api/workspaces", params={"path": str(folder)}).json()
        self.assertEqual(listing, {"path": str(folder), "parent": str(base), "directories": ["src"]})
        self.assertTrue(self.client.get("/api/workspaces").json()["directories"])
        created = self.client.post("/api/conversations", headers=self.headers, json={"workspace": str(base)}).json()
        self.assertEqual(created["workspace"], str(base))
        url = "/api/conversations/" + created["id"]
        for invalid in ("relative", str(folder / "file"), str(base / "missing")):
            response = self.client.put(url + "/workspace", headers=self.headers, json={"workspace": invalid})
            self.assertEqual(response.status_code, 422)
        response = self.client.put(url + "/workspace", headers=self.headers, json={"workspace": str(folder)})
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(self.client.get(url).json()["conversation"]["workspace"], str(folder))
        for target, expected in ((url, folder), ("/api/conversations/" + self.conversation(), Path.cwd())):
            stream = self.client.post(target + "/runs", headers=self.headers, json={"content": "workspace"})
            self.assertEqual(events(stream)[1]["text"], str(expected))
        self.login("another")
        self.assertEqual(self.client.put(url + "/workspace", headers=self.headers, json={"workspace": str(base)}).status_code, 404)

    def test_stream_and_persisted_history_keep_tools_separate(self):
        self.login()
        conversation = self.conversation()
        response = self.client.post(f"/api/conversations/{conversation}/runs", headers=self.headers, json={"content": "hello"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.headers["x-accel-buffering"], "no")
        stream = events(response)
        self.assertEqual([item["type"] for item in stream], ["run.started", "tool.started", "tool.completed", "message.delta", "run.completed"])
        detail = self.client.get(f"/api/conversations/{conversation}").json()
        self.assertEqual([item["role"] for item in detail["messages"]], ["user", "assistant"])
        reply = detail["messages"][-1]
        self.assertEqual(reply["content"], "你好，工作台。")
        self.assertEqual(reply["tool_events"][0]["status"], "completed")
        trace = reply["tool_events"][0]
        self.assertEqual(trace, stream[2]["tool"])
        self.assertEqual(trace["run_id"], stream[0]["run_id"])
        self.assertEqual(trace["sequence"], 1)
        self.assertEqual(trace["workspace"], str(Path.cwd()))
        self.assertGreaterEqual(trace["duration_ms"], 0)
        self.assertFalse(detail["running"])
        self.assertEqual(detail["conversation"]["title"], "hello")

    def test_stream_failure_is_persisted(self):
        self.login()
        conversation = self.conversation()
        response = self.client.post(f"/api/conversations/{conversation}/runs", headers=self.headers, json={"content": "fail"})
        self.assertEqual(events(response)[-1]["type"], "run.failed")
        reply = self.client.get(f"/api/conversations/{conversation}").json()["messages"][-1]
        self.assertEqual(reply["status"], "failed")
        self.assertIn("simulated provider failure", reply["error"])

    def test_terminal_event_survives_queue_backpressure(self):
        self.login()
        conversation = self.conversation()
        response = self.client.post(f"/api/conversations/{conversation}/runs", headers=self.headers, json={"content": "flood"})
        output = events(response)
        self.assertEqual(output[-1]["type"], "run.completed")
        self.assertEqual(''.join(item["text"] for item in output if item["type"] == "message.delta"), "x" * 400)

    def test_sse_disconnect_preserves_run_and_persists_reply(self):
        login = self.login()
        conversation = self.conversation()

        async def disconnect_during_send():
            runtime = self.app.state.runtime
            sending = asyncio.Event()
            stream = await runtime.start(login.json()["id"], conversation, "slow")

            async def receive():
                await sending.wait()
                return {"type": "http.disconnect"}

            async def send(message):
                if message["type"] == "http.response.body":
                    self.assertIn(b"event: run.started", message["body"])
                    sending.set()
                    await asyncio.Future()

            response = RunStreamResponse(stream, media_type="text/event-stream")
            scope = {"type": "http", "asgi": {"version": "3.0", "spec_version": "2.3"}}
            await asyncio.wait_for(response(scope, receive, send), timeout=2)
            handle = runtime.active[conversation]
            self.assertIsNone(handle["stream_queue"])
            await asyncio.wait_for(handle["task"], timeout=5)

        self.client.portal.call(disconnect_during_send)
        detail = self.client.get(f"/api/conversations/{conversation}").json()
        self.assertFalse(detail["running"])
        reply = detail["messages"][-1]
        self.assertEqual(reply["status"], "completed")
        self.assertEqual(reply["content"], "你好，工作台。")
        self.assertEqual(reply["tool_events"][0]["status"], "completed")

    def test_conflict_and_cancellation(self):
        self.login()
        conversation = self.conversation()
        output = []
        thread = Thread(target=lambda: output.append(self.client.post(f"/api/conversations/{conversation}/runs", headers=self.headers, json={"content": "slow"})), daemon=True)
        thread.start()
        for _ in range(100):
            if conversation in self.app.state.runtime.active:
                break
            time.sleep(0.01)
        self.assertIn(conversation, self.app.state.runtime.active)
        conflict = self.client.post(f"/api/conversations/{conversation}/runs", headers=self.headers, json={"content": "another"})
        self.assertEqual(conflict.status_code, 409)
        self.assertEqual(self.client.delete(f"/api/conversations/{conversation}", headers=self.headers).status_code, 409)
        self.assertEqual(self.client.post(f"/api/conversations/{conversation}/stop", headers=self.headers).status_code, 200)
        thread.join(5)
        self.assertFalse(thread.is_alive())
        self.assertEqual(events(output[0])[-1]["type"], "run.cancelled")
        reply = self.client.get(f"/api/conversations/{conversation}").json()["messages"][-1]
        self.assertEqual(reply["status"], "cancelled")


class CheckpointPersistenceTests(unittest.TestCase):
    def test_restart_preserves_memory_and_conversations_are_isolated(self):
        class HistoryModel(BaseChatModel):
            @property
            def _llm_type(self):
                return "offline-history-test"

            def _generate(self, messages, stop=None, run_manager=None, **kwargs):
                count = sum(isinstance(message, HumanMessage) for message in messages)
                return ChatResult(generations=[ChatGeneration(message=AIMessage(content=f"turns={count}"))])

        def factory(saver):
            return create_agent(model=HistoryModel(), tools=[], checkpointer=saver)

        with tempfile.TemporaryDirectory() as directory:
            settings = Settings(_env_file=None, data_dir=Path(directory), cookie_secure=False)
            for iteration in range(2):
                app = create_app(settings, agent_factory=factory)
                with TestClient(app) as client:
                    if iteration == 0:
                        app.state.auth.set_password("tester", PASSWORD, create=True)
                    csrf = client.post("/api/auth/login", json={"username": "tester", "password": PASSWORD}).json()["csrf_token"]
                    headers = {"X-CSRF-Token": csrf}
                    if iteration == 0:
                        conversation = client.post("/api/conversations", headers=headers).json()["id"]
                    response = client.post(f"/api/conversations/{conversation}/runs", headers=headers, json={"content": "hello"})
                    self.assertEqual(events(response)[-1]["type"], "run.completed", response.text)
                    content = ''.join(event["text"] for event in events(response) if event["type"] == "message.delta")
                    self.assertEqual(content, f"turns={iteration + 1}")
                    if iteration == 1:
                        other = client.post("/api/conversations", headers=headers).json()["id"]
                        response = client.post(f"/api/conversations/{other}/runs", headers=headers, json={"content": "fresh"})
                        self.assertIn('turns=1', response.text)
                        detail = client.get(f"/api/conversations/{conversation}").json()
                        self.assertEqual(len(detail["messages"]), 4)


class DeepSeekThinkingTests(unittest.TestCase):
    def test_thinking_stream_tools_and_effort_switching(self):
        requests = []

        def deepseek(request):
            if request.url.path == "/models":
                return httpx2.Response(200, json={"data": [{"id": "deepseek-flash", "context_window": 1048576}]})
            body = json.loads(request.content)
            requests.append(body)
            self.assertEqual(request.url.path, "/chat/completions")
            self.assertTrue(body["stream"])
            self.assertNotIn("thinking", body)
            is_first = len(requests) == 1
            delta = []
            if body["reasoning_effort"] != "none":
                delta.extend([
                    {"role": "assistant", "reasoning_content": "第一段"},
                    {"reasoning_content": "推理"},
                ])
            if is_first:
                delta.append({"tool_calls": [{
                    "index": 0,
                    "id": "multiply_test",
                    "type": "function",
                    "function": {"name": "multiply", "arguments": '{"a": 3, "b": 4}'},
                }]})
            else:
                delta.append({"role": "assistant", "content": "最终回答"})
            chunks = [
                {"id": f"mock-{len(requests)}", "object": "chat.completion.chunk",
                 "created": 0, "model": "deepseek-flash",
                 "choices": [{"index": 0, "delta": item, "finish_reason": None}]}
                for item in delta
            ]
            chunks.append({
                **chunks[-1],
                "choices": [{"index": 0, "delta": {}, "finish_reason": "tool_calls" if is_first else "stop"}],
            })
            stream = "".join(f"data: {json.dumps(chunk)}\n\n" for chunk in chunks)
            return httpx2.Response(
                200, text=stream + "data: [DONE]\n\n",
                headers={"Content-Type": "text/event-stream"},
            )

        def create_test_model(**kwargs):
            return AgentChatDeepSeek(
                **kwargs, http_async_client=httpx2.AsyncClient(transport=httpx2.MockTransport(deepseek)),
                http_client=httpx2.Client(transport=httpx2.MockTransport(deepseek)),
                api_base="https://deepseek.test",
            )

        with tempfile.TemporaryDirectory() as directory, patch.dict(
            "os.environ", {"DEEPSEEK_API_KEY": "offline-test-key", "DEEPSEEK_MODEL": "deepseek-flash"}
        ), patch("meowagent.LLM_init.deepseek_init.AgentChatDeepSeek", side_effect=create_test_model):
            settings = Settings(_env_file=None, data_dir=Path(directory), cookie_secure=False)
            with TestClient(create_app(settings)) as client:
                client.app.state.auth.set_password("tester", PASSWORD, create=True)
                login = client.post("/api/auth/login", json={"username": "tester", "password": PASSWORD})
                headers = {"X-CSRF-Token": login.json()["csrf_token"]}
                conversation = client.post("/api/conversations", headers=headers).json()["id"]
                path = f"/api/conversations/{conversation}/runs"

                invalid = client.post(path, headers=headers, json={"content": "hi", "reasoning_effort": "medium"})
                self.assertEqual(invalid.status_code, 422)
                for effort in ("max", "low", "none", "high"):
                    payload = {"content": "multiply"}
                    if effort != "high":
                        payload["reasoning_effort"] = effort
                    response = client.post(path, headers=headers, json=payload)
                    output = events(response)
                    self.assertEqual(output[-1]["type"], "run.completed", response.text)
                    self.assertEqual("".join(x["text"] for x in output if x["type"] == "message.delta"), "最终回答")
                    thinking = "".join(x["text"] for x in output if x["type"] == "reasoning.delta")
                    expected = {"max": "第一段推理\n\n第一段推理", "none": ""}
                    self.assertEqual(thinking, expected.get(effort, "第一段推理"))
                    reply = client.get(f"/api/conversations/{conversation}").json()["messages"][-1]
                    self.assertEqual(reply["reasoning"], thinking or None)
                    self.assertEqual(reply["content"], "最终回答")

        self.assertEqual([request["reasoning_effort"] for request in requests], ["max", "max", "low", "none", "high"])
        first_tools = {entry["function"]["name"]: entry["function"] for entry in requests[0]["tools"]}
        self.assertTrue({"read_file", "job_output", "cordis_inspect", "mcp_connect", "http_request"} <= first_tools.keys())
        self.assertFalse({"read", "write", "glob", "grep", "bash", "pwsh", "job_kill", "session_event_read"} & first_tools.keys())
        self.assertNotIn("mcp_list", first_tools)
        self.assertIn("plugin_call", first_tools)
        self.assertTrue(first_tools["read_file"]["description"])
        self.assertIn("max_lines", first_tools["read_file"]["parameters"]["properties"])
        self.assertEqual(requests[1]["messages"][-1]["role"], "tool")
        self.assertEqual(requests[1]["messages"][-1]["content"], "12.0")
        self.assertEqual(requests[1]["messages"][-2]["reasoning_content"], "第一段推理")
        assistants = [item for item in requests[-1]["messages"] if item["role"] == "assistant"]
        self.assertEqual([item["reasoning_content"] for item in assistants], ["第一段推理", "第一段推理", "第一段推理", ""])


if __name__ == "__main__":
    unittest.main()
