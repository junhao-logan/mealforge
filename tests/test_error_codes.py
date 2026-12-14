# tests/test_error_codes.py
"""错误码契约(I18N-2): 后端 ERROR_CODES ↔ 前端 en / zh 翻译。

加一个错误 = 登记码 + 两份翻译; 漏了任何一步这里就红, CI 拦下。
"""
import json
import re
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path

import pytest
from fastapi.security import HTTPAuthorizationCredentials

from app.ai import services as ai_svc
from app.ai.services import EmptyRecipeCatalogError, generate_meal_plan
from app.auth.dependencies import get_current_user
from app.core.errors import ERROR_CODES, AppError
from tests.factories import (
    error_code,
    make_entry,
    make_ingredient,
    make_plan,
    make_stock,
    make_user,
    make_variant,
    utc_today,
)

ROOT = Path(__file__).resolve().parents[1]
LOCALES = {lng: ROOT / "frontend" / "src" / "i18n" / f"{lng}.json" for lng in ("en", "zh")}
ASYNC = pytest.mark.asyncio(loop_scope="session")


def _load(lng: str) -> dict:
    return json.loads(LOCALES[lng].read_text(encoding="utf-8"))


def _lookup(tree: dict, dotted: str):
    node = tree
    for part in dotted.split("."):
        if not isinstance(node, dict) or part not in node:
            return None
        node = node[part]
    return node


def _flatten(tree: dict, prefix: str = "") -> set[str]:
    keys: set[str] = set()
    for k, v in tree.items():
        path = f"{prefix}.{k}" if prefix else k
        keys |= _flatten(v, path) if isinstance(v, dict) else {path}
    return keys


# 源码里出现错误码的写法: AppError(<status>, "code", ...)、code="code"(带码的业务异常)、
# 框架报错映射表的 `401: "code",` 与兜底 `.get(exc.status_code, "code")`(F12)
_CODE_PATTERNS = [
    re.compile(r'AppError\(\s*[^,()]+,\s*"([a-z_]+\.[a-z_]+)"'),
    re.compile(r'\bcode="([a-z_]+\.[a-z_]+)"'),
    re.compile(r'^\s*\d{3}: "([a-z_]+\.[a-z_]+)",', re.M),
    re.compile(r'\.get\(exc\.status_code, "([a-z_]+\.[a-z_]+)"\)'),
]


def _codes_in_source() -> set[str]:
    found: set[str] = set()
    for path in (ROOT / "app").rglob("*.py"):
        if path.name == "errors.py":
            continue
        text = path.read_text(encoding="utf-8")
        for pat in _CODE_PATTERNS:
            found |= set(pat.findall(text))
    return found


# ---------- 契约 ----------

@pytest.mark.parametrize("lng", ["en", "zh"])
def test_every_code_has_translation(lng):
    errors = _load(lng)["errors"]
    missing = [c for c in ERROR_CODES if not isinstance(_lookup(errors, c), str)]
    assert missing == [], f"{lng}.json 缺 errors.<code> 翻译: {missing}"


def test_source_codes_are_registered():
    """静态扫描: 覆盖测试没走到的分支(未登记的码运行时才会炸)。"""
    unregistered = _codes_in_source() - set(ERROR_CODES)
    assert unregistered == set(), f"源码用了未登记的错误码: {sorted(unregistered)}"


def test_registered_codes_are_used():
    """登记处不留死码: 删了报错点就要删登记和翻译。"""
    unused = set(ERROR_CODES) - _codes_in_source()
    assert unused == set(), f"已登记但源码没用到: {sorted(unused)}"


def test_locale_key_sets_match():
    """en / zh 键集合完全一致(不止 errors, 整份 locale)。"""
    en, zh = _flatten(_load("en")), _flatten(_load("zh"))
    assert sorted(en - zh) == [], "zh.json 缺这些键"
    assert sorted(zh - en) == [], "en.json 缺这些键"


def test_unregistered_code_rejected():
    with pytest.raises(ValueError, match="Unregistered error code"):
        AppError(400, "nope.not_registered", "x")


def test_params_are_json_safe():
    """Decimal / date 参数要先转成 JSON 可序列化的值, 否则错误响应本身会 500。"""
    e = AppError(422, "ingredient.quantity_too_large", "x", name="egg",
                 amount=Decimal("1.50"), on=date(2026, 1, 2))
    assert e.detail == {
        "code": "ingredient.quantity_too_large", "message": "x",
        "params": {"name": "egg", "amount": 1.5, "on": "2026-01-02"},
    }
    json.dumps(e.detail)


