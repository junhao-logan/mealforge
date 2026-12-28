"""只读诊断(I28): 小票里的品牌商品为什么没对上 USDA 品牌库。

看最近 3 次小票识别: 模型每个食物行给没给 brand; 再用生产的 USDA key 实际搜一次品牌库,
打印前 5 条记录(描述、brandOwner、brandName、packageWeight)和 parse_branded 选中了哪条、耗时。
不打印 key 和连接串; 数据库事务 READ ONLY, 不写任何数据, 也不写 Redis 缓存。

由 .github/workflows/prod-readonly-check.yml 手动触发, 在 Fly 机器内运行。
运行: python -m app.ops.check_branded
"""
import asyncio
import json
import time

from sqlalchemy import text

from app.ai import usda
from app.core.config import get_settings
from app.core.database import engine
from app.ingredients.access import normalize_name


async def probe(brand: str, product: str | None) -> None:
    query = normalize_name(f"{brand} {product or ''}")
    start = time.monotonic()
    try:
        payload = await usda._search_branded(query)
    except Exception as e:  # noqa: BLE001 —— 诊断脚本: 什么错都打印出来
        print(f"    search {query!r} FAILED after {time.monotonic() - start:.1f}s: {e!r}")
        return
    foods = payload.get("foods") or []
    took = time.monotonic() - start
    print(f"    search {query!r}: {took:.1f}s, totalHits={payload.get('totalHits')}")
    for f in foods[:5]:
        kcal = next((n.get("value") for n in f.get("foodNutrients") or []
                     if n.get("nutrientId") in (1008, 2047, 2048)), None)
        print(f"      fdc={f.get('fdcId')} desc={f.get('description')!r} "
              f"owner={f.get('brandOwner')!r} brandName={f.get('brandName')!r} "
              f"package={f.get('packageWeight')!r} kcal={kcal}")
    pick = usda.parse_branded(payload, brand, product)
    print(f"    parse_branded -> {pick.fdc_id + ' ' + pick.display_name() if pick else None}")


# 固定样例(Logan 实测小票里的商品): 不依赖最近的识别记录, 直接看品牌库怎么返回
SAMPLES = [
    ("Alexia", "sweet potato waffle fries"),
    ("Tastee Choice", "jumbo breaded shrimp"),
    ("Doritos", "nacho cheese tortilla chips"),
    ("House Foods", "tofu medium"),
    ("SeaPak", "calamari"),
]


async def main() -> None:
    s = get_settings()
    print("usda key set:", bool(s.usda_api_key), "timeout:", s.usda_timeout_seconds)
    async with engine.connect() as conn:
        await conn.execute(text("SET TRANSACTION READ ONLY"))
        rows = (await conn.execute(text(
            "SELECT id, kind, model, created_at, raw_response FROM ai_generation_logs "
            "WHERE kind IN ('receipt', 'receipt_fallback') ORDER BY id DESC LIMIT 3"
        ))).all()
        await conn.rollback()

    for log_id, kind, model, created_at, raw in rows:
        print(f"\nlog {log_id} {kind} {model} {created_at:%Y-%m-%d %H:%M}")
        try:
            lines = (json.loads(raw or "{}") or {}).get("lines") or []
        except ValueError:
            print("  raw_response is not JSON")
            continue
        for ln in lines:
            if ln.get("kind") != "food":
                continue
            names = ln.get("names") or {}
            brand = ln.get("brand")
            print(f"  {ln.get('raw_text')!r}: brand={brand!r} en={names.get('en')!r}")
            if brand:
                await probe(brand, names.get("en"))

    print("\nsamples:")
    for brand, product in SAMPLES:
        print(f"  {brand} / {product}")
        await probe(brand, product)


if __name__ == "__main__":
    asyncio.run(main())
