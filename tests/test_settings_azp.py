"""DEP13 / BACKLOG F3: 生产环境 azp 白名单为空时拒绝加载配置(fail-closed)。"""
import pytest
from pydantic import ValidationError

from app.core.config import Settings

BASE = {
    "database_url": "postgresql+asyncpg://u:p@localhost:5432/db",
    "clerk_issuer": "https://example.clerk.accounts.dev",
}


@pytest.mark.parametrize("raw", ["", "  ", " , "])
def test_production_without_allowlist_fails(raw):
    with pytest.raises(ValidationError, match="CLERK_AUTHORIZED_PARTIES_RAW"):
        Settings(_env_file=None, app_env="production", clerk_authorized_parties_raw=raw, **BASE)


def test_production_with_allowlist_ok():
    s = Settings(
        _env_file=None, app_env="production",
        clerk_authorized_parties_raw="https://mealforge.pages.dev", **BASE,
    )
    assert s.clerk_authorized_parties == ["https://mealforge.pages.dev"]


@pytest.mark.parametrize("env", ["local", "prod-test", "ci"])
def test_non_production_may_skip_allowlist(env):
    s = Settings(_env_file=None, app_env=env, clerk_authorized_parties_raw="", **BASE)
    assert s.clerk_authorized_parties == []
