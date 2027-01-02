# 开发历程存档
   > 各 chat 的详细总结,按时间正序。PROGRESS.md 只保留最近 2-3 个,
   > 其余归档于此,便于回溯但不占用工作台篇幅。
   
### Chat 1 — 开发环境搭建

**日期**：2026-05-13  
**任务**：Setup 阶段 Step 1-7（开发环境搭建）

**完成**：

- WSL2 + Ubuntu 22.04 LTS 安装并完成基础配置
- 系统更新 + 装齐 build-essential、curl、wget、git、unzip 等基础工具
- 配置 Git 全局身份（user.name / user.email / autocrlf=input）
- 通过 curl 安装 uv 0.11.14 到 ~/.local/bin/
- 通过 nvm 0.40.1 安装 Node 24.15.0 + npm 11.12.1
- 在 Docker Desktop 中开启 Ubuntu-22.04 WSL Integration
- 验证 docker run hello-world 成功
- 清理掉历史项目残留的 8GB Docker 镜像

**关键学习**：

- WSL2 是平台、Ubuntu 是发行版、Docker 容器是进程级隔离三者的区别
- 两个独立 PATH（Windows / WSL）+ appendWindowsPath 默认开启的特殊行为
- `which` / `dpkg -S` / `type -a` 等环境取证命令
- 镜像 vs 容器 vs Dockerfile 的关系
- 开发要在 Linux 原生文件系统里做，不能放 /mnt/c 或 /mnt/d

**遗留**：

- Windows 上 D:\nodeJs\ 还装着旧 Node，目前被 WSL 的 nvm 屏蔽，需要时再处理
- Step 8-10 待做：VS Code、GitHub SSH、项目骨架

**下一步**：
开新 chat 继续 Step 8：装 VS Code（Windows）+ Remote-WSL 扩展

### Chat 2 — Setup 收尾（Step 8-10）

**日期**：2026-05-13
**任务**：完成开发环境 Setup（Step 8-10）

**完成**：

- VS Code (Windows) + WSL 扩展配好，Remote-WSL 模式工作正常
- 在 `~/.ssh/` 生成 ed25519 SSH 密钥对
- 公钥添加到 GitHub Settings → SSH keys
- `ssh -T git@github.com` 验证通过，known_hosts 自动建立
- GitHub 网页建空仓库 https://github.com/junhao-logan/mealforge (Public, MIT, 无初始化文件)
- 本地建项目骨架：README.md + .gitignore + LICENSE
- `git init -b main` → `git add .` → `git commit` → `git remote add origin` → `git push -u origin main`
- 首个 commit hash: `3c828b7`，全程零密码（SSH 自动认证）

**关键学习**：

- VS Code 的 Remote-WSL 机制：Windows 装 VS Code 本体 + Server 自动装到 WSL；UI 在 Windows，所有操作在 Linux
- SSH key 的非对称加密原理：私钥本地永不外传，公钥到处贴；ed25519 算法是 2026 年默认推荐
- `ssh -T` 是"测试握手"不是"登录"，1 秒完事，无持久会话
- known_hosts 文件 = "信任过的服务器指纹列表"，防中间人攻击
- 三种 GitHub 认证方式互相独立：网页登录 / SSH key / Personal Access Token
- VS Code 在 SSH 流程里只是"显示窗口"，真正通信发生在 WSL 的 ssh 程序和 GitHub 服务器之间
- 排查 git 问题的标准动作：先 `pwd` + `ls -la` + `git status` + `git log --oneline`，再行动
- Claude Code 需要 CLI + Extension 两个组件配合，CLI 必须装在 WSL 里

**遗留**：

- Claude Code 待装（已加入清单）
- Windows 旧 Node 残留（已被 WSL nvm 屏蔽，暂不处理）

**下一步**：
开新 chat 进入 Week 1 主线 —— 设计 ER 图，搭建 FastAPI 项目骨架，配置 PostgreSQL + Redis Docker Compose

### Chat 3 — Week 1 数据库 ERD 设计

**日期**：2026-05-19
**任务**：设计 MealForge 数据库 schema，产出 `docs/ERD.md`

**完成**：

- 15 张表完整 schema（PostgreSQL 方言，含字段类型、约束、索引）
- 7 个核心设计决策的 trade-off 文档（每个都配了简历素材描述）
- Mermaid ER 图（GitHub 可直接渲染）
- 索引策略汇总表（含 partial index、复合索引、唯一约束的"服务于哪类查询"标注）
- MVP（15 张表立即建）与 Phase 2（`meal_logs` Week 5+ 加）的演进路径

**关键决策**（11 项，已全部进决策表）：

- 食材份量：改良方案 A——克数归一化 + Ingredient 表挂 unit 元数据（default_unit / grams_per_unit）
- 库存：快照（inventory_items）+ 事件流（inventory_transactions）双写
- 库存不足：不阻断，shortage_grams 记账 + CHECK quantity_grams ≥ 0
- MealPlan：任意起止日期 + 允许重叠 + plan_type 区分
- Recipe 两级抽象：Recipe（概念）→ Variant（具体做法），食材挂 Variant
- 标签系统：purpose_tag 固定 6 枚举 + recipe_variant_tags 自由标签双层混合
- 营养缓存：缓存到 RecipeVariant + 同步/异步混合 invalidation
- AI 调用日志独立成表（ai_generation_logs），prompt_input_hash 作缓存键
- inventory_transactions 区分 occurred_at vs created_at（支持补录）
- MVP 用 meal_plan_entries.is_completed 简化，Phase 2 演化出 meal_logs 表
- notes.rating 是 1-10 主观评分，语义由用户自定义

**关键学习**：

- 数据库设计的"产品决策权 vs 用户决策权"边界——核心分类系统属产品（固定枚举），个性化属用户（自由标签）
- Event sourcing 不是非黑即白——可以做成 snapshot + log 混合架构，读写两条路径分离
- 缓存字段的 invalidation 设计：同步 + 异步分级 + 时间戳兜底
- partial index 在业务驱动的查询场景下威力很大（`WHERE shortage_grams > 0`、`WHERE status = 'success'`）

**简历素材池新增**：

- "15-table normalized schema with documented trade-offs"
- "Event-sourced inventory with shortage tracking"
- "Two-level Recipe abstraction with hybrid tagging"
- "AI observability table powering rate limiting, A/B testing, and output caching"
- "Denormalized nutrition aggregates with hybrid invalidation"

**遗留问题**（Phase 2 或待用户反馈再决定）：

- 液体食材精度（油密度 ≠ 1）
- 食材别名 / 模糊搜索
- 多维度评分
- 多语言菜谱

**下一步**：

- 开新 chat，进入 Week 1 第二项主线：FastAPI 项目骨架 + Docker Compose（PostgreSQL + Redis）+ Alembic 初始化
- 新 chat 开始前需要先回答的 4 个架构决策：
  - Q-1：目录结构选 domain-driven（按领域）还是 layered（按层）
  - Q-2：SQLAlchemy 用 async（asyncpg）还是 sync（psycopg2）
  - Q-3：依赖管理用 pyproject.toml + uv 还是 requirements.txt
  - Q-4：本机 `docker --version` 和 `docker compose version` 跑一下确认环境

### Chat 4 — Week 1 FastAPI 骨架 + Docker Compose + Alembic

**日期**：2026-05-30
**任务**：搭 FastAPI 项目骨架，跑通 app→DB 链路

**完成**：

- domain-driven 骨架：app/core（config + database）+ app/health（liveness + readiness 双端点）
- async SQLAlchemy 2.0 引擎、AsyncSession 工厂、get_db 依赖、Base + naming_convention
- pydantic-settings 读 .env（DATABASE_URL / REDIS_URL / APP_ENV）
- Docker Compose：postgres:16-alpine + redis:7-alpine，各带 healthcheck
- Alembic async env.py（单 asyncpg driver，从 settings 注入 URL）
- uv sync 装 38 包 + 生成 uv.lock；app 以 editable 装入 venv
- 验证：/health → ok，/health/ready → database:ok（链路打通里程碑）
- Q-4 确认：Docker 28.5.1 / Compose v2.40.0（compose 文件不写 version 键正确）
- commit: `9e429d7`

**关键决策**（5 项，已进决策表）：

- domain-driven vs layered
- async vs sync ORM
- uv + pyproject vs requirements.txt
- Alembic async 单 driver vs 同步双 driver
- 约束 naming_convention

**关键学习**：

- WSL 原生文件系统 vs /mnt/d（项目必须在 ~/，挂载盘慢 10 倍；重启后容易迷失在 /mnt/d）
- liveness（不碰依赖）vs readiness（ping DB）健康检查的语义区别
- create_async_engine 在创建引擎时即 import asyncpg dialect（不是连接时才 import）

**遗留**：

- uv 默认抓了 Python 3.14.5，太新；建议加 .python-version 锁版本，Week 11 部署前确认 Railway/Fly 的 Python 版本对齐
- 认证方案未定（托管 Clerk/Supabase vs 自撸 JWT），决定 users 表 schema

**下一步**：

- 定认证方案 → 建 users 表 → 生成第一份 Alembic migration

### Chat 5 — Week 1 认证：Clerk + users 表 + auth 依赖

**日期**：2026-06-02
**任务**：定认证方案、建 users 表 + 第一份 migration、写 Clerk 验签依赖 + /users/me，收尾 Week 1

**完成**：

- 认证方案定为**托管 Clerk**（vs Supabase Auth vs 自撸 JWT）
- Clerk dev 实例：建 application、session token 加 email claim（`{{user.primary_email_address}}`）、Issuer = `https://literate-koala-34.clerk.accounts.dev`；建了测试用户 `001 test`（user_3EZN…RzQe）
- `app/users/models.py`：User 表（identity shadow），id 用 `gen_random_uuid()`（PG16 内置）
- 第一份 migration `911b07ee6f47_create_users_table.py`，已 `upgrade head`；`\d users` 结构 + 约束名（pk_users / uq_users_clerk_user_id）验证通过
- `app/core/config.py`：加 Clerk settings（clerk_issuer + clerk_authorized_parties_raw + 两个 property）
- `app/auth/dependencies.py`：networkless JWKS 验签 `get_current_user`（PyJWT + PyJWKClient + run_in_threadpool）+ JIT provisioning（IntegrityError 处理竞态）
- `app/users/schemas.py`（UserRead）+ `app/users/router.py`（/users/me）+ main.py 注册 router
- 装 `pyjwt[crypto]`；uvicorn 起服务，`/docs` 验证 /users/me 带锁、HTTPBearer 生效

**关键决策**（8 项，已进决策表）：托管 Clerk vs 自撸、Clerk vs Supabase、identity shadow、JIT（webhook 延后）、networkless JWKS、per-domain 增量 migration、clerk_user_id 仅 unique、dev azp 留空

**关键学习**：

- `uv run <cmd>` 跑 venv 内工具（alembic/uvicorn），免手动 activate
- Clerk dev 无前端时拿不到真 session JWT（Account Portal 需先登录激活、Dashboard 不导出 token）→ 真 token 验证天然属于前端阶段
- identity shadow / bounded context：auth provider 持有身份 source of truth，本地只存影子 + 业务关联

**遗留**：

- 真 token 端到端验证延后到前端（见技术债务）
- CLERK_ISSUER 取值、azp、验签延迟数据点待真 token 时核对/补
- README v1 未写（Week 1 唯一遗留）
- Python 版本未锁（uv 抓 3.14.5），Week 11 部署前对齐 Railway/Fly

**下一步**：

- （可选）补 README v1
- Week 2：USDA FoodData 导入 → Ingredient / Recipe / RecipeVariant / RecipeIngredient 模型 + migration → 菜谱 CRUD + 营养自动计算

### Chat 6 — Week 2 食材层：D1–D4 决策 + Ingredient 表

**日期**：2026-06-16
**任务**：锁定 Week 2 食材层设计决策（D1–D4），落地 Ingredient 模型 + 第二份 migration

**完成**：

- 落地顺序敲定：Ingredient 模型 → USDA seed → GET /ingredients → Recipe 三表 → 营养聚合 → Recipe CRUD
- D1–D4 全部锁定（见决策表）：USDA 子集/取法、四宏量 nullable + energy 优先级、独立幂等 seed、单 grams_per_unit
- docs/ERD.md ingredients 节按 D1–D4 修订
- app/ingredients/ 包 + Ingredient 模型（SQLAlchemy 2.0 Mapped/mapped_column 风格，对齐 users）
- alembic/env.py 补 \_ingredients_models import（防空 migration）
- migration 153bf345acc5：autogenerate → review（核对四宏量 nullable / partial unique index 的 WHERE / pk_ingredients 命名）→ upgrade，ingredients 表落库
- created_by_user_id 决定"留列不加 FK"：users.id 是 UUID 与 BIGINT 列类型不匹配，且 MVP 此列不写入，待"用户自定义食材"功能再连类型带 FK

**关键学习**：

- autogenerate 靠 Base.metadata 注册的表 diff，模型必须在 env.py 被 import（副作用 import + noqa）才看得见，否则生成空 migration
- autogenerate 必须人工 review：partial index 的 WHERE 子句、约束名、nullable 是高频出错点
- migration 是 schema 的"差异/版本历史"（类比 git commit），全局唯一一条链、与用户数据无关；seed 数据独立于 migration（D3）
- 0 ≠ unknown：营养数据用 NULL 表达未知，非 NULL 默认值会谎报数据

**下一步**：

- USDA seed 脚本（CSV 解析 + 1008→2048→2047 energy 取值 + 幂等 upsert + 人工/USDA 字段分离）
- 然后 GET /ingredients（分页 + name 过滤）

