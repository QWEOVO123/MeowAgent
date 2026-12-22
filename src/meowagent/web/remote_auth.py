"""Linux worker adapter. The local users table contains only foreign-key placeholders."""
from fastapi import HTTPException
import httpx
from sqlalchemy.dialects.sqlite import insert

from .models import User
from .security import AuthContext


class RemoteAuth:
    def __init__(self, database, settings):
        self.database = database
        self.client = httpx.Client(
            transport=httpx.HTTPTransport(uds=settings.elevation_socket),
            base_url="http://localhost/internal/auth/", timeout=10, trust_env=False,
            headers={"Authorization": "Bearer " + settings.elevation_worker_key.get_secret_value()},
        )

    def call(self, path, data, context=None):
        if context:
            session = {"token": context.cookie, "csrf": context.csrf_token}
            data = {"session": session, "payload": data} if data is not None else session
        try:
            response = self.client.post(path, json=data)
            result = response.json()
        except (httpx.HTTPError, ValueError):
            raise HTTPException(503, "身份验证服务不可用。") from None
        if not response.is_success:
            raise HTTPException(response.status_code, result.get("detail", "验证失败。"))
        return result

    def login(self, username, password, client, code=None):
        token, user = self.call("login", {"username": username, "password": password, "code": code})
        with self.database.session() as db:
            db.execute(insert(User).values(id=user["id"], username="@" + user["id"].replace("-", "")[:31],
                                           password_hash="!").on_conflict_do_nothing(index_elements=["id"]))
        return token, user

    def authenticate(self, token):
        if not token or len(token) > 256:
            raise HTTPException(401, "请先登录。")
        context = AuthContext(**self.call("session", {"token": token}))
        context.cookie = token
        return context

    def logout(self, context):
        self.call("logout", None, context)

    def change_credentials(self, context, current_password, **kwargs):
        return self.call("credentials", {"current_password": current_password, **kwargs}, context)

    def change_password(self, context, current, replacement):
        self.call("password", {"current_password": current, "new_password": replacement}, context)

    def manage_totp(self, context, password, action, code=None, enrollment=None):
        if action == "setup":
            return self.call("setup", {"password": password}, context)
        return self.call("totp/" + action, {"password": password, "code": code, "enrollment": enrollment}, context)
