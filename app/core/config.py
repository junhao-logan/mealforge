from functools import lru_cache

from pydantic import model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_env: str = "local"
    database_url: str
    # 迁移专用连接(可选, DEP12): 留空时由 database_url 推导 ——
    # Neon pooled 主机名去掉 "-pooler" 即直连地址。只在推导不对时才需要设。
    database_url_direct: str = ""
    redis_url: str = "redis://localhost:6379/0"

    # --- Clerk ---
    clerk_issuer: str
    clerk_authorized_parties_raw: str = ""  # 逗号分隔

    @property
    def clerk_jwks_url(self) -> str:
        return f"{self.clerk_issuer.rstrip('/')}/.well-known/jwks.json"

    @property
    def clerk_authorized_parties(self) -> list[str]:
        return [p.strip() for p in self.clerk_authorized_parties_raw.split(",") if p.strip()]


    # --- CORS ---
    cors_allowed_origins_raw: str = "http://127.0.0.1:5173,http://localhost:5173"

    @property
    def cors_allowed_origins(self) -> list[str]:
        return [o.strip() for o in self.cors_allowed_origins_raw.split(",") if o.strip()]

    
    # --- Inventory ---
    inventory_expiry_warning_days: int = 3  # 距过期 ≤N 天标记为临期(黄色, I4)
    # 库存流水保留天数(I2 / I23): 清理任务删更早的流水, 当前库存不受影响
    inventory_ledger_retention_days: int = 90

    # --- AI (Gemini) ---
    # 供应商封装在 app/ai/client.py; 换供应商只改 client + 这几行配置。
    # key 可空: mock 测试不需要; 真调用时由 .env 提供(Google AI Studio 免费层)
    gemini_api_key: str = ""
    # 模型串号放配置, 换模型/换档只改这里。免费层: gemini-2.5-flash / flash-lite
    # 模型串号放配置, 换模型/换档只改这里。免费层: gemini-3.1-flash-lite / gemini-3-flash
    # (2.5-flash 已对新用户下线 -> 404; 教训: 模型会下线, 串号必须可配置)
    gemini_model: str = "gemini-3.1-flash-lite"
    ai_max_tokens: int = 2048   # 单次生成输出上限(一个菜谱够用)

    # --- 小票导入(I25) ---
    receipt_max_tokens: int = 8192        # 一张长小票 40+ 行, 结构化输出比菜谱长
    receipt_max_upload_bytes: int = 8 * 1024 * 1024   # 前端会先压到 ~1600px, 8 MB 很宽裕
    # 长小票 / 订单截屏分几张图一起传(I35); 总大小留在 Gemini 单次请求 20 MB 以内(base64 会变大 1/3)
    receipt_max_files: int = 6
    receipt_max_total_bytes: int = 14 * 1024 * 1024
    # 每人 24 小时内最多识别几张(看图比文字贵; 目前 AI 接口没有别的限流)
    receipt_daily_limit: int = 20
    # 主模型读出来对不上账(各行 + 税 ≠ 合计)或件数对不上时, 用更强的模型再读一次(I26)。
    # 2026-12-28 实测 3 张小票: 3 Flash 价格全对, 8-22 秒, 约 $0.02 / 张;
    # 3.5 Flash 更准但要 1-2 分钟。
    # 留空 = 不兜底。
    receipt_fallback_model: str = "gemini-3-flash-preview"

    # --- USDA FoodData Central(E2 / D-AI11): AI 新食材按英文名查权威营养 ---
    # 可空: 空 = 功能关闭, 新食材照旧用 AI 估算(测试 / 本地默认)。免费申请: api.data.gov
    usda_api_key: str = ""
    usda_timeout_seconds: float = 3.0

    # --- MCP(D-AI13): 让用户自己的 AI(Claude / ChatGPT)读自己的 MealForge 数据 ---
    # MCP 接口的完整公网地址(含 /mcp), 也是 OAuth token 的 aud。空 = 功能关闭, 路由不存在。
    mcp_resource_url: str = ""

    @model_validator(mode="after")
    def _require_azp_allowlist_in_production(self) -> "Settings":
        """生产环境 azp 白名单不能为空(fail-closed, DEP13 / BACKLOG F3)。

        白名单为空时 auth 会跳过 azp 校验(本地裸 token 调试用)。生产上漏配或误删
        会让这项检查悄悄失效, 所以直接拒绝加载配置: release_command(alembic)和应用
        启动都会失败 → Fly 中止部署, 旧版本继续跑, 问题在部署时就暴露。
        """
        if self.app_env == "production" and not self.clerk_authorized_parties:
            raise ValueError(
                "CLERK_AUTHORIZED_PARTIES_RAW must be set when APP_ENV=production "
                "(Clerk azp allowlist; see fly.toml [env])"
            )
        return self

@lru_cache
def get_settings() -> Settings:
    return Settings()  # type: ignore[call-arg]