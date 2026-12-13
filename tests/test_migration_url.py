"""迁移连接串推导(DEP12 / 技术债 #20): Neon pooled → 直连, 其余原样。"""
from app.core.database import _build_connect_args, migration_database_url

POOLED = "postgresql+asyncpg://u:p%40ss@ep-cool-name-123-pooler.us-east-2.aws.neon.tech/neondb"
DIRECT = "postgresql+asyncpg://u:p%40ss@ep-cool-name-123.us-east-2.aws.neon.tech/neondb"


def test_neon_pooled_url_becomes_direct():
    assert migration_database_url(POOLED) == DIRECT


def test_password_with_special_chars_survives():
    """密码里的 URL 转义(%40 = @)原样保留, 不被解码或隐藏成 ***。"""
    assert "u:p%40ss@" in migration_database_url(POOLED)


def test_neon_direct_url_unchanged():
    assert migration_database_url(DIRECT) == DIRECT


def test_local_url_unchanged():
    local = "postgresql+asyncpg://mealforge:mealforge@localhost:5432/mealforge"
    assert migration_database_url(local) == local


def test_explicit_override_wins():
    other = "postgresql+asyncpg://x:y@somewhere.example/db"
    assert migration_database_url(POOLED, other) == other


def test_direct_neon_url_still_gets_ssl():
    """直连 Neon 同样强制 SSL: 连接参数仍要带 ssl=True。"""
    assert _build_connect_args(migration_database_url(POOLED))["ssl"] is True
