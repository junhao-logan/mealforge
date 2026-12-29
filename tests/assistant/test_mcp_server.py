"""MCP 接口(D-AI13): 登录校验 + 协议层。用自己签的 token 走真实 HTTP 路径。"""
import asyncio
import json
import time
from contextlib import asynccontextmanager
from types import SimpleNamespace

import jwt
import pytest
import pytest_asyncio
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.assistant import mcp_server
from app.auth import dependencies as auth
from app.core.config import get_settings
from app.core.error_handlers import install_error_handlers
from tests.factories import make_ingredient, make_stock, make_user

pytestmark = pytest.mark.asyncio(loop_scope="session")

URL = "https://api.test/mcp"
KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)
HEADERS = {"Accept": "application/json, text/event-stream"}


def make_token(*, typ="at+jwt", key=KEY, drop=(), **over) -> str:
    now = int(time.time())
    claims = {
        "iss": get_settings().clerk_issuer, "sub": "u_main", "aud": URL,
        "iat": now, "exp": now + 600, "client_id": "claude", "scope": "profile", **over,
    }
    return jwt.encode(
        {k: v for k, v in claims.items() if k not in drop}, key, algorithm="RS256",
        headers={"typ": typ},
    )


@pytest_asyncio.fixture(loop_scope="session")
async def mcp_client(db, monkeypatch):
    monkeypatch.setattr(auth, "_jwks_client", SimpleNamespace(
        get_signing_key_from_jwt=lambda _: SimpleNamespace(key=KEY.public_key())
    ))

    @asynccontextmanager
    async def session():
        yield db
    monkeypatch.setattr(mcp_server, "read_session", session)

    app = FastAPI()
    install_error_handlers(app)
    run = mcp_server.install_mcp(app, URL, get_settings().clerk_issuer)
    # run() 里有 anyio cancel scope, 进出必须在同一个 task; pytest-asyncio 的 fixture 前后半段
    # 不保证同 task, 所以放进一个专门的 task(线上是同一个 lifespan task, 没有这个问题)
    ready, stop = asyncio.Event(), asyncio.Event()

    async def serve():
        async with run():
            ready.set()
            await stop.wait()
    server = asyncio.create_task(serve())
    await ready.wait()
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="https://api.test"
    ) as client:
        yield client
    stop.set()
    await server


async def rpc(client, method, params=None, *, token=None, **headers):
    auth_header = {"Authorization": f"Bearer {token}"} if token else {}
    return await client.post(
        "/mcp", json={"jsonrpc": "2.0", "id": 1, "method": method, "params": params or {}},
        headers={**HEADERS, **auth_header, **headers},
    )


async def call(client, name, args=None, *, token=None):
    r = await rpc(
        client, "tools/call", {"name": name, "arguments": args or {}}, token=token or make_token()
    )
    assert r.status_code == 200, r.text
    return r.json()["result"]


async def test_no_token_gets_401_pointing_to_metadata(mcp_client):
    r = await rpc(mcp_client, "tools/list")
    assert r.status_code == 401
    meta_url = "https://api.test/.well-known/oauth-protected-resource/mcp"
    assert f'resource_metadata="{meta_url}"' in r.headers["www-authenticate"]
    meta = (await mcp_client.get(meta_url)).json()
    assert meta["resource"] == URL
    assert meta["authorization_servers"] == [get_settings().clerk_issuer.rstrip("/")]


@pytest.mark.parametrize("token", [
    pytest.param(lambda: make_token(typ="JWT"), id="web-session-token"),
    pytest.param(lambda: make_token(aud="https://other.test/mcp"), id="other-audience"),
    pytest.param(lambda: make_token(drop=("aud",)), id="no-audience"),
    pytest.param(lambda: make_token(exp=int(time.time()) - 10), id="expired"),
    pytest.param(lambda: make_token(iss="https://evil.test"), id="other-issuer"),
    pytest.param(
        lambda: make_token(key=rsa.generate_private_key(public_exponent=65537, key_size=2048)),
        id="other-key",
    ),
    pytest.param(lambda: "garbage", id="garbage"),
])
async def test_bad_tokens_rejected(mcp_client, token):
    r = await rpc(mcp_client, "tools/list", token=token())
    assert r.status_code == 401


async def test_all_tools_are_marked_read_only_and_take_no_user_argument(mcp_client):
    r = await rpc(mcp_client, "tools/list", token=make_token())
    listed = {t["name"]: t for t in r.json()["result"]["tools"]}
    assert set(listed) == {
        "get_inventory", "get_nutrition_day", "get_meal_plan",
        "find_cookable_recipes", "search_recipes", "get_recipe",
    }
    for t in listed.values():
        assert t["annotations"]["readOnlyHint"] is True
        assert not any("user" in p for p in t["inputSchema"].get("properties", {}))


async def test_call_returns_only_the_token_owners_data(mcp_client, db):
    me, other = await make_user(db, "u_main"), await make_user(db, "u_other")
    await make_stock(db, me, await make_ingredient(db, "egg"), 100)
    await make_stock(db, other, await make_ingredient(db, "secret"), 100)
    result = await call(mcp_client, "get_inventory", {"timezone": "Asia/Shanghai"})
    assert not result.get("isError")
    data = json.loads(result["content"][0]["text"])
    assert [i["name"] for i in data["items"]] == ["egg"]


async def test_every_tool_runs_with_default_arguments(mcp_client, db):
    await make_user(db, "u_main")
    for name in ("get_inventory", "get_nutrition_day", "get_meal_plan",
                 "find_cookable_recipes", "search_recipes"):
        assert not (await call(mcp_client, name)).get("isError"), name


async def test_errors_are_readable_by_the_model(mcp_client, db):
    unknown = await call(mcp_client, "get_inventory", token=make_token(sub="nobody"))
    assert unknown["isError"] and "Open the MealForge app" in unknown["content"][0]["text"]
    await make_user(db, "u_main")
    missing = await call(mcp_client, "get_recipe", {"recipe_id": 999999})
    assert missing["isError"] and "not found" in missing["content"][0]["text"]


async def test_cross_site_browser_request_rejected(mcp_client):
    r = await rpc(mcp_client, "tools/list", token=make_token(), Origin="https://evil.test")
    assert r.status_code == 403
    r = await rpc(mcp_client, "tools/list", token=make_token(), Origin="https://claude.ai")
    assert r.status_code == 200


async def test_read_session_refuses_writes(_engine, monkeypatch):
    monkeypatch.setattr(mcp_server, "SessionLocal", async_sessionmaker(_engine))
    async with mcp_server.read_session() as db:
        with pytest.raises(DBAPIError, match="read-only transaction"):
            await db.execute(text("INSERT INTO users (clerk_user_id) VALUES ('x')"))


async def test_disabled_without_url_and_unknown_paths_keep_error_codes(mcp_client):
    app = FastAPI()
    before = len(app.router.routes)
    async with mcp_server.install_mcp(app, "", "https://x.test")():
        assert len(app.router.routes) == before
    r = await mcp_client.get("/nope")
    assert r.status_code == 404 and r.json()["detail"]["code"] == "http.not_found"
