# scripts/bench/run.py
"""主要接口的服务端延迟 p50 / p95 / p99(D-P5)。

用法(仓库根目录, 先跑 seed.py):
    DATABASE_URL=postgresql+asyncpg://.../mealforge_bench uv run python -m scripts.bench.run \
        --label baseline --out docs/bench/baseline.json [--explain]

做法:
- 进程内跑真实的 FastAPI 应用(httpx ASGITransport), 连真实 Postgres + Redis。
  测到的是「应用 + 数据库」的处理时间, 不含网络往返和 Clerk 验签(验签被换成按 clerk id 查用户,
  和真实鉴权里的查用户那一步一样)。
- 顺序请求(并发 1): 测的是单次请求的快慢, 不是吞吐。
- 每个场景先预热 --warmup 次, 再测 --runs 次; daily-summary「未命中」每次请求前先删缓存 key。
- --explain: 额外把食材搜索实际发出的 SQL 拿去跑 EXPLAIN (ANALYZE, BUFFERS)。
"""
from __future__ import annotations

import argparse
import asyncio
import json
import math
import os
import platform
import statistics
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from fastapi import Depends
from sqlalchemy import event, select, text
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import AsyncSession

from scripts.bench.seed import BENCH_CLERK_ID


@dataclass
class Scenario:
    name: str
    path: str
    before_each: Callable[[], Awaitable[None]] | None = None


def pct(sorted_ms: list[float], p: float) -> float:
    """最近秩法分位数(nearest-rank), 不插值: p95 就是真实出现过的第 95% 那次。"""
    k = max(0, min(len(sorted_ms) - 1, math.ceil(p / 100 * len(sorted_ms)) - 1))
    return sorted_ms[k]


async def main(args: argparse.Namespace) -> None:
    from httpx import ASGITransport, AsyncClient

    from app.auth.dependencies import get_current_user
    from app.core.cache import summary_key
    from app.core.database import engine, get_db
    from app.core.redis import redis_client
    from app.main import app
    from app.meal_plans.models import MealPlan
    from app.users.models import User

    db_name = make_url(str(engine.url)).database or ""
    if "bench" not in db_name:
        raise SystemExit(f"拒绝运行: 库名 {db_name!r} 不含 'bench'。")

    async def bench_user(db: AsyncSession = Depends(get_db)) -> User:
        return (await db.execute(
            select(User).where(User.clerk_user_id == BENCH_CLERK_ID)
        )).scalar_one()

    app.dependency_overrides[get_current_user] = bench_user

    async with engine.connect() as conn:
        uid = (await conn.execute(
            select(User.id).where(User.clerk_user_id == BENCH_CLERK_ID)
        )).scalar_one()
        plan_id = (await conn.execute(
            select(MealPlan.id).where(MealPlan.user_id == uid).order_by(MealPlan.start_date)
            .offset(2).limit(1)   # 包含今天的那一周
        )).scalar_one()
        n_ing = (await conn.execute(text("SELECT count(*) FROM ingredients"))).scalar_one()
        pg_version = (await conn.execute(text("SHOW server_version"))).scalar_one()
        collation = (await conn.execute(text(
            "SELECT datcollate FROM pg_database WHERE datname = current_database()"
        ))).scalar_one()

    today = datetime.now(UTC).date()
    week_start = today - timedelta(days=today.weekday())
    week_end = week_start + timedelta(days=6)

    async def drop_summary() -> None:
        await redis_client.delete(summary_key(uid, today))

    scenarios = [
        # 参数照搬前端: 加库存弹窗默认 limit=50 + sort=recent; 切「按名字」时带 lang
        Scenario("食材搜索 · 英文常见词 chicken", "/ingredients?name=chicken&limit=50&sort=recent"),
        Scenario("食材搜索 · 中文常见词 鸡胸",
                 "/ingredients?name=鸡胸&limit=50&sort=name&lang=zh"),
        Scenario("食材搜索 · 精确长词(少量命中)",
                 "/ingredients?name=walnuts, premium, smoked&limit=50&sort=recent"),
        Scenario("食材搜索 · 无结果 zzzz", "/ingredients?name=zzzz&limit=50&sort=recent"),
        Scenario("食材浏览 · 按中文名排序", "/ingredients?limit=50&sort=name&lang=zh"),
        # 打开加库存弹窗的默认请求(不搜索, sort=recent); I20 起按最近使用排
        Scenario("食材浏览 · 最近使用(打开弹窗)", "/ingredients?limit=50&sort=recent"),
        # D-P6 起才有的行为(基线里没有可比数字)
        Scenario("食材搜索 · 词中间 breast", "/ingredients?name=breast&limit=50&sort=recent"),
        Scenario("食材搜索 · 单个汉字 蛋", "/ingredients?name=蛋&limit=50&sort=recent"),
        Scenario("食材搜索 · 拼写容错 chiken", "/ingredients?name=chiken&limit=50&sort=recent"),
        Scenario("每日营养 · 缓存未命中", f"/meal-plans/daily-summary?date={today}",
                 before_each=drop_summary),
        Scenario("每日营养 · 缓存命中", f"/meal-plans/daily-summary?date={today}"),
        Scenario("周计划详情", f"/meal-plans/{plan_id}"),
        Scenario("日历 · 一周餐次", f"/meal-plans/entries?start={week_start}&end={week_end}"),
        Scenario("库存列表", "/inventory"),
        Scenario("库存预留视图", "/inventory/reservations"),
        Scenario("采购缺口预览", "/shopping-lists/preview"),
        Scenario("菜谱列表", "/recipes?limit=20"),
        Scenario("反向推荐", "/recipes/recommendations"),
    ]
    if args.only:
        scenarios = [s for s in scenarios if any(k in s.name for k in args.only)]

    results = []
    transport = ASGITransport(app=app)
    # ASGITransport 不跑 lifespan; 手动进入, 让启动逻辑(如 D-P7 的 gc.freeze)与 uvicorn 一致
    async with (
        app.router.lifespan_context(app),
        AsyncClient(transport=transport, base_url="http://bench") as client,
    ):
        for sc in scenarios:
            samples: list[float] = []
            for i in range(args.warmup + args.runs):
                if sc.before_each:
                    await sc.before_each()
                t0 = time.perf_counter()
                resp = await client.get(sc.path)
                ms = (time.perf_counter() - t0) * 1000
                if resp.status_code != 200:
                    raise SystemExit(f"{sc.name}: HTTP {resp.status_code} {resp.text[:300]}")
                if i >= args.warmup:
                    samples.append(ms)
            samples.sort()
            row = {
                "scenario": sc.name, "path": sc.path, "runs": args.runs,
                "p50_ms": round(pct(samples, 50), 2), "p95_ms": round(pct(samples, 95), 2),
                "p99_ms": round(pct(samples, 99), 2), "mean_ms": round(statistics.mean(samples), 2),
                "items": len(resp.json()) if isinstance(resp.json(), list) else None,
            }
            results.append(row)
            print(f"  {sc.name:<28} p50 {row['p50_ms']:>8.2f}  p95 {row['p95_ms']:>8.2f}  "
                  f"p99 {row['p99_ms']:>8.2f} ms", flush=True)

        explains = await explain_search(client, engine) if args.explain else {}

    meta = {
        "label": args.label, "measured_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "git_sha": os.popen("git rev-parse --short HEAD").read().strip(),
        "ingredients": n_ing, "postgres": pg_version, "db_collation": collation,
        "python": platform.python_version(), "cpu": _cpu_name(), "cpus": os.cpu_count(),
        "warmup": args.warmup, "runs": args.runs,
    }
    print_markdown(meta, results)
    if args.out:
        os.makedirs(os.path.dirname(args.out) or ".", exist_ok=True)
        with open(args.out, "w", encoding="utf-8") as f:
            json.dump({"meta": meta, "results": results, "explain": explains}, f,
                      ensure_ascii=False, indent=2)
        print(f"\nsaved → {args.out}")
    await redis_client.aclose()
    await engine.dispose()