**遗留问题**：

- USDA CSV 已下载放置？（seed 前确认 Foundation 2025-12 + SR Legacy CSV 在项目 data 目录、已 gitignore）
- D5/D6/D7（Recipe 层）待食材跑通后定
- created_by_user_id 的 FK + BIGSERIAL/UUID 主键分叉，未来一并处理

### Chat 7 — Week 2 食材层：seed 脚本 S1–S3 + USDA 数据落地

**日期**：2026-06-16
**任务**：定 seed 实现层决策（S1–S4），下载/解压 USDA 数据，验证解析与 energy 取值

**完成**：

- S1 manifest 方案定稿：committed `curated_ingredients.csv`（fdc_id/name/category/default_unit/grams_per_unit）供人工字段，USDA 快照供营养，结构上分离（落实 D3）
- S1 子决策：shelf_life_days 留 null（Week 5 backfill）、source 脚本硬编码 'usda'
- 下载 Foundation 2026-04-30 + SR Legacy 2018-04 CSV，解压到 seed_data/usda/（已 gitignore）
- S2：food_nutrient.csv 列名两数据集一致（id/fdc_id/nutrient_id/amount/...），解析器无需改列名，路径填实
- S3：energy 取值规则实测通过（Foundation 2646170 落 2048=112.2；SR 171052 取 1008=119；kJ 1062 天然排除）
- 确认 SessionLocal 为 async_sessionmaker 工厂名（import 对齐）

**关键学习**：

- USDA food.csv 含大量中间过程数据（market_acquisition/sample_food），选料必须按 data_type 过滤只认成品
- 同一食材跨数据集 energy 用不同 nutrient_id（Foundation 2047/2048 vs SR 1008），D2 优先级规则的必要性被实测印证
- 0 ≠ unknown 在真数据上验证：carb=0 是 measured-zero（该存 0），整 nutrient 行缺失才是 NULL
- gitignored 快照下可复现性靠 fdc_id 稳定性兜底

**决策**：D1 版本号修正 2025-12→2026-04-30；新增「gitignored 快照 + fdc_id 兜底可复现」决策

**下一步**：grep 选料填 10–15 条 manifest → 跑真数据 extract_nutrients → 定 S4 → seed → GET /ingredients

**遗留问题**：

- SessionLocal 命名名实不符（async 工厂沿用 sync 老名），tech debt，将来重命名 AsyncSessionLocal
- S4（upsert 更新列集）待真数据后定
- D5/D6/D7（Recipe 层）食材跑通后定

### Chat 8 — Week 2 食材层：seed S4 + 真入库 + 幂等验证

**日期**：2026-06-16
**任务**：填 manifest（15 条精选）、dry-run 验数据、定 S4、真 seed 入库、验幂等

**完成**：

- manifest 填 15 条（蛋白/主食/蔬菜/乳制品，按选料铁律从真实 grep 结果裁决 fdc_id）
- dry-run（只读跑 extract_nutrients）肉眼验四宏量：西兰花 Foundation vs SR 数值一致、肉类 carb=0 正确存 0、白面包 2026-04-30 新条目营养全 NULL→回退 2019 版 325871
- S4 定方案 a（全刷）：manifest+USDA 唯一 SoT
- 真入库 15 条，营养收敛到 Numeric scale 位（112.20227→112.2、22.525→22.53）
- 幂等验证：跑两次 count 稳定 15，ON CONFLICT DO UPDATE 生效
- GET /ingredients 端点：schemas.py（IngredientRead，from_attributes，营养四列 Optional 透传 D2 语义，白名单不暴露 name_normalized/source/内部字段）+ router.py（APIRouter prefix=/ingredients；offset/limit 分页带 Query 范围校验；name 查询词同 normalize 后 LIKE 'xxx%' 走索引；order_by id 保证分页稳定）+ main.py include_router；/docs 测通三种（默认/翻页/name 过滤）

**关键学习**：

- Foundation 新发布日期条目可能"有名无实"（食材记录已建、营养未补），选料看 publication_date 新的要警惕全 NULL
- Numeric(precision, scale)：总位数/小数位，PG 入库自动四舍五入；用 Numeric 而非 Float 避免聚合浮点漂移
- .env 两个连接身份：DATABASE*URL（app via asyncpg）vs POSTGRES*\*（compose provision owner），psql 手连用后者；生产可拆 app/migration 角色
- D3 的"人工/营养分离"在 manifest 架构下已天然实现（物理双 SoT），不需 SQL 层再分离 → S4 可放心全刷
- FastAPI 声明式：函数签名 + Query/Depends 自动决定参数来源与校验；response_model 自动按 schema 过滤 ORM 对象字段；/docs（Swagger UI）由 OpenAPI 自动生成，非手写前端、是开发期接口试验台
- ORM 分层：model = 表定义 + 行载体（可读写库）；schema = API 出口形状（只读、白名单闸门）；db.execute 是 SQLAlchemy 提供、负责 stmt→SQL→asyncpg 发送→装成对象

**遗留问题**：

- 三文鱼/香蕉/橄榄油 grep 关键词需修正后补入 manifest
- GET /ingredients 三个小决策（分页风格/大小写 normalize/响应 schema）下段开头定
- D5/D6/D7（Recipe 层）待定
- 临时 dry-run 脚本已删，不入 commit

### Chat 9 — Week 2 Recipe 层：D5/D6/D7 + 三表建模

**日期**：2026-06-17
**任务**：定 Recipe 层三决策（D5/D6/D7），建 Recipe/RecipeVariant/RecipeIngredient 模型 + migration

**完成**：

- 食材层收尾确认：GET /ingredients 已跑通；grams_per_unit 单列开放项闭合（D4 已定）
- D5=B（克 + 原始输入双存）、D6（独立 service 同步聚合 + NULL 传播）、D7（读原始输入显示）锁定
- ERD review：原稿 recipe_ingredients 是方案 A（只存克），D5=B 需补两列 + 改 ERD（已记待办）；recipe_variants 的 total_grams/servings 支持 per-serving 营养，采纳
- app/recipes/{**init**,models}.py：三模型，SQLAlchemy 2.0 风格，含 relationship + back_populates + cascade
- 三个 FK 差异化：recipe_id/recipe_variant_id 走 CASCADE、ingredient_id 走 RESTRICT；created_by_user_id/ai_generation_log_id 留列不加 FK（UUID/BIGINT 不匹配 + ai_logs 表未建，同 ingredients）
- alembic/env.py 补 \_recipes_models import；migration 64c868f9d733 autogenerate → review（三表/FK 方向/ondelete/命名/nullable 四处核对）→ upgrade，三表落库验证（\dt 6 表、\d recipe_ingredients 两 FK 实锤 RESTRICT+CASCADE）

**关键学习**：

- relationship 是 ORM 对象导航（recipe.variants 免手写 JOIN），back_populates 双向绑定，cascade 在 ORM 层呼应 FK 的 CASCADE
- 同一表不同 FK 可用不同 ondelete 表达关系语义：依附关系 CASCADE、共享引用 RESTRICT
- autogenerate 日志只显示表/index，FK 和 ondelete 细节必须 cat 文件人工 review

**下一步**：Recipe CRUD（schemas → POST 创建含 D5 换算 → GET 读回）+ D6 聚合 service compute_variant_nutrition

**遗留问题**：

- docs/ERD.md recipe_ingredients 节待按 D5=B 更新
- created_by_user_id/ai_generation_log_id 的 FK 待 UUID/BIGINT 分叉 + ai_generation_logs 表建立后补
- recipe_variant_tags 表本期未建（自由标签，演进式延后）

---
### Chat 10 — Week 2 收尾：Recipe CRUD + 营养聚合（Week 2 完成）

**日期**：2026-06-17
**任务**：Recipe 层 schemas/services/router，POST 嵌套创建 + GET 读回，端到端测通

**完成**：

- 4 个 CRUD 形状决策：一次性嵌套创建 / service 校验单位 / 返回完整菜谱 / 列表+详情两 GET
- schemas.py：Create（入参，无 id/克/营养，Field 校验）vs Read（出参，含算好的值）两套；RecipeListItem 精简列表项
- services.py：resolve_grams（D5 换算，g×1 / default_unit×系数 / 其他 422）+ compute_variant_nutrition（D6 聚合，per_100g×克/100 累加，NULL 传播为不完整）
- router.py：POST 一个事务建 Recipe+Variant+配料（食材批量查避 N+1）→ D5 换算 → D6 聚合 → commit；GET 列表（精简）+ 详情（selectinload 预加载 variants→ingredients→ingredient 避 N+1）+ 404
- RecipeIngredient.ingredient relationship（纯 ORM 导航，无新列、无 migration）
- 测通：建菜（鸡胸 240g+米 185g+蛋 50g=475g，1024.5kcal）/ 非法单位 422 / 列表精简 / 详情嵌套 / 999→404

**关键学习**：

- back_populates 双向关系只设一端：variant.recipe=recipe 已自动加入 recipe.variants，再手动 append 会重复（踩坑，删掉手动 append 修复）
- 缓存列入库后按 Numeric scale 收敛（1024.540→1024.5），POST 返回是内存值、GET 读回是入库值
- --reload 服务独占终端前台，测试需开第二终端或用 /docs；一终端 Ctrl-C 会停服务（连接码 000）

**下一步**：Week 3 TDEE 计算 + 营养目标设置

**遗留问题**：

- docs/ERD.md recipe_ingredients 节待按 D5=B 补 input_amount/input_unit
- created_by_user_id/ai_generation_log_id FK 待补（UUID/BIGINT + ai_logs 表）
- recipe_variant_tags 表延后；Recipe 暂无 UPDATE/DELETE 端点（按需再加）
- 测试残留 id=1 重复菜谱（读取 bug 修复前建的，可 psql 清理）
### Chat 11 — Week 3：TDEE 计算 + 营养目标

**日期**：2026-06-18
**任务**：定 N1–N4 决策，实现 TDEE 计算 service + 营养目标 CRUD

**完成**：

- N1–N4 全部锁定（见决策表）
- users 表加 5 身体字段（height_cm/weight_kg/age/biological_sex/activity_level，全 nullable）
- 新建 app/nutrition/ 域：UserNutritionGoal 模型（user_id UUID FK→users，CASCADE+unique）
- migration 842633d6643a：users 加列 + 建 user_nutrition_goals（FK 类型 UUID 实锤、CASCADE、unique 校验）
- services.py：compute_bmr（Mifflin-St Jeor）+ compute_nutrition_goal（BMR→TDEE→目标热量→宏量），全 Decimal，临时脚本验证 5 用例（含自定义 delta、other 性别边界）通过
- router.py：4 端点（PUT body-metrics 部分更新 / POST compute 算并存 / PUT override 手动覆盖 / GET 读），upsert on user_id，is_custom 区分系统算 vs 手动改
- 营养目标存库逻辑用临时脚本验证（compute 存 2094→override 改 1800→psql 直连确认库内 1800/is_custom=true）

**关键学习**：

- session 身份映射 + expire_on_commit=False：单 session 内 commit 后对象可能 stale（脚本读到旧值假象），生产每请求独立 session 天然规避；测试脚本需 db.expire_all()/refresh 强制刷新
- Mifflin-St Jeor 不需体脂率，平衡精度与填写门槛；蛋白按体重定是健身场景标准
- 强制关键字参数（def f(\*, ...)）防多参数按位置传错

**下一步**：Week 4 餐食规划 → 补每日营养汇总 → 简化版前端里程碑

**遗留问题**：

- nutrition 4 端点的真 token 端到端测试 defer 到前端（同 /users/me）；逻辑已用绕认证脚本验证
- 每日营养汇总挪 Week 4（依赖 meal_plan_entries）
- ERD 待校准：users.clerk_user_id（非 auth_provider_id）、user_nutrition_goals.user_id 改 UUID、recipe_ingredients 补 input_amount/input_unit（D5=B）

### Chat 12 — Week 4：餐食规划（Phase 1 收官）

**日期**：2026-06-19
**任务**：定 P1–P4 决策，实现 MealPlan/Entry 建模 + 计划 CRUD + quick-log + 每日营养汇总

**完成**：

- P1–P4 + 选2 全部锁定（见决策表）
- app/meal_plans/ 域：MealPlan（UUID FK→users、CHECK 日期、partial index 模板）+ MealPlanEntry（两 FK：plan CASCADE / variant RESTRICT）
- migration a9f5136bc290：两表落库，CHECK 约束 + partial index + 三 FK ondelete 全 review 通过
- schemas：计划/entry 的 Create/Read + quick-log + daily-summary（MacroSummary 三元组）
- services：meal_type_sort_key（防 dinner 字母序）+ get_or_create_default_plan + expand_plan_range
- router 9 端点：计划 CRUD（含归属校验 \_get_owned_plan，非本人 404）+ entry 加/删/complete（PATCH）+ quick-log（default plan 无感）+ daily-summary（跨 plan join + NULL 传播 vs 目标）
- ERD 校准：meal_plans.user_id UUID、recipe_ingredients 补 input_amount/input_unit、顶部加 user_id BIGINT→UUID 草图欠债备注

**关键学习**：

- 认证 vs 授权：get_current_user 是认证（你是谁），\_get_owned_plan 是授权（你能不能碰这资源）；非本人返 404 而非 403 防资源存在性泄漏
- 固定路径（/quick-log /daily-summary）需排在动态路径 /{plan_id} 前，避免被误当 plan_id
- HTTP 方法语义：PATCH 局部改（标记完成只翻 is_completed）vs PUT 整体替换
- MealPlan 是 entry 的必需容器非可选功能；default plan 让容器对记录型用户隐形

