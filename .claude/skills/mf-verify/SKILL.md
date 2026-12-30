---
name: mf-verify
description: MealForge 完成前验证。准备说「好了」「修好了」「测试通过」之前，以及提交、开 PR 之前用。
---

# 完成前验证

**原则：先有证据，再下结论。** 没跑过就说没跑过；「应该没问题」不算证据。

## 怎么做

1. 想清楚：哪条命令或哪个画面能证明这句话？
2. 跑它，读完输出，看退出码和失败数。
3. 结果支持就带着数字说；不支持就如实说现状。

| 想说 | 需要 | 不够 |
|---|---|---|
| 测试通过 | 这份代码上的 pytest 结果，0 failed | 上次改动之前跑的 |
| bug 修好了 | 最初的症状重现不了，且重现测试先红后绿 | 代码改了 |
| 前端没问题 | lint + build + 页面截图 | 只过了 lint |
| 需求做完了 | 对着方案逐条核对 | 测试全绿 |
| 已上线 | main 上的部署 job 成功 | PR 合并了 |
| 子代理做完了 | 自己看过 diff | 它说完成了 |

## 开 PR 前的检查（和 CI 一致）

以 `.github/workflows/fly-deploy.yml` 为准，这里如有出入按它来。

```bash
# 后端
uv sync --locked --all-extras --dev
uv run ruff check .
uv run alembic upgrade head && uv run alembic check
uv run pytest tests/ --cov --cov-fail-under=75

# 前端
cd frontend && npm ci && npm run lint
VITE_CLERK_PUBLISHABLE_KEY=pk_test_Y2kucGxhY2Vob2xkZXIudGVzdCQ VITE_API_URL=https://api.ci.placeholder.test npm run build
```

- 只改了前端就跑前端那组，只改了后端就跑后端那组；碰了 en / zh 文案时，再跑 `uv run pytest tests/test_error_codes.py`。纯文档不用跑。
- **省用量：** 修的过程中只重跑失败的和相关的测试，全套在开 PR 前跑一次。跑完之后文件没变，就沿用那次结果，不重跑。
- 云端没有 docker daemon 时，用 `/usr/lib/postgresql/16/bin` 的 `initdb` / `pg_ctl` 起库，`redis-server --daemonize yes` 起 Redis，环境变量照 workflow 里的写。

## 对照清单（适用的才查）

- [ ] 新文案都走 `t()`，en 和 zh 的 key 一起加
- [ ] 有迁移：`upgrade` 不是空的；`downgrade` 能用，并且实际跑过 upgrade → downgrade → upgrade
- [ ] 有迁移：手写了 autogenerate 检测不到的 CHECK 约束
- [ ] 查询都限定在当前用户的数据里
- [ ] 界面改动看过手机宽度和中英文
- [ ] `docs/` 已按 `mf-ship` 更新
- [ ] diff 里没有密钥、调试输出或无关改动

测试里有不是自己造成的失败，也要写进汇报，不能略过。
