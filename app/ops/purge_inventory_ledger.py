"""清理超过保留期的库存流水(I2 / I23)。默认 dry-run: 只打印会删多少, 不写库。

规则见 app/inventory/retention.py(整餐原子删除)。保留天数默认取配置
INVENTORY_LEDGER_RETENTION_DAYS(90), 可用 --days 覆盖(不能少于 30, 防手滑)。

由 .github/workflows/prod-ledger-purge.yml 触发(每周定时 + 手动), 在 Fly 机器内运行,
用机器自己的 DATABASE_URL, 不经过 GitHub。

运行: python -m app.ops.purge_inventory_ledger          # dry-run
      python -m app.ops.purge_inventory_ledger --apply  # 真删
"""
import argparse
import asyncio
import sys

# 单独跑脚本时没有 app.main 注册全部模型: 流水外键指向 users / meal_plan_entries / ingredients,
# 这些表又连着 meal_plans → ai_generation_logs 等。和 alembic/env.py 一样全部注册一遍,
# 免得少一张就 NoReferencedTableError(E6 第二次 dry-run 踩过)
from app.ai import models as _ai_models  # noqa: F401, E402
from app.core.config import get_settings
from app.core.database import SessionLocal
from app.ingredients import models as _ingredients_models  # noqa: F401, E402
from app.inventory.retention import cutoff_for, purge_ledger, purge_stats
from app.meal_plans import models as _meal_plans_models  # noqa: F401, E402
from app.nutrition import models as _nutrition_models  # noqa: F401, E402
from app.recipes import models as _recipes_models  # noqa: F401, E402
from app.shopping import models as _shopping_models  # noqa: F401, E402
from app.users import models as _users_models  # noqa: F401, E402

MIN_DAYS = 30


async def run(apply: bool, days: int) -> int:
    cutoff = cutoff_for(days)
    async with SessionLocal() as db:
        s = await purge_stats(db, cutoff)
        mode = "APPLY" if apply else "DRY-RUN"
        print(f"mode: {mode} · 保留 {days} 天 · 截止 {cutoff:%Y-%m-%d %H:%M} UTC")
        print(f"流水共 {s['total']} 条, 最早 {s['oldest'] or '-'}")
        print(f"可删 {s['to_delete']} 条: " + (
            ", ".join(f"{r}={n}" for r, n in sorted(s["by_reason"].items())) or "无"
        ))
        print(f"已过期但同一餐还有新流水、整组暂留 {s['held_by_entry']} 条")
        if not apply or s["to_delete"] == 0:
            return 0
        deleted = await purge_ledger(db, cutoff)
        print(f"已删除 {deleted} 条")
    return 0


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--apply", action="store_true", help="真删(不加 = dry-run)")
    p.add_argument("--days", type=int, default=None, help="保留天数, 默认取配置(90)")
    args = p.parse_args(argv)
    days = args.days if args.days is not None else get_settings().inventory_ledger_retention_days
    if days < MIN_DAYS:
        print(f"--days 不能少于 {MIN_DAYS}")
        return 2
    return asyncio.run(run(args.apply, days))


if __name__ == "__main__":
    sys.exit(main())