**下一步**：Clerk 前端骨架里程碑（真 token 验证积压认证端点）→ Week 5 库存

**遗留问题**：

- 全部认证端点（/users/me + 营养目标 + 计划全家桶）真 token 端到端测试集中到前端骨架里程碑
- default plan 的 quick-log 逻辑（get-or-create + 撑大）未真测，随前端骨架验证
- 每日营养汇总已补（Week 3 挪来的债还清）
- ERD 其余表 user_id 草图仍 BIGINT（inventory/shopping/notes/meal_logs），做到那周再校准

### Chat 13 — Week 4 收尾：Clerk 前端骨架里程碑（完成）

**目标**：搭最小 React 前端，打通 Clerk 登录 → 拿真 JWT → 砸后端认证端点，
一次性真测积压的所有认证接口（此前只有 mock/curl 验证）。

**做了什么**
- 前端脚手架：Vite + React（纯 JS，非 TS——一次性骨架，正式前端 Week 10 再上分层 + TS）。
- 接 Clerk React SDK v5：`<ClerkProvider>` 包根、`.env.local` 存 publishable key
  （`VITE_` 前缀经 `import.meta.env` 注入）、`<SignedIn>/<SignedOut>/<SignInButton>/<UserButton>`。
- 后端 CORS：新增 `cors_allowed_origins_raw`（逗号分隔 property，复用 azp 同款模式），
  允许 `http://127.0.0.1:5173` + `http://localhost:5173` 双 origin。
- 启用 azp：`.env` 填 `CLERK_AUTHORIZED_PARTIES_RAW`（双 origin），否定测试确认能拦（错误 azp → 401）。

**端到端验证（全绿）**
- `GET /users/me` → 200，JIT 首次建 identity-shadow 行（sub→UUID，email claim 透传落库），
  二次调用 count 仍为 1（幂等确认）。
- 营养目标全链路：`PUT body-metrics`(200) → `POST compute`(200, TDEE≈2594 kcal maintenance)
  → `GET`(200 读回一致) → `PUT override`(200, upsert 覆盖为 2200, is_custom)。
- 真 token 解码核对：`iss=https://literate-koala-34.clerk.accounts.dev`（对上后端），
  `email` claim 存在（透传闭环），`exp-iat=60s`（轮换）。

**踩过的坑（简历素材）**
- `localhost` ≠ `127.0.0.1`：origin 层面不同，同时咬 CORS 允许列表和 Clerk azp——两处须与浏览器地址栏一致。统一改用 `localhost`。
- "假 CORS"：后端 500（DB 未起，asyncpg ConnectionRefused）时无法附加 CORS

#### Chat 13 补记 — FRONTEND_MILESTONE.md 归档（认证端到端打通）

**日期**：2026-06-19（Week 4 完成后插入，约 2–3 小时）
**任务**：一个极简 React 页面（Vite + Clerk SDK，无 UI 美化），一次性清掉积压的
"写了但从未用真 token 端到端测过"的认证端点。原独立文档 `FRONTEND_MILESTONE.md`
的完成归档（该文件已并入此处删除）。

**背景**：dev 阶段 Clerk 无前端时拿不到真 session JWT（Account Portal 未激活、
Dashboard 不导出 token），导致 5 个带认证端点代码写完但从未端到端验证：
`GET /users/me`、`PUT /users/me/body-metrics`、`POST /users/me/nutrition-goal/compute`、
`PUT /users/me/nutrition-goal`、`GET /users/me/nutrition-goal`。

**验证清单（全部达成）**：
- 真 JWT → JWKS 验签 → JIT 写库：首次带真 token 调 `/users/me` 返回 200，
  claim 透传 email，users 表新增影子行
- `CLERK_ISSUER` 核对：确认用 `...clerk.accounts.dev`（非 Account Portal 的
  `...accounts.dev` 无 `.clerk`，是不同域）
- 营养目标全链路真测：body-metrics → compute → override → get 走真 HTTP 打通
  （此前仅用绕认证脚本验证过存库逻辑）

**遗留简历素材（待补测）**：networkless 验签延迟数据点 —— JWKS 缓存命中 vs
打 Clerk API 的延迟对比（值得在有时间时实测记录）。

**说明**：Week 4 定义的这些任务在 Week 10 前端全功能开发时已全部覆盖；此条为历史里程碑归档。

---

### Chat 14 — Week 5：库存管理（完成）

**目标**：实现库存的批次模型、CRUD、FEFO 自动扣减、临期提醒；补齐相关技术债与文档。

**决策阶段**
- 开"设计决策会"，定 I1–I13（批次 FEFO / 状态表+流水 / 克本位 / 临期 / 预扣视图 /
  缺口统一 / 采购双来源 / 回流 / 采购项属性 / 自建内容 / entry.servings 语义）
- 新建 `docs/DECISIONS.md` 作为唯一决策记录处，D/N/P/I 系列全部集中

**实现（全部真 token 端到端验证）**
- 建表：`inventory_items`（批次，UUID user_id，D5=B 双表示，`location`）+
  `inventory_transactions`（append-only 审计），6 个 FK 的 ondelete 逐条 review（CASCADE/RESTRICT/SET NULL）
- CRUD：POST（入库+purchase流水，同事务）/ GET（FEFO序+临期状态，查询时算）/
  PATCH（盘点只改 quantity_grams，input_amount 快照不变）/ DELETE
- FEFO 扣减挂 `complete_entry`：跨批次 `min()` 逐批消耗、扣0不下穿、短缺分离返回、
  meal_consumption 流水带 source_entry_id、行锁防并发、幂等防重复扣、三表单事务
- 验证：单次完成跨 3 批次精确扣 240g；连跑两轮验 id tiebreaker + 零批次跳过 + 累积扣减

**修的 bug / 补的债**
- 🔴 路由顺序 bug（Week 4 埋）：`/daily-summary` 被 `/{plan_id}` 捕获→永远 422，
  静态路由移到动态前
- 排序非确定性：同过期日+purchased_at 均 NULL 时顺序随机 → 补 `id ASC` 全序兜底
- CHECK ≥ 0 约束（建表遗漏）→ 手写 migration 补（DB 层不变量兜底）
- `inventory_transactions.created_at`（建表遗漏）→ 补（支持事后补录时间回放）
- ERD 第 11/12 节约 10 处与实现不符 → 全节重写同步
- entry.servings 语义定案：= 配方倍数，扣减不除 variant.servings（对齐 Week4 营养聚合）

**踩坑固化（写进 DECISIONS 流程笔记）**
- Alembic 空 migration 静默"成功"三次 → checklist：apply 前 grep upgrade()、
  看 `Running upgrade` 那行、stamp 修指针
- 中文顿号混入代码 → SyntaxError

**收尾**：删前端脚手架、清测试数据、决策集中化、8 债清 4 defer 4

### Chat 15 — Week 6：智能采购清单（缺口 / 生成 / 回流 / CI）

**日期**：2026-07-28
**任务**：Week 6 智能采购 —— I7 缺口、I8 生成/重算、I9 回流、REST 端点、测试、CI

> 注：原编号 14 与 Week 5 条目重复，2026-12-13 起顺延为 15（之后各条同步 +1）。

**完成**：

- **ShoppingList / ShoppingListItem 两表 + migration**：部分唯一索引 `WHERE source='auto' AND is_purchased=FALSE`（重算幂等 + 保留已购）、两个 CHECK（forecast_range / has_identity）、SET NULL（溯源）与 CASCADE（依附）分工
- **I7 `compute_shortfall`**：未完成餐需求 − 库存，按食材聚合；3 条 query 无 N+1（JOIN 过滤用户 / IN 批量拉配料 / SUM 聚合库存）；只算未完成餐防双重计数；过期餐排除（D2）；量化到 0.01g 防微缺口
- **I8 生成/重算**：`generate_shopping_list` 物化缺口为 auto 快照；`regenerate_auto_items` 删未购 auto、保留已购 + manual
- **I9 `mark_item_purchased`**：打勾购买 → 复用 `create_inventory_item` 原子回流（建批次 + purchase 流水）；守卫：入库项必填购买量、拒重复购买
- **I10 采购项属性**：add_to_inventory / item_name / source / category_override
- **`line_demand` helper**：I13 公式抽为单一真相源，deduct 与 compute_shortfall 共用
- **REST 端点**：清单 CRUD + regenerate + 加项 + 打勾购买
- **测试基建 + 25 测试**：session 建 schema + 每测试事务回滚；HTTP 层 `join_transaction_mode='create_savepoint'` 回滚；`api_client` fixture 用 `dependency_overrides` 绕过 Clerk
- **CI/CD**：GitHub Actions（postgres service + ruff + pytest）+ README 徽章
- **修遗留 bug**：`meal_plans/router` 未 import `MacroSummary`（CI ruff F821 抓出，daily-summary 会 NameError）

**关键决策（本次敲定）**：

- 预测视界 `forecast_start/end` **落库**：重算沿用同一区间，清单语义边界稳定
- 同食材 auto + manual **允许两行**：partial unique 只管未购 auto，保留来源信息，展示层归组
- 重算**保留已购 auto**：已购是冻结的历史事实，未购才是活的预测（对齐 I6/I7 探索 vs 决策）
- auto 项**物化快照**而非读时计算：采购清单是决策性、要稳定可打勾，不同于 I6 探索性实时视图

**关键学习**：

- SQLAlchemy `naming_convention` 会给 CHECK 加 `ck_<表>_` 前缀，`name=` 只传语义后缀（否则双前缀）
- 部分唯一索引管辖范围要 = 重算变更范围（`is_purchased=FALSE`），否则保留已购时插新 auto 会撞唯一约束
- 上 CI 首次 lint 即暴露历史欠账（88 项）+ 一个真 bug；B008（FastAPI Depends 默认值）是公认误报，全局忽略

**遗留**：

- I6 库存预扣视图、I11 用户自建内容未做（Week 6 范围内）
- 全仓 lint 欠账 88 项待清（CI lint 暂限 `app/shopping tests`）
- Week 5 CHANGELOG 条目待补归档

**下一步**：
Week 6 收尾（I6 / I11 / lint 清理）或直接进 Week 7（AI 菜谱生成）；可选加覆盖率徽章

### Chat 16 — Week 6 收尾：预扣视图（I6）+ 用户自建内容（I11）

**日期**：2026-07-28
**任务**：Week 6 最后两块 —— I6 库存预扣视图、I11 用户自建内容（ingredient + recipe）

**完成**：

- **I6 库存预扣视图**：抽 `_demand_and_stock` 共享计算核；`compute_preview` 返回每食材 实际/需求/预计剩余（可负=会缺）；`GET /shopping-lists/preview`（注册在 `/{list_id}` 前避免路由遮蔽）；`compute_shortfall` 重构复用该核（25 旧测试守护，行为不变）
- **I11 用户自建内容（MVP，ingredient + recipe 两级）**：
  - `created_by_user_id`：BigInteger → UUID + FK→users（清类型债 #5），手写迁移 + `USING NULL::uuid`（全列 NULL 已验证）
  - 加 `visibility`(private/global)；数据回填现有共享数据为 global
  - 决策 A：`recipes.is_public` 收敛进 `visibility`，删 is_public
  - 查询过滤：`WHERE visibility='global' OR created_by=me`；创建端点固定 private/归属/source；别人私有按 id 直取返 404
  - ingredient/recipe 列表端点加认证（原先无 auth）
- 测试 25 → **41**（+I6 preview 5、+ingredient 可见性 6、+recipe 可见性 5）
- CI lint 范围扩到 `app/ingredients`、`app/recipes`；顺带修 `recipes/services.py` 历史 lint 欠账

**关键决策/学习**：

- **I11 范围重定**：用户提出"公开菜谱应带出其引用的私有食材（标注私人创建）"，推翻了纯内容级 `visibility='global'` 过滤 —— 该场景依赖尚不存在的"公开菜谱"功能。故 MVP 只做私有创建 + 过滤，把"带出私有食材 / 审核转公开 / AI 去重"三层写进 DECISIONS 愿景
- 决策 A：is_public 收敛进 visibility（单一概念）
- 迁移验证三板斧：完整链 upgrade + downgrade 往返 + `alembic check` 漂移检测
- 带索引的列改类型：PG 自动重建索引，alembic 无需显式处理（沙箱验证）

**遗留**：

- I11 愿景三层（依赖公开菜谱功能）
- 全仓 lint 欠账：已清 shopping/ingredients/recipes/tests，其余模块待清后扩 CI 到全仓

**下一步**：Week 7 AI 菜谱生成（项目核心亮点）

**Week 6 状态：I6–I11 全部完成，智能采购彻底收官 ✅**

### Chat 17 — Week 7：AI 菜谱生成（grounding + 结构化输出 + 供应商可切换，真实跑通）

**日期**：2026-08-07
**任务**：Week 7 AI 菜谱生成 —— 从库存生成、结构化输出、审计日志、供应商换 Gemini

**完成**：

- **基建**：`ai_generation_logs` 表 + 模型（成功/失败都记, token 输入输出分开, kind 预留 meal_plan）；
  `recipes.ai_generation_log_id` 补 FK（两表互相引用, 均可空）
- **`app/ai/` 新域**：client(供应商 adapter) / prompts(纯函数) / recipe_tool(中立 JSON schema) /
  services(核心) / schemas
- **grounding**：库存食材清单喂进 prompt, AI 只能用清单内 ingredient_id；`_validate` 硬校验兜底
- **结构化输出**：`save_recipe` function calling 强制结构化
- **service**：校验先于持久化（失败无需回滚, 只记 failed 日志）；成功菜谱+日志同事务两向链 +
  复用 compute_variant_nutrition