async def explain_search(client, engine) -> dict[str, str]:
    """抓食材搜索端点实际发出的 SQL(含参数), 原样跑 EXPLAIN (ANALYZE, BUFFERS)。"""
    captured: list[tuple[str, tuple]] = []

    def grab(conn, cursor, statement, parameters, context, executemany):
        if "FROM ingredients" in statement and "LIMIT" in statement:
            captured.append((statement, parameters))

    out: dict[str, str] = {}
    sync_engine = engine.sync_engine
    for label, path in [
        ("search_common_en", "/ingredients?name=chicken&limit=50&sort=recent"),
        ("search_common_zh", "/ingredients?name=鸡胸&limit=50&sort=name&lang=zh"),
        ("search_rare", "/ingredients?name=walnuts, premium, smoked&limit=50&sort=recent"),
        ("search_miss", "/ingredients?name=zzzz&limit=50&sort=recent"),
        ("search_fuzzy", "/ingredients?name=chiken&limit=50&sort=recent"),
        ("browse_recent", "/ingredients?limit=50&sort=recent"),
    ]:
        captured.clear()
        event.listen(sync_engine, "before_cursor_execute", grab)
        try:
            await client.get(path)
        finally:
            event.remove(sync_engine, "before_cursor_execute", grab)
        stmt, params = captured[-1]
        async with engine.connect() as conn:
            rows = (await conn.exec_driver_sql(
                "EXPLAIN (ANALYZE, BUFFERS) " + stmt, params
            )).scalars().all()
        out[label] = "\n".join(rows)
        print(f"\n── EXPLAIN {label} ──\n{out[label]}")
    return out


def print_markdown(meta: dict, results: list[dict]) -> None:
    print(f"\n### {meta['label']}  ({meta['measured_at']}, {meta['git_sha']}, "
          f"{meta['ingredients']:,} 食材, PG {meta['postgres']})\n")
    print("| 场景 | p50 (ms) | p95 (ms) | p99 (ms) | 返回条数 |")
    print("|---|---:|---:|---:|---:|")
    for r in results:
        print(f"| {r['scenario']} | {r['p50_ms']:.1f} | {r['p95_ms']:.1f} | "
              f"{r['p99_ms']:.1f} | {r['items'] if r['items'] is not None else '-'} |")


def _cpu_name() -> str:
    try:
        with open("/proc/cpuinfo") as f:
            for line in f:
                if line.startswith("model name"):
                    return line.split(":", 1)[1].strip()
    except OSError:
        pass
    return platform.processor() or "unknown"


def cli() -> None:
    p = argparse.ArgumentParser(description="MealForge 接口延迟基准(p50/p95/p99)")
    p.add_argument("--label", default="run")
    p.add_argument("--warmup", type=int, default=20)
    p.add_argument("--runs", type=int, default=200)
    p.add_argument("--out", help="结果 JSON 路径, 如 docs/bench/baseline.json")
    p.add_argument("--only", nargs="*", help="只跑名字里含这些关键词的场景")
    p.add_argument("--explain", action="store_true", help="附带食材搜索的 EXPLAIN ANALYZE")
    asyncio.run(main(p.parse_args()))


if __name__ == "__main__":
    cli()
