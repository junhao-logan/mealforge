"""只读诊断(I28): 品牌商品在 USDA 品牌库里搜得到吗、会选中哪条。

只搜下面固定的样例商品(公开的牌子名), 不读数据库、不读任何用户的小票记录 ——
仓库是公开的, Actions 日志谁都能看, 这里只能打印公开信息。
打印每次搜索里和商品名有词重合的前 8 条记录(描述、brandOwner、brandName、packageWeight)、
parse_branded 选中了哪条、耗时。key 走请求头, 不会出现在日志里; 
通用库部分和线上一样会写 Redis 缓存。

由 .github/workflows/prod-readonly-check.yml 手动触发, 在 Fly 机器内运行。
运行: python -m app.ops.check_branded
"""
import asyncio
import logging
import time

from app.ai import usda
from app.core.config import get_settings
from app.core.redis import redis_client


async def probe(brand: str, product: str | None) -> None:
    query = usda.branded_query(brand, product)
    start = time.monotonic()
    try:
        payload = await usda._search_branded(query)
    except Exception as e:  # noqa: BLE001 —— 诊断脚本: 什么错都打印出来
        print(f"    search {query!r} FAILED after {time.monotonic() - start:.1f}s: "
              f"{type(e).__name__}")
        return
    foods = payload.get("foods") or []
    took = time.monotonic() - start
    print(f"    search {query!r}: {took:.1f}s, totalHits={payload.get('totalHits')}")
    # 只列和商品名有词重合的, 看得出规则为什么没选它
    words = usda._tokens(product or "")
    near = [f for f in foods if words & usda._tokens(f.get("description"))]
    for f in near[:8]:
        kcal = next((n.get("value") for n in f.get("foodNutrients") or []
                     if n.get("nutrientId") in (1008, 2047, 2048)), None)
        print(f"      fdc={f.get('fdcId')} desc={f.get('description')!r} "
              f"owner={f.get('brandOwner')!r} brandName={f.get('brandName')!r} "
              f"package={f.get('packageWeight')!r} kcal={kcal}")
    pick = usda.parse_branded(payload, brand, product)
    print(f"    parse_branded -> {pick.fdc_id + ' ' + pick.display_name() if pick else None}")


# 商品搜索(I32)的样例: 店牌调料收录了多少、排序好不好用。只列描述, 不挑
CATALOG = [
    ("Good & Gather", "spice"), ("Good & Gather", "seasoning"),
    ("Good & Gather", "garlic powder"), ("Good & Gather", "ground cumin"),
    ("Good & Gather", "black pepper"), ("Good & Gather", "paprika"),
    ("Good & Gather", "diced tomatoes"), ("Great Value", "garlic powder"),
    ("", "garlic powder"), ("", "mccormick paprika"),
]


async def catalog(brand: str, words: str) -> None:
    query = usda.strict_query(brand, words)
    try:
        payload = await usda._search_branded(query)
    except Exception as e:  # noqa: BLE001
        print(f"  {query!r} FAILED {type(e).__name__}")
        return
    found = usda.parse_products(payload, brand, words)
    print(f"  {query!r}: totalHits={payload.get('totalHits')} shown={len(found)}")
    for m in found:
        print(f"      {m.fdc_id} {m.display_name()!r} package={m.package_grams} "
              f"kcal={m.calories} rounded={m.label_rounded}")


# 固定样例: 常见超市品牌商品, 只用公开的牌子名和品名
SAMPLES = [
    ("Alexia", "sweet potato waffle fries"),
    ("Tastee Choice", "jumbo breaded shrimp"),
    ("Doritos", "nacho cheese tortilla chips"),
    ("House Foods", "tofu medium"),
    ("SeaPak", "calamari"),
    ("First Street", "mushrooms"),
    ("First Street", "heavy whipping cream"),
    ("Fairlife", "2% milk"),
    ("NongShim", "shin ramyun"),
    ("NongShim", "shin ramen"),
    ("NongShim", "shin ramyun toomba"),
]


# 通用库(lookup_strict)的样例: 前面的该对上生的那条, 最后几个不该对上
GENERIC = [
    "mushrooms", "mung beans", "mung bean sprouts", "napa cabbage", "red onions",
    "tomatoes", "almonds", "shrimp", "spice", "canned tomatoes", "seasoning",
    "2% milk", "heavy whipping cream", "beer", "shin ramyun toomba", "jumbo breaded shrimp",
    "sweet potato waffle fries",
    "garlic powder", "onion powder", "cumin", "ground cumin", "black pepper", "paprika",
    "chili powder", "cinnamon", "oregano", "italian seasoning", "turmeric", "cayenne pepper",
    "red pepper flakes", "bay leaves", "ginger", "salt", "five spice powder",
]


async def main() -> None:
    # 缓存出错的日志带 Redis 主机名, 这里的输出是公开的: 只报连不连得上
    logging.getLogger("app.core.cache").setLevel(logging.CRITICAL)
    s = get_settings()
    for attempt in range(3):
        try:
            await redis_client.ping()
            print("redis: ok")
            break
        except Exception as e:  # noqa: BLE001
            print(f"redis: FAILED (try {attempt + 1}) {type(e).__name__}")
            await asyncio.sleep(3)
    print("usda key set:", bool(s.usda_api_key), "timeout:", s.usda_timeout_seconds)
    print("generic:")
    for name in GENERIC:
        try:
            m = await usda.lookup_strict(name)      # 和线上走同一条路(含缓存)
        except Exception as e:  # noqa: BLE001
            print(f"  {name} FAILED {type(e).__name__}")
            continue
        print(f"  {name} -> {f'{m.fdc_id} {m.description} {m.calories}' if m else None}")
    print("catalog:")
    for brand, words in CATALOG:
        await catalog(brand, words)
    print("samples:")
    for brand, product in SAMPLES:
        print(f"  {brand} / {product}")
        await probe(brand, product)


if __name__ == "__main__":
    asyncio.run(main())