- **端点** `POST /recipes/generate`：空库存 400 / AI 失败 502
- **供应商 Anthropic → Gemini**：只改 client.py + config + 依赖, services/端点/49 测试零改动全过
- **49 测试**（+AI service 5 + endpoint 3, 全 mock）
- CI lint 加 app/ai；config 默认模型 → gemini-3.1-flash-lite

**关键决策/学习**：

- **输入方式重定**：不做多轮聊天（省 token）；用"结构化选项(免费)+一句自由文本(便宜)+单次生成"；
  食材清单限量
- **供应商可切换实证**：adapter 层让换 Gemini 只动一个文件, 业务零改 —— 面试硬素材
- **模型会下线**：`gemini-2.5-flash` 对新用户返 404, 改 `.env` 一行换 3.1-flash-lite 即修复 →
  串号必须配置化
- **失败留痕的价值**：真出 502 时 `ai_generation_logs.error_message` 精确记下 404 原因, 一眼定位
- **Gemini 免费层坑**：开 billing 即失去免费层；配额可能被砍；免费层数据用于训练

**真实验证（$0）**：Gemini 免费层生成「洋葱滑蛋炒鸡胸西兰花」, ingredients 全部是库存食材 id
(鸡胸1/西兰花10/洋葱12/鸡蛋6), 营养自动聚合(371 kcal / 56g 蛋白), source=ai_generated + private

**遗留**：

- `.python-version` 锁 3.14, 部署前降 3.12（google-genai 在 3.14 有 DeprecationWarning, 第三方库内部, 忽略）
- D-AI 愿景：生成来源演进（库存→全库→网络热门 + I11(c) 自动建食材）
- 全仓 lint 欠账：已清 shopping/ingredients/recipes/ai/tests, 其余待清

**下一步**：Week 8 — AI 周计划 + 反向推荐（里程碑：核心闭环完成）

**Week 7 状态：AI 菜谱生成真实端到端跑通 ✅**

### Chat 18 — Week 8：AI 周计划 + 反向推荐（🏆 核心闭环里程碑）

**日期**：2026-08-07
**任务**：Week 8 两个功能 —— 反向推荐(纯查询) + AI 周计划(排布已有菜谱)

**完成**：

- **功能 B 反向推荐**（纯查询, 不用 AI）：`recommend_recipes` —— 库存能做哪些已有可见菜谱做法;
  variant 级; 宽松匹配（缺 ≤max_missing 默认2, 列出缺啥）; 按缺料数升序; 无 N+1（库存集合 +
  JOIN 拉全 + 内存差集）; `GET /recipes/recommendations`; 真实验证通过
- **功能 A AI 周计划**：`generate_meal_plan` —— AI 从可见菜谱 variant 清单挑选, 排 N 天（默认7天午晚）;
  grounding + 三重校验（variant_id/day_offset/meal_type）; 落 meal_plans/entries, plan_type=ai_generated;
  日志 kind=meal_plan; `POST /meal-plans/generate`（空目录 400 / AI 失败 502）
- **client 泛化**：抽通用 `_call_tool`, recipe+plan 共用（开闭原则）
- meal_plans.ai_generation_log_id 补 FK（迁移 d5a8c3f10e29, 往返+漂移检测通过）
- **62 测试**（+5 推荐 +5 周计划 service +3 端点）; CI lint 加 app/meal_plans
- 菜谱同名策略 A+D 存档（D-R2）; 清 Week2 遗留重复 "Chicken rice bowl"

**关键决策/学习**：

- 反向推荐用纯查询而非 AI —— 与 Week7 "AI 从库存现编" 互补, 集合运算又快又准（D-R1）
- 两个同名菜谱是测试误建, 不是 bug —— 引出同名策略 A(允许)+D(引导用 variant)（D-R2）
- adapter 泛化: 加 AI 功能只写 schema+包装, 印证 Week7 封装的可扩展性
- 一表多用: Week7 预留的 kind 字段 Week8 直接复用, 不建新表
- conftest 漏 import app.ai.models 导致单独跑测试时 FK 找不到目标表 —— 补齐（models 必须 import 才被 create_all 收到）

**🏆 里程碑：核心闭环成立** —— 库存→AI周计划→排餐→扣库存→采购→回流, 反向推荐闭合入口。
完整、能用的 AI 驱动膳食管理产品。

**遗留**：

- 周计划第二版"不足时 AI 生成补齐"（D-AI4 愿景）
- 全仓 lint 欠账: 已清 shopping/ingredients/recipes/ai/meal_plans/tests, 其余待清
- `.python-version` 锁 3.14, 部署前降 3.12

**下一步**：Week 9 — 测试与性能优化

**Week 8 状态：核心闭环里程碑达成 ✅🏆**

### Chat 19 — Week 9：测试完整度 + Redis 缓存与失效策略

**日期**：2026-08-09
**任务**：Week 9 线1(测试) + 线2(性能/缓存)

**完成**：

- **线1 测试**: pytest-cov + `[tool.coverage]`(排除种子); CI `--cov-fail-under=75` 门槛;
  补 FEFO 扣减(7)、TDEE/BMR/宏量(11)、meal_plans 辅助(7)测试
- **线2 缓存**: `app/core/redis.py`(连接层, 全局 client + get_redis 依赖) +
  `app/core/cache.py`(cache_get/set/delete + summary_key + invalidate_summary, 全 try/except 降级)
- daily-summary 加 Cache-Aside; 6 个写操作精准失效(quick-log/add/delete/complete/generate/delete-plan)
- **修复路由遮蔽**: /{plan_id} → /{plan_id:int} + 静态路径前置(daily-summary 之前返 422)
- fakeredis 写 6 个缓存测试(命中/失效/重算/降级/路由); api_client 加 fakeredis 注入 + cache_redis fixture
- **93 测试, 覆盖率 86%**

**关键决策/学习**：

- Cache-Aside: 业务零改动只包一层; key `summary:{user}:{date}` 存删统一生成
- 缓存失效: 写操作后精准删对应天; 删操作删前记录日期(删后取不到); TTL 1h 兜底
- 优雅降级: Redis 可丢, 真相在 PG; 缓存任何错不向上抛, 最坏"慢一点"
- 失效难点(记录): 改 variant 营养影响多天缓存, 需反查引用, 第一版未做
- 路由遮蔽: 静态路径必在动态前; {plan_id:int} 类型约束比靠顺序健壮
- 覆盖率哲学: 覆盖核心逻辑, 不为 router 样板/外部调用凑 100%
- fakeredis: 测缓存不依赖真容器(同 mock Gemini 思路); api_client 返回值不变以免破坏旧测试
- async 测试事件循环: loop_scope="session" 对 asyncpg 必需; 同步+异步混排要逐个标记

**遗留**：

- 缓存失效第二版: variant 营养变更 → 反查影响天精准失效
- Python 3.14→3.12; 全仓 lint 欠账
- 覆盖率徽章仍静态(未接 Codecov)

**下一步**：Week 10 前端 / Week 11 部署

**Week 9 状态：测试完整度 + Redis 缓存与失效策略完成 ✅**


---

## Week 10 — 前端全功能(6 页)+ 后端配套增强

**前端**(React+Vite+纯JS + Tailwind+shadcn):
- 骨架:api.js 统一调用 + useApi 注入 Clerk token + AppLayout/Sidebar + 路由
- 库存:三区渐变 + 未指定区 + 两步式加 + 卡片编辑 + 过期/临期标签
- 菜谱:反向推荐三态 + 我的菜谱 + AI 生成 + 详情页(营养/配料/做法)
- 餐计划:天/周视图 + 周横竖 + 多plan(建/删/筛选)+ AI周计划 + 排餐选plan + 完成扣库存
- 采购:缺口预览 + 生成清单 + 勾选结算(分配区域/过期日)+ 回流 + 加入清单
- 今日概览:营养汇总(缓存端点)+ 今日餐次 + 临期
- 营养目标:TDEE 表单(Mifflin-St Jeor)

**后端配套**:
- D-R1 升级:反向推荐三态(have/partial/missing)+ 完整食材清单,向后兼容,+2 测试
- 新增 GET /meal-plans/entries?start=&end=(日历数据源,一次 join 无 N+1)
- add_entry 超范围自动扩展(与 quick-log 一致)
- shopping purchase 加 location + expires_at 透传(回流批次归区带过期日)

**踩坑记录**:
- 后端路由 prefix 易猜错:nutrition=/users/me、shopping=/shopping-lists;前端拼路径前先 grep prefix
- 文件位置铁律:代码全在 src/,public/ 只放静态资源(踩过页面误放 public/pages)
- 附件名前缀(layout_/pages_)只为区分目录,放项目时去前缀放对目录
- shadcn 命令必须在 frontend/ 跑(先 pwd),根目录跑会误建 next-app/(要 rm -rf 删,勿 commit)
- DialogTrigger asChild 内用 <span role="button"> 不用 <button>(button 套 button 报错)
- shadcn destructive badge 是浅红底红字,自定义深红底要配白字(否则文字看不见)
- api 封装漏了 put 方法(body-metrics 用 PUT),补上
- limit 上限:/ingredients le=100,传 200 报 422
- Vite 旧进程/缓存:改文件不生效时 kill 端口 + rm -rf node_modules/.vite 重启
- 回流批次无 location → 落"未指定区";结算选区修复
- 采购缺口"没同步"实为回流成功但无 location 没显示在三区(排查:查 DB location IS NULL)

**遗留 / backlog**:
- 食材搜索前缀匹配(搜不到中间词,需 pg_trgm)
- AddEntryDialog 逐个查菜谱 detail 拿 variant_id(N+1,后端列表可带 variant_id)
- 月视图 + 月下钻;plan description 字段(需 model+迁移);多命名 plan 增强
- 缓存失效第二版;Python 3.14→3.12;全仓 lint

**下一步**:Week 11 部署(Fly.io + Python 3.12 + S3/R2)

**Week 10 状态:前端 6 页全功能完成 ✅**

---

## Week 12 — 迭代第二批：默认计划保护 + 撤销完成 + AI 周计划增强（2026-09-18 ~ 09-23）

**完成**：
- **i18n Phase 2 收尾**：6 页 + 全部弹窗 + 单位 + 日期中英可切换；新规矩：此后新 UI 文案一律走 `t()`，en/zh 同时加 key
- **默认计划（Quick Log）保护**：列表端点自动确保存在；DELETE 拒绝删除 default；前端隐藏删除按钮；排餐默认选中计划（+3 测试）
- **撤销已完成餐次**：`PATCH .../entries/{id}/uncomplete` + `restock_for_entry` 按 `source_entry_id` 净额回补，幂等（+4 测试）
- **AI 周计划 阶段 A**：`/generate` 只返回草稿，`/generate/commit` 才入库；食材来源（任意 / 只用库存，不硬凑）；语言透传
- **AI 周计划 阶段 A′**：草稿以闪烁的绿色虚线卡片铺进周/天视图，只能删；确认条；生成前选目标计划；离开页面抹掉草稿。按用户反馈去掉了份数编辑
- **AI 周计划 阶段 B**：菜谱来源（已有 / 允许现编）；AI 混用已有 variant 与 `new_recipe`；新食材按规范化名去重，命中就复用库内准确营养，未命中才用 AI 估算新建；新菜谱只在确认时入库；生成文字跟随界面语言（+3 测试）
- 后端测试 104 → **116 passed**；ruff（CI 范围）全绿；前端 `vite build` 通过

**关键决策**：D-AI5（草稿 → 确认入库）、D-AI6（palette grounding + 按名去重 + AI 估算兜底）、I2 补充（净额回补）

**踩坑**：
- Cloudflare Pages 构建失败：asdf 装 `.python-version` 时拉 GitHub 插件偶发失败（`could not read Username`），与代码无关，Retry 即可
- 两个 dev server 粘到同一终端 → 端口占用；`fuser -k 8000/tcp 5173/tcp` 后分两个终端启动
- heredoc 生成的文件缺结尾换行会吞掉结束标记；ruff E501（中文长串）需要拆短
- 本机 `grep -P` 不支持 `\p{Han}`，扫残留中文改用 ripgrep

**推迟**：E1 食材多单位（unit_options）、E2 USDA API 按名补营养、B4.4 去重命中但与估算差距大时换食材

**下一步**：A4/A5/A6 一组（餐次状态 ↔ 库存回补）先谈设计


---

## Week 12 — A4 库存预留视图 + 手选批次（2026-09-23 ~ 09-24）

**完成**：
- 库存页按「食材 + 储存区」合并卡片，展开看每批被哪顿饭预留（未预留在前/在后可切换），顶部缺口提示
- 餐次弹窗：这顿饭全部食材及来源批次；可手选批次（只能选未被预留的余量，按顺序取够，过期批次只能手选）
- 后端 `GET /inventory/reservations` 读时两阶段分配；`PUT .../entries/{id}/picks`；新表 `entry_batch_picks`（迁移 `a4b7c2d9e813`，往返 + `alembic check` 通过）
- `deduct_for_entry` 与预留同规则：先手选、再 FEFO 未过期、让开别人手选的量
- 顺带修库存页食材名只取前 20 条的 bug；编辑弹窗按规范单位显示
- 测试 116 → **137**，覆盖率 81%

**关键决策**：I14（自动预留读时算、手选持久化；显示 = 扣减），修订 I6 / I1

**踩坑**：规则改成「自动不用过期批次」后，原 FEFO 测试写死的 1 月过期日全变成过期 → 改为相对今天的未来日期

**遗留**：I7 采购缺口仍计入过期库存；「今天」用服务器 UTC 日期