# ---------- 响应格式 & 典型错误 ----------

@ASYNC
async def test_error_response_shape(api_client):
    client, _, _ = api_client
    r = await client.get("/meal-plans/987654321")
    assert r.status_code == 404
    assert r.json() == {"detail": {
        "code": "meal_plan.not_found",
        "message": "Meal plan 987654321 not found",
        "params": {"id": 987654321},
    }}


# ---------- 框架报错也带错误码(F12) ----------

@pytest.fixture
async def anon_client():
    """不带 token、也不绕过 auth 的客户端: 看框架自己抛的错。DB 依赖换成空的, 不碰数据库。"""
    from httpx import ASGITransport, AsyncClient

    from app.core.database import get_db
    from app.main import app

    async def _no_db():
        yield None

    app.dependency_overrides[get_db] = _no_db
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
        yield c
    app.dependency_overrides.clear()


@ASYNC
async def test_missing_token_has_code(anon_client):
    r = await anon_client.get("/meal-plans")
    assert r.status_code == 401
    assert r.json() == {"detail": {
        "code": "auth.not_authenticated", "message": "Not authenticated", "params": {},
    }}
    assert r.headers["www-authenticate"] == "Bearer"   # 原响应头保留


@ASYNC
async def test_unknown_route_has_code(anon_client):
    r = await anon_client.get("/no-such-route")
    assert r.status_code == 404
    assert error_code(r) == "http.not_found"
    assert r.json()["detail"]["message"] == "Not Found"


@ASYNC
async def test_wrong_method_has_code(anon_client):
    r = await anon_client.delete("/")
    assert r.status_code == 405
    assert error_code(r) == "http.method_not_allowed"
    assert r.headers["allow"] == "GET"


@ASYNC
async def test_other_framework_status_falls_back(anon_client):
    """没列进映射表的状态码 → http.error, params 带 status。"""
    from fastapi import HTTPException

    from app.main import app

    @app.get("/__f12_teapot")
    async def _teapot():
        raise HTTPException(status_code=418, detail="I'm a teapot")

    try:
        r = await anon_client.get("/__f12_teapot")
    finally:
        app.router.routes.pop()   # 别把测试路由留在全局 app 上
    assert r.status_code == 418
    assert r.json() == {"detail": {
        "code": "http.error", "message": "I'm a teapot", "params": {"status": 418},
    }}


@ASYNC
async def test_unhandled_error_is_readable_cross_origin(anon_client, caplog):
    """未捕获异常(F13): 500 JSON 带错误码 + CORS 头, request_id 与日志对得上, 不回传异常原文。"""
    from app.core.config import get_settings
    from app.main import app

    @app.get("/__f13_boom")
    async def _boom():
        raise RuntimeError("secret internal detail")

    origin = get_settings().cors_allowed_origins[0]
    try:
        with caplog.at_level("ERROR", logger="app.core.error_handlers"):
            r = await anon_client.get("/__f13_boom", headers={"Origin": origin})
    finally:
        app.router.routes.pop()
    assert r.status_code == 500
    assert r.headers["access-control-allow-origin"] == origin   # 浏览器读得到响应体
    detail = r.json()["detail"]
    assert detail["code"] == "server.internal_error"
    assert detail["message"] == "Internal server error"
    request_id = detail["params"]["request_id"]
    assert re.fullmatch(r"[0-9a-f]{8}", request_id)
    assert "secret internal detail" not in r.text
    # 日志里有同一个 request_id 和完整堆栈
    [record] = [rec for rec in caplog.records if request_id in rec.getMessage()]
    assert "GET /__f13_boom" in record.getMessage()
    assert record.exc_info and isinstance(record.exc_info[1], RuntimeError)


@ASYNC
async def test_error_after_response_started_is_not_rewritten(anon_client):
    """流式响应发到一半出错: 头已发出改不了, 兜底中间件原样抛出(不会伪造第二个响应头)。"""
    from fastapi.responses import StreamingResponse

    from app.main import app

    async def _chunks():
        yield b"partial"
        raise RuntimeError("mid-stream")

    @app.get("/__f13_stream")
    async def _stream():
        return StreamingResponse(_chunks())

    try:
        with pytest.raises(RuntimeError, match="mid-stream"):
            await anon_client.get("/__f13_stream")
    finally:
        app.router.routes.pop()


