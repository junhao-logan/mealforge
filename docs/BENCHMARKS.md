# MealForge 性能基准（BENCHMARKS）

> 每次性能相关的改动，都用同一套脚本、同一份合成数据量「改前 / 改后」，结果追加在这里。
> 方法上的决策见 `DECISIONS.md` D-P5。原始数据（含 EXPLAIN）在 `docs/bench/*.json`。

## 怎么跑

```bash
# 1. 独立的测速库（库名必须带 bench，脚本会清空它）
createdb mealforge_bench
export DATABASE_URL=postgresql+asyncpg://mealforge:mealforge@localhost:5432/mealforge_bench
uv run alembic upgrade head

# 2. 生成合成数据（固定随机种子，约 5 秒）
uv run python -m scripts.bench.seed            # --ingredients 可调，默认 100000

# 3. 测速（需要本地 Redis）
uv run python -m scripts.bench.run --label "说明" --out docs/bench/<名字>.json --explain
```

- 进程内跑真实 FastAPI 应用（httpx ASGITransport），连真实 Postgres 16 + Redis。
- 测的是**服务端处理时间**（应用 + 数据库），不含网络往返和 Clerk 验签（换成按 clerk id 查用户，和真实鉴权里查用户那一步一样）。
- 顺序请求（并发 1），每个场景预热 20 次、测 200 次，分位数用最近秩法（不插值）。
- 接口参数照搬前端（加库存弹窗：`limit=50`，默认 `sort=recent`，按名字排序时带 `lang`）。

**数据**（`scripts/bench/seed.py`）：100,000 个全局食材（中英双语，仿 USDA 命名，如 `Chicken breast, skinless, raw (Brazil)` / `鸡胸肉（去皮，生，巴西）`）+ 50 个私有食材、1 个用户、200 道菜谱（各 6 样配料）、4 个周计划共 84 餐（过去的已完成）、300 批库存、1 张 30 项的采购清单。

**和生产的差别**（解读数字时要记得）：
- 生产库只有 15 个内置食材，这里是 10 万，专门放大数据量相关的问题。
- 生产走 Neon 连接池，`statement_cache_size=0`（不缓存 prepared statement），本地会缓存，单条查询略快。
- 生产还要加上 Fly ↔ Neon 的网络往返，每条 SQL 多几毫秒。

## 结果

### 1. 基线（2026-12-13，main `bf7caa1`）

环境：云端容器，Intel Xeon × 4 vCPU，Postgres 16.15（库排序规则 `C.UTF-8`），Python 3.12。

| 场景 | p50 (ms) | p95 (ms) | p99 (ms) | 返回条数 |
|---|---:|---:|---:|---:|
| 食材搜索 · 英文常见词 chicken | 4.9 | 5.1 | 5.8 | 50 |
| 食材搜索 · 中文常见词 鸡胸（按中文名排序） | **182.0** | **194.9** | 244.4 | 50 |
| 食材搜索 · 精确长词（少量命中） | **176.6** | **180.0** | 215.2 | 5 |
| 食材搜索 · 无结果 zzzz | **176.1** | **182.1** | 228.9 | 0 |
| 食材浏览 · 按中文名排序（不搜索） | 36.4 | 38.4 | 40.2 | 50 |
| 每日营养 · 缓存未命中 | 4.1 | 4.4 | 4.8 | - |
| 每日营养 · 缓存命中 | 2.0 | 2.2 | 2.3 | - |
| 周计划详情 | 3.1 | 3.3 | 3.5 | - |
| 日历 · 一周餐次 | 2.5 | 2.7 | 2.8 | 21 |
| 库存列表 | 10.9 | 12.0 | 67.3 | 300 |
| 库存预留视图 | 17.2 | **75.3** | 79.0 | - |
| 采购缺口预览 | 9.8 | 11.3 | 52.5 | 221 |
| 菜谱列表 | 2.5 | 3.6 | 3.8 | 20 |
| 反向推荐 | 9.7 | **58.5** | 64.6 | 109 |

**读出来的问题**：

1. **食材搜索在「命中少」时整表扫描**（技术债 #21，第 3 批第 2 项要解决的）。
   EXPLAIN 显示：只要匹配的行少（精确长词 / 搜不到）或者要按名字排序，执行计划就是把 10 万行全部过一遍，每行跑一次 `jsonb_each_text` 展开译名，约 174 ms。
   常见词（chicken）快只是碰巧：按 id 倒序走主键，扫到 1,078 行就凑够 50 条提前停了。
   另外，**规范名那一支其实也走不了索引**：`idx_ingredients_name_normalized` 是普通 btree，库排序规则不是 `C` 时不能用于 `LIKE '前缀%'`（单独 EXPLAIN `name_normalized LIKE 'zzzz%'` 是 Seq Scan）。
2. **几个接口的 p95 / p99 比 p50 高 4–6 倍**（库存预留 17 → 75 ms，反向推荐 10 → 58 ms）。
   对照实验：关掉 Python 垃圾回收（`gc.disable()`）后，库存预留 p95 降到 13.6 ms、反向推荐 10.4 ms、库存列表 p99 10.0 ms。尾延迟来自 Python 分代 GC 的全量回收，不是数据库。记为技术债 #24。
3. **daily-summary 缓存在这个数据量下只省约 2 ms**（4.1 → 2.0 ms）：一天就 3 餐，营养已预聚合在 variant 上，未命中本身就很快。缓存的价值主要在减轻数据库压力，以及生产环境每条 SQL 的网络往返；不能拿它当「大幅提速」的简历数据。