**下一步**：A5 / A6 先谈设计


---

## Week 12 — A5 删除时退回库存 + A6 零数量批次隐藏（2026-09-24）

**完成**：
- 删除已完成的餐次：弹窗三选一（取消 / 只删记录 / 删除并退回库存），餐计划页与今日概览共用 `useEntryDelete`
- 删除计划：有已完成餐次时统一问一次是否退回
- 退不回去的部分（原批次已删）：`reversal_lost` 冲销流水 + 操作后提示；撤销完成同样提示
- 用到 0 的批次默认不在 `GET /inventory` 返回（`?include_empty=true` 可查看），数据库保留
- 补缺失翻译 key `mealPlans.errPlanName`
- 测试 137 → **147**，覆盖率 81%

**关键决策**：I15（删除时由用户选是否退回；退回在删除前同事务；零数量批次保留但隐藏）

**踩坑**：退回必须在删除之前 —— 删除后流水的 `source_entry_id` 被置空，就找不到扣过哪些批次

**下一步**：A4.1 / A4.2


---

## Week 12 — A4.2「今天」按用户时区 + A4.1 采购不算过期库存（2026-09-24）

**完成**：
- 前端每个请求带 `X-Timezone`；后端 `get_today` 依赖统一算当地日期，无效退回 UTC；原 8 处 `date.today()` 全部替换
- 新增 `tzdata` 依赖（精简镜像无系统时区数据），`uv.lock` 只 +11 行
- 采购缺口 / 预扣视图的现有库存排除过期批次，与库存预留口径一致
- 测试 147 → **157**，覆盖率 82%；CORS 预检带 `x-timezone` 验证通过

**关键决策**：I16（请求头时区 vs 存用户资料；tzdata 兜底；采购口径统一到「不算过期」）

**踩坑**：同一测试文件混排同步 / 异步测试时，模块级 `pytestmark = asyncio` 会对同步测试报警告 → 异步测试逐个标记（Week 9 教训再次出现）

**下一步**：A8 采购缺口去重


---

## Week 12 — A8 采购去重：在途量（2026-09-24）

**完成**：
- `in_flight_by_ingredient`：所有进行中清单里未购入库项按食材合计
- 生成 / 重算清单扣在途量；缺口预览返回已在清单 / 还需加；已安排够的显示「已在清单中」
- 加入清单并入同清单已有 manual 行；结算关掉同食材兄弟行，只入库一批
- 清单同食材 auto + manual 显示合并一行（`shoppingView.groupListItems`）
- 采购页按规范单位显示与结算（修单位本位食材结算 422）；食材名 / 单位随条目返回
- 测试 157 → **169**，覆盖率 82%

**关键决策**：I17（在途量在使用处扣，I7 保持纯粹；auto 行不并入；显示合并 + 结算关兄弟行）

**里程碑**：最初 8 条迭代需求除 A7（缺描述）外全部完成


---

## Week 12 — 第 1 批：全仓代码审查 + 工程清理（2026-09-24）

**完成**：
- 三路并行代码审查 → 核实 → 修复；独立 agent 复核 diff 再修 3 个回归风险
- 安全：写入口统一可见性（`app/ingredients/access.py`、`recipe_visible_to`、`_invisible_variants`）
- 并发：entry 行锁；批次锁一条查询 + 固定顺序 + `populate_existing`
- 精度：扣减需求量化 0.01；输入上限与 `resolve_quantity` 溢出拦截
- 稳定：时区目录名不再 500、Redis 超时、营养目标变更失效全部汇总缓存、PATCH 可清空字段
- 前端：菜谱详情 i18n、名字随接口返回、加餐 1+N → 1、列表 limit、弹窗重置、稳定 key、结算部分失败、`lib/meals.js`
- CI：`uv sync --locked`、ruff、`alembic upgrade head` + `alembic check`、前端 lint + build，deploy 依赖两个门禁
- 前后端 lint 清零；删除死代码 / 模板残留 / 已应用的 patch 文件
- 测试 169 → **192**，覆盖率 83%

**关键决策**：DEP10（CI 质量门禁）、I11 补充（写入口可见性）

**踩坑**：
- `ruff --fix` 会顺手改已上线的迁移文件 → 还原，并对 `alembic/versions` 豁免格式规则
- React Compiler 的 `set-state-in-effect` 对「effect 里调 reload()」一律报错，await 之后再 setState 也不行 → 暂降 warn，记技术债
- 往 JSX return 顶层塞注释会变成两个兄弟节点 → 注释挪到函数上方

**下一步**：第 2 批 i18n 收尾


---

## Week 12 — 第 2 批：i18n 收尾 —— 后端错误码 + 食材多语言名（2026-09-25 设计，2026-12-12 重新实现）

> 原实现（2026-09-25）只在本地、从未推送；按同一设计在云端重做，拆成两个 PR：错误码（PR #1）→ 食材多语言名 `name_i18n`（带迁移，单独审）。

**完成**：
- 后端错误全部改成错误码（`AppError` + `ERROR_CODES` 登记处，32 个码、38 个抛出点）；前端 `lib/apiErrors.js` 按码翻译，35 个调用点不动
- 校验错误显示「输入不合法：字段」；两个 AI 弹窗改按错误码分支；认证 401 也有码
- 契约测试：en / zh 翻译齐全、源码里的码都已登记且无死码、两份 locale 键一致
- 测试「今天」统一 UTC（修纽约晚 8 点后 2 个预留测试对时错，已在 `TZ=America/New_York` 下复现并验证），服务层兜底同改
- `ingredients.name_i18n` JSONB + 迁移 `c2d8f4a61b93`（回填 15 个内置食材中英名）；manifest 加 `name_zh` 列
- 所有带食材名的响应附带译名，前端 `lib/localName.js` 按界面语言挑；搜索匹配任一语言、LIKE 通配符转义；按名排序支持 `lang`
- AI 新食材去重比对译名；排餐 grounding 的食材名跟随生成语言
- 测试 192 → 207（错误码）→ **225**（多语言名），覆盖率 84%

**关键决策**：I18N-2（错误码 + 前端翻译，否决服务端 Accept-Language）、I18N-3（JSONB 多语言名，否决 `name_zh` 列 / 前端字典）；补记 I18N-1

**踩坑**：
- FastAPI 的 HTTPException 处理器不做 `jsonable_encoder`，detail 里有 Decimal 会让错误响应本身 500 → `AppError` 构造时先转
- 决策编号撞车：I 系列下一个是 I20，和 "i18n" 混淆 → 新开 I18N 系列；顺手修正第 1 批技术债编号重复（#13–15 → #18–20）
- 中文排序依赖库的 collation，码位序和拼音序不一致 → 测试用两者一致的字（八 < 鸡）；拼音序记技术债 #22
- 迁移 downgrade 里 `drop_constraint` 传完整名会被 naming_convention 再加一次前缀 → 用 `op.f()` 标记为最终名
- CI 的前端 build 没有 `VITE_CLERK_PUBLISHABLE_KEY`，`main.jsx` 直接 throw，整个应用被 tree-shake 掉（产物只有 348 kB）→ 页面代码其实没被编译检查；带假 key 构建才是真实产物（604 kB / gzip 182 kB）

**下一步**：第 3 批性能与简历数据（pg_trgm 搜索 + 技术债 #21、缓存失效第二版、p50/p95、前端按路由拆包）

## 2026-12-13 — 文档小修 + PR 门禁

- 纯文档 PR（#4）：DEP10 指向技术债 #18、#5 标完成、#17 改「待做」、DECISIONS 目录补 I18N 并统一 D-AI、CHANGELOG 重复的 Chat 13/14 重新编号
- PR 也跑 CI 门禁（test + frontend），只有 push 到 main 才部署；CI 前端构建带占位 Clerk key，页面代码真正参与编译（DEP11）

## 2026-12-13 — 第 3 批 ①：测速脚本 + 基线

- 新增 `scripts/bench/seed.py`（10 万双语食材合成库，库名必须带 bench）和 `scripts/bench/run.py`（14 个场景，p50 / p95 / p99，`--explain`）
- 新增 `docs/BENCHMARKS.md`（方法 + 结果）和 `docs/bench/baseline.json`（原始数据 + EXPLAIN）
- 基线：搜索命中少时整表扫描约 175 ms（#21）；多个接口 p95 被 Python GC 拉高（新技术债 #24）；daily-summary 缓存只省约 2 ms
- 决策 D-P5（本地合成数据 + 进程内真实应用，不测生产）

## 2026-12-13 — 第 3 批 ②：pg_trgm 食材搜索

- 迁移 `d7e3a9f1c2b4`：`pg_trgm`、函数 `ingredient_search_text`、生成列 `ingredients.search_text`、GIN 索引 `idx_ingredients_search_trgm`
- 搜索改包含匹配 + 「完全相同 > 开头 > 包含」排序 + 搜不到时拼写容错（响应头 `X-Search-Mode: fuzzy`，CORS expose）
- 前端：`searchIngredients()`，加库存 / 建菜谱两处搜索显示「相近结果」提示（en / zh）
- 直连数据库 `plan_cache_mode=force_custom_plan`（对齐生产，修本地通用计划退化）
- 基准：搜索最坏 p95 195 → 17 ms；技术债 #21 ✅，新增 #25
- 测试 225 → 243

## 2026-12-13 — 第 3 批 ③：GC 尾延迟

- 缓存失效第二版核实后暂无触发点 → 改做技术债 #24（Logan 决定）；#13 补设计说明
- `app/main.py`：lifespan 启动时 `gc.collect()` + `gc.freeze()`（D-P7）
- 基准脚本进入 lifespan；库存预留 p95 79 → 22 ms、反向推荐 70 → 18 ms
- 测试 243 → 245

## 2026-12-13 — 第 3 批 ④：前端按路由拆包（第 3 批完成）

- 页面懒加载（`src/pages/lazyPages.js`）+ `AppLayout` 内容区 Suspense；空闲时预取其余页面
- `vite.config.js`：`codeSplitting.groups` 分 react / clerk / i18n / shared 四个稳定 chunk
- `main.jsx`：`vite:preloadError` 自动刷新一次（防部署后旧标签页白屏）
- 新增 `frontend/scripts/bundle-report.mjs`；登录页 JS 605 → 439 kB，部署后回访重新下载 605 → 30 kB
- 决策 D-F8

## 2026-12-13 — 前端数据缓存（React Query）

- 依赖 `@tanstack/react-query` 5.108；`main.jsx` 包 `QueryClientProvider`；`vite.config.js` 新增 `query` 稳定 chunk
- 新增 `src/lib/queryClient.js`、`src/hooks/useApiQuery.js`；`useApi().call` 写请求后全部失效
- 页面：首页、库存、菜谱（我能做什么 / 我的菜谱）、菜谱详情、餐计划、采购（清单 / 缺口预览）、营养改用缓存取数，删掉各自的 `reload` / `refreshKey`
- 弹窗：编辑库存、添加餐次、加入购物清单的表单每次打开重新挂载；加库存 / 建菜谱的食材搜索走缓存
- `App.jsx`：换账号 / 退出时清空缓存
- eslint `set-state-in-effect` 12 处 → 0，恢复为 error（技术债 #18 ✅）
- 首屏 JS +34 kB（gzip +10 kB），`docs/bench/frontend_query.json`
- 决策 D-F9

## 2026-12-13 — 生产稳健性：只读诊断 + F2 默认计划唯一约束

- PR #11：`app/ops/check_hardening.py`（重复默认计划 / azp 白名单 / 数据库地址类型），`prod-readonly-check.yml` 新增 `check` 下拉选项；线上已跑
- 迁移 `a4c7e2b9d1f0`：`uq_meal_plans_user_default` 部分唯一索引
- `get_or_create_default_plan` 改为 `INSERT … ON CONFLICT DO NOTHING` + 再查（谓词用字面量，避开通用计划下的推断失败）
- 测试 245 → 248（含两条真实连接的并发测试）；技术债 #19 ✅

## 2026-12-13 — 生产开启 azp 校验（F3 前置）

- `fly.toml` `[env]`：`CLERK_AUTHORIZED_PARTIES_RAW = "https://mealforge.pages.dev"`（与 CORS 域名一致）

## 2026-12-13 — F4：迁移走 Neon 直连地址

- `app/core/database.py`：新增 `migration_database_url()`（`DATABASE_URL_DIRECT` > 去掉 `-pooler` 推导 > 原样）
- `alembic/env.py`：用推导出的地址 + `_build_connect_args` 建引擎，不再 `set_main_option`（修复密码含 `%` 时的 configparser 报错）
- `app/core/config.py` / `.env.example`：新增可选 `DATABASE_URL_DIRECT`
- `app/ops/check_hardening.py`：多打印一行迁移地址类型
- 测试 248 → 254；技术债 #20 ✅；决策 DEP12

## 2026-12-13 — F3：生产 azp 校验 fail-closed

- `app/core/config.py`：`APP_ENV=production` 且 `CLERK_AUTHORIZED_PARTIES_RAW` 为空时配置加载失败
- `tests/test_settings_azp.py`：+7；测试 254 → 261
- 决策 DEP13；BACKLOG F2 / F3 / F4 全部完成

## 2026-12-13 — F11：AI 单菜谱生成跟随界面语言

- `RecipeGenerateRequest` 新增可选 `language`；`generate_recipe` / `_inventory_catalog` 按语言给食材名
- `app/ai/prompts.py`：新增 `LANGUAGE_NAMES` + `language_instruction()`，单菜谱与周计划共用（提示词写语言名而非代码）
- AI 单菜谱的做法名「AI 生成」→「AI」
- 前端 `GenerateRecipeDialog` 传界面语言
- `tests/ai/test_generation_language.py`：+6；测试 261 → 267；决策 D-AI7