@ASYNC
async def test_validation_422_keeps_fastapi_shape(api_client):
    """Pydantic 校验 422 刻意不改(I18N-2): 仍是数组, 前端 parseApiError 单独处理。"""
    client, _, _ = api_client
    r = await client.get("/meal-plans/entries", params={"start": "not-a-date", "end": "x"})
    assert r.status_code == 422
    assert isinstance(r.json()["detail"], list)


@ASYNC
async def test_body_metrics_incomplete_lists_fields(api_client):
    client, _, _ = api_client
    r = await client.post("/users/me/nutrition-goal/compute", json={"goal_type": "maintenance"})
    assert r.status_code == 422
    assert error_code(r) == "nutrition.body_metrics_incomplete"
    assert r.json()["detail"]["params"]["fields"] == [
        "height_cm", "weight_kg", "age", "biological_sex", "activity_level"]


@ASYNC
async def test_goal_not_set(api_client):
    client, _, _ = api_client
    r = await client.get("/users/me/nutrition-goal")
    assert r.status_code == 404
    assert error_code(r) == "nutrition.goal_not_set"


@ASYNC
async def test_entries_range_too_large(api_client):
    client, _, _ = api_client
    r = await client.get("/meal-plans/entries",
                         params={"start": "2026-01-01", "end": "2027-12-31"})
    assert r.status_code == 422
    assert error_code(r) == "validation.date_range_too_large"
    assert r.json()["detail"]["params"] == {"max_days": 400}


@ASYNC
async def test_picks_duplicate_batch(api_client):
    client, session, user = api_client
    today = utc_today()
    egg = await make_ingredient(session, "egg_dup")
    batch = await make_stock(session, user, egg, 100, expires_at=today + timedelta(days=5))
    plan = await make_plan(session, user, start=today, end=today)
    variant = await make_variant(session, (egg, 50))
    entry = await make_entry(session, plan, variant, servings=1, day=today)

    r = await client.put(f"/meal-plans/{plan.id}/entries/{entry.id}/picks",
                         json={"ingredient_id": egg.id, "inventory_item_ids": [batch.id, batch.id]})
    assert r.status_code == 400
    assert error_code(r) == "picks.duplicate_batch"


@ASYNC
async def test_commit_draft_with_unknown_ingredient(api_client):
    client, _, _ = api_client
    r = await client.post("/meal-plans/generate/commit", json={
        "start_date": utc_today().isoformat(),
        "entries": [{"day_offset": 0, "meal_type": "lunch", "new_recipe": {
            "name": "x", "instructions": "x",
            "ingredients": [{"ingredient_id": 987654321, "amount": 10}]}}],
    })
    assert r.status_code == 400
    assert error_code(r) == "ai.draft_unknown_ingredient"
    assert r.json()["detail"]["params"] == {"id": 987654321}


@ASYNC
async def test_empty_catalog_codes_distinguish_reason(db, monkeypatch):
    """同是 400, 两种原因两个码:
    不允许现编 → no_recipes; 允许现编但库存无食材 → no_stock_ingredients。"""
    u = await make_user(db, clerk="u_codes")

    async def fake_raw(prompt):
        raise AssertionError("不该调 AI")
    monkeypatch.setattr(ai_svc, "generate_meal_plan_raw", fake_raw)

    with pytest.raises(EmptyRecipeCatalogError) as e1:
        await generate_meal_plan(db, u, start_date=utc_today())
    assert e1.value.code == "ai.no_recipes"

    with pytest.raises(EmptyRecipeCatalogError) as e2:
        await generate_meal_plan(db, u, start_date=utc_today(),
                                 ingredient_source="inventory", recipe_source="new")
    assert e2.value.code == "ai.no_stock_ingredients"


@ASYNC
async def test_invalid_token_code(db):
    """验签失败(WSL 时钟漂移时就是这条) → auth.invalid_token。坏 token 在解析头部就失败, 不联网。"""
    creds = HTTPAuthorizationCredentials(scheme="Bearer", credentials="not-a-jwt")
    with pytest.raises(AppError) as e:
        await get_current_user(creds=creds, db=db)
    assert e.value.status_code == 401
    assert e.value.code == "auth.invalid_token"
