"""URL checks shared by HTTP and browser tools."""

import ipaddress
from urllib.parse import urlsplit


def _fetch_payload(url):
    url = url.strip()
    parsed = urlsplit(url)
    host = parsed.hostname
    if len(url) > 8192 or parsed.scheme not in {"http", "https"} or not host or parsed.username is not None:
        raise ValueError("请提供不含登录凭据的 HTTP(S) 网页链接。")
    try:
        public = ipaddress.ip_address(host).is_global
    except ValueError:
        domain = host.rstrip(".").lower()
        public = "." in domain and not domain.endswith((".localhost", ".local", ".internal"))
    if not public:
        raise ValueError("请提供可公开访问的网页地址。")
    return {"url": parsed._replace(fragment="").geturl()}
