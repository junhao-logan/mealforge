# ============================================================================
# 多阶段 Dockerfile —— 生产镜像。
#   builder: 装依赖(含构建工具), 产出 .venv
#   runtime: 只拷 .venv + 源码, 不含 uv/构建工具/缓存 -> 体积小、攻击面小
# ============================================================================

# ---------- Stage 0: uv 二进制来源 ----------
# 固定到版本 + digest(DEP14): 标签给人看, digest 给 Docker 用(两者都写时以 digest 为准, 内容不可变)。
# 单独成一个 FROM 阶段而不是 COPY --from=<镜像>, 是为了让 Dependabot 能识别并自动开 PR 升级。
# 升级时 tag 和 digest 一起改; 与 CI 里 setup-uv 的 version 保持一致
FROM ghcr.io/astral-sh/uv:0.13.15@sha256:9e1afff0fa28872489c48436636abdb8b81f1a7cb4ad2052e73cb28b834f0027 AS uv

# ---------- Stage 1: builder ----------
FROM python:3.12-slim AS builder

COPY --from=uv /uv /uvx /bin/

WORKDIR /app

# 依赖层: 只拷描述文件, 命中缓存则跳过重装
COPY pyproject.toml uv.lock ./

# --frozen 锁死版本; --no-dev 不装 dev 依赖; --no-install-project 只装依赖不装本项目
# (本项目源码稍后拷贝, 分开可让"改源码"不触发"重装依赖")
RUN uv sync --frozen --no-dev --no-install-project

# ---------- Stage 2: runtime ----------
FROM python:3.12-slim AS runtime

# 非 root 用户运行 —— 容器安全基线, 即使被攻破也不是 root
RUN useradd --create-home --uid 1000 appuser

WORKDIR /app

# 只从 builder 拷过来两样: 装好的 venv + (下面单独拷)源码。
# 构建工具、uv、apt 缓存全留在 builder, 不进最终镜像。
COPY --from=builder /app/.venv /app/.venv

# 源码放 runtime 拷, 保证改源码不必重跑 builder 的依赖层
COPY app ./app
COPY alembic ./alembic
COPY alembic.ini ./

ENV PATH="/app/.venv/bin:$PATH" \
    PYTHONUNBUFFERED=1

USER appuser

EXPOSE 8000

# liveness: /health 不碰 DB。DB 抖动不应触发容器重启(重启修不了 DB, 只会雪上加霜)
HEALTHCHECK --interval=30s --timeout=3s --start-period=10s --retries=3 \
    CMD python -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://localhost:8000/health').status==200 else 1)"

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]