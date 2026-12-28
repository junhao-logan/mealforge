"""只读实验(I28): USDA 品牌库搜索怎么写才能把指定牌子排到前面。

对几个实测商品试不同写法(普通 / 必含词 + / 引号 / brandOwner 参数 / 更大 pageSize),
打印每种写法前 50 条里有几条是这个牌子、第一条这个牌子的商品是什么。不读写数据库, 不写缓存。
运行: python -m app.ops.probe_branded_query
"""
import asyncio
import time

import httpx

from app.ai.usda import SEARCH_URL, _squash
from app.core.config import get_settings

CASES = [
    ("Alexia", "sweet potato waffle fries"),
    ("SeaPak", "calamari"),
    ("Tastee Choice", "jumbo breaded shrimp"),
    ("House Foods", "tofu medium"),
]


def text_of(f: dict) -> str:
    return " ".join(str(f.get(k) or "") for k in ("brandName", "brandOwner", "description"))


def variants(brand: str, product: str) -> list[tuple[str, dict]]:
    plus = " ".join(f"+{w}" for w in brand.lower().split())
    return [
        ("plain", {"query": f"{brand} {product}"}),
        ("plus-brand", {"query": f"{plus} {product}"}),
        ("quoted-brand", {"query": f'"{brand}" {product}'}),
        ("brandName-field", {"query": f"brandName:{brand.lower().replace(' ', '')} {product}"}),
        ("brand-only", {"query": brand}),
    ]


async def main() -> None:
    s = get_settings()
    async with httpx.AsyncClient(timeout=10) as client:
        for brand, product in CASES:
            print(f"\n== {brand} / {product}")
            want = _squash(brand)
            for name, body in variants(brand, product):
                start = time.monotonic()
                try:
                    resp = await client.post(
                        SEARCH_URL, params={"api_key": s.usda_api_key},
                        json={**body, "dataType": ["Branded"], "pageSize": 50},
                    )
                    resp.raise_for_status()
                    data = resp.json()
                except Exception as e:  # noqa: BLE001
                    print(f"  {name}: FAILED {e!r}")
                    continue
                foods = data.get("foods") or []
                hits = [f for f in foods if want in _squash(text_of(f))]
                first = hits[0] if hits else None
                rank = foods.index(first) + 1 if first else None
                desc = first and f"{first.get('description')!r} pkg={first.get('packageWeight')!r}"
                took = time.monotonic() - start
                print(f"  {name}: {took:.1f}s total={data.get('totalHits')} "
                      f"brand-hits-in-50={len(hits)} first-rank={rank} first={desc}")
                for f in hits[:6]:
                    pkg = f.get("packageWeight")
                    print(f"      {f.get('fdcId')} {f.get('description')!r} pkg={pkg!r}")


if __name__ == "__main__":
    asyncio.run(main())
