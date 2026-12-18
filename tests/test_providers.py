"""Offline provider and delegation integration checks."""
import json
import httpx2 as httpx
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from fastapi.testclient import TestClient
from langchain_core.language_models.fake_chat_models import GenericFakeChatModel
from langchain_core.messages import AIMessage, HumanMessage
from pydantic import SecretStr

from meowagent.Agents.core import init_agent
from meowagent.LLM_init.providers import CURRENT, Endpoint, Selection, catalog, RunBudget, RunPolicy
from meowagent.web.database import Database
from meowagent.web.app import create_app
from meowagent.web.config import Settings
from meowagent.web.models import ModelProvider


class FakeModel(GenericFakeChatModel):
    def bind_tools(self, tools, **kwargs):
        self.metadata["tools"] = {item.name for item in tools}
        return self


class ProviderTests(TestCase):
    def test_existing_database_keeps_providers_with_feature_off(self):
        db = Database("sqlite://")
        self.addCleanup(db.engine.dispose)
        with db.engine.begin() as conn:
            conn.exec_driver_sql("CREATE TABLE model_providers (id TEXT PRIMARY KEY)")
            conn.exec_driver_sql("INSERT INTO model_providers VALUES ('old')")
        db.initialize()
        db.initialize()
        with db.engine.connect() as conn:
            self.assertEqual(conn.exec_driver_sql("SELECT native_tool_search FROM model_providers").scalar(), 0)

    def test_protocol_wire_format(self):
        for protocol, name, field in [
            ("anthropic", "claude-sonnet-4-6", "output_config"),
            ("responses", "deepseek-flash", "reasoning"),
            ("chat", "gpt-5.4", "reasoning_effort"),
        ]:
            model = Endpoint(protocol, "https://example.invalid", name, SecretStr("dummy")).build("high")
            payload = model._get_request_payload([HumanMessage(content="hello")])
            self.assertEqual(payload[field], "high" if protocol == "chat" else {"effort": "high"})
            self.assertIn("input" if protocol == "responses" else "messages", payload)
            self.assertNotIn("response_format", payload)

    def test_real_clients_against_mock_http(self):
        requests = []

        def reply(request):
            body = json.loads(request.content)
            requests.append((request.url.path, body))
            if request.url.path == "/v1/messages":
                return httpx.Response(200, json={
                    "type": "message", "role": "assistant", "model": body["model"], "id": "msg_test",
                    "content": [{"type": "text", "text": "hello"}], "stop_reason": "end_turn",
                    "usage": {"input_tokens": 10, "output_tokens": 1},
                })
            return httpx.Response(200, json={
                "object": "response", "id": "resp_test", "model": body["model"], "created_at": 123,
                "status": "completed", "output": [{"type": "message", "id": "msg_test", "role": "assistant",
                    "status": "completed", "content": [{"type": "output_text", "text": "hello", "annotations": []}]}],
                "usage": {"input_tokens": 10, "output_tokens": 1, "total_tokens": 11},
            })

        with patch.object(httpx.HTTPTransport, "handle_request", lambda _, req: reply(req)):
            for protocol, model, url in [
                ("responses", "deepseek-flash", "https://example.invalid/v1"),
                ("anthropic", "claude-sonnet-4-6", "https://example.invalid"),
            ]:
                for enabled in (False, True, False):
                    endpoint = Endpoint(protocol, url, model, SecretStr("dummy"), native_tool_search=enabled)
                    token = CURRENT.set(RunPolicy(endpoint, "high", RunBudget(Selection())))
                    try:
                        agent = init_agent(probe=False)
                        result = agent.invoke({"messages": [HumanMessage(content="hi")]},
                                              {"configurable": {"thread_id": "test"}})
                        self.assertEqual(result["messages"][-1].text, "hello")
                    finally:
                        CURRENT.reset(token)
                    path, payload = requests[-1]
                    self.assertEqual(path, "/v1/messages" if protocol == "anthropic" else "/v1/responses")
                    definitions = payload["tools"]
                    search_type = "tool_search_tool_bm25_20251119" if protocol == "anthropic" else "tool_search"
                    self.assertEqual(sum(t.get("type") == search_type for t in definitions), int(enabled))
                    by_name = {t.get("name"): t for t in definitions}
                    self.assertNotIn("defer_loading", by_name["read_file"])
                    self.assertEqual(by_name["job_start"].get("defer_loading", False), enabled)
                    if not enabled:
                        self.assertNotIn("defer_loading", json.dumps(definitions))

    def test_series_resolution_and_limits(self):
        rows = [{"id": name} for name in ["gpt-5.9", "gpt-5.10", "gpt-5.11-mini", "gpt-image-1",
                                            "claude-sonnet-4-6", "claude-sonnet-4-10", "claude-opus-5"]]
        by_id = {m["id"]: m["model"] for m in catalog(rows, "chat")}
        self.assertEqual(by_id["@gpt-latest"], "gpt-5.10")
        self.assertEqual(by_id["@claude-sonnet-latest"], "claude-sonnet-4-10")
        self.assertNotIn("gpt-image-1", by_id)
        budget = RunBudget(Selection(multi_agent=True, max_children=1, max_calls=1))
        budget.reserve_child()
        budget.on_chat_model_start({}, [])
        with self.assertRaises(ValueError):
            budget.reserve_child()
        with self.assertRaises(ValueError):
            budget.on_chat_model_start({}, [])

    def test_provider_and_child_policy(self):
        with TemporaryDirectory() as folder, TestClient(create_app(Settings(
            _env_file=None, data_dir=Path(folder), cookie_secure=False,
        ))) as client:
            def login(username):
                client.app.state.auth.set_password(username, "temporary-testing-password", create=True)
                response = client.post("/api/auth/login", json={
                    "username": username, "password": "temporary-testing-password",
                })
                return {"X-CSRF-Token": response.json()["csrf_token"]}

            headers = login("tester")
            draft = {"protocol": "responses", "name": "test", "base_url": "https://example.invalid/v1",
                     "api_key": "dummy-local-test-key"}
            with patch("meowagent.web.api.providers.fetch", return_value=[]):
                self.assertEqual(client.post("/api/providers", json=draft, headers=headers).status_code, 424)
            with patch("meowagent.web.api.providers.fetch", return_value=[{"id": "deepseek-flash"}]):
                response = client.post("/api/providers", json=draft, headers=headers)
                self.assertEqual(response.status_code, 200, response.text)
                self.assertNotIn(draft["api_key"], response.text)
                provider_id = response.json()["id"]
            with client.app.state.database.session() as db:
                self.assertNotIn(draft["api_key"], db.get(ModelProvider, provider_id).encrypted_key)
            self.assertFalse(response.json()["native_tool_search"])
            invalid = dict(draft, protocol="chat", native_tool_search=True, manual=["dummy"], manual_only=True)
            self.assertEqual(client.post("/api/providers", json=invalid, headers=headers).status_code, 422)
            edited = dict(draft, id=provider_id, name="renamed", api_key="", native_tool_search=True)
            with patch("meowagent.web.api.providers.fetch") as fetch:
                renamed = client.post("/api/providers", json=edited, headers=headers)
                self.assertEqual(renamed.json()["name"], "renamed")
                self.assertTrue(renamed.json()["native_tool_search"])
                fetch.assert_not_called()
                fetch.return_value = [{"id": "deepseek-flash"}, {"id": "new-model"}]
                updated = client.post(f"/api/providers/{provider_id}/refresh", headers=headers)
                self.assertIn("new-model", updated.text)
                self.assertNotIn(draft["api_key"], updated.text)
            self.assertTrue(next(p for p in client.get("/api/providers").json()
                                 if p["id"] == provider_id)["native_tool_search"])
            edited["native_tool_search"] = False
            self.assertFalse(client.post("/api/providers", json=edited, headers=headers).json()["native_tool_search"])
            changed = dict(draft, id=provider_id, base_url="https://other.invalid", api_key="")
            self.assertEqual(client.post("/api/providers", json=changed, headers=headers).status_code, 422)
            conversation = client.post("/api/conversations", headers=headers).json()["id"]
            path = f"/api/conversations/{conversation}/runs"
            args = dict(content="test", provider_id=provider_id, model_id="deepseek-flash",
                        multi_agent=True, reasoning_effort="low", child_effort="high")
            self.assertEqual(client.post(path, json=args, headers=headers).status_code, 422)
            args.update(reasoning_effort="high", child_effort="low")
            calls = []
            def factory(**kwargs):
                policy = CURRENT.get()
                calls.append((policy.endpoint.model, kwargs["reasoning_effort"], policy.budget))
                if len(calls) == 1:
                    return FakeModel(metadata={}, disable_streaming=True, messages=iter([
                        AIMessage(content="", tool_calls=[{"id": "sub", "name": "subagent",
                                                          "args": {"name": "helper", "prompt": "test"}}]),
                        AIMessage(content="", tool_calls=[{"id": "wait", "name": "wait_agent",
                                                          "args": {"agent_id": "helper", "timeout_seconds": 10}}]),
                        AIMessage(content="done"),
                    ]))
                return FakeModel(metadata={}, disable_streaming=True, messages=iter([AIMessage(content="child done")]))
            with patch("meowagent.Agents.core.LLM_init", side_effect=factory):
                result = client.post(path, json=args, headers=headers)
                self.assertIn("run.completed", result.text, result.text[-500:])
                self.assertEqual([c[:2] for c in calls], [("deepseek-flash", "high"), ("deepseek-flash", "low")])
                self.assertIs(calls[0][2], calls[1][2])
                self.assertEqual(calls[0][2].calls, 4)
            single = FakeModel(metadata={}, disable_streaming=True, messages=iter([AIMessage(content="solo")]))
            with patch("meowagent.Agents.core.LLM_init", return_value=single):
                result = client.post(path, json=dict(args, multi_agent=False), headers=headers)
                self.assertIn("run.completed", result.text)
                self.assertFalse({"subagent", "subagent_fork", "ralph"} & single.metadata["tools"])
            manual = dict(draft, manual=["manual-test"], manual_only=True)
            extra = client.post("/api/providers", json=manual, headers=headers).json()["id"]
            self.assertEqual(client.delete("/api/providers/" + extra, headers=headers).status_code, 200)
            self.assertNotIn(extra, client.get("/api/providers").text)
            other = login("second")
            self.assertEqual(client.post(f"/api/providers/{provider_id}/refresh", headers=other).status_code, 404)
            self.assertNotIn(provider_id, client.get("/api/providers").text)
            self.assertEqual(client.delete("/api/providers/" + provider_id, headers=other).status_code, 404)
