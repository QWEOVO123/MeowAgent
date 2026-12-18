import json
from pathlib import Path
import tempfile
import time
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import httpx
import httpx2
from fastapi.testclient import TestClient

from meowagent.LLM_init.deepseek_init import AgentChatDeepSeek
from meowagent.Tools import http_request
from meowagent.web.app import create_app
from meowagent.web.config import Settings
from meowagent.web.models import Attachment
from test_task_tools import runtime_for


class RawHttpTests(unittest.TestCase):
    def test_preserves_raw_json_and_pages_the_same_authenticated_response(self):
        received = []
        body = '{ "stars": 42, "language": "Go" }\n'

        def upstream(request):
            received.append(request)
            return httpx.Response(200, text=body, headers={"X-RateLimit-Remaining": "59"})

        native_client = httpx.Client
        address = (2, 1, 6, "", ("140.82.112.6", 443))
        args = {"runtime": runtime_for("owner"), "url": "https://api.github.com/repos/demo/test",
                "headers": {"Accept": "application/vnd.github+json"}, "max_chars": 15}
        with patch.dict("os.environ", {"AGENT_HTTP_BEARER_TOKENS": '{"https://api.github.com":"fixture-token"}'}), patch(
            "meowagent.Tools.http_tools.socket.getaddrinfo", return_value=[address],
        ), patch(
            "meowagent.Tools.http_tools.httpx.Client",
            side_effect=lambda **kwargs: native_client(transport=httpx.MockTransport(upstream), **kwargs),
        ):
            first = http_request.invoke(args)
            self.assertTrue(first["ok"], first)
            self.assertEqual(first["headers"]["x-ratelimit-remaining"], "59")
            other = http_request.invoke({"runtime": runtime_for("other"), "response_id": first["response_id"]})
            self.assertFalse(other["ok"])
            rest = http_request.invoke({"runtime": args["runtime"], "response_id": first["response_id"],
                                        "offset": first["next_offset"]})
            self.assertEqual(first["body"] + rest["body"], body)
            self.assertEqual(len(received), 1)
        self.assertEqual(received[0].url.host, "140.82.112.6")
        self.assertEqual(received[0].headers["Host"], "api.github.com")
        self.assertEqual(received[0].headers["Authorization"], "Bearer fixture-token")
        self.assertEqual(received[0].extensions["sni_hostname"], "api.github.com")

    def test_rejects_nonpublic_dns_targets(self):
        address = (2, 1, 6, "", ("127.0.0.1", 443))
        with patch("meowagent.Tools.http_tools.socket.getaddrinfo", return_value=[address]):
            response = http_request.invoke({"runtime": runtime_for("owner"), "url": "https://public.example"})
        self.assertFalse(response["ok"])
        self.assertIn("公开地址", response["error"])


