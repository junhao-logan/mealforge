import asyncio
from logging.config import fileConfig

from sqlalchemy import pool
from sqlalchemy.ext.asyncio import create_async_engine

from alembic import context
from app.ai import models as _ai_models  # noqa: F401
from app.core.config import get_settings
from app.core.database import Base, _build_connect_args, migration_database_url
from app.ingredients import models as _ingredients_models  # noqa: F401
from app.inventory import models as _inventory_models  # noqa: F401   
from app.meal_plans import models as _meal_plans_models  # noqa: F401
from app.nutrition import models as _nutrition_models  # noqa: F401
from app.receipts import models as _receipts_models  # noqa: F401
from app.recipes import models as _recipes_models  # noqa: F401
from app.shopping import models as _shopping_models  # noqa: F401

# Import all model modules here so that `target_metadata` sees every table
# when running `alembic revision --autogenerate`. Add per domain as we go:
from app.users import models as _users_models  # noqa: F401

config = context.config

# 迁移连接(DEP12 / 技术债 #20): Neon 时改走直连地址, 并复用应用的连接参数(SSL、语句缓存)。
# 不经 config.set_main_option: configparser 会把密码里的 % 当插值语法。
_settings = get_settings()
MIGRATION_URL = migration_database_url(
    _settings.database_url, _settings.database_url_direct
)

if config.config_file_name is not None:
    fileConfig(config.config_file_name)

target_metadata = Base.metadata


def do_run_migrations(connection) -> None:
    context.configure(
        connection=connection,
        target_metadata=target_metadata,
        compare_type=True,
    )
    with context.begin_transaction():
        context.run_migrations()


async def run_async_migrations() -> None:
    connectable = create_async_engine(
        MIGRATION_URL,
        poolclass=pool.NullPool,
        connect_args=_build_connect_args(MIGRATION_URL),
    )
    async with connectable.connect() as connection:
        await connection.run_sync(do_run_migrations)
    await connectable.dispose()


def run_migrations_offline() -> None:
    context.configure(
        url=MIGRATION_URL,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
    )
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    asyncio.run(run_async_migrations())


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()