## 2026-12-13 — F10：AI 新建食材带中英名

- `save_meal_plan` 工具新食材行加 `names: {en, zh}`；提示词要求新建食材时给两种名字
- `MealPlanDraft` 返回 `language`，`MealPlanCommitRequest` 接收 `language`；`NewRecipeIngredient.names` 清洗不合规项
- `app/ai/services.py`：新增 `new_ingredient_names()`；`_dedupe_or_create_ingredient` 写 `name_i18n`，所有名字参与去重；`persist_new_recipe` 接收语言
- 前端 `MealPlansPage`：草稿保存 `language`，确认时带回
- `tests/ai/test_new_ingredient_language.py`：+9；测试 267 → 276；决策 D-AI8；技术债 #23 ✅

## 2026-12-14 — 单菜谱 AI 生成支持「不限库存」

- `RecipeGenerateRequest` 新增 `ingredient_source`（`any` / `inventory`，默认 `inventory`）
- `app/ai/recipe_tool.py`：新增共用的 `INGREDIENT_LINE_SCHEMA`（周计划 `new_recipe` 也用它）；`amount_grams` → `amount`（按食材单位）
- `app/ai/prompts.py`：单菜谱 prompt 改用带单位的 palette + 食材来源说明；删除不再使用的 `build_ingredient_catalog`
- `app/ai/services.py`：`build_ai_recipe` 统一建 AI 菜谱（`persist_new_recipe` 改为它的薄包装）；`_validate_lines` 共用；删除 `_inventory_catalog`
- 前端：`GenerateRecipeDialog` 加「食材来源」切换（默认不限）；`SrcBtn` 抽到 `components/common/`；en / zh 新增 5 个 key，改 2 个文案
- `tests/ai/test_generate_recipe_sources.py`：+9；测试 276 → 285；决策 D-AI9；BACKLOG F1 单菜谱部分 ✅

## 2026-12-14 — F1：AI 新食材查重只复用按克计量的食材

- `app/ai/services.py`：`_dedupe_or_create_ingredient` 加条件 `coalesce(nutrition_basis_unit, 'g') = 'g'`
- `tests/ai/test_new_ingredient_language.py`：+4；测试 285 → 289；决策 D-AI10；BACKLOG F1 ✅

## 2026-12-14 — E2：AI 新食材的营养优先用 USDA 数据

- 新增 `app/ai/usda.py`：FoodData Central `/foods/search`（Foundation + SR Legacy）、解析、Redis 缓存 30 天、失败降级
- `app/ai/services.py`：拆出 `_find_existing_ingredient`；`_prefetch_usda` 并行查没命中的新食材；`_dedupe_or_create_ingredient` 按 FDC 编号复用种子 / 旧食材，或用 USDA 营养新建
- 迁移 `b8e1f4c2a7d3`：`ingredients.nutrition_source`、`nutrition_ref_fdc_id`（回填）；种子脚本写入这两列；`IngredientRead` 加 `nutrition_source`
- 配置 `USDA_API_KEY`、`USDA_TIMEOUT_SECONDS`；`.env.example` 同步
- `tests/ai/test_usda.py`：+11；测试 289 → 300；决策 D-AI11；ERD 同步

## 2026-12-14 — B4.4：查重命中但热量差太多时 USDA 仲裁

- `app/ai/services.py`：`_find_existing_ingredient` 返回候选列表；新增 `kcal_too_different`、`_kcal_per_100g`；`_dedupe_or_create_ingredient` 对可疑命中查 USDA 仲裁，不一致则跳过候选
- `tests/ai/test_dedupe_kcal_gap.py`：+7；测试 300 → 307；决策 D-AI12；第 4 批完成

## 2026-12-14 — 营养来源标签（USDA / AI 估算）

- `RecipeIngredientRead` 新增 `ingredient_nutrition_source`
- 前端新增 `components/common/NutritionSourceBadge.jsx`；`RecipeDetailPage` 配料 + 营养总计提示、`AddInventoryDialog` 选食材列表接入；en / zh 新增 `nutritionSource` 5 个 key
- 测试 307 → 308

## 2026-12-14 — F7：构建依赖固定

- `Dockerfile`：`uv:latest` → 单独 FROM 阶段 `ghcr.io/astral-sh/uv:0.13.15@sha256:9e1a…0027`
- `.github/workflows/fly-deploy.yml`：`astral-sh/setup-uv` 钉 SHA（v5.4.2）+ `version: 0.13.15`；`setup-flyctl@master` → 钉 SHA（v1.6）+ `version: 0.5.33`
- `.github/workflows/prod-readonly-check.yml`：flyctl 同上
- 新增 `.github/dependabot.yml`（每月，github-actions + docker）
- 测试 308（无变化）；决策 DEP14；BACKLOG F7 ✅

## 2026-12-14 — F12：框架报错也带错误码

- 新增 `app/core/error_handlers.py`（`install_error_handlers`，`main.py` 调用）：Starlette `HTTPException` 全局处理器，字符串 detail → 错误码，`AppError` 不变，保留原响应头
- `app/core/errors.py`：登记 `auth.not_authenticated`、`http.not_found`、`http.method_not_allowed`、`http.error`（32 → 36 个码）
- 前端 `en.json` / `zh.json`：`errors.auth.not_authenticated` + `errors.http.*`；`lib/apiErrors.js` 只改注释
- `tests/test_error_codes.py`：静态扫描补映射表写法；+5 接口测试；测试 308 → 313；决策 I18N-4；BACKLOG F12 ✅

## 2026-12-14 — F9：中文按拼音排序

- 迁移 `e6b2d9a4c815`：`CREATE COLLATION zh_pinyin (provider = icu, locale = 'zh')`（只建 collation，不动表）
- `app/ingredients/access.py`：新增 `SORT_COLLATIONS`；`localized_sort_key` 中文时加 `COLLATE zh_pinyin`
- `app/ingredients/models.py`：`before_create` 同步建 collation（测试库 `create_all`）
- `tests/ingredients/test_name_i18n.py`：+1（拼音序 + zh-CN 兜底 + 英文不受影响）；测试 313 → 314；决策 I18N-5；技术债 #22 ✅；BACKLOG F9 ✅

## 2026-12-14 — F13：服务器 500 前端可读

- `app/core/error_handlers.py`：新增纯 ASGI 中间件 `UnhandledErrorMiddleware`（CORS 内层），未捕获异常 → 500 `server.internal_error` + `request_id`，日志记完整堆栈；`install_error_handlers` 负责注册，`main.py` 注释注明须在 CORS 之前调用
- `app/core/errors.py`：登记 `server.internal_error`（36 → 37 个码）
- 前端 `en.json` / `zh.json`：`errors.server.internal_error`、`common.networkError`；`lib/api.js`：`fetch` 失败时抛可读的 `ApiError(status 0)`
- `tests/test_error_codes.py`：+2（500 带 CORS 头 / request_id 对得上日志 / 不泄露原文；流式中途出错不改写）；测试 314 → 316；决策 I18N-6；BACKLOG F13 ✅

## 2026-12-14 — F6：去重重构

- `app/meal_plans/services.py`：新增 `ingredients_by_variant`、`entry_demand`；`shopping/services.py`、`inventory/reservations.py`、`inventory/services.py` 改用
- `app/recipes/services.py`：新增 `build_variant`；`recipes/router.py`（`create_recipe`）、`ai/services.py`（`build_ai_recipe`）改用
- 前端 `lib/inventoryView.js`：新增 `zoneOptions`、`PICKER_ZONE_KEYS`；`AddInventoryDialog` / `EditInventoryDialog` / `CheckoutDialog` / `InventoryPage` 改用
- 前端新增 `hooks/useEntryCompletion.js`；`DashboardPage` / `MealPlansPage` 改用
- 新增 `tests/meal_plans/test_entry_demand.py`（6）、`tests/recipes/test_build_variant.py`（2）；测试 316 → 324；决策见修订 2026-12-14 第 7 条；BACKLOG F6 ✅

## 2026-12-14 — E1 第 1 步：食材多单位（后端 + 迁移）

- 迁移 `c9d3e5f7a1b2`：新表 `ingredient_units`（食材 + 单位 + 换算量 + 定义方式 + 用户原样填的营养 + 归属人），两个部分唯一索引；只建表，不动已有数据
- 新增 `app/ingredients/units.py`：单位列表（展示单位 → 规范单位 → 固定换算 kg / 斤 / 两、L / 汤匙 / 茶匙 → 内置 → 本人自定义）、换算、按营养反推（热量反推 + 三大营养素双阈值核对）
- `app/ingredients/models.py`：新模型 `IngredientUnit`；`Ingredient.unit_options`，`allowed_units` 由它派生
- `app/recipes/services.py`：`resolve_quantity` 改成查单位列表
- `app/ingredients/access.py`：`ensure_visible_ingredients` 顺带挂上「内置 + 本人」的单位（库存 / 菜谱 / 采购写入口都走它）
- `app/ingredients/router.py`：列表带单位；新接口 `POST /ingredients/{id}/units`、`DELETE /ingredients/{id}/units/{unit_id}`；建 ml 食材时展示单位不再默认成 `g`
- `app/ingredients/schemas.py`：`IngredientRead.unit_options`、`IngredientUnitCreate`（换算量 / 营养二选一）
- `app/core/errors.py`：+5 个码（`unit_exists` / `unit_limit` / `unit_not_found` / `unit_needs_amount` / `unit_nutrition_mismatch`），en / zh 翻译同步
- 新增 `tests/ingredients/test_multi_unit.py`（14）；`test_unit_native.py` 1 条断言按新单位列表更新；测试 324 → 338
- 决策：DECISIONS 修订 8（D-E1）；ERD 新增 3a 节

## 2026-12-14 — E1 第 2 步：食材多单位（前端）

- 新增 `components/ingredients/UnitPicker.jsx`：`UnitSelect`（下拉，食材自己的单位带大小）、`UnitHint`（「≈ 300 g」）、`AddUnitButton`（原地展开的添加面板：填换算量 / 填营养；删除我加的单位；营养对不上时可建成新食物 / 仍然保存 / 返回修改）
- `lib/units.js`：新增 `unitsOf`、`canonicalOf`、`optionOf`、`canonicalAmount`
- `AddInventoryDialog`、`CreateRecipeDialog` 改用上面的组件；加 / 删单位后用后端返回的新食材，加成功直接选中新单位
- `CreateIngredientForm`：新增可选 `initial`（预填单位 + 营养，给「建成新食物」用）
- en / zh 新增 `units.*` 24 个 key
- 前端 lint 0 问题，build 通过；后端测试不变（338）

## 2026-12-14 — E1 第 3 步：AI 认识食材的其他单位

- `app/ai/services.py`：
  - `_ingredient_palette` 带上每个食材可用的单位（校验用）和它自己的其他单位（给 AI 看，带大小）
  - `_validate_lines` 拒绝不在该食材单位里的 `unit`
  - `build_ai_recipe` 按 `unit` 换算（不给 = 规范单位，新食材 = 克）
  - 查重条件 `_GRAM_BASED` → `_gram_usable(user_id)`（有 g 换算的「块」食材也算），`_kcal_per_100g` 按换算折算
- `app/ai/prompts.py`：palette 行加「也可用: 碗=150g」；系统提示和周计划提示说明 `unit`
- `app/ai/recipe_tool.py`：配料行 schema 加可选 `unit`；`meal_plans/schemas.NewRecipeIngredient` 加 `unit`（草稿往返不丢）
- 新增 `tests/ai/test_ai_units.py`（8）；测试 338 → 346
- 决策：DECISIONS 修订 8 补 AI 部分；D-AI10 加修订说明。**BACKLOG E1 完成**

## 2026-12-14 — 选食材按「最近使用」排序（I20）

- `app/ingredients/router.py`：`sort=recent` 从 id 倒序改为按当前用户库存流水的最后使用时间（`purchase` / `meal_consumption`）倒序，没用过的排后面按 id 倒序；搜索时仍先按匹配度；不搜索时拆两段查（`_list_recent_unfiltered`）
- 前端：zh `inventory.sortRecent`「最近添加」→「最近使用」（en 不变）
- 测速：`scripts/bench/seed.py` 加 2000 条流水（放在最后生成，其余数据与旧基线一致）；`scripts/bench/run.py` 加「食材浏览 · 最近使用(打开弹窗)」场景和 EXPLAIN；结果见 BENCHMARKS 第 4 节，原始数据 `docs/bench/recent_usage*.json`
- 测试 +9（`tests/ingredients/test_list_sort_scope.py`）；346 → 355。没有迁移
- 决策：DECISIONS I20

## 2026-12-14 — 采购结算可选单位（E5 / I21）

- 后端：清单条目响应加 `unit_options` / `allowed_units`（`ingredient_briefs` 新增 `with_units`，按当前用户挂私人单位）；`mark_item_purchased` 先入库再标记已购
- 前端：清单行数量框旁的单位改成 `UnitSelect`，预填量随单位换算（`lib/units.js` 新增 `unitSourceOf` / `convertAmount`）；结算弹窗显示「≈ 规范量」；「已买」按用户填的单位显示（`lib/shoppingView.js`）
- 测试 +3（`tests/shopping/test_purchase_units.py`）；355 → 358。没有迁移，没有新文案 key
- 决策：DECISIONS I21。**BACKLOG E5 完成**

## 2026-12-14 — iPhone PWA + 手机布局（D-F10）

