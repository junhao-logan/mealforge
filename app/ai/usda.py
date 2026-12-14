# app/ai/usda.py
"""USDA FoodData Central 按名查营养(BACKLOG E2 / D-AI11)。

AI 新建食材时, 用它的英文名搜 FoodData Central(只搜 Foundation + SR Legacy, 与内置种子同源),
取第一条结果的每 100 g 营养。任何失败(没配 key / 超时 / 网络 / 格式不对 / 搜不到)都返回 None,
调用方退回 AI 估算 —— 外部 API 只是「更准」的增强, 绝不让生成失败。

缓存: 同一个查询词的结果(包括「搜不到」)在 Redis 存 30 天, 避开每小时 1000 次的限额;
出错不缓存(下次再试)。Redis 不可用时 cache.py 静默降级。
"""
from __future__ import annotations

import logging
from collections.abc import Iterable
from dataclasses import asdict, dataclass
from decimal import Decimal

import httpx

from app.core.cache import cache_get, cache_set
from app.core.config import get_settings
from app.core.redis import redis_client
from app.ingredients.access import normalize_name
from app.ingredients.seed_ingredients import (
    ENERGY_PRIORITY,
    NUTRIENT_CARB,
    NUTRIENT_FAT,
    NUTRIENT_PROTEIN,
)
from app.ingredients.usda_portions import parse_portions

logger = logging.getLogger(__name__)

SEARCH_URL = "https://api.nal.usda.gov/fdc/v1/foods/search"
FOODS_URL = "https://api.nal.usda.gov/fdc/v1/foods"
FOODS_BATCH = 20        # /v1/foods 一次最多 20 个 fdcIds
DATA_TYPES = ["Foundation", "SR Legacy"]
CACHE_TTL = 30 * 24 * 3600
CACHE_PREFIX = "usda:search:v1:"
PORTIONS_CACHE_PREFIX = "usda:portions:v1:"


@dataclass(frozen=True)
class UsdaMatch:
    """一条 USDA 记录: FDC 编号 + 描述 + 每 100 g 四宏量(没有的项为 None, D2: 0 ≠ unknown)。"""
    fdc_id: str
    description: str
    calories: float | None
    protein: float | None
    carbs: float | None
    fat: float | None

    def per100g(self) -> dict:
        return {"calories": self.calories, "protein": self.protein,
                "carbs": self.carbs, "fat": self.fat}


def parse_first_food(payload: dict) -> UsdaMatch | None:
    """从 /foods/search 的响应里取第一条; 没有结果或没有热量 → None。
    热量按种子脚本同一优先级取(1008 → 2048 → 2047, 都是 kcal)。"""
    foods = payload.get("foods") or []
    if not foods:
        return None
    food = foods[0]
    values: dict[int, float] = {}
    for n in food.get("foodNutrients") or []:
        nid, val = n.get("nutrientId"), n.get("value")
        if isinstance(nid, int) and isinstance(val, (int, float)):
            values.setdefault(nid, float(val))
    calories = next((values[i] for i in ENERGY_PRIORITY if i in values), None)
    if calories is None or food.get("fdcId") is None:
        return None
    return UsdaMatch(
        fdc_id=str(food["fdcId"]),
        description=str(food.get("description") or ""),
        calories=calories,
        protein=values.get(NUTRIENT_PROTEIN),
        carbs=values.get(NUTRIENT_CARB),
        fat=values.get(NUTRIENT_FAT),
    )


async def _search(query: str) -> dict:
    """真调 API(测试里 monkeypatch 掉)。POST 才能稳定传 dataType 数组。"""
    settings = get_settings()
    async with httpx.AsyncClient(timeout=settings.usda_timeout_seconds) as client:
        resp = await client.post(
            SEARCH_URL,
            params={"api_key": settings.usda_api_key},
            json={"query": query, "dataType": DATA_TYPES, "pageSize": 1},
        )
        resp.raise_for_status()
        return resp.json()


async def lookup(name: str | None) -> UsdaMatch | None:
    """按英文名查 USDA。没配 key / 没名字 → None; 出任何错 → None(记 warning, 不缓存)。"""
    if not name or not get_settings().usda_api_key:
        return None
    query = normalize_name(name)
    key = CACHE_PREFIX + query
    cached = await cache_get(redis_client, key)
    if cached is not None:
        return UsdaMatch(**cached) if cached else None     # {} = 缓存的「搜不到」

    try:
        match = parse_first_food(await _search(query))
    except (httpx.HTTPError, ValueError, TypeError, KeyError) as e:
        logger.warning("USDA lookup failed for %r: %s", query, e)
        return None
    await cache_set(redis_client, key, asdict(match) if match else {}, ttl=CACHE_TTL)
    return match


# ── 份量(E6, 修订 10)──

async def fetch_foods(fdc_ids: list[str], *, timeout: float | None = None) -> list[dict]:
    """真调 /v1/foods 取完整记录(含 foodPortions), 自动按 20 个一批。出错直接抛, 由调用方决定降级。
    format=full 默认带上全部营养素, 一批 15 条响应很大(线上 3 秒读超时); 份量不需要营养,
    只要一项热量(208)把响应压小。timeout 不传 = 设置里的 usda_timeout_seconds(AI 路径);
    运维命令传更长的。测试里 monkeypatch 掉。"""
    settings = get_settings()
    foods: list[dict] = []
    timeout = settings.usda_timeout_seconds if timeout is None else timeout
    async with httpx.AsyncClient(timeout=timeout) as client:
        for i in range(0, len(fdc_ids), FOODS_BATCH):
            resp = await client.post(
                FOODS_URL,
                params={"api_key": settings.usda_api_key},
                json={
                    "fdcIds": [int(x) for x in fdc_ids[i:i + FOODS_BATCH]],
                    "format": "full", "nutrients": [208],
                },
            )
            resp.raise_for_status()
            foods.extend(f for f in resp.json() if isinstance(f, dict))
    return foods


async def portions_for(fdc_ids: Iterable[str]) -> dict[str, dict[str, Decimal]]:
    """AI 新建食材时用(E6): {fdc_id: {单位: 每 1 个多少克}}, 只含白名单单位。

    和 lookup 一样只是增强: 没配 key / 出错 → 缺的那几条当没有(记 warning, 不缓存)。
    结果(含「没有可用份量」)按 fdc_id 在 Redis 存 30 天。"""
    ids = sorted({str(x) for x in fdc_ids if x})
    if not ids or not get_settings().usda_api_key:
        return {}
    out: dict[str, dict[str, Decimal]] = {}
    todo = []
    for fdc in ids:
        cached = await cache_get(redis_client, PORTIONS_CACHE_PREFIX + fdc)
        if cached is None:
            todo.append(fdc)
        else:
            out[fdc] = {u: Decimal(g) for u, g in cached.items()}
    if not todo:
        return out
    try:
        foods = await fetch_foods(todo)
    except (httpx.HTTPError, ValueError, TypeError, KeyError) as e:
        logger.warning("USDA portions failed for %s: %s", todo, e)
        return out
    got = {str(f.get("fdcId")): parse_portions(f).units for f in foods}
    for fdc in todo:
        units = got.get(fdc, {})
        out[fdc] = units
        await cache_set(
            redis_client, PORTIONS_CACHE_PREFIX + fdc,
            {u: str(g) for u, g in units.items()}, ttl=CACHE_TTL,
        )
    return out
