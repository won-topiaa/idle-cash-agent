"""Locks the HTTP mode of the MCP server.

By default it listens on 127.0.0.1 only, so nothing outside this computer can reach it, and DNS rebinding
protection only accepts Host headers for this computer. --public listens on all interfaces, but only with a
bearer token of 32+ characters from MCP_HTTP_TOKEN in .env (never typed into a chat or committed); every
request without that exact token gets 401.
"""
import hmac, os, sys

MIN_TOKEN = 32
LOCAL_HOSTS = ["127.0.0.1:*", "localhost:*", "[::1]:*"]


class BearerAuth:
    """Pure ASGI middleware: HTTP requests need 'Authorization: Bearer <token>'. Lifespan passes through."""

    def __init__(self, app, token: str):
        self.app, self.token = app, token.encode()

    async def __call__(self, scope, receive, send):
        if scope["type"] == "http":
            got = dict(scope.get("headers") or []).get(b"authorization", b"")
            ok = got.startswith(b"Bearer ") and hmac.compare_digest(got[7:].strip(), self.token)
            if not ok:
                await send({"type": "http.response.start", "status": 401,
                            "headers": [(b"content-type", b"application/json"), (b"www-authenticate", b"Bearer")]})
                await send({"type": "http.response.body", "body": b'{"error":"unauthorized"}'})
                return
        await self.app(scope, receive, send)


def token_from_env() -> str | None:
    try:
        from dotenv import load_dotenv
        load_dotenv()
    except ImportError:
        pass
    t = (os.getenv("MCP_HTTP_TOKEN") or "").strip()
    return t if len(t) >= MIN_TOKEN else None


def build_app(server, public: bool, token: str | None = None):
    from mcp.server.transport_security import TransportSecuritySettings
    if not public:
        sec = TransportSecuritySettings(enable_dns_rebinding_protection=True, allowed_hosts=LOCAL_HOSTS,
                                        allowed_origins=["http://127.0.0.1:*", "http://localhost:*"])
        return server.streamable_http_app(host="127.0.0.1", transport_security=sec)
    if not token:
        raise SystemExit(f"--public needs MCP_HTTP_TOKEN in .env, at least {MIN_TOKEN} characters. "
                         "Make one with: python -c \"import secrets; print(secrets.token_urlsafe(32))\"")
    extra = [h.strip() for h in os.getenv("MCP_ALLOWED_HOSTS", "").split(",") if h.strip()]
    sec = TransportSecuritySettings(enable_dns_rebinding_protection=bool(extra), allowed_hosts=LOCAL_HOSTS + extra,
                                    allowed_origins=[])
    return BearerAuth(server.streamable_http_app(host="0.0.0.0", transport_security=sec), token)


def serve(server, public: bool = False, port: int | None = None):
    import uvicorn
    port = port or int(os.getenv("MCP_HTTP_PORT", "8000"))
    app = build_app(server, public, token_from_env() if public else None)
    host = "0.0.0.0" if public else "127.0.0.1"
    print(f"MCP HTTP on {host}:{port} ({'token required' if public else 'this computer only'})", file=sys.stderr)
    uvicorn.run(app, host=host, port=port, log_level="warning")
