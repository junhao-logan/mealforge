"""只读诊断: F2 / F3 / F4 动手前核实线上状态。

- F2: 有没有用户拥有多条默认计划(plan_type='default'); 有的话唯一索引迁移会失败。
- F3: 生产的 APP_ENV、azp 白名单(CLERK_AUTHORIZED_PARTIES_RAW)是否已设。
  白名单是前端域名, 不是密钥, 可以打印。
- F4: DATABASE_URL 是 Neon pooled 还是直连地址。只打印主机名类型, 不打印用户名 / 密码。

由 .github/workflows/prod-readonly-check.yml 手动触发, 在 Fly 机器内运行。事务 READ ONLY, 结束回滚。

运行: python -m app.ops.check_hardening
"""
import asyncio
import os

from sqlalchemy import text
from sqlalchemy.engine import make_url

from app.core.config import get_settings
from app.core.database import _build_connect_args, engine, migration_database_url


def _describe_url(name: str, raw: str | None) -> None:
    if not raw:
        print(f"{name}: (not set)")
        return
    url = make_url(raw)
    host = url.host or ""
    if "-pooler" in host:
        kind = "neon-pooled"
    elif "neon.tech" in host:
        kind = "neon-direct"
    else:
        kind = "other"
    print(f"{name}: driver={url.drivername} host_kind={kind} query_keys={sorted(url.query)}")
    print(f"  _build_connect_args keys: {sorted(_build_connect_args(raw))}")


async def main() -> None:
    settings = get_settings()

    print("== F3 auth config ==")
    print("APP_ENV:", settings.app_env)
    parties = settings.clerk_authorized_parties or "(empty -> azp check skipped)"
    print("CLERK_AUTHORIZED_PARTIES:", parties)
    print("CORS_ALLOWED_ORIGINS:", settings.cors_allowed_origins)

    print("== F4 database url ==")
    _describe_url("DATABASE_URL", settings.database_url)
    _describe_url("DATABASE_URL_DIRECT env", os.environ.get("DATABASE_URL_DIRECT"))
    _describe_url(
        "migration url (alembic)",
        migration_database_url(settings.database_url, settings.database_url_direct),
    )

    print("== F2 default plans ==")
    async with engine.connect() as conn:
        await conn.execute(text("SET TRANSACTION READ ONLY"))
        versions = (await conn.execute(text("SELECT version_num FROM alembic_version"))).scalars()
        print("alembic_version:", list(versions))
        users = (await conn.execute(text("SELECT count(*) FROM users"))).scalar_one()
        print("users total:", users)
        dup = (await conn.execute(text(
            "SELECT user_id, count(*) AS n, array_agg(id ORDER BY id) AS plan_ids "
            "FROM meal_plans WHERE plan_type = 'default' "
            "GROUP BY user_id HAVING count(*) > 1"
        ))).mappings().all()
        print("users with >1 default plan:", len(dup))
        for r in dup:
            print("  ", dict(r))
        missing = (await conn.execute(text(
            "SELECT count(*) FROM users u WHERE NOT EXISTS ("
            "SELECT 1 FROM meal_plans p WHERE p.user_id = u.id AND p.plan_type = 'default')"
        ))).scalar_one()
        print("users without default plan:", missing)
        await conn.rollback()
    await engine.dispose()


if __name__ == "__main__":
    asyncio.run(main())