class AttachmentsIntegrationTests(unittest.TestCase):
    def test_attachment_ownership_replay_renewal_and_usage(self):
        file_requests = []
        chat_requests = []

        def file_api(request):
            file_requests.append(request)
            if request.method == "DELETE":
                return httpx.Response(200, json={"deleted": True})
            self.assertEqual(request.url.path, "/files")
            body = request.read()
            self.assertLess(body.index(b'name="purpose"'), body.index(b'name="file"'))
            self.assertIn(b"rich_layout_recognition", body)
            self.assertIn(b'expires_after[seconds]', body)
            return httpx.Response(200, json={
                "id": f"file-api-record-{len(file_requests)}", "expires_at": int(time.time()) + 86400,
            })

        def model_api(request):
            if request.url.path == "/models":
                return httpx2.Response(200, json={"data": [{"id": "deepseek-flash", "context_window": 1048576}]})
            payload = json.loads(request.content)
            chat_requests.append(payload)
            content = "已读取附件"
            base = {"id": "mock-id", "object": "chat.completion.chunk", "created": 123, "model": "deepseek-flash"}
            chunks = [
                {**base, "choices": [{"index": 0, "delta": {"role": "assistant", "content": content}, "finish_reason": None}]},
                {**base, "choices": [{"index": 0, "delta": {}, "finish_reason": "stop"}]},
                {**base, "choices": [], "usage": {
                    "prompt_tokens": 20, "completion_tokens": 5, "total_tokens": 25,
                    "prompt_cache_hit_tokens": 12, "prompt_cache_miss_tokens": 8,
                }},
            ]
            stream = "".join(f"data: {json.dumps(chunk)}\n\n" for chunk in chunks)
            return httpx2.Response(200, text=stream + "data: [DONE]\n\n", headers={"Content-Type": "text/event-stream"})

        def test_model(**kwargs):
            return AgentChatDeepSeek(
                **kwargs, api_base="https://deepseek.test",
                http_client=httpx2.Client(transport=httpx2.MockTransport(model_api)),
                http_async_client=httpx2.AsyncClient(transport=httpx2.MockTransport(model_api)),
            )

        file_http = SimpleNamespace(
            AsyncClient=lambda **kwargs: httpx.AsyncClient(transport=httpx.MockTransport(file_api), **kwargs),
            Timeout=httpx.Timeout,
            HTTPError=httpx.HTTPError,
        )
        with tempfile.TemporaryDirectory() as folder, patch.dict(
            "os.environ", {"DEEPSEEK_API_KEY": "offline-test-key", "DEEPSEEK_MODEL": "deepseek-flash"}
        ), patch(
            "meowagent.web.services.attachments.httpx", file_http,
        ), patch("meowagent.LLM_init.deepseek_init.AgentChatDeepSeek", side_effect=test_model):
            settings = Settings(_env_file=None, data_dir=Path(folder), cookie_secure=False)
            with TestClient(create_app(settings)) as client:
                for username in ("tester", "other"):
                    client.app.state.auth.set_password(username, "temporary-testing-password", create=True)

                def login(username):
                    response = client.post("/api/auth/login", json={
                        "username": username, "password": "temporary-testing-password",
                    })
                    return {"X-CSRF-Token": response.json()["csrf_token"]}

                headers = login("tester")
                conversation = client.post("/api/conversations", headers=headers).json()["id"]
                path = f"/api/conversations/{conversation}"
                forged = client.post(path + "/attachments", headers=headers, files={
                    "files": ("fake.png", b"<html>", "image/png"),
                })
                self.assertEqual(forged.status_code, 415)
                staged = client.post(path + "/attachments", headers=headers, data={"rich": "true"}, files={
                    "files": ("report.pdf", b"%PDF-mock", "application/pdf"),
                })
                self.assertEqual(staged.status_code, 201, staged.text)
                attachment = staged.json()[0]
                self.assertNotIn("remote_id", attachment)
                self.assertFalse(file_requests)
                download = path + f"/attachments/{attachment['id']}"
                self.assertEqual(client.get(download).content, b"%PDF-mock")

                other_headers = login("other")
                other = client.post("/api/conversations", headers=other_headers).json()["id"]
                self.assertEqual(client.get(download).status_code, 404)
                denied = client.post(f"/api/conversations/{other}/runs", headers=other_headers, json={
                    "attachment_ids": [attachment["id"]],
                })
                self.assertEqual(denied.status_code, 404)
                self.assertFalse(file_requests)
                self.assertFalse(chat_requests)

                headers = login("tester")
                initial = client.post(path + "/runs", headers=headers, json={
                    "content": "分析报告", "attachment_ids": [attachment["id"]],
                })
                self.assertIn("attachment.preparing", initial.text)
                self.assertIn("usage.completed", initial.text)
                self.assertIn("run.completed", initial.text)
                self.assertEqual(chat_requests[0]["messages"][-1]["content"][0], {
                    "type": "file", "file_id": "file-api-record-1",
                })
                detail = client.get(path).json()["messages"]
                self.assertEqual(detail[0]["attachments"], [attachment])
                self.assertEqual(detail[1]["usage"], {
                    "input_tokens": 20, "output_tokens": 5, "cache_read_tokens": 12,
                })
                followup = client.post(path + "/runs", headers=headers, json={"content": "继续"})
                self.assertIn("run.completed", followup.text)
                self.assertEqual(len(file_requests), 1)
                self.assertIn("file-api-record-1", json.dumps(chat_requests[-1]["messages"]))

                with client.app.state.database.session() as db:
                    db.get(Attachment, attachment["id"]).expires_at = 0
                renewal = client.post(path + "/runs", headers=headers, json={"content": "再看一次"})
                self.assertIn("run.completed", renewal.text)
                self.assertEqual(len(file_requests), 2)
                self.assertIn("file-api-record-2", json.dumps(chat_requests[-1]["messages"]))
                self.assertNotIn("file-api-record-1", json.dumps(chat_requests[-1]["messages"]))

                json_run = client.post(path + "/runs", headers=headers, json={
                    "content": "返回状态", "output_mode": "json",
                })
                self.assertIn("run.completed", json_run.text)
                self.assertNotIn("response_format", chat_requests[-1])
                self.assertEqual(client.get(path).json()["messages"][-1]["content"], "已读取附件")

                self.assertEqual(client.delete(path, headers=headers).status_code, 200)
                self.assertEqual(client.get(download).status_code, 404)
                self.assertFalse((Path(folder) / "attachments" / attachment["id"]).exists())
                self.assertEqual(file_requests[-1].url.path, "/files/file-api-record-2")