- 新增 `public/manifest.webmanifest`、`apple-touch-icon.png`、`pwa-192.png`、`pwa-512.png`；`favicon.svg` 换成 MealForge 图标（原来是 Vite 默认图标）
- 新增 `scripts/icons/icon.svg`（图标源文件）+ `scripts/gen-icons.mjs`（用 Playwright 生成 PNG）
- `index.html`：标题 `MealForge`、`viewport-fit=cover`、manifest / apple-touch-icon / theme-color / iOS standalone meta
- 布局：新增 `layout/MobileNav.jsx`（手机顶栏 + 底部标签栏）、`layout/navItems.js`（侧栏和底栏共用导航项）；`Sidebar` 只在 md 以上显示；`AppLayout` 用 `h-dvh` + 安全区，内容区手机内边距 `p-4`
- 窄屏修正：`ui/dialog.jsx` 限高可滚动；餐计划顶部按钮换行、周横版可左右滑、日期不折行、草稿条抬到底栏之上；菜谱详情营养手机 2 列；`index.css` 触屏输入框 16px 防止 iOS 自动放大
- 没有新文案 key（复用 `app.name` / `nav.*`）；没有加 service worker；后端未改

## 2026-12-14 — 库存按常用单位显示（E3 / I22）

- 后端：`compute_reservations(with_units=True)` 让 `GET /inventory/reservations` 的食材简介带 `display_unit`（最近一次入库用的单位，不可用时为规范单位）+ `unit_options` / `allowed_units`；新增 `attach_display_units`（一条 `DISTINCT ON` 查询）。内部调用不变
- 前端：`lib/inventoryView.js` 新增 `makeAmountFmt`；库存卡片 / 批次 / 预留行 / 缺口徽标 / 缺口提示条 / 餐次预留弹窗按常用单位显示，总量附「≈ 规范量」；编辑批次弹窗加单位下拉（没改数量时原样回传规范量）
- 新文案 key：`inventory.totalApprox`（en + zh）
- 测试 +7（`tests/inventory/test_display_unit.py`）；358 → 365。没有迁移。电脑宽屏和 iPhone 宽度（390 px）都截图检查过
- 决策：DECISIONS I22。**BACKLOG E3 完成**

## 2026-12-14 — 编辑自定义单位的大小（E4 / 修订 9）

- 后端：新接口 `PATCH /ingredients/{id}/units/{unit_id}`（只认自己的单位，否则 404）；添加 / 修改共用 `_unit_size`、`_own_unit`；请求体拆出 `IngredientUnitSize`；单位列表给本人的单位带 `entered_nutrition`
- 前端：`UnitPicker` 的「我加的单位」加编辑按钮，同一面板预填后保存（PATCH）；改大小时营养对不上不显示「建成新食物」
- 新文案 key：`common.edit`、`units.editTitle`、`units.editHint`、`units.saveEdit`（en + zh）
- 测试 +5（`tests/ingredients/test_multi_unit.py`）；365 → 370。没有迁移。电脑宽屏和 iPhone 宽度都截图检查过
- 决策：DECISIONS 修订 9。**BACKLOG E4 完成**

## 2026-12-14 — USDA 份量导成内置单位（E6 / 修订 10）

- 新增 `app/ingredients/usda_portions.py`：`parse_portions`（白名单单位词、每 1 个折算、优先无修饰语）+ `import_builtin_units`（写内置单位，同名跳过，只处理 g 食材）
- `app/ai/usda.py`：`fetch_foods`（`POST /v1/foods`，20 个一批）+ `portions_for`（Redis 缓存 30 天，出错降级）
- `app/ai/services.py`：`build_ai_recipe` 新建带 USDA 营养的食材后顺带导份量
- `app/ingredients/units.py`：同名时私人单位优先于内置单位
- 运维：`app/ops/import_usda_portions.py`（默认 dry-run，`--apply` 才写）+ workflow `prod-usda-portions.yml`（手动触发，在 Fly 机器内跑）
- 前端：`lib/units.js` 加 large / medium / small 的中英文案（大个 / 中个 / 小个）
- 测试 +11（`tests/ingredients/test_usda_portions.py`），`test_usda.py` / `test_dedupe_kcal_gap.py` 的假 USDA 补上 `fetch_foods`；370 → 381。没有迁移
- 决策：DECISIONS 修订 10
- **线上导入（2026-12-14）**：dry-run 核对清单后 apply（Actions run 49347524183），15 个内置食材共写入 **17 个**内置单位：鸡蛋 cup 243 / large 50 / medium 44 / small 38；洋葱 cup 160 / slice 38 / large 150 / medium 110 / small 70 / tbsp 10；胡萝卜 cup 128 / slice 3 / large 72 / medium 61 / small 50；老豆腐 cup 252；全脂牛奶 tbsp 15（单位：克）。6 个 Foundation 种子（鸡胸、牛肉末、白米、燕麦、希腊酸奶、土豆）只有不带单位词的份量，跳过；西兰花 / 菠菜 / 白面包已有同名 cup / slice，不覆盖。洋葱 slice 取的是 USDA「大片（1/4 英寸厚）」，因为没有不带修饰语的那条
- 补丁（PR #38）：第一次线上 dry-run 在 `/v1/foods` 读超时（3 秒，15 条完整记录响应太大）。请求只带一项营养素（`nutrients: [208]`）压小响应；运维命令超时改为 60 秒，AI 路径仍用 3 秒
- 补丁 2（PR #39）：第二次 dry-run 拿到了 USDA 数据，但写入时 `NoReferencedTableError`：脚本单独运行时没有经过 `app.main`，`users` 模型没注册，`ingredient_units` 的外键排不出顺序。脚本里补上 import，并加了一个子进程测试（干净进程只 import 这个脚本）；381 → 382

## 2026-12-14 — 库存流水 90 天清理（I23）

- 新表 `ingredient_last_used`（迁移 `d4f8a2c6e1b3`，按 `purchase` / `meal_consumption` 从流水回填）；`app/inventory/services.py` 新增 `touch_last_used`，入库和完成餐次扣减时同事务 upsert（`GREATEST`）
- `app/ingredients/router.py`：`sort=recent` 的「最后使用时间」改读新表，查询结构不变
- 新增 `app/inventory/retention.py`（`purge_stats` / `purge_ledger`：入库流水按时间删，挂了餐次的按整餐删，分批 5000 行）
- 运维：`app/ops/purge_inventory_ledger.py`（默认 dry-run，`--apply` 才删，`--days` ≥ 30）+ workflow `prod-ledger-purge.yml`（每周一 09:00 UTC 定时 + 手动；定时只在仓库变量 `LEDGER_PURGE_APPLY=true` 时真删）
- 配置：`INVENTORY_LEDGER_RETENTION_DAYS`（默认 90）
- 测速：seed 同步回填新表；BENCHMARKS 第 5 节，打开弹窗 p50 6.7 → 5.0 ms
- 测试 +14（`tests/inventory/test_ledger_retention.py`），`test_list_sort_scope.py` 的造数据辅助函数同时写最后使用时间；382 → 396
- 决策：DECISIONS I23（I20、I2 追加修订说明）
- **线上清理（2026-12-14）**：部署时迁移回填了 `ingredient_last_used`。dry-run（Actions run 49360327857）显示流水共 17 条，可删 13 条（`meal_consumption` 8、`purchase` 5，都是 9 月 14 到 15 日的），整组暂留 0 条；Logan 确认后 apply（run 49377194596）删除 13 条，再跑 dry-run 剩 4 条、可删 0 条。每周定时真删需要仓库变量 `LEDGER_PURGE_APPLY=true`（由 Logan 在 GitHub 设置里添加）

## 2026-12-15 — 采购清单 / 缺口页按常用单位显示（I24）

- 后端：清单条目（`_read_items`）和缺口行（`compute_preview`）调用 I22 的 `attach_display_units`，多返回 `display_unit`；缺口行再带 `unit_options` / `allowed_units`。数量字段仍是规范单位
- 前端：`lib/shoppingView.js` 新增 `prefillIn`（按常用单位预填）；`ShoppingPage` 清单行「需 3 碗（≈ 450 克）」、自动 / 手动拆分、缺口页各数量改用 `makeAmountFmt`；勾选结算默认常用单位；「加入清单」弹窗加单位下拉 + 「≈ 规范量」提示（没改预填时原样提交规范量）
- 新文案 key：`shopping.needApprox`（en + zh）
- 测试 +5（`tests/shopping/test_list_display_unit.py`）；396 → 401。没有迁移。电脑宽屏和 iPhone 宽度都截图检查过
- 决策：DECISIONS I24（I21、I22 的「不做」追加说明）

## 2026-12-27 — 小票导入第 1 步：后端（I25）

- 新模块 `app/receipts/`：`models.py`（`receipts` / `receipt_lines`，迁移 `a889401603c9`）、`schemas.py`（草稿 / 确认 / 读取）、`services.py`（限流、匹配、清洗模型输出、对账、确认入库）、`router.py`（`POST /receipts/parse`、`POST /receipts`、`GET /receipts`、`GET /receipts/{id}`、`DELETE /receipts/{id}`；按文件头判断类型）
- 新增 `app/ai/receipt_tool.py`：`save_receipt` 工具 schema、小票识别 system prompt、美国超市常见缩写词典
- `app/ai/client.py`：`_call_tool` 支持附件（图片 / PDF）和单独的 token 上限；新增 `generate_receipt_raw`
- `app/ai/services.py`：`_ingredient_palette` 新参数 `recent_first`（按 `ingredient_last_used` 排前）
- `app/ingredients/units.py`：固定换算加 lb / oz（g）、gal / qt / fl oz（ml）；前端 `lib/units.js` 加中英文案（磅 / 盎司 / 加仑 / 夸脱 / 液量盎司）
- 配置：`RECEIPT_MAX_TOKENS`（8192）、`RECEIPT_MAX_UPLOAD_BYTES`（8 MB）、`RECEIPT_DAILY_LIMIT`（20）
- 新错误码 5 个：`receipt.not_found` / `daily_limit` / `file_too_large` / `unsupported_file` / `unreadable`（en + zh 翻译）
- 新依赖：`python-multipart`
- `receipt_lines.prediction`（JSONB）：草稿食物行带预测快照（预选食材、前 3 候选、把握、来源、预填量和单位），确认时原样带回存下，以后算准确率
- 测试 +12（`tests/receipts/test_receipt_import.py`），3 个固定单位列表的断言补上新单位；401 → 413。两个时区（UTC、America/New_York）都跑过；迁移 upgrade / downgrade / `alembic check` 通过
- 决策：DECISIONS I25

## 2026-12-28 — 小票识别实测修正（I26）

- 实测：3 张真实小票 × 4 个模型（3.1 Flash-Lite / 3 Flash Preview / 3.5 Flash / 3.5 Flash-Lite），结果写进 `docs/BENCHMARKS.md`「小票识别准确率」
- `app/ai/receipt_tool.py`：提示词加分类标题、原价行、价格错行、$0 行、两位数年份、没印日期留空、件数、包装规格估算；schema 加 `items_sold`、`amount_is_estimate`；`build_receipt_message` 带「今天」；缩写词典加 Regular Price / Basket Verify
- `app/ai/client.py`：`AiError.retryable`（5xx）；`_call_tool` / `generate_receipt_raw` 可指定模型
- `app/receipts/services.py`：拆成 `_read`（调用 + 日志 + 503 重试一次）和 `_build_draft`；对不上时用兜底模型重读（`receipt_fallback` 日志不计入每日次数）；日期早于一年前留空；件数核对（行数或件数）；去掉拼写容错；过滤 < 10 g 的规格估算
- 草稿新增 `items_sold`、`items_match`、`model`、每行 `amount_estimated`
- 配置：`RECEIPT_FALLBACK_MODEL`（默认 `gemini-3-flash-preview`，留空关闭）
- 测试 +6（`tests/receipts/test_receipt_import.py`，原拼写容错测试改为「不容错」）；413 → 419。两个时区都跑过。没有迁移
- 决策：DECISIONS I26

## 2026-12-28 — 小票导入第 2 步：前端扫描 + 确认页（I27）

- 库存页加「扫小票」按钮；窄屏上排序按钮只显示图标
- 新页面 `/inventory/receipt`（`pages/ReceiptScanPage.jsx`，懒加载）：选文件 → 识别中 → 确认 → 提交 `POST /receipts`，回库存页提示入库了几项
- `components/receipt/ReceiptFoodLine.jsx`：勾选框、小票原文、金额、候选 / 新食物 / 行内搜索、数量 + 单位、储存区、过期日、「估算」标签
- `components/receipt/ReceiptFilePicker.jsx`：选照片 / PDF（库存页按钮和确认页大选择框共用）
- `lib/receiptDraft.js`：默认勾选规则、换食材、提交前检查、拼请求体、草稿存 sessionStorage
- `lib/receiptImage.js`：上传前缩到最长边 1600 像素 JPEG
- `lib/api.js`：支持 `form`（FormData 上传）
- 中英文案 `receipt.*`
- 检查：lint、build 通过；用模拟后端在手机尺寸（390 × 844）中英文各走一遍：识别 → 换食材 → 漏填数量报错 → 提交，请求体逐行核对。没有改后端
- 决策：DECISIONS I27

## 2026-12-28 — 小票里的品牌商品（I28）

- `app/ai/usda.py`：`branded_lookup`（品牌库搜索 + 30 天缓存）、`parse_branded`（牌子必须对上、按商品名挑）、`package_grams`（解析整包净重）、`BrandedMatch`
- `app/ai/receipt_tool.py`：行加 `brand`，提示词说明哪些写牌子
- `app/receipts/services.py`：有牌子的行并行查品牌库（`_prefetch_branded`），`_apply_branded` 预选品牌商品 / 复用之前建过的同一商品、按整包净重预填；确认时品牌商品按 FDC 编号查重，建成 `usda_branded`
- `app/ai/services.py`：`_dedupe_or_create_ingredient(branded=True)`：不按名字查重，营养来源 `usda_branded`
- `app/receipts/schemas.py`：`NewIngredientDraft` 加 `fdc_id` / `brand` / `package_grams`；`LinePrediction.source` 加 `branded`、加 `fdc_id`
- 前端：确认页显示「品牌：X · 567 克」+ 说明；营养来源标签加「USDA · 品牌」
- 测试 +6（`tests/receipts/test_receipt_branded.py`）；419 → 425，两个时区都跑过。没有迁移
- 决策：DECISIONS I28

## 2026-12-28 — 确认页：再点取消 + 「不加入」（I27 修订）

- `components/receipt/ReceiptFoodLine.jsx`：去掉勾选框；深色食材 = 会入库，再点一下退回之前；每行「不加入」→ 折叠成一行，可撤销
- `lib/receiptDraft.js`：`withChoice` 记下之前的状态，`undoChoice` / `skipLine` / `unskipLine`
- 中英文案 `receipt.skip` / `skipped` / `undo` / `pickToAdd`，`checkHint` 改说法
- 检查：lint、build 通过；模拟后端手机尺寸走一遍（点新食物 → 再点退回；不加入 → 撤销）


## 2026-12-28 — 只读诊断：品牌商品为什么没对上（I28 排查）

- `app/ops/check_branded.py` + `prod-readonly-check.yml` 加选项 `check_branded`：打印最近 3 次小票识别里每个食物行的 brand，并用生产的 USDA key 实际搜一次品牌库（前 5 条记录、parse_branded 选中哪条、耗时）。只读，不写库、不写缓存

## 2026-12-28 — 修：识别时模型不给牌子（I28 修订）

- `app/ai/receipt_tool.py`：`brand` 改成必填（没有写空字符串），规则 3 改说法并举例；之前线上 3.1 Flash-Lite 一个牌子都没给，品牌库从没被查
- `app/ops/check_branded.py`：除了最近的识别记录，再固定搜几个实测商品，直接看品牌库返回
- 本地 3 张真小票重跑：有牌子的商品都给出了 brand

## 2026-12-28 — 品牌库搜索改「+牌子」+ 收紧挑选；USDA key 放请求头（I28 修订 2）

- `app/ai/usda.py`：`branded_query`（牌子每个词前加 `+`）、一次取 50 条、`MIN_COVERAGE = 0.6`、商品名清理（`_strip_brand`、去规格和重复段）、整包净重认 ONZ、缓存前缀 v2；所有 USDA 请求的 key 改放 `X-Api-Key` 请求头
- 删掉一次性实验脚本 `app/ops/probe_branded_query.py`（及工作流选项）
- 测试 +3；425 → 428，两个时区都跑过


## 2026-12-28 — 品牌库诊断只搜固定样例

- `app/ops/check_branded.py`：不再读数据库里的小票识别记录（仓库公开，Actions 日志谁都能看），只搜固定的公开样例商品；查询改用 `branded_query`；报错只打印错误类型

## 2026-12-28 — 品牌商品按「盒」入库（I28 修订 3）

- `app/receipts/services.py`：有整包净重的品牌商品预填「件数 × 盒」；确认时新建的品牌食物 `default_unit='盒'`、`grams_per_unit` = 整包净重；之前建过的同一商品也预填盒
- 前端：品牌新食物单位下拉框多一个「盒」（排第一）；换单位时按克换算已填的量；提示改成「1 盒 = 整包 623 克」
- 测试数不变（428），断言改成按盒

## 2026-12-28 — 品牌库没写整包净重时用 AI 估的规格（I28 修订 4）

- `app/receipts/services.py`：`_ai_package` 把模型估的量折成每包克数；重量 → 盒、体积 → 瓶；预填件数并标估算；确认时展示单位用 `package_unit`
- `NewIngredientDraft` 加 `package_unit`、`package_estimated`；前端下拉框 / 提示 / 换算跟着用
- 测试 428 → 429

## 2026-12-28 — 小票识别加必填 package_size（I28 修订 5）

- `app/ai/receipt_tool.py`：每个食物行必填 `package_size`（一包规格，没印按常见规格估）
- `app/receipts/services.py`：`_package_size` 解析（含 fl oz / pt）；品牌库没写整包净重时优先用它
- 测试数不变（429），断言加了 package_size 的情况

## 2026-12-28 — 品牌商品不再配成同牌子的加工品（I28 修订 6）

- `app/ai/usda.py`：`OTHER_FOOD_WORDS` + 并列时取多余词最少的；「2%」算一个词；罐头 / 腌 / 干制品也排除；缓存前缀 v4
- `app/ops/check_branded.py`：固定样例加 3 个
- 测试 429 → 430

## 2026-12-28 — 没对上品牌的包装商品用一包规格预填量（I28 修订 7）

- `app/receipts/services.py`：amount / unit 没给全时用 `package_size` × 件数，标估算
- 测试 430 → 431

## 2026-12-28 — 辛拉面对得上、豆腐规格不再偏大、过期日必填（I28 修订 8）

- `app/ai/usda.py`：ramen / ramyun / noodle 同词，拉面放行 soup；缓存前缀 v5
- `app/receipts/services.py`：品牌库净重和估的规格差 2 倍以上时用估的；称重商品的量从原文读
- `app/ai/receipt_tool.py`：`names`、`location`、`shelf_life_days` 必填；产品名写全
- `app/ops/check_branded.py`：加 3 个拉面样例，只列有词重合的记录
- 测试 431 → 433

## 2026-12-28 — 小票匹配要准确，核对页显示营养来源（I28 修订 9）

- `app/ai/usda.py`：品牌商品每个词都要对上；新增 `lookup_strict` / `parse_strict`（通用库，对不上就不要）；去复数改进
- `app/receipts/services.py`：`_attach_usda` 扫描时查通用库；数量优先用 `package_size`
- `app/ai/receipt_tool.py`：`per100g` 必填
- 前端：新食物默认选中；下面显示营养来自哪条 USDA 记录，或 AI 估算
- `app/ops/check_branded.py`：加通用库样例
- 测试 433 → 436

## 2026-12-28 — 核对页改名字、手动填营养（I29）

- `app/receipts/`：`NewIngredientDraft` 加 `manual_nutrition`、`usda_name`；手填的营养优先，不查 USDA
- 前端：新食物旁「修改」，按包装每份填、自动换算每 100 g；核对页的改动刷新不丢
- 测试 436 → 437

## 2026-12-28 — 连包按小包入库（I29 修订 1）

- `app/ai/receipt_tool.py`：连包的 `package_size` 写「个数 x 每个的规格」
- `app/receipts/services.py`：`_multi_pack`，泡面 4 连包预填「4 包」，多瓶饮料按瓶；复用的食材没有这个单位时折成克
- 前端：新食物下面显示 1 包约多少克
- 实测 3 张小票各扫 3 次：辛拉面 Toomba 每次都是 4 包；小票没印罐数的啤酒是 6 或 12，要用户核对
- 测试 437 → 438

## 2026-12-28 — 没印规格的按价格反推，可以改包装大小（I29 修订 2）

- `app/ai/`：新增 `generate_package_options_raw`，问每种商品的包装和价格
- `app/receipts/services.py`：`_price_packages`，没印规格的挑价格最接近的包装
- 实测：百威 $8.99 从 6 / 12 罐改为 3 大罐，按价格步骤跑通的 4 次都对
- `app/receipts/services.py`：`_packs_of`，连包总量按已存的包装大小折成个数
- 前端：「修改」里可以改 1 盒 / 瓶 / 包多大
- 测试 438 → 440

## 2026-12-29 — 小票商品名：豆芽（包装）、常用中文叫法（I29 修订 3）

- `app/ai/receipt_tool.py`：结合部门和价格判断食物，中文用常用叫法，口味名不编
- `app/receipts/services.py`：原文写 Package 的中文名加「（包装）」；豆腐「14 oz」不再变成 14 块；反推规格的请求失败重试一次
- `app/ai/usda.py`：sprouts = sprouted，缓存前缀 strict v4
- 测试 440 → 441

## 2026-12-29 — 库存页显示和修改营养（I30）

- 后端：`GET /inventory/reservations` 的食材带 `nutrition`；新增 `PUT /ingredients/{id}/nutrition`，重算用到它的菜谱、清每日汇总缓存；错误码 `ingredient.not_editable`、`ingredient.nutrition_too_high`
- 前端：库存卡片显示热量和来源，展开看三大营养和总热量，`NutritionEditDialog` 照包装改
- 测试 441 → 444

## 2026-12-29 — 库存卡片重新排版（I30 修订 1）

- 前端：`IngredientGroupCard` 收起时精简成两行，展开后营养分四格；`fmtExpiry` 统一库存页过期日的写法；删掉不用的文案

## 2026-12-29 — 用户自己的 AI 可以只读接入（D-AI13）

- `app/assistant/tools.py`：6 个只读查询（库存、某天营养和目标、餐计划、能做的菜、搜菜谱、菜谱详情）
- `app/assistant/mcp_server.py`：MCP 接口 `/mcp`，Clerk OAuth token 校验，只读事务
- `app/auth/dependencies.py`：`decode_clerk_jwt` 可校验 `aud`；`recommend_recipes` 加 `usable_on`（不算过期批次，默认不变）
- 新依赖 `mcp`，新配置 `MCP_RESOURCE_URL`（空 = 关闭）
- 测试 444 → 468

## 2026-12-30 — 关闭 MCP 接口（D-AI13 修订）

- `fly.toml`：`MCP_RESOURCE_URL` 设为空，线上 `/mcp` 不再存在；代码和测试保留
- App 内 AI 聊天先搁置

## 2026-12-30 — 开发流程 skill（DEP15）

- `.claude/skills/`：6 个 `mf-*` skill，改写自 obra/superpowers v7.1.0（MIT），附来源和许可证
- `CLAUDE.md`：工作约定和 skill 索引
- 不改应用代码，测试数不变（468）

## 2026-12-30 — 精简界面说明（D-F11）

- 前端：删 12 条说明文字，缩短 24 条（en / zh 一起）；只动文字，功能和布局不变
- 测试数不变（468）

## 2026-12-31 — 点批次直接修改（I30 修订 2）

- 前端：库存页点批次整行 / 自己食材的营养整块弹出修改窗口，去掉笔和垃圾桶图标；删除移到批次弹窗底部；触屏打开这两个弹窗不自动弹键盘
- 后端没改，测试数不变（468）

## 2026-12-31 — 一次删掉食材的全部批次（I31）

- 后端：`POST /inventory/batch-delete`，按批次 id 一次删完，有一个不存在或不是自己的就一批都不删
- 前端：库存页展开的卡片底部加「全部删除」，确认框写明批数、总量和已预留的量
- 测试 +12：468 → 480

## 2026-12-31 — 小票按店认牌子，核对页搜商品（I32）

- 后端：`STORE_BRANDS`、`usda.is_vague`、`usda.search_products`、`GET /receipts/products`；小票草稿行加 `brand`、`vague`
- 前端：核对页「搜索」分「我的食材」和「商品」，选中商品带上营养和包装大小；只写大类的行提示去搜
- 诊断脚本 `check_branded` 加店牌调料样例
- 香料（孜然、牛至、香叶）能配到通用库的「Spices, …」
- 测试 480 → 487

## 2026-12-31 — 诊断脚本说明 Redis 连不上的原因

- `app/ops/redis_check.py`：检查 `REDIS_URL` 格式、域名和连接，只打印类别，不打印地址和密码
- 起因：Upstash 免费库 14 天没人用被自动删除，缓存失效（应用自动退回查库）
- 测试 487 → 490

## 2026-12-31 — 营养按食品单位显示（I33）

- 前端：`nutritionPerUnit`、`kcalText`、`draftKcalText`（`lib/inventoryView.js`）；库存卡片、改营养弹窗、加库存列表、小票核对页按包 / 盒 / 瓶 / 个显示营养，按重量入库的仍是每 100 克
- 后端没改，测试数不变（490）
- 修订 1：删掉展开后的「现有多少克，约多少千卡」，和右上角的数量重复

## 2026-12-31 — 修 iPhone 日期框伸出弹窗（D-F12）

- 前端：`index.css` 让 iOS 的日期框按普通输入框排版，6 处一起修好；采购入库的日期框加最小宽度
- 后端没改，测试数不变（490）

## 2026-12-31 — 入库后也能改食材名字（I34）

- 后端：`PATCH /ingredients/{id}`，改当前语言看到的名字；内置食材 403，别人的 404
- 前端：库存弹窗「改营养」变成「修改食材」，加名称；只改名字时不动营养。小票页「修改」改叫「改名 / 营养」
- 测试 490 → 493

## 2027-01-01 — 一张小票可以传几张图（I35）

- 后端：`/receipts/parse` 收 1–6 张图，一次调用一起读；新错误码 `receipt.too_many_files`；件数、规格、牌子按小票原文改正；包装规格认中文单位
- 前端：扫小票可以多选
- 实测：Weee 订单 4 张截图（有重叠，打乱顺序也试过）读 3 次，19 样食物和合计都对，约 5 秒；3 张旧小票结果没变差
- 测试 493 → 515

## 2027-01-02 — 小票核对页的编辑框填好现有营养（I29 修订 4）

- 前端：「改名 / 营养」打开时就填好现在的营养，按包装入库填一包的，按重量填每 100 克；没动过营养就保存，来源不变；去掉「留空就不改」
