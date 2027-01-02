# MealForge 设计决策记录

> 本文件是所有架构决策的**唯一记录处**（single source of truth）。
> 记录内容：决策本身、理由、备选方案，以及后续实现中的**修订**。
> 决策编号：`D` = 环境与架构（Week 1-4，含 D/N/P 系列），`I` = 库存与采购（Week 5+），
> `I18N` = 国际化（Week 12），`D-AI` / `R` / `P` / `F` = AI 生成 / 菜谱内容 / 性能缓存 / 前端，`DEP` = 部署（Week 11）。
> 设计在实现中演进是正常的 —— 修订会保留原条目并标注，不做无痕修改。

## 目录

- [D 系列 — 环境与架构决策（Week 1-4）](#d-系列--环境与架构决策week-1-4)
- [修订记录](#修订记录)
- [I 系列 — 库存与采购决策（Week 5+）](#i-系列--库存与采购决策week-5)
- [I18N 系列 — 国际化决策（Week 12）](#i18n-系列--国际化决策week-12)
- [D-AI 系列 — AI 生成决策（Week 7+）](#d-ai-系列--ai-生成决策week-7)
- [R 系列 — 菜谱内容决策](#r-系列--菜谱内容决策)
- [P 系列 — 性能与缓存决策（Week 9）](#p-系列--性能与缓存决策week-9)
- [技术债](#技术债)
- [流程笔记](#流程笔记)
- [F 系列 — 前端决策(Week 10)](#f-系列--前端决策week-10)
- [DEP 系列 — 部署决策（Week 11）](#dep-系列--部署决策week-11)

---

## D 系列 — 环境与架构决策（Week 1-4）

> 共 57 条，按日期排列。含 D1-D7（数据模型）、N1-N4（营养）、P1-P4（餐食计划）等编号决策。
> 其中 5 条已在 Week 5 实现时修订，见下节。

| 日期 | 决策 | 理由 | 备选方案 |
| --- | --- | --- | --- |
| 2026-05-13 | 开发环境选 Windows + WSL2/Ubuntu 22.04 | 部署目标是 Linux，本地用 Linux 保证一致性；避开 Windows 上 uvloop 等库的兼容问题 | 纯 Windows、Mac、Linux 双系统 |
| 2026-05-13 | Python 工具链选 uv | Rust 实现速度快 10-100 倍、统一替代 pip/poetry/pyenv/virtualenv、海外新项目主流 | pipenv（维护乏力）、poetry（更新慢）、pip+venv（手动管理累） |
| 2026-05-13 | Node 通过 nvm 安装而非 apt | apt 源里的 Node 版本过老（12.x，已 EOL）；nvm 支持多版本切换便于回退 | apt install、NodeSource 源、fnm |
| 2026-05-13 | 用 Node 24 LTS | 当前最新 LTS（Active LTS 阶段），30 个月支持周期 | Node 22（前一代 LTS）、Node 20（更稳） |
| 2026-05-13 | Docker 用 Docker Desktop + WSL Integration，不在 Ubuntu 独立装 | 一次配置 Windows/WSL 共用 Engine；Docker Desktop 个人用户免费；管理方便 | WSL 里独立 apt install docker.io |
| 2026-05-13 | 代码放 `/home/junhao_logan/`，不放 `/mnt/d/` | WSL 原生文件系统比挂载的 Windows 盘快 10 倍，npm install/docker build/git 都受益 | 放 D 盘方便 Windows 端访问 |
| 2026-05-13 | 项目目录用 `~/projects/mealforge` | `~/projects` 集中放所有项目，符合行业惯例；不放 `/mnt/d` 避免文件系统慢 10 倍 | 直接放家目录、放 D 盘 |
| 2026-05-13 | GitHub 仓库选 Monorepo（前后端同仓） | 个人项目前后端强耦合；招聘官点一个链接看全部；docker-compose 统一启动 | 双仓库分离 |
| 2026-05-13 | 用 SSH key 而非 HTTPS + PAT 跟 GitHub 通信 | 配一次永久无密码；私钥不外传比 PAT 安全；服务器运维必备技能 | HTTPS + Personal Access Token |
| 2026-05-13 | SSH key 算法选 ed25519 | 2014 后的最佳选择，短、快、安全；GitHub 推荐 | RSA 4096（兼容性更好但更长） |
| 2026-05-13 | SSH key 不设 passphrase | 个人开发机物理被偷概率低；git 操作完全无感更顺 | 设 passphrase + ssh-agent 缓存 |
| 2026-05-13 | Conventional Commits 规范（feat:/fix:/chore: 等）从第一个 commit 开始用 | commit history 像产品、未来可自动生成 CHANGELOG | 自由格式 commit message |
| 2026-05-13 | 项目骨架走"最小起步"路线，不一次性建完整目录 | commit history 看着像"持续工作"而非一次性堆完；学习曲线更平缓；每步都能跑 | 一次性建完整 Monorepo 结构 |
| 2026-05-13 | README 用纯文字 + 粗体，不用 badges | 干净专业，避免"入门项目堆 badges"的廉价观感 | 满屏 badges |
| 2026-05-13 | License 选 MIT | 最宽松最常见，海外项目标配；不影响商用未来扩展 | Apache 2.0、GPL |
| 2026-05-19 | 食材份量统一存克数，UI 单位元数据下放到 Ingredient 表 | 营养计算 O(1) 算术；与 USDA per-100g 数据天然对齐；用户输入体验不损失（default_unit + grams_per_unit）；跨菜谱营养汇总简单 | 在 RecipeIngredient 上存原始单位 + UnitConversion 表（N+1 查询噩梦） |
| 2026-05-19 | 库存采用 Snapshot + Event Log 双写架构 | 读路径 O(1)，事件流支持时间点回放、消耗趋势、临期预测；对账机制可检测漂移；是真实生产系统常见做法 | 纯 CRUD 覆写 quantity（丢历史）、纯事件溯源（读慢） |
| 2026-05-19 | 库存不足不阻断，记 shortage_grams 字段；inventory_items.quantity_grams CHECK ≥ 0 | 用户体验流畅；自动喂入"急需采购"建议；语义清晰（库存永远 ≥ 0） | 允许 quantity 为负（语义怪）、硬阻断（用户体验差） |
| 2026-05-19 | MealPlan 任意起止日期 + 允许重叠 + plan_type 字段 | 支持任意周期（周/月/5 天冲刺）；模板和实际计划可并存；用户灵活分类 | 固定周一到周日（不够灵活）、DB 强制不重叠（用户难用） |
| 2026-05-19 | Recipe → RecipeVariant 两级抽象，食材挂 Variant | 一个菜可有多种做法（经典/减脂/增肌）；AI 可生成"已有菜谱的减脂变体"；产品体验更好 | 单层 Recipe + parent_recipe_id 软关联（搜索体验差） |
| 2026-05-19 | purpose_tag 固定枚举 + recipe_variant_tags 自由标签的双层混合 | 核心分类强约束（保证 AI 理解、筛选、统计）；个性化标签完全自由；产品和用户决策权分明 | 完全自由文本（拼写漂移污染筛选）、纯固定枚举（用户表达力受限） |
| 2026-05-19 | 营养信息缓存到 recipe_variants 表 + 同步/异步混合 invalidation | 读路径零计算；21 餐 × 5 食材的周聚合从 100+ JOIN 降到 21 次直接读；nutrition_computed_at 兜底排查 | 实时算（每次 JOIN，N+1 风险） |
| 2026-05-19 | AI 调用独立 ai_generation_logs 表，prompt_input_hash 作缓存键 | 支撑限流、prompt A/B、输出缓存（预期节省 60% LLM 成本）、成本看板、失败率监控 | 把 AI 字段直接挂到 Recipe 表（数据混乱、无法分析） |
| 2026-05-19 | inventory_transactions 同时记 occurred_at（事件发生）和 created_at（DB 写入） | 支持用户事后补录（"我中午做的饭刚想起来记一下"），时间点回放查询走 occurred_at 才正确 | 只记 created_at（补录数据会错位） |
| 2026-05-19 | meal_logs 暂不建表，MVP 用 meal_plan_entries.is_completed 替代 | 减少 Week 1-4 实现负担；等真用起来观察用户偏离计划的模式再演化；演进式设计本身是简历故事 | Week 1 就建 meal_logs 表（前 4 周用不上） |
| 2026-05-19 | notes.rating 是 1-10 主观评分，语义由用户自定义 | 不强加单一维度（好吃 / 难度 / 满意度由用户决定）；产品决策权下放 | 固定"好吃程度 5 分制"（限制用户） |
| 2026-05-30 | 目录结构走 domain-driven（按领域：core/health/...，后续 auth/recipes/inventory/ai） | 10+ 领域模块按层划分会很乱；相关代码同目录、重构友好；fastapi-best-practices 推荐；面试叙事更专业 | layered（按层：api/models/schemas/services） |
| 2026-05-30 | ORM 用 async（asyncpg + AsyncSession + SQLAlchemy 2.0） | 与 FastAPI async-first 一致；后续 AI 调用是多秒级 I/O，async 让 worker 等待时处理别的请求；海外 SDE 基础要求 | sync（psycopg2 + Session，需 run_in_threadpool 包一层） |
| 2026-05-30 | 依赖管理用 pyproject.toml + uv（PEP 621），app 以 hatchling editable 装入 venv | 海外主流、uv 原生支持；editable 安装保证 import app 不受 cwd/sys.path 影响 | requirements.txt、uv workspace |
| 2026-05-30 | Alembic 走 async 模板，单一 asyncpg driver | 全栈只用一个 driver，不必为迁移装 psycopg2、不维护两套连接串；代价是 env.py 略复杂（一次性） | 同步迁移（psycopg2，双 driver） |
| 2026-05-30 | Base.metadata 挂 naming_convention（ix/uq/ck/fk/pk） | 约束名确定可读，autogenerate diff 干净、downgrade 能精准点到约束名；15 张表建完再补是迁移灾难 | 用 SQLAlchemy 默认隐式约束名 |
| 2026-06-02 | 认证用托管 Clerk 而非自撸 JWT | 自撸 auth（密码哈希/重置/邮箱验证/OAuth/session 撤销/防爆破）高风险低回报、面试不加分；精力留给 AI + 库存差异化；免费 50k MAU | 自撸 JWT（fastapi-users / 纯手写）、Auth0 |
| 2026-06-02 | Clerk over Supabase Auth | 栈已 commit 自托管 Postgres + SQLAlchemy + Alembic；Supabase Auth 的 RLS 红利（auth.users 与业务表同库）用不上、反成 split-brain；Clerk 是独立身份层，契合现状 | Supabase Auth |
| 2026-06-02 | users 表用 identity shadow（业务 FK 指 internal UUID，非 Clerk ID） | 第三方身份与本地领域用户解耦；换 provider 只重映射影子表一列，业务表不动；clerk_user_id 作锚点 | 直接拿 Clerk user id 当 PK（provider 锁定） |
| 2026-06-02 | JIT user provisioning（webhook 延后） | 首鉴权请求 upsert 影子行，免 webhook 投递可靠性/乱序/本地隧道；删除同步等需要时再补 user.deleted webhook（演进式设计） | 启动即 webhook 全量同步 |
| 2026-06-02 | networkless JWT 验证（JWKS 公钥本地验签 + 缓存） | 延迟低、避开 API 限流；自己用 PyJWT 验 iss/azp/exp，面试能讲清原理；run_in_threadpool 不堵事件循环 | 每请求调 Clerk authenticate API、SDK 黑盒验 |
| 2026-06-02 | per-domain 增量 migration（非一次性建 15 表） | ERD 是蓝图、按域逐步物化；migration history 可 review、像持续工作；避免一堆空表 | big-bang 一次建完 15 表 |
| 2026-06-02 | clerk_user_id 仅 unique 不加 index | Postgres 唯一约束自带索引，再加 index 造成重复索引 | 额外 index=True |
| 2026-06-02 | dev 阶段 azp 校验留空跳过 | 无前端时用裸 token/Backend API 测、azp 来源不固定；接前端后填 origin 再启用 | dev 即强制 azp |
| 2026-06-16 | USDA 子集 = Foundation Foods 2025-12 + SR Legacy 精选；CSV 快照、版本钉死、不走实时 API；精选 200–400 条通用食材 | seed 是一次性可复现离线动作，CSV 快照保证确定性+无网络耦合+无限流；Foundation 新质量高但覆盖窄、SR Legacy 广但 2018 冻结，二者互补；精选子集搜索干净、seed 快、可扩 | 实时 API（运行时耦合网络+限流）、全量 7800 条（稀释搜索）、含 Branded（百万级噪声污染搜索） |
| 2026-06-16 | 营养锁四宏量 kcal/protein/fat/carb，numeric nullable，不设非 NULL 默认值；energy 取值优先级 1008→2048→2047 单位锁 kcal | 0 ≠ unknown，NULL 才能表达"无数据"（避免给控钠/控糖用户错误信息）；USDA 一条食材可能多行 energy（SR 用 1008、Foundation 常见 Atwater 2047/2048），定确定性优先级保证跨数据集一致；幂等 seed 让延迟加列零成本 | 全字段 NOT NULL（语义错）、默认值填 0（把 unknown 谎报成 0）、一次性全加 100+ 营养素（列爆炸） |
| 2026-06-16 | seed 走独立幂等脚本（非 Alembic data migration），usda_fdc_id 作 upsert key（ON CONFLICT DO UPDATE）；人工单位字段与 USDA 营养字段分离更新 | schema migration 只管结构、不背批量参考数据；fdc_id 全球唯一稳定，重跑安全；分离更新避免重灌冲掉手工裁决的 default_unit/grams_per_unit | 把 seed 塞进 data migration（文件臃肿、downgrade 删数据语义乱）、name 作 key（不稳定） |
| 2026-06-16 | grams_per_unit 用单列 NUMERIC（方案 a），每食材一个非克单位 + 克兜底；手工填 + foodPortions 机会性参考；多单位等 Phase 2 unit_options 表 | MVP 真实需求是"每食材一个好用单位 + 克兜底"（鸡蛋→个、米→杯、肉→克），单列够用；foodPortions 脏（modifier 自由文本）不盲信，精选子集让人工裁决可行；JSONB 多单位会增加 D7 查询复杂度且提前打乱 ERD 演进 | 现在上 JSONB 多单位（过早抽象）、全量 import foodPortions（脏数据污染单位下拉）、UnitConversion 表（ERD 已否决，N+1） |
| 2026-06-16 | USDA 子集 = Foundation Foods **2026-04-30** + SR Legacy 2018-04 精选；CSV 快照、版本钉死、不走实时 API；精选 200–400 条通用食材 | （理由同前）实际下载版本为 2026-04-30（锁决策后 USDA 又发新版），版本号以硬盘真实快照为准 | （同前） |
| 2026-06-16 | 原始 USDA CSV gitignored，不进 commit；可复现性靠「决策表记录的发布版本 + manifest 里的 fdc_id」双重兜底 | fdc_id 全局稳定（D3），即便重下新版，manifest 的 fdc_id 仍解析到同一批食材，仅营养数值可能微调；原始 CSV 体积大、不宜入库 | 把原始 CSV 也 commit（仓库臃肿）、纯靠版本号（CSV 不在库无法核对） |
| 2026-06-16 | seed upsert（S4）= 方案 a 全刷：ON CONFLICT DO UPDATE 同时刷营养 4 列 + 单位 4 列（name/category/default_unit/grams_per_unit） | manifest + USDA 快照是唯一 SoT，"改 manifest→重跑→DB 同步"心智模型最简；D3 设想的"人工/营养分离"在 manifest 架构下已天然实现（单位来自 committed manifest、营养来自 CSV，物理分离），无需 SQL 层再分离；MVP 无"用户编辑 seed 食材"功能 | 方案 b 只刷营养（单位冻结，改 manifest 不生效）、方案 c 全刷+WHERE source='usda' 守卫（防用户改动被冲，但防的是不存在的风险，过早抽象） |
| 2026-06-17 | D5：RecipeIngredient 存份量 = 方案 B（归一化 quantity_grams + 用户原始 input_amount/input_unit 双存）；写入时换算（input_amount × grams_per_unit），单位限 default_unit 或克（D5a） | 克数供 O(1) 营养聚合、与 USDA per-100g 对齐；同存原始输入供友好显示（"2 个"而非"100g"）；单位约束直接由 D4"单 default_unit + 克兜底"推导，不引入多单位换算表 | 方案 A 只存克（丢显示语义）、方案 C 只存原始单位（读时现算，N+1，ERD 已否决） |
| 2026-06-17 | D6：营养聚合 = 独立 service（compute*variant_nutrition）+ 配料变动时同步算 + 缓存回写 RecipeVariant（total*\* + nutrition_computed_at）；NULL 传播为"不完整"不当 0；异步批量重算留 Phase 2 | 配料就几条，同步聚合毫秒级，无需异步；NULL 传播延续 D2 的 0≠unknown 到聚合层，避免 unknown 误当 0 误导用户；异步价值在 Phase 2 食材更新批量重算场景 | 一上来就上异步（过早）、NULL 当 0 加（语义错） |
| 2026-06-17 | D7：读取份量直接显示 input_amount/input_unit，quantity_grams 仅供计算 | D5=B 的自然结果——写时换算一次、读时零换算；memory 里"换算查询时机"顾虑就此消解 | 读时反算（多余）、ERD 原稿方案 A 无原始单位可显示 |
| 2026-06-18 | N1：BMR 用 Mifflin-St Jeor；活动系数标准 5 档；目标热量 TDEE±默认增减（减脂−500/维持0/增肌+400）可由 calorie_delta 覆盖；宏量蛋白按体重 2g/kg + 脂肪 25% 热量 + 碳水填余 | Mifflin-St Jeor 不需体脂率（降低填写门槛）且精度公认最优；蛋白按体重是健身场景科学做法；增减可覆盖兼顾默认与个性化 | Harris-Benedict（老、偏高5%）、Katch-McArdle（需体脂率，users 无此字段）；宏量按纯百分比（不贴合个体） |
| 2026-06-18 | N2：身体数据存 users 表（5 列 nullable）；营养目标独立 user_nutrition_goals 表（user_id UUID FK→users CASCADE unique）；is_custom 标记手动覆盖 | 身体数据是用户属性归 users，目标是算出的独立实体可扩历史；user_id 必须 UUID 对齐真实 users.id（非 ERD 草图 BIGINT） | 全塞 users 表（目标无法扩历史）、user_id 用 BIGINT（与 UUID 主键不匹配连不上） |
| 2026-06-18 | N3：营养目标算一次存库（非实时算） | 用户可手动覆盖，覆盖值必须存（实时算会冲掉自定义）；目标不常变无需每次重算；同 D6 缓存思想 | 每次请求实时算（冲掉用户自定义、且无谓重算） |
| 2026-06-18 | N4：身体数据与算目标分两步（PUT body-metrics / POST nutrition-goal/compute）；4 端点挂 /users/me 带认证；upsert on user_id（一人一条目标） | 分步让用户先填身体数据再选目标，改身体数据不无脑覆盖已自定义目标；认证照常用 get_current_user | 一步提交（耦合）、加 dev 后门绕认证（增加临时代码） |
| 2026-06-19 | P1/P2：meal_plans + meal_plan_entries 照 ERD；user_id 用 UUID；entry 三 FK 差异化（meal_plan_id CASCADE、recipe_variant_id RESTRICT）；不直接存 user_id（经 plan 间接关联） | 计划是容器、餐次依附计划走 CASCADE；排进计划的菜谱版本受保护走 RESTRICT（同 recipe_ingredient 护共享资源）；归属在 plan 层，entry 无需 UUID FK | entry 直挂 user（削弱多计划能力）、recipe_variant CASCADE（删菜谱悄悄清空计划） |
| 2026-06-19 | P2-a/P2-b：同餐次不防重复（靠 sort_order 排多道菜）；加 entry 校验日期在 plan 范围内（超范围 422，default plan 除外） | 一餐多道菜是常态不该约束；显式计划日期越界是脏数据该拦；DB CHECK(end≥start) 兜底 | 唯一约束防重复（早餐吃两样就挂）、不校验日期（脏数据） |
| 2026-06-19 | P3/P4：daily-summary 按 user+date 跨所有 plan 汇总 vs 目标；NULL 传播到达标率；单计划操作做归属校验（非本人 → 404 不泄漏存在性） | 记录型用户餐在 default plan、规划型在显式 plan，「今天吃了啥」须跨 plan；404 而非 403 防 plan id 枚举；NULL 传播延续 D2 避免未知伪装成 0 | 按单 plan 汇总（漏跨 plan 的餐）、403（泄漏存在性）、NULL 当 0（误导达标率） |
| 2026-06-19 | 选 2：quick-log 端点 + default plan（get-or-create）+ 动态撑大范围，服务记录型用户无感记录；显式建计划服务规划型用户 | 识别规划型 vs 记录型两种用户心智，MVP 同时服务；MealPlan 灵活日期范围（单日/多日/重叠）无需改结构即支持两者 | 只做显式计划（挡记录型用户）、重构 entry 直挂 user（削弱规划能力、大改结构） |

---

## 修订记录

### 2026-07-23（Week 5 实现时对 D 系列的修订）

以下 Week 1-2 设计期决策在实现中调整。**原条目保留**以显示演进过程。

**1. "库存记 `shortage_grams` 字段" → 短缺不落库**

改为仅在 API 响应中返回短缺列表（见 I1）。
理由：短缺是瞬时计算结果；落库会与 Week 6 采购缺口（I7）形成两个真相源，重复计算易漂移。

**2. "Snapshot + Event Log 双写架构" → 状态表 + append-only 审计流水**

措辞修正（见 I2）。关键差异：**当前库存不由事件求和得出**，`inventory_items` 是唯一真相源，
`inventory_transactions` 纯审计。因此流水可设 90 天保留期而不影响库存正确性 ——
纯事件溯源无法随意截断历史（截断即算错当前值）。

**3. "`quantity_grams` CHECK ≥ 0" → 建表时遗漏，已补 ✅**

2026-07-23 补上，约束名 `ck_inventory_items_qty_non_negative`（migration `7ce8329404eb`）。
非负性现有**双层保护**：应用层 FEFO 的 `min()` + DB 层 CHECK 兜底。
面试点：关键不变量应在 DB 层用约束固化，不只依赖应用层逻辑。

**4. "`inventory_transactions` 双时间戳（occurred_at + created_at）" → 建表时只做了 occurred_at，已补 ✅**

2026-07-23 补上 `created_at`（migration `e43bb8446f56`）。
两者分开的意义：支持用户事后补录（"中午做的饭刚想起来记"），
时间点回放需按 `occurred_at`（事件发生时间）切片，而非 `created_at`（DB 写入时间）。

**5. ERD 中 inventory 两表的字段级差异 → 已同步 ✅**

`docs/ERD.md` 第 11/12 节已于 2026-07-23 重写为实际实现
（UUID、DATE、`input_amount`/`input_unit`、`location`、CHECK 约束、FEFO 三级排序、
`reason`/`source_entry_id`、去掉 `shortage_grams`/`transaction_type`/`related_meal_log_id`）。
架构原则第 3 条措辞修正；Decision 2 / Decision 6 保留原文并追加修订说明。

### 2026-12-13（代码审查遗留 F2 / F3 / F4）

**6. 默认计划（Quick Log）「每个用户一条」由应用保证 → DB 部分唯一索引兜底 ✅**

原来 `get_or_create_default_plan` 先查后建，并发首请求会建出两条（技术债 #19）。
- **决定**：迁移 `a4c7e2b9d1f0` 加 `uq_meal_plans_user_default ON meal_plans(user_id) WHERE plan_type = 'default'`；应用层 `INSERT … ON CONFLICT (user_id) WHERE plan_type = 'default' DO NOTHING`，然后再查一次。后到的事务会等先到的提交，DO NOTHING 后查到先到那条。
- **为什么 ON CONFLICT 而不是捕获 IntegrityError**：唯一冲突会让整个事务进入失败状态，调用方（quick-log 会在同一事务里继续建 entry）只能用 savepoint 包住再重试；ON CONFLICT 不抛错，调用方无感。
- **备选**：应用层锁 / `SELECT … FOR UPDATE`（行还不存在，锁不住；要锁就得锁用户行，所有默认计划请求串行化）；Redis 分布式锁（多一个依赖，Redis 挂了就失效，还是要 DB 兜底）；建用户时同步建默认计划（历史用户仍需兜底，且 JIT 建用户本身也有同样的并发问题）。
- **注意**：部分索引谓词必须写成字面量。绑定成参数时，Postgres 对同一语句改用通用计划后无法证明谓词匹配，报「no unique constraint matching ON CONFLICT」。
- **上线前核实**：线上只读诊断（`app/ops/check_hardening.py`）确认无重复数据，否则建索引会失败、部署卡住。线上数据量小，普通 `CREATE INDEX`（不用 `CONCURRENTLY`，保持迁移在事务内）。

### 2026-12-14（代码审查遗留 F6：去重重构）

**7. 重复代码只合并「同一条规则」，有意的差异留在调用方 ✅**

纯代码整洁，用户可见行为不变。原则：合并后改一处即全改的，才值得合并；看起来像重复、实际是故意不同的，参数化或保留。
- **需求构建**（采购缺口 / 库存预留视图 / 完成扣库存）：新增 `ingredients_by_variant`（一条 IN 拉配料，按配料 id = 配方顺序）和 `entry_demand`（一餐每食材合并后的需求），与 `line_demand` 同在 `meal_plans/services.py`。
  - **故意保留**：`entry_demand` 不量化，0.01 量化的时机留在调用方 —— 预留 / 扣减每餐每食材各量化一次（两边数字一致，防「完成 → 撤销」多出 0.01），采购先跨餐加总再量化。合成一个口径会改变数字。
- **variant 构建**（手动建菜谱 / AI 建菜谱）：新增 `recipes/services.build_variant`（D5 换算 → 配料行 → D6 营养聚合），不挂 recipe、不 flush，事务边界留给调用方。BACKLOG 写 3 处，核实后生产代码只剩 2 处（`persist_new_recipe` 早已改调 `build_ai_recipe`）。
  - **故意保留**：`tests/factories.make_variant` 不走它 —— 测试数据直接写克数、绕开换算和营养聚合，夹具简单，也不会被生产代码的 bug 一起带偏。
- **储存区列表**（添加 / 编辑 / 入库弹窗 + 库存页）：键和文案统一取自 `lib/inventoryView.js`（`ZONED_KEYS`、`ZONE_LABEL_KEYS`，新增 `zoneOptions(keys)`、`PICKER_ZONE_KEYS`）。
  - **故意保留**：各处顺序（添加弹窗 / 库存页常温在前；编辑 / 入库弹窗冷藏在前 + 「未指定」）由调用方传入，不顺手统一（那是 UI 改动，另议）；库存页的区域颜色只属于该页。
- **完成 / 撤销完成**（今日概览 / 餐计划页）：新增 hook `useEntryCompletion(shortStockKey)`，与 `useEntryDelete` 并列（后者带弹窗状态，不合并）。
  - **故意保留**：两页「库存不足」提示文案不同（餐计划页多「短缺已记录，可去采购」），由页面传 key。
- **Trade-off**：多一层跳转、一处改动影响多个调用方；换来规则单一真相源（以后多单位 E1 / 新储存区只改一处）。用全量后端测试 + 新增单元测试（`entry_demand` 合并 / 份数 / 不量化、`build_variant` 换算 / 营养 / 422）兜住。


### 2026-12-14（BACKLOG E1：食材多单位）

**8. D-E1：D4「单展示单位 + 克兜底」→ 多单位换算表 ✅（修订 D4 / D5a）**

- **问题**：每个食材最多两个单位（规范单位 + 一个展示单位）。「白米」不能按碗记，「块」本位食材不能按克记。D4 当初把多单位推迟到 Phase 2，D-AI6 / D-AI10 也因此绕了路。
- **决定 1 —— 存换算系数，不存「每单位一套营养」**：每个单位只记「1 个该单位 = 多少规范单位量」，营养仍只有一套。
  - 每单位一套营养的问题：两套数会对不上（按碗 200 kcal、按克算出 180，信哪个？），而且同一食材按碗入库、按克做菜时库存没法相减。
- **决定 2 —— 用户可以直接填「1 碗的营养」（Logan 选定）**：按热量反推 1 碗 = 多少规范单位量（`derive_amount_from_nutrition`）。蛋白质 / 碳水 / 脂肪与反推结果对不上时（相对差 > 25% **且** 绝对差 > 2 g，双阈值同 D-AI12 的思路）返回 409 `ingredient.unit_nutrition_mismatch`，带反推量和「按比例应是多少」；前端提示「可能是另一种食物」，用户确认后带 `accept_mismatch` 再提交（只认热量）。热量未知时 422 `ingredient.unit_needs_amount`，请用户直接填换算量。
  - 例：白米（生）365 kcal / 100 g，一碗米饭 200 kcal → 1 碗 ≈ 54.8 g 生米，碳水 43.9 g、蛋白 3.9 g 都对得上 —— 熟饭只是加了水，按生米反推是对的。
  - 用户原样填的营养存在 `entered_nutrition`（展示 / 以后核对用）。
- **决定 3 —— 新表 `ingredient_units`，不用 JSONB 列**（迁移 `c9d3e5f7a1b2`）：每行带归属人，空 = 跟着食材走的内置单位，非空 = 私人单位。用户可以给内置食材加私人单位（碗的大小因人而异），JSONB 挂在食材上会改到所有人。`name_i18n` 用 JSONB 是因为译名人人共享，这里不一样。
- **决定 4 —— 展示单位不回填进新表**：`default_unit` + `grams_per_unit` 继续从原列读（种子脚本照旧更新），避免一个系数存两份。迁移只建空表。
- **决定 5 —— 固定换算写在代码里**（`FIXED_CONVERSIONS`）：g → kg / 斤 / 两，ml → L / 汤匙 / 茶匙。汤匙 / 茶匙不给 g（一勺面粉和一勺油克数不同）。已有「斤」本位的食材保持原样。
- **决定 6 —— 只做加 / 删，不做编辑；改了也不回溯**：库存 / 配方存的是换算后的规范量（D5 快照），删单位不影响历史数据。内置单位和别人的单位接口删不掉（404）。（2026-12-14 起自己的单位可以改大小，见第 9 条。）
- **单位顺序**（= 前端下拉顺序，第一项默认选中）：展示单位 → 规范单位 → 固定换算 → 内置自定义 → 我的自定义。展示单位排第一保持旧行为。
- **顺带修正**：用户自建 ml 食材时 `default_unit` 曾被默认成 `'g'`，下拉里多出「g（1 g = 1 ml）」。现在建食材时对齐规范单位，读取时也忽略 g/ml 互作展示单位的旧数据（已有库存不受影响）。
- **实现**：`app/ingredients/units.py`（单位列表、换算、营养反推）；`resolve_quantity` 改成查单位列表；`ensure_visible_ingredients` 和食材列表一次查询挂上「内置 + 本人」的单位；新接口 `POST /ingredients/{id}/units`、`DELETE /ingredients/{id}/units/{unit_id}`（都返回更新后的食材）；食材响应加 `unit_options`。错误码 +5。
- **Trade-off**：存储和计算路径一行没改（营养聚合、FEFO 扣减、采购缺口都只认规范单位量），换来的代价是单位只在输入时有意义 —— 库存页仍按规范单位显示（「300 g」而不是「2 碗」），按首选单位显示另记 BACKLOG。
- **否决**：每单位独立营养（见决定 1）；JSONB 列（见决定 3）；把展示单位搬进新表（两份真相）。
- **AI（第 3 个 PR）**：
  - palette 每个食材后面列「也可用: cup=185g, 碗=150g」，只列食材自己的单位（展示单位 / 内置 / 本人加的）。斤、两这类固定换算人人都懂，不列，省 prompt。
  - 配料行加可选 `unit`：不给 = 规范单位（旧行为）。给了但不是该食材可用的单位 → 当幻觉拒绝，和引用清单外 id 一样，因为单位错了用量就全错。确认草稿时 `unit` 原样带回。
  - 修订 D-AI10，见该条。
- **前端（第 2 个 PR）**：加库存、手动建菜谱的单位下拉改用共享组件 `UnitPicker`。
  - 食材自己的单位在下拉里带上大小（「碗 · 150 g」）；选了非规范单位时数量下方显示「≈ 300 g」。
  - 「+ 添加单位」在弹窗里原地展开，不开新弹窗。两种填法：填换算量 / 填营养。这里也能删「我加的单位」。
  - 营养对不上时给出三个选项：建成新食物（带着单位和营养跳到创建表单）/ 仍然保存 / 返回修改。
  - **不做**：采购结算按别的单位填。缺口量已经按规范单位预填，用户大多只是打勾；改的话每行都要拿到食材的单位列表，等有需要再做。（2026-12-14 已做，见 I21）创建食物表单里也不加「其他单位」：建完就进入填详情页，「添加单位」就在那里，表单保持简短。

### 2026-12-14（BACKLOG E4：编辑自定义单位的大小）

**9. D-E1 决定 6「只加 / 删」→ 自己的单位可以改大小，不能改名 ✅**

- **问题**：碗定错了大小只能删了重加，还得重新选单位。
- **决定 1 —— 新接口 `PATCH /ingredients/{id}/units/{unit_id}`，请求体和添加一样**：填换算量或填营养（热量反推、409 `unit_nutrition_mismatch` + `accept_mismatch`），可以换填法。添加和修改共用 `_unit_size`，请求体共用 `IngredientUnitSize`（`IngredientUnitCreate` = 它 + 单位名）。和删除一样只认自己的单位，内置单位和别人的单位 404（`_own_unit`）。
- **决定 2 —— 只改大小，不改名**：库存「按常用单位显示」（I22）按单位名记最近一次入库的单位，改名会让显示悄悄退回规范单位。要换名字就删了重加。
  - 否决：允许改名并同步改 `inventory_items.input_unit`。那是入库时的原文快照（D5），不该被后来的改动改写。
- **影响面（不回溯）**：库存批次 / 配方存的是规范量，入库原文「2 碗」也原样保留；只有「按这个单位显示」的库存会按新大小重新折算（600 g 原来 4 碗，碗改成 200 g 后显示 3 碗）。编辑表单里写明这一点。
- **前端**：「我加的单位」每行在删除旁加编辑（铅笔）。点了在同一个面板里改：标题「修改『碗』的大小」，按当初的填法预填；填营养的单位带回当初填的营养 —— 所以单位列表给本人的单位多带 `entered_nutrition`（内置单位不带）。改大小时营养对不上，不显示「建成新食物」（那是添加时的出口）。
- **Trade-off**：比「删了重加」多一个接口和一点前端状态；换来单位 id 不变，以后要做「单位被改过」之类的追溯也有落脚点。没有迁移。

### 2026-12-14（BACKLOG E6：从 USDA 导入份量单位）

**10. USDA 份量 → 内置单位：只收白名单单位词，线上默认 dry-run ✅（扩展 D-E1）**

- **问题**：内置食材只有一个展示单位（鸡蛋 1 piece = 50 g），「1 cup 切碎的洋葱多少克」只能用户自己去查。USDA FoodData Central 的 `foodPortions` 里本来就有这些权威份量。
- **决定 1 —— 只收白名单单位词，不存 USDA 原文**：cup / tbsp / tsp / slice / large / medium / small（`PORTION_UNITS`），前端给 large / medium / small 加了中英文案（大个 / 中个 / 小个）。
  - 否决：原样存 USDA 文字（「slice, large (1/4" thick)」）。超过 20 字符的列宽，而且只有英文，中文界面没法显示；要翻译就得加 `label_i18n` 列 + 迁移 + AI 翻译，代价远大于收益。
  - 代价：覆盖面变小，「package (10 oz)」「extra large」「jumbo」这类会跳过（dry-run 报告里会列出来）。
- **决定 2 —— 解析规则**：Foundation 的单位词在 `measureUnit.name`，SR Legacy 的在 `modifier` 开头（`measureUnit` = undetermined）。份量按「每 1 个」折算（0.5 cup = 57.5 g → cup = 115 g）。同一个单位词有多条时，先看有没有修饰语（「slice」胜过「slice, large」），再看 USDA 的 `sequenceNumber`。克数或数量 ≤ 0 的跳过。
- **决定 3 —— 写成内置单位，已有同名的跳过**：写进 `ingredient_units`，`created_by_user_id` 为空。和展示单位、规范单位、斤两这类固定换算、已有内置单位同名的不覆盖（菠菜的 cup = 30 g 是 curated 展示单位，保持不变），所以可以重复跑。只处理规范单位是 g 的食材（`gramWeight` 是克，ml 食材 1 g ≠ 1 ml）。
- **决定 4 —— 同名时私人单位优先**（改 `build_unit_options`）：原来同名的只保留先出现的那个，内置的排在前面。现在内置单位可能是事后导入的，如果还按原来的规则，用户早就定义好的「large = 60 g」会被悄悄换成 50 g。改成同名时私人单位优先，本人删掉自己的之后就回到 USDA 的值。别人不受影响。
- **决定 5 —— 范围和跑法**：
  - 已有食材：内置种子（`usda_fdc_id`）+ AI 新建时用了 USDA 营养的食材（`nutrition_ref_fdc_id`，E2）。命令 `python -m app.ops.import_usda_portions`，用手动触发的 workflow `prod-usda-portions.yml` 在 Fly 机器内跑（机器上有 `DATABASE_URL` 和 `USDA_API_KEY`，都不经过 GitHub）。**默认 dry-run**，只打印每个食材会加哪些单位、跳过了什么，写入部分放在 savepoint 里，dry-run 只撤销这一段；勾选 apply 才真写。
  - 以后新建的：`build_ai_recipe` 新建了带 USDA 营养的食材时，顺带批量调一次 `/v1/foods` 导份量（`usda.portions_for`，按 fdc_id 在 Redis 缓存 30 天）。和 E2 一样只是增强：没配 key、超时、出错都当作没有份量，不影响建菜谱，出错的结果也不缓存。
  - 开发环境连不到 USDA（代理不放行），所以解析用照 FDC API 结构写的样例测试，真实结果以线上 dry-run 为准。
  - 线上结果（2026-12-14）：15 个内置食材里 6 个有可用份量，共写入 17 个单位；Foundation 来源的种子大多只有不带单位词的一条份量（RACC），被白名单跳过。详见 CHANGELOG。
- **AI 也能用**：palette 本来就会列出食材的内置单位，导入后 AI 能看到「large=50g」，可以写「2 large」。
- **Trade-off**：多了一个外部调用（只在 AI 新建 USDA 食材时才调，有批量和缓存），换来内置食材开箱就有权威份量。没有迁移：复用 E1 的表。

---

## I 系列 — 库存与采购决策（Week 5+）

> 编号说明：I5、I12 为讨论中合并/取消的条目，编号保留不复用，避免历史引用失效。I18、I19 不用（容易和 I18N 系列混淆），I17 之后直接是 I20。

### I1 — `inventory_items` 批次模型 ✅ 已实现

- **批次模型**：一食材可多行（按批次），无唯一约束
- **扣减顺序（FEFO）**：`expires_at ASC NULLS LAST, purchased_at ASC NULLS LAST, id ASC`
  （2026-09-24 修订，见 I14：自动扣减跳过已过期批次；手选批次优先）
  - 先过期先扣；平手或都为空则先买先扣（FIFO）
  - **`id ASC` 是必需的确定性兜底**：前两个键可空且可重复，无法保证全序；
    缺它会导致同过期日批次的扣减顺序不确定（同样输入两次跑结果不同）
- **库存下限**：扣到 0 为止，不下穿负数（`SUM` 恒 ≥ 0，语义 = "实际持有"）
  - DB 层 `CHECK (quantity_grams >= 0)` 固化此不变量（2026-07-23 补）
- **短缺处理**：不足部分作为独立信号返回，**不写回库存表**
- **主键**：`BigInteger`（对齐既有业务表约定；仅 `users.id` 为 UUID）
- **`user_id`**：UUID FK → `users.id`（清 Week 2 的 BIGINT 类型债）
- **可空**：`expires_at` / `purchased_at`（类型为 `DATE`，非 TIMESTAMPTZ）
- **`location`**（`VARCHAR(20)` 可空，值域 `fridge` / `freezer` / `pantry`，2026-07-23 加）
  - **加它的理由（用户视角）**：同一食材冷冻可放 3 个月、冷藏 2 天 ——
    **存放位置改变保质期语义**；且取用时需知道是否要提前解冻
  - 与批次模型天然契合：1kg 肉一半冷藏一半冷冻 = 两个批次，`expires_at` 与 `location` 都不同
  - 未来可长出：按 location 建议默认 `expires_at`（选冷冻 → +90 天）、
    "明天计划用冷冻食材 → 今晚解冻"提醒、库存按位置分组显示
  - **`notes` 不实现**：用户不会填，填了也不驱动任何行为
    （典型的"看似有用、实际无人用"字段）
- **索引**：`(user_id, ingredient_id, expires_at)`
- **零余量批次保留**（不删除；2026-09-24 起列表默认隐藏，见 I15）：撤销完成餐次时可直接 `+= take` 回补，
  批次元数据（过期日/入库日）尚在；删除则无法重建。查询需 `WHERE quantity_grams > 0` 过滤。
  空间代价可忽略（约 150 字节/行，重度用户 1000 行/年 ≈ 150 KB）

**补充（2026-07-23）：`input_amount` 是入库快照，不可修改**

- `input_amount` / `input_unit` = 入库时的原始输入（D5=B 双表示，展示用），**仅 POST 写入**
- `quantity_grams` = 当前余量，可被 FEFO 扣减与 PATCH 盘点修改
- **PATCH 只改 `quantity_grams`**
  - 用户视角：库存界面改数字意为"我现在还剩多少"，不是"我当初买了多少"
  - 入库历史应保持不变，否则记录失真（扣过的批次会把已消耗量凭空变回来）
- 盘点值允许为 0（`ge=0`，"吃完了"）；入库必须 > 0（`gt=0`）
- **已知局限**：PATCH 无法把日期字段主动清空回 NULL
  （JSON 的 `null` 与"未传"在 Python 中均为 `None`，无法区分）。
  需要时可用 Pydantic `model_fields_set` 区分。

### I2 — 扣减机制：状态表 + append-only 流水 ✅ 已实现

- `inventory_items` = **当前库存真相源**（读路径 O(1)，不聚合事件）
- `inventory_transactions` = append-only 审计流水
  （`delta_grams` / `reason` / `inventory_item_id` / `source_entry_id` / `occurred_at` / `created_at`）
- **`occurred_at` vs `created_at` 分开**（2026-07-23 补）：
  前者是事件发生时间、后者是 DB 写入时间。支持事后补录，
  时间点回放按 `occurred_at` 切片才正确
- **保留策略**：流水只留近 90 天（可配），到期清理**不影响当前库存**
  —— 这是相对纯事件溯源的关键优势（审计日志有独立生命周期）
  **（2026-12-14 落地，见 I23）**：每周定时清理；挂了餐次的流水按整餐删，撤销净额不受影响
- **撤销完成餐次**：追加反向流水 + 回补 `inventory_items`
- **FK 语义**：`inventory_item_id` / `source_entry_id` 均 `ON DELETE SET NULL`
  —— 批次或餐次被删，审计记录保留，仅指针置空
- **并发安全**：取批次时用 `SELECT ... FOR UPDATE`（`with_for_update()`）加行锁，
  防两个请求同时完成餐次导致重复扣同一批次
- **事务边界**：service 内只 `flush`，`commit` 由 router 统一执行 ——
  使"标记完成 + 扣库存 + 记流水"三表在单一事务内原子提交
- **幂等**：`complete_entry` 遇 `is_completed=True` 直接返回，不重复扣减

**补充（2026-09-21）：撤销完成餐次落地 —— 按 `source_entry_id` 净额回补** ✅ Week 12

- 端点 `PATCH /meal-plans/{plan_id}/entries/{entry_id}/uncomplete`：`is_completed=False` + `restock_for_entry`，同一事务提交，并精准失效当天缓存
- **不逐条反转，而是净额**：按 (批次, 食材) 对该 entry 的全部流水求和 `delta_grams`；净额为负（仍有未退的消耗）才回补 `-净额`，并记 `reason='meal_reversal'` 反向流水
- **理由**：完成 → 撤销 → 再完成 → 再撤销 的循环中，逐条反转会重复退回；净额天然幂等
- **依赖 I1**：零余量批次被保留，才能退回原批次（保留原过期日 / 储存区）；原批次已删（`inventory_item_id` 为 NULL）的跳过
- 回补批次同样 `with_for_update()` 加行锁

**补充（2026-07-23）：流水只记系统性消耗**

- **记流水**：`purchase`（入库）、`meal_consumption`（做饭扣减）
- **不记流水**：PATCH 盘点修正、DELETE 删批次
- **理由（用户视角）**：用户查流水是想追溯"食材被哪顿饭消耗了"，
  不关心自己手动修正的历史。人工调整属于"修正记录本身"，不是消耗事件。
- 代价：手动改动无审计痕迹 —— 接受（单用户场景，无合规需求）
- `reason` 枚举中 `'adjustment'` / `'waste'` 保留字段值，暂不使用

### I3 — 单位：克本位地基 → 多单位换算 🚧 分期

**Week 5 已实现：克本位地基**

- 库存 `quantity_grams` 一律存基准单位（g / ml）
- 菜谱需求、扣减、入库全部在基准单位下运算
- 输入即克（`input_unit` 暂为 `'g'`，`quantity_grams = input_amount`）

**Week 6+ 叠加：换算层**

- 用 `ingredients.grams_per_unit`（Week 2 已建）实现"2 个洋葱 → 克"
- 用户可改换算率默认值；用户可自定义单位

**设计要点**：换算隔离在 I/O 边界，核心库存逻辑永远在克本位下运行
—— 加换算不动核心，只在"用户输入"与"内部存储"间插一层翻译。

### I4 — 临期提醒 ✅ 已实现

- **单级黄色**：`expires_at` 在未来 N 天内
  （N 默认 3，`settings.inventory_expiry_warning_days` 可配）
- **已过期也算 `'expiring'`**（`days_left <= N`，负数自然满足）；
  未来若需区分可加 `'expired'` 值（字段预留、值渐进）
- **查询时计算，不落库** —— `status = f(expires_at, now)` 是时间的函数，
  落库就要跟时钟赛跑刷新；派生值随输入变化时，存储是负债不是优化
- **`expires_at IS NULL` 永不提醒**（显式排除）

### I6 — 库存预扣视图 ✅ Week 6 实现（2026-09-24 部分修订：手选批次持久化，见 I14）

- **实际库存**（存储，非负）+ **预计剩余**（实时算，**可负**）
- 预计剩余 = 实际库存 − 范围内未完成 entry 的食材需求
- **负数是核心信号**：`洋葱 -200g` = "排的饭会缺 200g" → 驱动采购
  （这是"短缺可见"需求的正确归宿：让预测为负，而非让实际库存为负）
- **预测视界**：默认 7 天（一个采购周期），支持自定义范围 / 全量
  —— 纯全量会把三周后的计划算进来，导致现在囤货、囤了会坏
- **绝不真扣库存**：预扣是读时计算的视图，不落库。
  否则计划一改就要反向回补，且"还没做的饭"凭什么扣真实库存

### I7 — 缺口统一计算 ✅ Week 6 实现

- 单一函数 `compute_shortfall(user, start_date, end_date)`
  = Σ（范围内未完成 entry 的食材需求）− 现有库存 SUM
- **一函数多呈现**：库存视图显示为"预计剩余（负）"；采购清单显示为"待购（正）"
- **范围参数各自可传**，默认值共享（7 天）
  —— 计算逻辑共用避免数值漂移；但库存视图是探索性范围、采购是决策性范围，不锁同一值
- 面试点：single source of computation，避免两处各算一遍导致不一致

### I8 — 采购清单双来源 ✅ Week 6 实现

- `auto`：由 I7 缺口生成，随计划/库存**重算**
- `manual`：用户手动添加，重算时**保留不覆盖**
- 两者隔离 —— 否则重算一次会把用户手动加的项冲掉

### I9 — 采购回流库存 ✅ Week 6 实现

- 填"实际购买量" → `inventory_items` 新增批次 + `purchase` 流水
- 新批次 `expires_at` 默认 NULL（按 I4 不提醒），之后可在库存界面补填
- 购买单位 ↔ 库存单位换算依赖 I3 的换算层
- 可顺带填 `location`（决定默认保质期建议）

### I10 — 采购项属性 ✅ Week 6 实现

- `add_to_inventory: bool` —— 厨房纸等非食材 = `false`（纯提醒，买完打勾即完）
- 与 I8 的 `source`（auto/manual）**正交**，两个独立维度
- `manual` 项可为纯文本，**不必关联 `ingredient_id`**（非食材不进 ingredients 表）
- 添加物品的交互：选已有食材 / 创建新食材（填营养）/ 创建非食材（纯文本）

### I11 — 用户自建内容（ingredient / recipe）✅ Week 6 实现（MVP）

**Week 6 MVP：仅私有创建 + 可见性过滤**

- `created_by_user_id`：`BigInteger` → 改 **UUID + FK → users.id**（清 Week 2 的类型债 #5）
- 新增 `visibility` 字段：`'private'`（默认）/ `'global'`
  —— **独立于 `source`**：`source` 是"哪来的"（usda/system/user），`visibility` 是"谁能看"
- 查询过滤：用户只见「自己私有的 + `visibility='global'` 的」
  → `WHERE visibility='global' OR created_by_user_id = <me>`
- 加在 **ingredient + recipe 两级**（不加 variant）：variant 可见性天然继承其 recipe，
  现实无独立控制需求
- **决策 A：`recipes.is_public` 收敛进 `visibility`**（True→global / False→private），删 is_public，
  统一一个概念，与 ingredient 一致
- 数据回填：现有 USDA 食材、系统菜谱是共享参考数据 → `visibility='global'`
  （否则加完字段默认 private，用户看不见已有食材，直接崩）

**明确不在本次 MVP（依赖尚不存在的"公开菜谱"功能，记录设计意图）**

以下三层均依赖"公开菜谱浏览/分享"流程（当前 `is_public` 只是字段，无真正公开流程），
待做 UGC / 公开分享迭代（Week 8+ 或专门迭代）时统一设计：

1. **公开菜谱"带出"其引用的私有食材**（核心修正，否则公开菜谱会坏）：
   菜谱一旦 global，其引用的私有食材必须对查看者**可读**（显示名/算营养），但标注"私人创建"。
   → 食材可见性不能只看自身行，需考虑"是否被某个 global 菜谱引用"（JOIN 引用关系）。
   → 这推翻了纯内容级 `WHERE visibility='global'` 的简单规则。
2. **私有食材申请转公开**：`private → pending_review → global / rejected` 状态机
   （直接扩展 `visibility` 值域，不需改表 —— 字段预留、值渐进）+ 审核工作流
3. **公开时 AI/搜索去重**：用户公开菜谱时，AI 对比私有食材与现有公开食材库
   （或用户搜索公开食材），提示"保留私有版 or 替换为公开版"，避免重复建"腐乳"

- **判断**：第 1 层依赖公开菜谱功能；第 2/3 层属平台成熟期（审核治理 + AI 去重）。
  单人开发 MVP 只做私有创建 + 过滤，预留 `visibility` 值域与演进路径。

**补充（2026-09-24，第 1 批代码审查）：写入口统一校验可见性**

- **发现**：列表 / 详情都按 I11 过滤了，但多个**写入口**只查「存在」不查「可见」——
  建菜谱 / 入库 / 加采购项能引用别人的私有食材，手动排餐 / quick-log 能排别人的私有菜谱；
  随后对方私有食材名、菜名会出现在自己的库存、采购、日历与每日汇总里
- **修复**：`app/ingredients/access.py` 统一 `visible_to` / `ensure_visible_ingredients`（不可见一律 404，不泄漏存在性），
  `recipe_visible_to` 与 `_invisible_variants` 同理；所有「用户传 id 进来」的写入口都走它们。
  名字规范化、按 id 取名字与单位也收到同一模块（原先 3~5 处各写一份）

### I13 — `entry.servings` = 配方倍数 ✅ 语义定案

- **`entry.servings` = 做且吃的配方倍数**（`0.25` = 只做了 1/4 个配方）
- **扣减 = `RecipeIngredient.quantity_grams × entry.servings`**（不除 `variant.servings`）
- **与 Week 4 营养聚合一致**：`daily-summary` 用 `variant.total_calories × entry.servings`，
  同样不除 —— 同一字段必须同一语义，否则营养与扣减会各算一套
  （这是发现该语义的关键：若扣减除以 `variant.servings` 而营养不除，同一个 entry
  会算出"吃了两锅的热量、用了半锅的料"）
- **`variant.servings` = 纯展示**（"每份热量" = `total ÷ servings`），**不参与任何计算**

**已知缺口：批量烹饪 / 剩菜**

- 物理现实：做整锅消耗整锅原料；若分几顿吃，系统按"吃的倍数"扣减会低估原料消耗
- **正确解（未实现）**：双层库存 —— `cook` 动作扣整锅原料 + 增成品库存；
  `eat` 动作扣成品份数。需新增成品实体、成品保质期（熟食远短于生食）、营养换算
- **判断**：批量烹饪与剩菜管理是独立子系统（Phase 3+）。
  主流场景"做一份吃一份"下当前模型准确，不为边缘场景引入双层库存复杂度
- 备选方案 B（完成时扣整锅）已否决：同一锅分 2 顿吃会重复扣两次整锅，比当前偏差更大
- 命名 smell：字段名 `servings` 实为"倍数"，略误导；改名需 migration，暂不动，以本条说明语义

### I14 — 库存预留视图 + 手选批次（A4）✅ Week 12 实现（修订 I6）

**需求**：库存里区分「已排未做」占用的量；看得到每批被哪顿饭预留；用户能指定某顿饭用哪一批。

- **两阶段分配**（`app/inventory/reservations.py`）：
  1. **手选 = 硬预留**：用户为某餐某食材勾选的批次，按勾选顺序取够；可以选过期批次
  2. **自动 = 软预留**：剩余需求按餐次先后（日期 → 早/午/晚 → sort_order → id）走 FEFO，**只用未过期批次**；不够记为缺口
- **对 I6 的修订**：I6 原则「预扣是读时视图、不落库」**对自动部分保持不变**；手选是用户的决定，必须持久化 → 新表 `entry_batch_picks(entry_id, ingredient_id, inventory_item_id, position)`。
  只存「选了哪几批、什么顺序」，不存取量 —— 取量每次按规则现算，批次余量变了也不会存出矛盾的数字
- **显示 = 扣减**：`deduct_for_entry` 改为同一规则（先手选、再 FEFO 未过期、让开其他餐的手选量）。
  两边共用 `fefo_key` / `is_expired` / `line_demand`，有测试互相印证。按日期顺序做饭时，模拟与真实扣减完全一致
- **可选范围**：只能选「未被其他餐预留的余量 + 本餐当前占的」，后端同口径校验（400）。手选从未预留的量里取，所以不会抢走别人的分配
- **窗口**：今天及以后所有未完成餐次；已过日期没做的不占库存；已完成的已扣过库存，不单独显示
- **生命周期**：餐次删 / 批次删 → picks CASCADE；已完成餐次不能改手选；撤销完成后手选重新生效
- **备选（否决）**：
  - 全部预留落库（真预留）—— 计划一改就要回滚，正是 I6 当初否决的理由
  - 只改显示、扣减不变 —— 页面显示和实际扣的对不上
- **行为变化**：完成餐次时自动扣减不再动过期批次（以前会）；不够即短缺
- **已知遗留**：~~I7 采购缺口仍把过期库存计入「有」；「今天」按服务器 UTC 日期~~ → 已由 I16 解决

### I15 — 删除时退回库存（A5）+ 零数量批次隐藏（A6）✅ Week 12 实现

**A5 删除已完成的餐次 / 计划**
- **由用户决定**：已完成的餐次删除时弹窗问「只删记录（饭确实吃了）」还是「删除并退回库存（其实没做）」；计划里有已完成餐次时统一问一次。
  理由：删除的意图两种都常见，系统猜哪一种都会错一半
- **接口**：`DELETE .../entries/{id}?restock=true`、`DELETE /meal-plans/{id}?restock=true`，默认不退（与旧行为一致）
- **顺序**：退回必须在删除**之前**、同一事务内 —— 删除后流水的 `source_entry_id` 被 SET NULL，就不知道这顿饭扣了哪些批次了
- **复用 I2 的净额回补**（`restock_for_entry`），撤销完成与删除走同一条路径
- **退不回去**（原批次已被手动删除）：不新建批次（流水里没有过期日 / 储存区，建出来的是残缺数据），
  记一条 `reason='reversal_lost'` 的冲销流水让净额归零 —— 否则反复「完成 → 撤销」会重复提示同一笔；
  库存数量不动，审计里留痕。响应返回 `unrestorable`，前端提示用户
- **接口变化**：删除从 204 改 200（带 `unrestorable`）；撤销完成返回 `{entry, unrestorable}`

**A6 用到 0 的批次**
- **保留在数据库，界面隐藏**：I1「零余量批次保留」不变 —— 退回原批次（A5 / 撤销完成）要靠它，才能保留原过期日和储存区
- `GET /inventory` 默认过滤 `quantity > 0`，`?include_empty=true` 可查看
- **备选（否决）**：
  - 归零即删 —— 退回时原批次已不在，只能建缺信息的新批次
  - 定期清理 —— 需要后台任务，且超过期限就退不回；当前数据量下空间成本可忽略（I1 估算约 150 KB/年），不值得

### I16 —「今天」按用户时区（A4.2）+ 采购不算过期库存（A4.1）✅ Week 12 实现

**A4.2 时区**
- **问题**：服务器（Fly）跑 UTC，所有「今天」都是 UTC 日期。纽约晚 8 点后 UTC 已是次日 →
  当天到期的批次被判过期（I14 自动分配跳过它）、当天晚餐被当成「已过日期」不占预留
- **决策**：前端每个请求带 `X-Timezone`（`Intl.DateTimeFormat().resolvedOptions().timeZone`）；
  后端 `get_today` 依赖（`app/core/dates.py`）按它算当地日期，**缺失 / 无效 / 超长一律退回 UTC**，不报错
- **备选（否决）**：存进用户资料（users.timezone）—— 要迁移 + 设置界面；换设备 / 出差不会自动跟着走。
  将来若做定时任务（如每天早上的临期提醒）需要服务端知道用户时区时，再加这一列
- **覆盖范围**：原 8 处 `date.today()` 全部改为依赖注入；service 层保留 `today=None` 参数（默认当天），便于测试注入固定日期
- **tzdata**：`zoneinfo` 依赖系统时区数据，新版 `python:3.12-slim`（Debian trixie）不再自带 → 加 `tzdata` 包兜底，
  否则线上会静默退回 UTC。只 `uv add` 这一个包，不连带升级其他依赖（DEP0 教训）
- **CORS**：`allow_headers=["*"]` 在带凭据时由 Starlette 回显请求头，`x-timezone` 预检已验证通过

**A4.1 采购口径**
- I7 采购缺口 / I6 预扣视图的「现有库存」**排除已过期批次**（当天到期仍算），与 I14「自动分配不用过期批次」一致
- **已知小差异（接受）**：用户手选过期批次给某餐时，库存页不缺、采购页仍建议买 —— 完全统一需让采购改用 I14 预留引擎，改动大、收益小，暂不做

### I17 — 采购去重：在途量（A8）✅ Week 12 实现

- **问题**：I7 缺口只看「需求 − 库存」，不知道哪些已经在清单上等着买 → 多张清单、缺口页反复加入、重算叠加手动项，都会重复采购
- **在途量**（on-order quantity）：所有 `status='active'` 清单里 `is_purchased=false` 且 `add_to_inventory=true`、有食材与数量的条目，按食材合计。
  已购的会回流入库，缺口自然减少，不算在途；纯文本项 / 不入库项与库存缺口无关，不算
- **扣减位置**：I7 `compute_shortfall` **保持纯粹**（需求 − 可用库存），在途量在使用处扣：
  - 生成 / 重算清单：auto 需求 = 缺口 − 在途量（重算时本清单未购 auto 已先删掉，本清单 manual 计入在途）
  - 缺口预览：返回 `in_list_grams` 与 `to_add_grams = max(0, 缺口 − 在途)`
- **加入清单并入**：同清单已有该食材未购 manual 入库行 → 加量不新建。**不并入 auto 行** —— 重算删未购 auto 时并进去的量会丢
- **显示合并 + 结算关兄弟行**：界面把同清单同食材的 auto + manual 合成一行；结算代表行时后端把兄弟行一并标记已购（`close_sibling_items`），
  购买量与入库批次只记在代表行 —— 与显示一致，不重复入库
- **保留 I8**：auto / manual 仍是独立行（重算只动 auto），不改表结构、不需要迁移
- **备选（否决）**：
  - 只在单张清单内去重 —— 多清单并存时仍重复
  - 同时只允许一张进行中清单 —— 限制用法（如按超市分清单）
- **已知取舍**：别的清单里的 auto 是生成时的快照，可能已过时；在途量照单全收（宁可少买一点，下次重算会补）

### I20 — 选食材「最近」= 最近使用，读库存流水 ✅ 2026-12-14

- **问题**：加库存弹窗的「最近添加」按食材 id 倒序，只反映食材何时被建。内置食材（白米）入库多少次都排不上来，而这个排序本来就是给「常买的那几样」用的。
- **规则**：用过的排前面，按最后一次使用时间倒序；「使用」= 入库（`purchase`）或完成餐次扣减（`meal_consumption`），撤销（`meal_reversal` / `reversal_lost`）不算。没用过的排后面，按 id 倒序（新建的在前，保留旧行为，刚建还没入库的食物不会沉底）。搜索时仍先按匹配度（D-P6），同一档内再按使用时间。全部 / 我的两个 tab 一致。参数名 `sort=recent` 不变。
- **数据来源（选 A）**：
  - **A 读 `inventory_transactions`（采用）**：每用户每食材 `MAX(occurred_at)`，表上已有 `(user_id, ingredient_id, occurred_at)` 索引。零迁移、不动写入路径、历史数据当天生效。
  - B 读 `inventory_items.created_at`（否决）：批次删掉就丢记录，也看不到「吃掉」。
  - C 新表 `ingredient_usage(user, ingredient, last_used_at, use_count)`（暂缓）：读最快、不受流水保留期影响、以后可做「最常用」；但要迁移 + 回填，每条写入路径都要同步维护，等于同一事实存两份。真要做「最常用」或流水量大到聚合变慢时再上。
- **已知取舍**：流水按 I2 只保留 90 天（清理任务尚未实现）。上线后超过 90 天没碰的食材会回到「没用过」组 —— 90 天没用本来也不算「最近」，接受。**（2026-12-14 修订，见 I23：改为读 `ingredient_last_used`，清理流水不再影响排序；这条取舍作废。）**删批次不记流水，所以录错后删掉的那次入库仍算「用过」，影响很小。
- **性能**（`docs/BENCHMARKS.md` 第 4 节）：一条 SQL「左连接使用时间 + `ORDER BY last_used DESC NULLS LAST, id DESC`」在不搜索时要把全部可见食材（10 万）连上再排序，打开弹窗 p50 从 4.2 ms 变成 26.9 ms。改为不搜索时拆两段：① 用过的（有界，最多几百个）内连接后排序；② 不够一页再按 `id DESC` 走主键反连接补没用过的，取够即停。结果和单条 SQL 完全一致（含翻页，测试覆盖），p50 **7.2 ms**。搜索时候选已被 trigram 索引缩小，仍用单条 SQL（噪声内）。生产只有十几个内置食材，两种写法都不到 1 ms；拆两段是为将来导入大量 USDA 食材准备。


### I21 — 采购结算可选单位（BACKLOG E5）✅ 2026-12-14

- **问题**：E1 之后加库存、写配方都能按「斤」「碗」填，采购清单结算还只能按规范单位（克 / 块）填 —— 买菜正是最常按斤买的场景。
- **决定 1 —— 单位选在清单行上，紧挨数量框**（不放进结算弹窗）：数字和单位在同一处填，不会先填 450 再到弹窗里改成斤。下拉复用 E1 的 `UnitSelect`，选项和加库存一样；默认规范单位（预填的「缺多少」本来就是规范单位）。结算弹窗每项显示「0.9 斤 · ≈ 450 克」供核对。
- **决定 2 —— 换单位时只换算「还没改过的预填量」**：
  - 采用：数量框还是预填的缺口量 → 跟着换算（450 g → 0.9 斤）；用户自己打过数 → 数字不动（先打 2 再选斤 = 2 斤）。
  - 否决「一律换算」：先打数再选单位的人会被改掉（2 → 0.004）。
  - 否决「一律不换算」：预填的 450 直接变成 450 斤。
- **决定 3 —— 清单接口每个条目带 `unit_options` / `allowed_units`**（同食材接口，含本人私人单位），`ingredient_briefs(with_units=True)` 多一次查询；不让前端逐个拉食材（N 次请求）。纯文本项为空。
- **写入路径不变**：购买接口本来就经 `create_inventory_item → resolve_quantity` 换算（E1 只在输入边界换算），`purchased_amount` / `purchased_unit` 存用户原样，`purchased_grams` 存规范量。这次一行没改换算。
- **顺带修正**：
  - 「已买 X」原来拿 `purchased_amount` 配规范单位显示，能选单位后会显示成「已买 2 克」。现在显示用户填的原样（「已买 2 斤」）；同一行合并的多次购买单位不一致时，改按规范量相加。
  - `mark_item_purchased` 改为先建库存批次、再把条目标为已购：单位不认识（422）时条目在会话里也保持原样，不依赖事务回滚兜底。
- **不做**：采购页不放「添加单位」（行要保持紧凑，斤 / 两本来就有，加单位去库存或配方弹窗）；「需 450 克」仍按规范单位显示（属 E3；E3 只做了库存页，见 I22）；缺口预览「加入清单」的数量仍按规范单位。**（2026-12-15 已做，见 I24。）**

### I22 — 库存按常用单位显示（BACKLOG E3）✅ 2026-12-14

- **问题**：E1 之后可以按「碗」「斤」入库，但库存页仍按规范单位显示（「450 g」），用户得自己心算回「3 碗」。
- **决定 1 —— 「常用单位」= 该用户最近一次入库这个食材时用的单位**（Logan 选定）：
  - 采用：取 `inventory_items.input_unit`，按 `created_at DESC, id DESC` 每食材一条（`DISTINCT ON`），含余量为 0 的批次（「上次怎么买的」）。零迁移，手机和电脑天然一致；想换显示单位就用新单位入库一次。
  - 暂缓：卡片上手动指定、存进新表（`user_ingredient_prefs`）。多一张表 + 迁移，工作量约翻倍；以后真有需要再加，默认规则不变。
  - 否决：存在浏览器 localStorage。电脑和 iPhone PWA 各记各的，两边不一致。
  - 回退：那个单位已经不可用（私人单位被删 / 是别人的单位）或从没入过库（只出现在缺口里）→ 规范单位。
- **决定 2 —— 只在显示那一刻换算**：存储、预留、扣减、缺口仍是规范单位（同 D-E1）。`GET /inventory/reservations` 的 `ingredients[id]` 多带 `display_unit` + `unit_options` / `allowed_units`（复用 E5 的 `ingredient_briefs(with_units=True)`），前端 `makeAmountFmt` 换算。`compute_reservations` 新增 `with_units`，只有这个接口打开，完成扣减 / 手选校验等内部调用不多查。
- **显示**：卡片汇总「共 4 碗（≈ 600 克）· 预留 2 碗 · 可用 2 碗」，总量附规范量保证换算透明；批次、预留到各餐、缺口徽标、缺口提示条、餐次预留弹窗都按常用单位。常用单位就是规范单位时界面与之前完全一样。量太小、换算后四舍五入成 0（3 g 米 = 0 斤）时那一个数退回规范单位，不显示「0 斤」。
- **编辑批次**：数量旁加单位下拉，默认常用单位；保存时换成规范单位（`PATCH` 接口不变）。**没改过数量就原样回传原规范量**，避免「0.67 碗」四舍五入后存成 100.5 g；换单位时数量跟着换算。
- **不做**：采购清单的「需 450 克」、配方里的用量仍按规范单位 / 原输入单位（I21 提过的「属 E3」部分，E3 这次只做库存页，采购页可另开）**（采购页 2026-12-15 已做，见 I24。）**；英文单位不加复数（「4 bowl」，与现有「6 piece」一致）。

### I23 — 库存流水 90 天清理 + 「最后使用时间」单独存（I20 选项 C）✅ 2026-12-14

- **问题**：I2 设计时就说流水只留 90 天（`idx_inventory_transactions_occurred` 就是为清理建的），但清理任务一直没做，表会无限增长。动手前查了谁在读流水：
  - **I20「最近使用」排序**：每个食材取 `MAX(occurred_at)`。按时间一删，久没用的食材（白米半年没买）会掉进「没用过」组，内置食材 id 小，直接沉底。
  - **撤销完成餐次**：按 `source_entry_id` 求净额回补（I2 补充）。只删一餐的一部分流水会算错：完成（−100，第 0 天）→ 撤销（+100，第 60 天）→ 再完成（−100，第 100 天）；第 95 天只删掉第 0 天那条，再撤销时净额 = +100 − 100 = 0，**不退库存**。
  - E3「常用单位」（I22）读的是 `inventory_items`，不受影响。
- **决定 1 —— 「最后使用时间」单独存一张表**（Logan 选定，即 I20 当时暂缓的选项 C）：
  - 采用：新表 `ingredient_last_used(user_id, ingredient_id, last_used_at)`，主键 (user, ingredient)。入库（`create_inventory_item`）和完成餐次扣减（`deduct_for_entry`，只算真扣到的食材）在写流水的同一事务里 upsert，`GREATEST` 防时间回退；撤销不碰（与 I20 口径一致）。迁移时从现有流水回填（同一口径）。`sort=recent` 改读这张表，查询结构不变。
  - 否决 A「直接按时间删，接受 I20 记的取舍」：零迁移，但内置食材会沉到列表最底，用户能感觉到。
  - 否决 B「每个食材保留最新一条使用流水当锚点」：也零迁移，但锚点那条如果属于某一餐，就和下面的「整餐删」冲突，规则和 SQL 都变绕。
  - 代价：多一次迁移；同一事实（最后使用时间）存两份，写入路径只有两处，测试覆盖。没加 `use_count`：回填只能数到 90 天内的次数，口径不干净，真做「最常用」时再加。
- **决定 2 —— 按整餐删**：没挂餐次的流水（入库）早于截止时间就删；挂了餐次的，这一餐的所有流水都早于截止时间才一起删，有一条还在保留期内就整组保留（dry-run 会报「整组暂留」条数）。这样净额永远正确。整组删光后再撤销这一餐：没有流水 → 只改回未完成、不退库存。三个月前的食材早就不在了，不退才对。
- **决定 3 —— 调度用 GitHub Actions 定时 + 运维命令**（沿用 E6 的模式）：`app/ops/purge_inventory_ledger.py` 由 `prod-ledger-purge.yml` 用 `flyctl ssh` 在 Fly 机器里跑，用机器自己的 `DATABASE_URL`。每周一 09:00 UTC 一次（90 天保留不需要更勤），也可手动触发（默认 dry-run）。
  - 否决 Fly scheduled machine：跑的是创建时的镜像，每次部署都要同步更新，否则用旧代码删数据。
  - 否决应用内后台任务：占 web 进程；以后多台机器要加锁防重复跑；机器挂起时不跑。
  - 已知限制：公开仓库连续 60 天没有提交，GitHub 会自动停用定时任务（会发邮件），到时在 Actions 页重新启用。
- **安全闸**：定时触发只有仓库变量 `LEDGER_PURGE_APPLY = 'true'` 时才真删，否则也是 dry-run；上线流程是先手动 dry-run 看数量、确认后再打开变量。分批删（每批 5000 行，每批单独提交，锁时间短，失败可重跑）；保留天数走配置 `INVENTORY_LEDGER_RETENTION_DAYS`（默认 90），命令行 `--days` 可覆盖但不能少于 30。
- **性能**（`docs/BENCHMARKS.md` 第 5 节）：打开选食材弹窗 p50 6.7 → **5.0 ms**（不再聚合 2000 条流水，直接读每食材一行）。

### I24 — 采购清单 / 缺口页按常用单位显示（I22 的采购页部分）✅ 2026-12-15

- **问题**：E3（I22）之后库存页写「共 4 碗」，采购页同一个食材还写「需 450 克」，用户要自己换算；I21、I22 都把这块记成「采购页可另开」。
- **决定 1 —— 「常用单位」和库存页同一个规则、同一个函数**：最近一次入库这个食材用的单位（`attach_display_units`），不可用 / 没入过库时退回规范单位。采购结算本身就是入库，所以按「斤」结算一次，之后库存页和采购页都显示「斤」，两页不会各说各的。没有另立「采购单位」：多一套规则要解释，也会让两页不一致。
- **决定 2 —— 显示范围**：
  - 清单行：「需 3 碗（≈ 450 克）」，规范量只附在「需」上；「自动 + 手动」拆分只写常用单位（行要紧凑，手机上已经两行）。
  - 缺口页：有 / 需 / 缺 / 已在清单 / 剩余全部按常用单位。
  - 「已买 2 斤」不变（显示用户填的原样，I21）。
- **决定 3 —— 预填也用常用单位**：清单勾选后数量框预填「3」、单位下拉默认「碗」；缺口页「加入清单」弹窗加单位下拉（复用 `UnitSelect` + 「≈ 450 克」提示），默认常用单位。换单位时的换算规则同 I21（预填的跟着换，自己打的数不动）。换算后四舍五入成 0 时退回规范单位预填（不预填「0 斤」）。
- **取舍**：
  - 加入清单：没改过预填（数量、单位都没动）就原样提交原来的规范量，避免「0.67 碗」存成 100.5 g（同 I22 编辑批次）。
  - 清单结算：预填按两位小数换算后原样提交（100 g 米 = 0.67 碗 → 入库 100.5 g）。买菜的量本来就是估的，结算入库的是「实际买了多少」，不值得为这点误差加特殊分支。
  - 接口：清单详情和缺口接口各多一次查询（单位列表 + 最近入库单位，都是按食材 id 批量查）；数量字段仍是规范单位，只多 `display_unit`（缺口行再带 `unit_options` / `allowed_units`）。生产数据量下可以忽略，没单独测速。
- **不做**：配方用量的显示（配方存的是用户写配方时的原单位）；英文单位不加复数（同 I22）。

### I25 — 小票导入第 1 步：Gemini 看图出草稿，确认后存小票 + 批量入库（后端）✅ 2026-12-27

- **问题**：入库要一样一样加，是全 App 最费手的一步。Logan 2026-12-21 定了方向：拍照 / 上传小票 → 识别 → 用户稍改 → 进冰箱，同时记花销（以后做每周花销、每顿饭成本、浪费金额）。整体分几个 PR：① 后端识别 + 存小票 + 批量入库（本条）② 前端扫描和确认页 ③ 个人别名记忆 ④ 管理员钉住 + 多人共享记忆 ⑤ 向量匹配 ⑥ 花销统计 ⑦ 电子小票导入。
- **决定 1 —— 不接 OCR，用现在的 Gemini 直接看图**：`gemini-3.1-flash-lite` 支持图片 / PDF 输入，沿用 `_call_tool`（强制 function call）返回结构化行。`client.py` 只加了「附件」参数和单独的 token 上限（`RECEIPT_MAX_TOKENS=8192`，长小票 40+ 行），换供应商仍然只改这一个文件。
  - 备选（否决）：专用小票 API（Mindee / Veryfi）—— 要多一个付费供应商，而且它们只负责「读字」，不帮我们对上自己的食材库，真正难的那一步还得自己做。准确率对比留到有评测集之后。
  - 备选（否决）：自己训练 / 微调视觉模型 —— 没有美国超市逐行标注数据，Fly 上也没有 GPU；可以以后当旁支实验比较。
- **决定 2 —— 两步走，和 AI 周计划一样「草稿 → 确认」**：`POST /receipts/parse` 只返回草稿（不落库，只记一条 `ai_generation_logs`，kind=`receipt`）；`POST /receipts` 用户改完后存小票 + 勾选的食物行入库，同一事务，任何一行失败整张不存。
- **决定 3 —— 匹配顺序（冷启动）**：
  1. 模型看小票时手里有【可用食材】清单（复用 `_ingredient_palette`，新参数 `recent_first`：最近入库 / 用过的排前，上限 80），同一种食物直接给 id；prompt 附一份美国超市常见缩写（GV / KS / ORG / CT / BNLS…），零成本，帮模型读懂「KS ORG EGG 24CT」。
  2. 模型给的通用名（en + zh，复数去尾）再到食材库搜：名字完全相同 → `high`；包含 → `medium`；拼写相近（pg_trgm）→ `low`；没有 → `none`。模型从清单挑的、名字也完全相同 → `high`，否则 `medium`。
  3. 每行最多给 3 个候选（最像的预选），`low` / `none` 再附「建成新食物」需要的名字和模型估的每 100 g 营养；确认时走 AI 新食材那条路（查重 → USDA → AI 估算，D-AI6 / D-AI11，USDA 份量顺带导入，E6）。
  - 以后的个人别名记忆、管理员钉住、共享记忆、向量匹配都插在第 1 步之前，草稿格式不用变。优先级定为：个人记忆 > 管理员钉住 > 多人投票 > AI。
- **决定 4 —— 模型输出一律当建议**：清单外 / 看不见的 id 丢掉改用名字搜；食材不支持的单位（鸡蛋按「个」记、模型写了 500 g）→ 量清空让用户填，单位给默认第一项；不合法的日期（未来）、金额、位置、保质期（>10 年）置空。一张小票里个别行读坏了不影响其他行。图片不是小票 → 422 `receipt.unreadable`。
- **决定 5 —— 小票要存（推翻 12-21 方案里「价格只识别不存」）**：Logan 要记花销，所以第一个 PR 就建 `receipts` + `receipt_lines`（迁移 `a889401603c9`）。非食物、折扣、费用行也记（花销要算），只有勾选入库的食物行建批次，并用 `inventory_item_id` 连过去（以后：批次单价 = 行金额 / 入库量 → 每顿饭成本、浪费金额）。删小票不动库存（东西还在冰箱里）。
- **决定 6 —— 原图不保存**：只在请求内存里，识别完即丢；日志只记 prompt 文字和模型返回（注明附件类型和大小）。好处是隐私、不用接对象存储（DEP2 本来就推迟了）；代价是以后不能回看原图。
- **决定 7 —— 对账当准确率指标**：各行金额（含折扣负数）+ 税 = 合计（差 ≤ 5 分算对上），草稿带 `lines_total` / `reconciled`，前端对不上时提示检查。
- **决定 8 —— 限流和文件校验**：每人 24 小时最多识别 20 张（`RECEIPT_DAILY_LIMIT`，按日志条数算，失败也算：一样花了调用），超了 429 `receipt.daily_limit`。之前 AI 接口完全没有限流，看图比文字贵所以先从这里加。文件 ≤ 8 MB（413），按文件头判断类型（JPEG / PNG / WebP / HEIC / PDF，415），不信客户端的 Content-Type（iOS 有时给 octet-stream）。新依赖 `python-multipart`（FastAPI 收文件必需）。
- **决定 9 —— 补英美制固定换算**：g 加 lb / oz，ml 加 gal / qt / fl oz（美制液量）。美国小票几乎都按磅 / 盎司 / 加仑，不认就对不上数量。所有克 / 毫升食材的单位下拉都会多这几项。用户自己加过同名私人单位（如自定义的「oz」）的，固定换算排在前面会盖住它；线上没核对过有没有这种数据，属于极少数情况。
- **决定 10 —— 存下「当时猜的是什么」（Logan 2026-12-28 同意）**：`receipt_lines.prediction`（JSONB）存识别时的预测快照：预选食材、前 3 候选、把握档位、来源（`ai` = 模型从清单挑的 / `search` = 名字搜到的，以后加 `alias` / `pinned` / `shared` / `vector`）、预填的量和单位。草稿每个食物行带 `prediction`，确认时前端原样带回。和确认后的 `ingredient_id` / 入库量对比，就能算第一候选命中率、前 3 命中率、手改比例，画出「扫得越多越准」的曲线，也能比较不同匹配来源的效果。
  - 不加外键：是历史快照，食材删了也要保留当时猜的是什么。值由客户端带回，只用于统计，不影响任何业务逻辑，所以不校验 id 是否可见。
  - 已知偏差：用户没改默认值就算「猜对」，有人不看就点确认会让 high / medium 的命中率偏高；统计时按「用户是否改过」分开看。
- **不做（本 PR）**：前端（下一个 PR）；个人 / 共享别名记忆和管理员页；花销统计页；电子小票 / CSV / 粘贴文字导入；小票编辑（删了重扫）。准确率评测集要 Logan 提供几张真实小票后再做。

### I26 — 小票识别：真实小票实测后的修正（提示词、日期、件数核对、兜底模型）✅ 2026-12-28

- **起因**：I25 上线后用 Logan 的 3 张真实小票对比了 4 个模型（数字见 `docs/BENCHMARKS.md`「小票识别准确率」）。主模型 3.1 Flash-Lite 价格 20/21、2–3 秒、约 $0.002 / 张，问题集中在：分类标题被当成商品（Target），两位数年份读错（26 → 2024），名字搜索的拼写容错误配（beer → beef）。3.5 Flash 全对但要 1–2 分钟且遇到 503，不适合让用户等。
- **决定 1 —— 不换主模型，改提示词**：分类标题不是商品；「Regular Price $x」是原价说明，不是行也不是折扣；价格可能印在商品名上一行；$0 行也列（件数核对要用）；告诉模型「今天」，两位数年份按当前年代理解，没印日期就留空（实测给了今天后，没印日期的小票被填成今天，加了这一句才好）。
- **决定 2 —— 日期检查**：读出的日期早于一年前也当读错（留空），和「晚于明天」一样。
- **决定 3 —— 件数核对补对账的漏洞**：模型读出 `items_sold`（「Total # Items Sold 7」），商品行（食物 + 非食物）的**行数或件数**任一等于它就算对上。只按件数会误判：模型把「6 罐一箱」的啤酒写成件数 6。草稿新增 `items_sold` / `items_match`。
- **决定 4 —— 对不上就换更强的模型再读一次**：对账不平、件数不符或一行都没读出 → 用 `RECEIPT_FALLBACK_MODEL`（默认 `gemini-3-flash-preview`：实测价格全对、8–22 秒、约 $0.02）重读，兜底结果可信就用它，否则仍用主模型的（兜底出错也不让用户白等）。兜底调用记 `kind=receipt_fallback`，**不占用户每天 20 次**（是系统自己决定重读的）。草稿新增 `model`（最终用的是哪个）。留空配置 = 关闭兜底。
  - 备选（否决）：直接用 3.5 Flash —— 准但 1–2 分钟，而且主模型改完提示词后 3 张小票已经全对。
- **决定 5 —— 供应商临时出错自动重试一次**：`AiError` 新增 `retryable`（Gemini SDK 的 `ServerError`，即 5xx，如 503「模型繁忙」），等 1 秒重试一次；其他错误（key 无效、没按工具返回）不重试。目前只有小票识别用，菜谱 / 周计划没改。
- **决定 6 —— 小票匹配不用拼写容错**：搜索框的容错是给用户打错字的；模型给的名字本来就拼对了，容错只会误配。现在只有「完全相同」（high）和「包含」（medium）两档，`low` 留给以后的向量匹配。
- **决定 7 —— 包装规格估算**：小票没写规格的常见包装让模型估净重（`amount_is_estimate`），草稿标 `amount_estimated` 让前端显示「估算」。小模型猜不出时会填「1 g」凑数，所以不到 10 克 / 毫升的估算直接丢掉。效果不稳定，主要还是靠用户改。
- **结果**：改后主模型 2 轮都是价格 21/21、日期全对、没有假行、没触发兜底，成本不变（约 $0.002 / 张，提示词多了约 400 token）。
- **不做**：截断名字认错（「Jumbo Bre」→ 鸡胸肉）—— 小模型的上限，靠确认页修改和以后的别名记忆；菜谱 / 周计划的 503 重试。

### I27 — 小票导入第 2 步：前端扫描 + 确认页 ✅ 2026-12-28

- **入口**：库存页「扫小票」按钮（和「加库存」并排），选照片或 PDF（iPhone 上会让你选拍照、照片图库或文件）。手机上按钮放不下，所以「未预留在前」排序按钮在窄屏只显示图标。
- **决定 1 —— 单独一页 `/inventory/receipt`，不用弹窗**：小票通常有十来行，每行有候选、数量、单位、储存区和过期日，手机上弹窗放不下。
- **决定 2 —— 上传前在手机上缩小**：最长边 1600 像素、JPEG 0.85（`lib/receiptImage.js`）。iPhone 原图 3–5 MB 缩到约 300 KB，I26 实测 1600 像素和原图识别一样。PDF 和解码失败的图原样上传。`<img>` 解码时已经按 EXIF 方向转正。
- **决定 3 —— 按把握程度默认勾选**（Logan 2026-12-28）：high / medium 默认勾上；low / none 默认不勾，用黄边标出并显示「看起来是：X」（AI 认出的名字），用户点了候选、新食物或搜索结果就自动勾上。勾上的行才显示数量、单位、储存区和过期日。
- **决定 4 —— 换食材**：每行最多 3 个候选 + 「新食物：X」 + 行内搜索。搜索可以选库里的食材，也可以用输入的名字建成新食物。换了食材后，如果原单位还能用就保留数量，不能用就换成第一个单位并清空数量（量的意思变了）。新食物按克建（D-AI10），只给克、千克、磅、盎司。
- **决定 5 —— 「估算」标签**：数量（I26 包装规格）和过期日是估出来的就标灰色「估算」，用户一改就不标。
- **决定 6 —— 所有行都提交**：非食物、折扣、税费收在底部（默认折叠），只记账不入库；没勾的食物行也提交（记账 + 预测记录），只是不带 `stock_in`。一项都不勾时按钮变成「只保存小票」。
- **决定 7 —— 识别结果存 sessionStorage**：刷新页面不用重新识别（每次识别都占每天 20 次的额度）；提交或取消时清掉。
- **提交前检查**：勾上的行必须选了食物、数量 > 0；不满足就标红，不发请求。对账或件数对不上时，页面顶部显示黄色提示。
- **不做**（Logan 2026-12-28）：历史小票列表，留到花销统计（第 6 步）一起做。
- **修订（Logan 2026-12-28 实际用过以后）**：去掉勾选框，改成「深色的那个 = 会入库」：再点一下深色的（包括「新食物」）退回点之前的样子（只记一层；草稿预选的退回成「没选、不入库」）；每行加「不加入」，点了折叠成一行（划掉 + 「撤销」），撤销后恢复原来是否入库。没把握的行显示「选一个才会入库」。
- **前端改动**：`api.js` 支持 `form`（FormData，不设 Content-Type）；新文件 `pages/ReceiptScanPage.jsx`、`components/receipt/ReceiptFoodLine.jsx`、`components/receipt/ReceiptFilePicker.jsx`、`lib/receiptDraft.js`（默认勾选、换食材、拼请求体等纯逻辑）、`lib/receiptImage.js`。页面懒加载，单独一个 chunk（12 kB，gzip 4 kB）。没有改后端。

### I28 — 小票里的品牌商品：用 USDA 品牌库的包装营养表 ✅ 2026-12-28

- **起因**（Logan 2026-12-28）：有牌子、有营养表的包装食品，扫小票后应该直接用包装上的营养，不用 AI 估。
- **决定 1 —— 数据源用 USDA 品牌库（Branded Foods）**：约 40 多万个美国超市商品，营养来自包装营养表（FDC 换算成每 100 g），和现有通用库查询同一个 API、同一个 key。备选：Open Food Facts（全球、免费，但用户上传，质量参差），暂不接。
- **决定 2 —— 模型多读一个 `brand`**：只给包装商品（散装蔬果肉类不给），`names.en` 写具体商品（sweet potato waffle fries）。识别后对有牌子的食物行**并行**查品牌库（每条 3 秒超时，结果含「没对上」在 Redis 存 30 天，兜底模型重读时直接命中缓存）。
- **决定 3 —— 宁可不给也不拿错**：搜前 10 条，牌子必须对上（brandName / brandOwner / 描述里有这个牌子，忽略大小写和标点），再按商品名的词重合挑最像的；一个词都对不上就不要，退回原来的做法（通用库 / AI 估算）。没有热量的记录跳过。
- **决定 4 —— 确认页上怎么摆**：
  - 之前建过同一商品（按 FDC 编号）→ 直接预选它，high。
  - 否则预选「品牌：X · 567 克」（新食物草稿带 `fdc_id`、`brand`、`package_grams`），medium（默认勾上）；原来的候选留作备选。
  - 例外：库里有名字**完全相同**的食材（用户常用的通用「豆腐」）仍预选它，品牌商品只作为备选、量不动 —— 不打乱用户已有的食材和菜谱。
  - 数量 = 整包净重（`packageWeight`，优先写明的克数；液量盎司不算）× 件数（称重或没写件数按 1），单位克，不标「估算」。没有整包净重就让用户填。
- **决定 5 —— 入库时建成 `nutrition_source='usda_branded'`**：不按名字查重（「Alexia 红薯薯条」不该复用通用的「红薯」），也不再查通用库，只按 FDC 编号复用；名字 = 牌子 + 描述（「Alexia Sweet potato waffle fries」），中文名 = 牌子 + 模型给的中文名。私有。营养用草稿带回来的数字（食材是用户私有的，不需要再向 USDA 核对一次）。前端标签「USDA · 品牌」，和 USDA 一样是淡灰色。
- **prediction**：`source='branded'` + `fdc_id`，以后能算品牌库对上的比例和被用户改掉的比例。
- **没验证的**：开发容器连不上 USDA，品牌库的返回格式按官方示例写（`brandOwner` / `brandName` / `packageWeight` / `foodNutrients[].nutrientId+value`），测试全用模拟数据；要等上线后用真小票看命中率。店铺自有牌子（First Street 等）、亚洲商品品牌库里多半没有。
- **以后**：扫条形码（品牌库有 `gtinUpc`，比按名字准得多）；Open Food Facts 补亚洲商品。
- **修订（上线后实测，2026-12-28）**：线上诊断（`app/ops/check_branded`）显示 3.1 Flash-Lite **一个 brand 都没给**（可选字段 + 规则 3 里「去掉品牌」互相打架）。改成 `brand` 必填（没有牌子写空字符串）、规则里举了几个牌子的正式写法；本地用 3 张真小票重跑，Tastee Choice / Alexia / Doritos / House Foods / SeaPak / NongShim / Krusteaz 等都给出了牌子，散装蔬菜和非食物为空，耗时和费用不变（输入多约 130 token）。
- **修订 2（线上搜索实测，2026-12-28）**：USDA 搜索按商品名排序、几乎不看牌子 —— 「alexia sweet potato waffle fries」前 50 条只有 2 条 Alexia（满屏 Kroger 薯条）。试了 5 种写法，**牌子每个词前加 `+`（必须包含）**能把结果限定在这个牌子（Alexia 共 70 条、Tastee Choice 39 条），改用这个，一次取 50 条。挑选规则收紧：商品名的词至少 **60%** 出现在描述里（Tastee Choice「jumbo breaded shrimp」对「SHRIMP FRIED RICE」只有 1/3，之前会误配成炒饭）。商品名去掉开头重复的牌子、末尾规格（「, 24 OZ」）和重复段。整包净重认「ONZ」。缓存前缀换成 v2，旧结果作废。
- **USDA key 改放请求头 `X-Api-Key`**：之前放在 URL 里，httpx 报错信息带完整 URL，实验脚本在公开仓库的 Actions 日志里打出过一次（几分钟后已删日志，建议换 key）。
- **修订 3（按「盒」入库，2026-12-28，Logan：「要以用户为主，用 1 盒吧」）**：知道整包净重的品牌商品，核对页默认「小票件数 × 盒」（1 盒 = 整包净重），不再写「623 克」。确认时新建的品牌食物把「盒」设成展示单位（`default_unit='盒'`、`grams_per_unit` = 整包净重，单位下拉框第一项），之后库存也按盒显示（I22 按最近入库单位）；再买同一商品也预填盒。存储仍是克，营养照旧按每 100 克算。只改用户自己的、展示单位还是克的食物。前端新食物换单位时按克换算已填的量（1 盒 ↔ 623 克）。不需要迁移。
- **修订 4（品牌库没写整包净重，2026-12-28）**：USDA 品牌记录常没有 packageWeight（实测 Doritos、Fairlife 牛奶、First Street 奶油），之前这时量被清空、只能手填克。现在用模型按常见规格估的量（规则 4，已有字段）折成一包多少克：重量单位 → 「盒」，体积单位 → 「瓶」（1 ml ≈ 1 g）。核对页预填「件数 × 盒/瓶」并标「估算」，提示写「1 瓶 ≈ 1.54 千克（AI 按常见规格估算）」。草稿 `new_ingredient` 多 `package_unit`（盒/瓶）、`package_estimated`。模型也没估的照旧让用户填克。
- **修订 5（模型不主动估规格，2026-12-28）**：本地用 Logan 的小票重跑，3.1 Flash-Lite 对 Fairlife 牛奶、First Street 奶油等**都不填** amount（规则 4 允许「猜不到就不填」），修订 4 等于没生效。改成同 brand 一样的做法：新增**必填**字段 `package_size`（一包的净重 / 容量，如「52 fl oz」，没印就按常见规格估，散装 / 非食物写空字符串）。重跑两次都给全了（牛奶 52 fl oz、奶油 16 fl oz、豆腐 14 oz）。品牌库没写整包净重时优先用它，没有再用 amount ÷ 件数。
- **修订 6（鲜蘑菇 ≠ 蘑菇意面酱，2026-12-28）**：First Street「mushrooms」配成了「Hearty mushroom pasta sauce」——商品名只有一个词，60% 覆盖率拦不住。加一份「做成了别的东西」的词表 `OTHER_FOOD_WORDS`（sauce / soup / pizza / salad…）：描述里有、商品名里没有 → 不要，退回通用食材那条路。对上的词一样多时，改取多余词最少的那条。代价：小票名省略了「sauce」的酱会对不上品牌，退回通用做法。上线后实测又补两处：蘑菇改配成了罐头「Mushrooms pieces & stems」→ 词表加 stem / canned / pickled / dried 等；Fairlife「2% milk」配成了没写脂肪含量的「Milk, ultra-filtered」（「2」是单字符被丢掉了）→「2%」整个算一个词，必须对上。缓存前缀换 v4。
- **修订 7（没对上品牌的包装商品也预填量，2026-12-28）**：修订 6 之后鲜蘑菇退回通用食材，模型又没给 amount，数量会是空的。模型没给全 amount + unit 时，用 `package_size` × 件数预填并标「估算」（按克记的液体按 1 ml ≈ 1 g）。
- **修订 8（辛拉面 / 豆腐规格 / 过期日，2026-12-28）**：① 辛拉面对不上：修订 6 的词表把方便面包装上的「NOODLE SOUP」当成了汤 → 商品是拉面时放行 soup；ramen / ramyun / noodle 算同一个词；提示词要求产品名写全（shin ramyun toomba）。② House Foods 豆腐配到 1190 g 的多盒装：品牌库的整包净重和模型估的一包规格差 2 倍以上 → 用估的、标估算。③ 加了 package_size 后模型常整张小票不给 shelf_life_days（本地 4 次里 3 次）→ 和 location 一起改成必填（非食物写 0）；同样的原因 names 也改成必填。④ 称重商品（「0.66 lb @ 1.29 USD/lb」）的量直接从原文读，不会被一包规格盖掉。缓存前缀 v5。
- **修订 9（要准确 + 核对页显示营养来源，2026-12-28，Logan：「要准确」）**：① 品牌商品的名字每个词都要对上（只说包装大小的词除外），取消 60% 覆盖率：辛拉面 Toomba 不再配成原味碗装，裹粉大虾不再配成椰子虾；代价是品牌命中率下降，对不上的走通用库 / AI 估算。② 没对上品牌和食材库的新食物，扫描时就查 USDA 通用库，核对页显示配到的记录名和热量。用新的 `lookup_strict`：取 50 条，名字每个词都要在描述里、排除加工品、优先生的；对不上就是 None，不像 `lookup` 直接拿第一条。确认时用同一个函数。③ `per100g` 改必填，对不上 USDA 时一定有 AI 估算（全 0 当作没估）。④ 库里没有的食物默认选中「新食物」（改掉修订前「没对上的等用户选」）。⑤ 数量优先用 `package_size`，模型的 amount 常填成「1 oz」；小票原文印了规格的不标估算。上线后实测「2% milk」配成淡炼乳、「beer」配成低度啤酒，已把 evaporated / condensed / light 等也排除；「beer」又配成 root beer → 描述以大类开头时，后面得有单独一段就是这种食物。菜谱生成仍用原来的 `lookup`。

### I29 — 核对页改新食物的名字、照包装填营养 ✅ 2026-12-28

- **背景**：USDA 没有的商品（如辛拉面 Toomba）只能用 AI 估算；最准的是包装上的营养表。Logan 同意加。
- **做法**：选中「新食物」时多一个「修改」，行内展开：名字 + 每份克数 + 热量 / 蛋白 / 碳水 / 脂肪。按包装的「每份」填，前端换算成每 100 g（液体 1 ml ≈ 1 g）；换算后热量超过 900、单项超过 100 或三项合计超过 110 g 就不让存，多半是每份克数填错。
- **优先级**：手填 > USDA > AI。`manual_nutrition=true` 时两个 USDA 库都不查，`nutrition_source` 留空（沿用「空 = 用户手填」），整包净重仍按 1 盒。没填的营养素存空（未知），不拿 AI 的数补。
- **同名**：自己已有同名且营养一样的就复用；营养不同就新建，不改旧食物，免得影响已有菜谱。
- **只改名字**：营养不变。确认时用 `usda_name`（改名前的英文名）查 USDA，和核对页显示的一致。认错了食物应该用「搜索」重选，或照包装填。
- 核对页的改动跟着存 sessionStorage，刷新不丢。没有迁移。
- **修订 1（连包按小包入库，2026-12-28，Logan：「辛拉面不应该是5包或者4包吗」）**：`package_size` 对连包 / 多瓶装写成「4 x 4.83 oz」，入库为「4 包」（饮料「12 瓶」），1 包 = 一小包的克数，存在 `default_unit` / `grams_per_unit`。小票没印个数时是 AI 按常见连包估的，标「估算」。再扫同一商品时，已有食材的单位和一小包大小差不多才按小包数预填；以前按整盒建的仍按盒。确认时如果复用了没有这个单位的食材，折成克入库。单独包装的新食物不变。
- **修订 2（没印规格的按价格反推，2026-12-28，Logan：「按照价格来」「以后所有的可以的话我想不确定的都这样」）**：只在识别提示词里要求看价格没用，小模型仍把 $8.99 的 Budweiser Cans 答成 12 罐。改成识别后再问一次模型（只发商品名和价格，不发图）：每个没印规格的商品有哪几种包装、各卖多少钱，由代码挑价格最接近的（`_price_packages` / `_pick_package`）。
  - 原来估的规格在选项里、常识价格差 25% 以内就不换，避免相近规格来回跳；最接近的也差 50% 以上说明价格不可信，不换。
  - 原文印了规格的、称重的不问。约 2 秒、每张约 1000 token，与查品牌库并行；每次最多等 6 秒、失败重试一次，还不行就用识别时估的。日志 `kind=receipt_sizes`，不占用户次数。
  - 价格是模型的常识，不是实时查的，仍标「估算」。3 x 25 fl oz 和 6 x 12 fl oz 的总量、价格几乎一样，光看价格分不出，提示词里写明了国产罐装啤酒 $9 = 3 大罐。
- 核对页「修改」可以改 1 盒 / 瓶 / 包多大。食物存过包装大小后，再扫时用连包总量 ÷ 存的大小算个数，以用户改过的规格为准。
- **修订 3（商品名，2026-12-29，Logan：「绿豆包装应该是豆芽，然后是（包装）」）**：中英文名是识别小票的模型一起给的，不查词典。之前它逐字翻译，现在要求结合部门标题和价格判断（蔬果区 $1.19 的 Mung Bean Package = 豆芽），中文用超市常用叫法，拿不准的口味名保留英文。原文带 Package / PKG 的，由代码在中文名后加「（包装）」，匹配食材库时用不带后缀的名字。USDA 查询把 sprouts 和 sprouted 当同一个词。另修：模型把「14 oz」豆腐写成 14 块时改按规格算。
- **修订 4（2027-01-02）**：编辑框预先填好现在的营养（按包装单位入库填一包的，按重量填每 100 克，同 I33）。原来留空、「留空就不改」，看起来像没有营养。没动过就不算手填，来源不变；清空也退回系统给的。

### I30 — 库存页显示食材营养，自己的食材可以改 ✅ 2026-12-29

- **背景**：营养存在食材上（`ingredients`），库存页只显示数量，Logan 扫完小票找不到营养。
- **显示**：卡片名字下一行热量 + 来源（USDA / AI 估算；手填的不标）；展开看蛋白 / 碳水 / 脂肪和现有总热量。数据随 `GET /inventory/reservations` 的 `ingredients[*].nutrition` 返回，不多一次请求。
- **修改**：`PUT /ingredients/{id}/nutrition`，照包装填「每多少克 + 营养」，后端换算成食材原来的基准。只能改自己建的；内置食材大家共用，403。按每 100 g 超过 900 千卡、或三大营养合计超过 110 g → 422。改后来源为空（用户手填），`nutrition_ref_fdc_id` 保留，再扫同一品牌商品还能认出来。
- **连带更新**：菜谱营养是缓存列（D6），同一事务里重算用到它的做法，再清该用户的每日汇总缓存。过去几天的汇总也会变：汇总读的是菜谱当前营养，原来的数字本来就是错的。
- 没有迁移。
- **修订 1（2026-12-29，Logan「让格式更好看然后去掉不重要的备注」）**：收起时只留名字、总量（右侧）、热量和过期日。预留 / 可用只在真有预留时显示；「≈ 克数」、来源标签、「营养未知」挪到展开后；只有一批时不编号，没有预留时不写「未预留」。三大营养改成四格。过期日写成「6月27日」，离今天超过 300 天才带年份。
- **修订 2（2026-12-31，Logan「不要点旁边那个笔来修改，直接点一下就蹦出一个页面来修改」）**：
  - 点批次整行弹出修改窗口，点自己食材的营养整块弹出改营养窗口；去掉笔、垃圾桶和「改营养」按钮，右侧小箭头表示可点。内置食材的营养不能改，没有箭头。预留行照旧打开那顿饭。
  - 删除移到批次弹窗底部，仍先确认。代价是多点一下；整行可点之后旁边再留垃圾桶更容易误删。
  - 触屏上打开这两个弹窗不聚焦输入框（`lib/dialogFocus.js`），免得键盘挡住过期日和储存区；鼠标设备照旧聚焦第一个输入框。
  - 备选（否决）：在行内直接改数字和日期，手机上太挤，也容易误改。

### I31 — 一次删掉一张卡片里的全部批次 ✅ 2026-12-31

- **问题**：清掉一个食材要逐批点开、逐批删（Logan「添加一个按钮，能直接删除整个食材的全部批次」）。
- **决定**：展开的卡片最下面加「全部删除」，确认一次后全删。确认框写明批数和总量，有预留时加一句「其中 X 已预留给餐次」。
- **范围 = 点开的这张卡片**（一个食材在一个储存区）：同一食材在别的储存区是另一张卡片，确认时看不到，所以不动。
- **接口**：`POST /inventory/batch-delete`，传具体的批次 id，不传「食材 + 储存区」：只删用户看到的那几批，刚入库、页面还没刷新出来的不会被带走；已用完的隐藏批次也不在里面，撤销完成餐次仍能退回（I1 / I15）。
- **要么全删要么都不删**：先加锁核对归属，有一个不存在或不是自己的就 404，一批都不删。
- **删除后**：和删单批一样不能恢复、不记流水；旧流水保留，手选记录跟着删，受影响的餐次显示缺口。没有迁移。
- **已知小差异（接受）**：页面打开后，别的设备刚好把某批用到 0 或挪到别的储存区，这批仍会被删（只核对归属，和删单批一样）；切回页面会自动刷新，窗口很小。
- **备选（否决）**：前端逐批调用现有删除接口，中途断网会只删一半；按钮放在收起的卡片上，滑动时容易误点。

### I32 — 小票按店认牌子，核对页能搜商品 ✅ 2026-12-31

- **背景**：Logan 扫 Target 小票，「GG SPICE」只认成「调味料」，营养还配成了白胡椒；番茄罐头配成了生的小番茄。
- **按店认牌子**：模型读店名（只有标志时按标志认），代码按店名套 `STORE_BRANDS`：Target 的 GG = Good & Gather。别的店里的 GG 不认。店名没读出来但商品行以 9 位编号开头，按 Target 算。
- **笼统的名字不乱配**：名字全由 `VAGUE_WORDS` 组成（spice、sauce…）→ 不查 USDA、不用 AI 估的营养、默认不入库，请用户搜索选一种。
- **搜商品**：`GET /receipts/products?q=&brand=` 查 USDA 品牌库，每个词都要对上；用户自己写了别的牌子才搜别的牌子。每一项都是「新食物草稿」，选中即带名字、营养、包装大小。中文先由 Gemini 翻成英文（缓存 30 天，每人每天最多 100 次）。
- **每个词前加 `+`**：线上实测 Good & Gather 有 2607 条，不加时搜大蒜粉排出来的是芝士和火腿。
- **店牌调料多半没收录**：线上实测 Good & Gather 的调料只有辣椒粉、taco 调料等几种。所以再给一条「牌子 + 输入的名字」，营养用通用库的同名调料，标「通用营养」，没有同名商品时排第一。
- **0 千卡的调料**：包装按半克一份标营养，四舍五入成 0。这种改用通用库同名调料的营养，来源记 USDA。
- 顺带：「罐头」的英文补上 canned；「tomatoes」不再优先配小番茄。
- **做不到**：小票没印是哪种调料时只能由用户选。Target 编号没找到官方的公开查询。以后可以加扫条形码。
- 没有迁移。

### I33 — 营养按食品单位显示 ✅ 2026-12-31

- **问题**：库存写「4 包」，营养却写「430 千卡/100 克」，用户得自己换算。
- **决定**：按包、盒、瓶、个这类单位入库的，显示每 1 个单位的营养（589 千卡/包），展开写明一包多少克。按重量、容量单位（克、盎司、磅、毫升…）入库的仍按原来的基准量（多数是每 100 克），「每克 0.3 千卡」没法看。
- **单位跟着 I22 走**：库存页用最近一次入库的单位；加库存列表还没有入库单位，用食材自带的展示单位；小票核对页用这一行选的单位。
- **改营养弹窗**按 1 个单位预填，也可以改成包装上写的一份。什么都没改就点保存时不发请求，避免换算过的数写回去、来源变成「手填」。
- **只改显示**：数据库仍按基准量存，菜谱和每日汇总不变。没选「改成按单位存」：换个单位入库就要改数据，还要迁移。
- **局限**：单位大小是估算的时，每包的营养也跟着有误差。
- 没有迁移。
- **修订 1（2026-12-31）**：删掉展开后的「现有 410.7 克，约 1766 千卡」。数量在卡片右上角已经写了「3 包」，这行重复。`totalKcal` 保留，以后可能用到。

### I34 — 入库后也能改食材名字 ✅ 2026-12-31

- **问题**：USDA 的商品名又长又是英文。小票核对页能改名，入库后就没地方改，只能删掉重来。
- **决定**：库存页营养那块的弹窗改成「修改食材」，加一栏名称；`PATCH /ingredients/{id}`。只能改自己建的，内置食材大家共用，不能改（403）。小票页的「修改」改叫「改名 / 营养」。
- **只改当前语言看到的那个名字**：其他语言的译名留着，再扫小票时还能靠英文名认出来，英文界面也不受影响。看到的就是规范名（没有译名，或两者相同）时，规范名一起改，不留旧名字。
- **没选**：把所有语言的名字都换成新的（下次扫小票认不出来，会重复建食材）。
- **菜谱、采购清单不用动**：它们存的是食材 id，名字每次现查。
- **局限**：没有译名的食材改名后，旧名字就没有了，扫小票可能认不出来；留给个人别名记忆解决。
- 没有迁移。

### I35 — 一张小票可以传几张图 ✅ 2027-01-01

- **问题**：Weee 这类订单很长，一屏截不下；原来一次只能传一张图。
- **决定**：`POST /receipts/parse` 的 `file` 字段可以重复，最多 6 张、共 14 MB（Gemini 单次请求 20 MB，base64 会变大 1/3）。几张图放进**同一次**模型调用，说明是同一张小票、会重叠、顺序可能乱，重叠的商品只列一次。每天的次数只算 1 次。
- **没选**：每张单独读再合并。重叠的商品靠名字和价格分不清是重复还是买了两次，还要多花几倍次数。
- **漏截一段**：各行加起来和合计对不上，核对页照旧提醒（实测少传一张会提醒）。
- **件数**：实测「数量: 2」常读成 1。`unit_price`、`quantity` 改成必填（小模型会省掉可选字段），代码用「单价 × n = 金额」改正。散装的（单价是每磅的）和连包（单价可能是每小瓶的）不改。
- **以原文为准**：原文印了「16 盎司」、模型写「2 x 16 oz」且件数也是 2 → 按一包 16 盎司；中文商品被换成别的中文牌子（思念 → 湾仔码头）→ 不要这个牌子。包装规格认中文单位。
- **店名和日期**：图上看不到就留空，不猜；状态栏的日期不算购买日期。
- **不做**：用相机直接拍时一次只有一张，这是系统选择器的限制；长纸质小票先拍好，再从相册多选。
- 没有迁移。

---

## I18N 系列 — 国际化决策（Week 12）

> 编号用 `I18N-n`，不接 I 系列的 I18 / I19（避免与 "i18n" 混淆）。

### I18N-1 — 前端双语：key-based 翻译，UI 文案与用户数据分开 ✅ Week 12 实现（补记）

- react-i18next + `en.json` / `zh.json`，默认英文，语言存 `localStorage(mf_lang)`；单位只改显示标签（存储值不动）；日期走 `toLocaleDateString`
- **边界**：UI 文案翻译；用户自建食材名、AI 生成正文保持创建语言（不做机器翻译）。系统自带的数据（错误信息、内置食材）由 I18N-2 / I18N-3 处理
- 详细过程见 PROGRESS §4

### I18N-2 — 后端错误：结构化错误码，前端翻译 ✅ 2026-09-25 决策（第 2 批）· 2026-12-12 重新实现

- **问题**：后端 37 处 `HTTPException` 写死文案（中文为主，手选批次 / 认证几处英文），AI 相关的 400 还把 `str(e)` 原样透传；前端 35 处 `e.message` 原样显示 → 英文界面冒中文、中文界面冒英文
- **方案**：`AppError(status, code, message, **params)`（继承 `HTTPException`，`app/core/errors.py`），响应
  `{"detail": {"code": "meal_plan.not_found", "message": "Meal plan 12 not found", "params": {"id": 12}}}`
  - `message` 统一写英文：前端缺翻译时的兜底，也是日志 / curl 里看到的文案
  - 前端只改 `api.js` 一处（`lib/apiErrors.js`）：`t('errors.<code>', params)`，缺翻译退回 `message`；35 个调用点不动
  - 参数按语言加工后再插值：食材名走 I18N-3（参数附带 `name_i18n`）、字段名 → 表单标签、单位 → 单位标签、列表用本语言写法（`Intl.ListFormat`，en「a, b, and c」/ zh「a、b和c」）
  - Pydantic 422 保持 FastAPI 原格式（数组），前端统一显示「输入不合法：字段」
  - `ApiError` 增加 `code` / `params`，需要分支的地方按错误码判断（比按状态码精确：同是 400 可能是不同原因）。两个 AI 弹窗已改按码分支；`EmptyRecipeCatalogError` 带码区分「无可用菜谱」与「库存无食材」
  - 认证 401（验签失败 / azp 不符）也给码 —— WSL 时钟漂移时用户看到的就是 `auth.invalid_token`
- **契约保障**：`ERROR_CODES` 唯一登记处（未登记的码构造时直接报错）；`tests/test_error_codes.py` 核对 ①每个码在 en / zh 都有翻译 ②源码里写的码都已登记、登记的码都有人用（静态扫描，覆盖没被测试走到的分支）③两份 locale 键集合完全一致
- **params 经 `jsonable_encoder`**：FastAPI 的 HTTPException 处理器直接 json 序列化 detail，Decimal / date 参数不转会让错误响应变 500
- **备选（否决）**：后端读 `Accept-Language` 服务端翻译 —— 翻译分成前端 json + 后端 .po 两套、易不同步；后端变得与语言相关（缓存 key 也可能要按语言拆）
- **扩展性**：加一种语言 = 加一份 locale 文件，后端零改动；加一个错误 = 登记码 + 两份翻译（测试会逼着补齐）
- **规模**：32 个码、38 个 `AppError` 抛出点
- **未覆盖（接受）**：FastAPI 自带的 403 `Not authenticated`（请求没带 token）、404 `Not Found`（路由不存在）仍是英文字符串 —— 正常使用不会出现。**2026-12-14 由 I18N-4 补上**

### I18N-3 — 食材多语言名：`name_i18n` JSONB ✅ 2026-09-25 决策（第 2 批）· 2026-12-12 重新实现

- **问题**：15 个内置种子食材只有一个名字，换界面语言不跟着变
- **方案**：`ingredients.name_i18n JSONB NOT NULL DEFAULT '{}'`（CHECK 必须是对象），`{"en": "Chicken breast (raw)", "zh": "鸡胸肉（生）"}`
  - `name` 仍是**规范名**（唯一必填；用户 / AI 新建的食材只有它，`name_i18n` 为 `{}`）
  - **显示**：接口同时给 `name` 和 `name_i18n`，前端 `lib/localName.js` 按「精确语言码 → 基础语言码 → 规范名」挑；后端不认语言（与 I18N-2 同一思路）。所有带食材名的响应都补了译名（食材列表、库存列表、预留视图、菜谱详情、推荐、采购清单 / 缺口预览、退回失败提示、错误参数）
  - **搜索**：规范名或任一译名前缀匹配（中文界面搜「鸡胸」能找到英文规范名的种子）；LIKE 通配符转义（搜「2%」不再匹配一切）
  - **排序**：`/ingredients?sort=name&lang=zh` 按该语言的译名排（基础语言码兜底），没译名的按规范名；`lang` 有格式校验
  - **AI**：新食材去重同时比对译名（规范名命中优先）；排餐 grounding 的食材名按生成语言给（中文生成时 AI 看到中文名）
  - **种子**：manifest 加 `name_zh` 列（`name` 列是英文规范名，`name_<语言码>` 列自动进 `name_i18n`，加语言 = 加一列）；迁移 `c2d8f4a61b93` 按 `usda_fdc_id` 回填，数据写死在迁移里（已发布迁移必须可重放），测试核对迁移数据与 manifest 一致
- **为什么 JSONB 而不是 `name_zh` 列 / 前端字典**：
  - `name_zh` 列：每加一种语言要一次迁移
  - 前端字典（按 fdc_id 映射）：零迁移，但搜索、AI 都用不上中文名
  - JSONB：加语言不改表；搜索 / AI / 排序都能用；代价是译名搜索不走 B-tree 索引（见技术债 #21）
- **不动现有数据**：迁移只加列 + 回填译名，不改任何行的 `name`（线上内置食材的 `name` 是什么都不影响显示）；回滚 = downgrade 删列
- **分类名**：`category` 是英文代码（protein / grain …），前端目前不显示，不需要双语；以后显示时走 UI 翻译 key，不进数据

### I18N-4 — 框架报错也走错误码：全局 HTTPException 处理器 ✅ 2026-12-14（BACKLOG F12）

- **问题**：I18N-2 只覆盖了自己抛的 `AppError`。FastAPI / Starlette 自己抛的报错 `detail` 仍是英文字符串，前端没法按语言翻译：没带 token 时 401 `Not authenticated`、路由不存在 404 `Not Found`、HTTP 方法不对 405 `Method Not Allowed`。（I18N-2 当时记的是「403 Not authenticated」；新版 FastAPI 的 `HTTPBearer` 缺 token 返回 401 + `WWW-Authenticate: Bearer`，现锁定 0.141 已是如此）
- **决定**：`app/core/error_handlers.py` 在 Starlette 的 `HTTPException` 上注册一个全局处理器（`main.py` 调 `install_error_handlers(app)`）：
  - `detail` 已是 `{code, ...}`（`AppError`）→ 交回 FastAPI 默认处理器，行为不变
  - `detail` 是字符串 → 按状态码套码：401 `auth.not_authenticated`、404 `http.not_found`、405 `http.method_not_allowed`，其余 `http.error`（params 带 `status`）；原英文串留作 `message` 兜底
  - 原响应头保留（401 的 `WWW-Authenticate`、405 的 `Allow`）
  - 注册在 Starlette 的基类上，因为路由 404 / 405 由 Starlette 抛，不是 FastAPI 的子类
- **备选（否决）**：只给 `HTTPBearer` 写子类改 401 —— 改动更小，但 404 / 405 照旧是英文串，只修一半
- **刻意不动**：
  - 422 校验错误：沿用 I18N-2 的决定，保持 FastAPI 原格式（数组），前端已单独处理
  - 500 未捕获异常：Starlette 的 `ServerErrorMiddleware` 在 CORS 中间件外层，返回的纯文本没有 CORS 头，浏览器读不到响应体，只看到网络错误。要修得把异常拦在 CORS 里面，另开一条处理。**2026-12-14 由 I18N-6 补上**
- **契约**：码仍登记在 `ERROR_CODES`，en / zh 翻译齐全；契约测试的静态扫描补了映射表写法，新码同样受「登记 ↔ 使用 ↔ 翻译」三向检查
- **规模**：错误码 32 → 36；前端 `parseApiError` 不用改（字符串分支保留作最后兜底，如代理层返回的非 JSON 错误）

---

### I18N-5 — 中文按拼音排序：ICU 排序规则 `zh_pinyin` ✅ 2026-12-14（BACKLOG F9，技术债 #22）

- **问题**：`sort=name&lang=zh` 按库的默认排序规则排（线上 / 本地都是 `C.UTF-8`，即 Unicode 码位序），中文顺序是乱的：八角、牛肉、米饭、苹果、藕、西兰花、豆腐、香蕉、鸡蛋。中文用户一眼就能看出不对
- **前提核实**：Neon 2023-02 起支持 ICU（可 `CREATE COLLATION ... provider = icu`）；本地 / CI 的 `postgres:16-alpine` 与云端 PG16 均带 ICU。实测 ICU `locale = 'zh'` 排出：八角、豆腐、鸡蛋、米饭、牛肉、藕、苹果、西兰花、香蕉 = 拼音序
- **决定**：
  - 迁移 `e6b2d9a4c815` 建 `CREATE COLLATION zh_pinyin (provider = icu, locale = 'zh')`；**自建固定名字**而不是用系统预置的 `"zh-x-icu"`：预置列表取决于 initdb 时的 ICU 版本，自建的三处一致、可干净回滚
  - `localized_sort_key`：基础语言码为 `zh` 时排序键加 `COLLATE zh_pinyin`（语言 → 排序规则的映射表 `SORT_COLLATIONS`，以后加日文等只要加一项 + 一条迁移）；英文及其他语言不变
  - 测试库走 `create_all`，所以 `Ingredient` 表的 `before_create` 也建同一个 collation（和 pg_trgm 扩展一样的做法）
  - 与 pg_trgm 搜索（D-P6）兼容：带搜索词时仍先按匹配度排，同档内才按名字
- **备选（否决）**：存一列拼音排序键（pypinyin 计算）—— 不依赖数据库，但要回填、每次写名字都要维护，还要处理多音字（「重庆」「长豆角」），代码多且会排错
- **刻意不做**：
  - 不建表达式索引：只在可见食材上排序（量小，见技术债 #25）；也就不怕 ICU 大版本升级后排序规则变化导致索引需要重建（最坏只是顺序微调）
  - 没有中文名的食材按英文规范名排，落在中文之后（ICU 中文规则里拉丁字母在汉字后），对中文界面可接受
- **规模**：迁移 1 条（只建 collation，不动表和数据）；测试 313 → 314（新测试用码位序与拼音序相反的词，去掉 collation 时会失败）

---

### I18N-6 — 未捕获异常也可读：CORS 内层兜底中间件 + `server.internal_error` ✅ 2026-12-14（BACKLOG F13）

- **问题**：路由里漏出来的异常由 Starlette 的 `ServerErrorMiddleware` 处理，它**永远在最外层**（CORS 外面），返回纯文本 `Internal Server Error` 且没有 CORS 头。浏览器直接丢掉响应体，前端只拿到 `TypeError`（Chrome「Failed to fetch」、Safari「Load failed」），用户分不清是自己断网还是服务器出错，也没有任何线索可以报给开发者
- **决定**：
  - `app/core/error_handlers.py` 新增纯 ASGI 中间件 `UnhandledErrorMiddleware`，由 `install_error_handlers` 在 `CORSMiddleware` **之前** add（后 add 的在外层），所以它落在 CORS 内层，返回的 500 照常带 CORS 头
  - 接住异常后：生成 8 位 `request_id`，`logger.exception` 记方法、路径和完整堆栈；返回 500 `{detail: {code: "server.internal_error", message: "Internal server error", params: {request_id}}}`
  - 前端翻译为「服务器出错了，请稍后再试（错误编号 xxxx）」：用户截图里带编号，到 Fly 日志里一搜就能定位到那条堆栈
  - `message` 只放通用英文，**不回传异常原文**（避免把 SQL、路径等内部信息漏给客户端）
  - 响应已经开始发送（流式接口中途出错）时不改写，原样抛给外层：头已发出，再发一个 500 会破坏 ASGI 协议
  - 顺带：前端 `api.js` 在 `fetch` 本身失败（真的断网 / 服务器不可达）时，抛 `ApiError(status 0)`，文案为 `common.networkError`「无法连接服务器，请检查网络后重试」；`AbortError` 原样抛出
- **备选（否决）**：
  - 给 `Exception` 注册 exception handler：Starlette 会把它挂到最外层的 `ServerErrorMiddleware` 上，仍在 CORS 外面，得手动复算 CORS 头（白名单、credentials），迟早与 `CORSMiddleware` 配置不一致
  - `BaseHTTPMiddleware` 写法：会包装请求 / 响应流，对以后的流式接口（AI SSE）不友好；纯 ASGI 更轻
- **规模**：错误码 36 → 37；en / zh 各 +2 条文案；测试 314 → 316（500 带 CORS 头 + request_id 与日志对得上 + 不泄露原文；流式中途出错不改写）
- **验证**：真实 uvicorn 下故意抛异常，修复前 `text/plain` 无 CORS 头；修复后 `application/json` + `access-control-allow-origin`，日志首行 `Unhandled error request_id=… GET /…` 后接完整堆栈

---

## D-AI 系列 — AI 生成决策（Week 7+）

### D-AI1 — AI 菜谱生成：grounding + 结构化输出 ✅ Week 7 实现

- **场景（第一版）**：从用户库存生成菜谱（"我冰箱里这些能做啥"）
- **grounding（防幻觉，核心）**：把用户库存食材清单（id + 名字）喂进 prompt，
  要求 AI 只能用清单内的 `ingredient_id` 引用，不得自造食材
  → **软约束（prompt）+ 硬校验（代码 `_validate` 逐个 id 查是否在清单内）双层防幻觉**
  → 即便 AI 幻觉出清单外 id，代码拦截、判失败、不写脏数据
- **结构化输出**：用 tool use / function calling（`save_recipe` 工具，schema = 菜谱结构），
  强制 AI 按结构返回，避免解析自由文本的脆弱性
- **输入方式**：结构化选项（免费，前端拼 prompt）+ 一句自由文本（便宜）+ **单次生成**
  → 不做多轮聊天（省 token；2026-12-29 起由 D-AI13 修订：先开放给用户自己的 AI，App 内聊天随后做）；食材清单**限量**（库存 or 精选常用，只给 id/name 省 input token）
- **落库**：`source='ai_generated'`、`visibility='private'`、归属当前用户；复用 recipe 创建逻辑
  + `compute_variant_nutrition` 聚合营养（不信 AI 自报营养）

### D-AI2 — 失败也记日志 + 两段事务 ✅ Week 7 实现

- `ai_generation_logs` 表：user/kind/status/model/prompt/raw_response/token(输入输出分开)/
  error_message/created_recipe_id/created_at。`kind` 预留 meal_plan（Week 8 复用）
- **成功/失败都记**：失败的调用最需要留痕（debug 幻觉/超时/模型下线）
- **事务策略**：校验先于持久化 → 失败时尚未建任何菜谱行 → 无需回滚，只独立提交 failed 日志；
  成功时菜谱 + 日志同事务提交，两向 FK 互链（recipe.ai_generation_log_id ↔ log.created_recipe_id）
- **价值实证**：真出 502 时（模型下线），error_message 精确记下 404 原因，一眼定位

### D-AI3 — 供应商：Anthropic → Gemini，adapter 层可切换 ✅ Week 7 实现

- **选型**：起步 Anthropic（tool use 强），后因成本改用 **Google Gemini 免费层**
  （永久免费、Flash-Lite 1000 次/天，够 MVP + 30-50 用户）
- **⚠️ Gemini 坑**：一旦开启 billing，该项目免费层立即消失（每 token 计费）；配额可能被砍；
  免费层数据用于改进 Google 产品（菜谱不敏感，可接受）
- **adapter 层实证**：从 Anthropic 切到 Gemini **只改 `app/ai/client.py` 一个文件 + 配置**，
  `services.py`/端点/49 个测试**零改动全过** → LLM 供应商可插拔，业务不锁定单一厂商
- **模型串号配置化**：`GEMINI_MODEL` 放 settings/.env。`gemini-2.5-flash` 对新用户下线返 404，
  改 `.env` 一行换 `gemini-3.1-flash-lite` 即修复 → **模型会下线，串号绝不硬编码**

### D-AI4 — AI 周计划：从已有菜谱排布 ✅ Week 8 实现

- **第一版**：AI 从用户【可见菜谱的做法(variant)】里挑选, 排布成 N 天计划(默认 7 天午晚餐)
  —— 不生成新菜谱(生成 Week 7 已会, 后续叠加)
- **grounding**：喂"可用做法清单(variant_id + 菜名 + 主料)", AI 只能挑清单内 variant;
  `_validate_plan` 硬校验 variant_id 在清单内 + day_offset 合法 + meal_type 合法(三重防幻觉)
- **落库**：复用 meal_plans/meal_plan_entries, plan_type='ai_generated';
  `ai_generation_logs.kind='meal_plan'`(Week 7 预留字段用上);meal_plans.ai_generation_log_id 补 FK
- **client 泛化**：抽通用 `_call_tool`, recipe 生成与 plan 生成共用调用核 —— 加新 AI 功能
  只需新 tool schema + 瘦包装, 不改调用逻辑(开闭原则)
- **愿景**：第二版"已有不足时 AI 生成新菜谱补齐"(catalog 不够时调 generate_recipe, 主流程不变)

### D-AI-愿景 — 生成来源演进（第二版已实现，第三版部分实现）

食材清单来源可替换，主流程（拼 prompt→调 AI→校验→落库→记日志）不变：

1. **第一版（已实现）**：从库存生成 —— grounding=库存
2. **第二版**：从库存 + 全库按要求选 —— grounding=更大清单（换"取清单"那一步）
3. **第三版**：网络/知识热门菜谱 —— 放开 grounding + AI 联网 + I11(c) 自动建私有食材
   （突破"只能用给定食材"前提，与 I11 公开菜谱愿景勾连）

**进度（2026-09-21）**：第二版已由 D-AI6 实现（grounding 从「已有菜谱」扩到「全部可见食材 palette」，并可现编）；
第三版的「自动建私有食材」部分也已实现（按名去重后新建 `ai_generated` 私有食材），联网部分未做（见 BACKLOG E2）。
**2026-12-14**：单菜谱也接入第二版（D-AI9：`ingredient_source='any'`）。

### D-AI5 — AI 周计划：草稿 → 预览 → 确认入库 ✅ Week 12 实现

- **拆成两个端点**：`POST /meal-plans/generate` 只返回草稿（除 AI 成功日志外不写库）；
  `POST /meal-plans/generate/commit` 才把条目追加进目标计划（`target_plan_id=None` → 新建 `ai_generated` 计划）
- **理由**：AI 输出总有不想要的条目；先落库再让用户删是「写完再撤销」，数据里会留下临时状态。
  草稿模式下 AI 的错误在入库前就能被用户拦下，数据库只存用户认可的结果
- **代价**：草稿存在前端内存，刷新 / 离开页面就丢 —— 这是**有意为之**（离开即放弃，不留孤儿草稿）；
  commit 时后端必须**重新校验**（variant 可见性、新菜谱字段），不能信任前端回传的草稿
- **食材来源**：`ingredient_source='inventory'` 时 catalog / palette 只限库存食材，排不满就少排，**不硬凑**
- **预览 UI（D-F 延伸）**：草稿以闪烁的绿色虚线卡片直接铺进周/天视图（而非单独列表），只能删；目标计划在生成前选好
- **语言**：前端把界面语言传给 `/generate`，prompt 要求所有生成文字用该语言

### D-AI6 — AI 现编新菜谱 / 新食材：palette grounding + 按名去重 ✅ Week 12 实现

- **混用**：`recipe_source='new'` 时，每个条目可以是已有 `recipe_variant_id`，也可以是完整的 `new_recipe`
  （名、菜系、做法、配料 `[{ingredient_id | new_name, amount, per100g?}]`）；新菜谱**只在 commit 时入库**
- **营养准确性的三层策略**（核心 trade-off，简历素材）：
  1. **Grounding**：给 AI 一份可用食材 palette（id + 名 + 规范单位，上限 80），AI 优先按 id 引用 → 直接用库里的准确营养（多来自 USDA）
  2. **按名去重**：AI 给的 `new_name` 在 commit 时按规范化名（小写 + 折叠空白）匹配全局或本人私有食材，命中就复用，**以库为准，不用 AI 估的数**
  3. **AI 估算兜底**：只有真正查不到的食材才用 AI 估的每 100g 营养新建（`source='ai_generated'`，私有，克本位）
- **备选方案（否决）**：生成时联网搜营养 —— 每个食材多一次搜索调用，贵且慢，结果质量不稳定；
  改用免费的 USDA FoodData Central API 按名查更合适，推迟到 Phase 2（BACKLOG E2）
- **多单位（推迟）**：AI 复用已有食材时沿用它的规范单位（允许 0.8 碗这类小数），不为同一食材新增第二套单位数据 ——
  那需要 unit_options 表（原 D4 推迟项，BACKLOG E1）
- **校验**：`_validate_plan` 对新菜谱检查名 / 做法 / 配料非空，每行要么 `ingredient_id` 在 palette 内、要么有 `new_name`，且 `amount > 0`
- **未做**：去重命中后与 AI 估算差距过大时换食材 / 换菜（BACKLOG B4.4）
- **无 schema 变更**：`source` 是 `String(20)` 无约束，`ai_generated` 直接可用，不需要迁移

### D-AI7 — 生成语言跟随界面语言 ✅ 2026-12-13（BACKLOG F11；新食材名见 D-AI8）

- **问题**：`/recipes/generate` 没有语言参数，给 AI 的库存清单用英文规范名、提示词又是中文，输出语言不固定；做法名写死「AI 生成」，英文界面也显示中文。
- **做法**：
  1. 单菜谱请求加可选 `language`（与周计划同一字段，前端传界面语言 `zh` / `en`）；不传 = 旧行为。
  2. grounding 清单的食材名按同一语言挑（`local_name`，与周计划 palette 一致），AI 不会照抄英文名。
  3. 提示词写可读语言名（`简体中文` / `English`）而非代码；`zh-CN` 退到 `zh`，不认识的代码原样给。单菜谱和周计划共用 `language_instruction()`，加语言只需加一行映射。
  4. AI 单菜谱的做法名改为中英通用的「AI」（周计划现编本来就是「AI」）。已有的「AI 生成」旧数据不迁移（仅测试数据）。
- **trade-off**：语言放在请求里而不是存到用户资料 —— 界面语言本来就在前端 localStorage，存后端要多一列 + 同步逻辑；生成是一次性动作，跟随「点按钮那一刻」的界面语言最符合直觉。
- **不做**：检测 AI 是否真的用了要求的语言。没遵守时显示效果与不传语言相同，不会更差。

### D-AI8 — AI 新建食材带中英名 ✅ 2026-12-13（BACKLOG F10，技术债 #23）

- **问题**：周计划现编时 AI 新建的食材 `name_i18n` 为空，系统不知道名字是哪种语言；中文界面建的「小白菜」在英文界面也只能显示中文，英文生成的「Bok choy」又会被当成新食材再建一份。
- **选项**：A 只记生成语言 `{lang: name}`（BACKLOG 原方案，改动最小，但用户看不到变化）；**B（Logan 选定）** AI 在同一次结构化输出里顺带给出 en + zh 两个名字。
- **做法**：
  1. `save_meal_plan` 工具的新食材行加可选 `names: {en, zh}`，提示词要求新建食材时给出两种名字。
  2. 草稿返回生成时的 `language`，前端确认时原样带回（不用确认那一刻的界面语言，避免中途切换语言记错）。
  3. 建食材时 `name_i18n` = AI 给的译名 + `{生成语言: new_name}`（生成语言那项以 new_name 为准，与规范名一致）；AI 没给译名时退回 A；旧客户端不带语言时保持 `{}`。规范名 `name` 仍是生成语言的名字。
  4. 去重时所有名字都参与：任一名字等于已有食材的规范名或任一译名即复用；`new_name` 命中规范名仍最优先。
  5. `names` 清洗而非拒绝：语言码 ≤ 10、名字 1–100 字符、最多 8 种，不合规的项直接丢掉 —— 草稿响应也经过这个模型，报错会变成 500。
- **trade-off**：零额外 AI 调用，只多几十个输出 token；代价是译名由 AI 给，可能不够地道 —— 但只影响用户自己的私有食材，且用户能看到、以后可改。
- **不做**：命中旧食材时回填缺的译名（会改动已有数据，留到有食材编辑功能时一起考虑）；检测 AI 给的名字是否真是对应语言。

### D-AI9 — 单菜谱生成支持「不限库存」，与周计划现编统一路径 ✅ 2026-12-14（修订 D-AI1 的「只能用库存」）

- **问题**：单菜谱只能从库存生成，库存为空直接报错 —— 新用户第一次点「AI 生成」就失败（Logan 在 iPad 验证 F11 时发现）。
- **做法**：
  1. 请求加 `ingredient_source`：`any`（不限）/ `inventory`（只用库存）。API 默认 `inventory`（旧客户端行为不变），前端弹窗默认「不限」。
  2. 两种模式都改用周计划现编那套：grounding = 带单位的 palette（`_ingredient_palette`，只用库存时限定库存食材），配料行 = 共用的 `INGREDIENT_LINE_SCHEMA`（`ingredient_id` + 该食材单位下的用量，或 `new_name` + `names` + `per100g`），落库 = 共用的 `build_ai_recipe`（去重、新食材中英名、按单位换算）。
  3. 只用库存：不允许 `new_name`，引用库存外的 id 也拒绝（与旧语义一致）。不限：清单里没有的可新建。
  4. 校验拆出 `_validate_lines`，单菜谱与周计划共用；生成后仍直接保存，AI 日志与菜谱互链保留。
- **顺带修复**：BACKLOG F1 的单菜谱部分 —— 旧工具只有 `amount_grams`，「块」本位食材给 200 会存成 200 块；现在用量按食材自己的单位给。
- **trade-off**：选「统一路径」而不是只在旧路径上加开关 —— 改动更大、旧的只用库存路径也换了实现，但两种 AI 生成以后只需维护一套 grounding / 校验 / 落库；旧测试全部保留（AI 假输出从 `amount_grams` 改为 `amount`）。palette 上限 80 条，只用库存时库存超过 80 种会截断（按规范名排序，结果稳定）。
- **否决**：前端检测库存为空时自动切到「不限」—— 用户选了「只用库存」时不该被悄悄改掉，改为在报错文案里提示切换。

### D-AI10 — AI 新食材查重只复用按克计量的食材 ✅ 2026-12-14（BACKLOG F1 剩余部分）

- **问题**：AI 新建食材（`new_name`）的用量按克给。查重命中用户自建的「块」本位食材时，落库按该食材的单位解释，200 克变成 200 块，营养放大上百倍。D-AI9 之后单菜谱「不限」和周计划共用 `build_ai_recipe`，两边都受影响。
- **做法**：`_dedupe_or_create_ingredient` 只在规范单位为克（`coalesce(nutrition_basis_unit, 'g') = 'g'`）的食材里查重；只命中「块 / 个」等单位本位食材时，按克新建一个私有食材。
- **trade-off**：极少数情况下会出现同名的两个食材（一个按块、一个按克）。触发条件本来就少：palette 把用户自建食材排在最前面并标出单位，AI 通常直接用 id 引用；只有 AI 忽略清单、或清单超过 80 条被截断时才会走到这里。同名并存后，下次查重会复用按克的那个，不会继续增多。
- **否决**：① 拒绝并报错让 AI 重来 —— 用户看到「AI 暂时不可用」，更差；② 按块强行换算 —— 一块多少克未知，换出来的数是编的。
- **修订（2026-12-14，E1 / D-E1）**：「块」本位食材只要有 `g` 这个单位（内置的，或当前用户自己加的换算），一块多少克就已知了，查重也复用它，用量 200 g 经换算存成 4 块。热量差距检查（D-AI12）按这个换算折成每 100 g 再比。没有 g 换算的照旧按克新建；别人的私人换算不算。

### D-AI11 — AI 新食材的营养优先用 USDA 数据 ✅ 2026-12-14（BACKLOG E2）

- **问题**：AI 新建（查重没命中）的食材营养全靠 AI 估算，可能偏差很大。
- **做法**：
  1. 查重没命中时，用英文名（F10 的 `names.en`，或本身就是英文的 `new_name`；只有中文名时不查）搜 USDA FoodData Central，只搜 Foundation + SR Legacy（与内置种子同源），取第一条；热量按种子脚本同一优先级取（1008 → 2048 → 2047）。
  2. 查到的 FDC 编号正好是内置种子（`usda_fdc_id`）或自己之前建过的食材（`nutrition_ref_fdc_id`）→ 直接复用，跨语言、跨叫法也能对上；内置种子优先。
  3. 否则用 USDA 营养新建私有食材，`nutrition_source='usda'` + `nutrition_ref_fdc_id`；查不到时照旧用 AI 估算，`nutrition_source='ai_estimate'`。
  4. 先查重再查 USDA：命中库里的食材（最常见）不花外部调用。一个菜谱里的多个新食材并行查。
  5. 降级：没配 `USDA_API_KEY`、超时 3 秒、网络或格式错误、搜不到 → 一律退回 AI 估算，生成不会失败。结果（包括「搜不到」）在 Redis 缓存 30 天，避开每小时 1000 次的限额；出错不缓存。
- **存法（Logan 选 A）**：存成私有食材 + 记来源，而不是加进公共库。按名字自动匹配难免出错，私有只影响一个人；新增两个可空列（迁移 `b8e1f4c2a7d3`，回填内置种子为 `usda`、已有 AI 食材为 `ai_estimate`）。私有食材不能占用 `usda_fdc_id`（内置种子的唯一键），所以另开 `nutrition_ref_fdc_id`。
- **trade-off**：只取第一条结果、不做相关性打分 —— 简单可解释；错配的风险留给 B4.4 的营养差距检查兜底。USDA 有缺项时保留 `None`，不拿 AI 估的数补（D2：0 ≠ 未知，也不混用来源）。
- **否决**：生成时让 AI 联网查（贵、慢、不稳定，D-AI6 已否决）；后台异步补数据（项目没有任务队列，为此引入一套基础设施不划算）。
- **界面（2026-12-14 补）**：菜谱详情配料、加库存选食材列表在食材名旁打标签 —— `usda` 用淡灰小字（内置食材大多是，避免满屏）、`ai_estimate` 用琥珀色（少数，提醒可能不准）、手填不显示；菜谱含 AI 估算配料时营养总计下加一行提示。提示文字放在 `title` 上（桌面悬停可见）；iPad 上靠这行总提示说明。

### D-AI12 — 查重命中但热量差太多：USDA 仲裁，不一致就不复用 ✅ 2026-12-14（BACKLOG B4.4）

- **问题**：按名字查重可能撞上「同名不同物」（如 AI 说的 cream 是 45 kcal 的奶油汤底，库里的 cream 是 340 kcal 的重奶油），复用后营养差好几倍。
- **判定「差太多」**：每 100 g 热量相差超过较大值的 50%，**并且**超过 60 kcal。两条都要：只看相对差，低热量蔬菜 13 vs 25 也会误判；只看绝对差，高热量食物 500 vs 560 也会误判。营养基准不是 100 g 的按克食材先换算到每 100 g；任一方热量未知就不判，照常复用。
- **流程**：命中且和 AI 估算差太多 → 查 USDA 仲裁（只在可疑时才查，不给每次命中加外部调用）：USDA 和库里一致 → AI 估错了，照常复用；USDA 也不支持或查不到 → 跳过这个候选，看下一个同名候选（最多 5 个），都不行就新建（有 USDA 用 USDA 营养，否则用 AI 估算）。
- **trade-off**：阈值是经验值，可能漏掉差 40% 的错配，也可能在 AI 估得离谱又没有 USDA 时多建一个同名食材 —— 后者只多一行私有数据，营养反而更接近 AI 认为的那种东西；下次查重会按热量找到它，不会越建越多。
- **不做**：让 AI 换菜重排（要多调一次 AI、改草稿交互）；把差距提示给用户（需要新的 UI，等真遇到再说）。

### D-AI13 — 用户自己的 AI 接入：只读 MCP 接口 ✅ 2026-12-29（修订 D-AI1「不做多轮聊天」）

- **需求**（Logan）：能聊天、有上下文；或者让用户接自己的 AI，我们只提供数据。第一版只读。
- **决定 1 —— 先做 MCP 接口，App 内聊天随后做**：用户在 Claude / ChatGPT 里连接 `/mcp`，登录授权后直接问自己的库存、营养、餐计划和菜谱。AI 费用由用户自己的账号承担，不占我们的 Gemini 额度，上下文也由对方管理。代价：设置有门槛，代替不了 App 内聊天。
- **决定 2 —— 工具和协议分开**：查询在 `app/assistant/tools.py`（纯函数，不认识 MCP 也不认识模型），`mcp_server.py` 只管登录和协议。App 内聊天以后直接复用同一套工具。
- **决定 3 —— 只读由三层保证**：
  1. 只注册 6 个查询工具，标 `readOnlyHint`（ChatGPT 对没标的工具每次都要用户确认）；
  2. 工具在 `SET TRANSACTION READ ONLY` 事务里跑，误写会被 Postgres 拒绝（事务级设置，PgBouncer 下安全）；
  3. 用户由 token 得出，不是工具参数，模型没法指定查谁的数据。
- **决定 4 —— 登录用 Clerk 当 OAuth 授权服务器，我们只验 token**：没带 token 回 401 并指向 `/.well-known/oauth-protected-resource/mcp`。OAuth token 和网页 session token 是同一把公钥签的，所以必须分开：MCP 只收 `typ=at+jwt` 且 `aud` = 本接口地址的；REST API 照旧靠 azp 白名单挡住 OAuth token。
- **决定 5 —— 无状态 HTTP**：不在内存里存会话，重新部署和多机都不影响已连接的用户。路由逐条挂到主应用，不用 `mount("/")`，否则未知路径的 404 会丢错误码（F12）。
- **决定 6 —— 两处口径和现有页面不同（现有页面不动）**：
  - 今日概览把没完成的餐也算已摄入；`get_nutrition_day` 分开给「已吃」和「计划未吃」，剩余量两种都算好，不让模型做减法。
  - 菜谱页的「能做的菜」把过期批次也算有货；`find_cookable_recipes` 不算（`recommend_recipes(usable_on=...)`，默认不传 = 原行为）。
- **决定 7 —— 饮食建议的规则写在服务器说明里**：先推荐简单现成的；补剂只用来补缺口，不推荐减肥药；家里的菜可以粗估但要标明；不低于用户的目标；涉及疾病让用户问医生。对方的 AI 不一定完全遵守，所以安全性靠决定 3，不靠提示词。
- **已知限制**：access token 是自包含的 JWT，用户在 Clerk 撤销授权后，已发出的 token 最多还能用到过期（Clerk 文档写 1 天）。只读数据可以接受；要立即失效就得改成不透明 token，每次多一次网络请求。没有单独限流（每次调用只有几条查询，不调 AI）。
- **修订（2026-12-30，Logan）**：不推广、线上关闭。让用户自己去连 AI 对用户更麻烦；App 内聊天先搁置（方案已出，没有动工）。代码保留，`MCP_RESOURCE_URL` 设为空，路由不存在。真实的 Clerk 授权流程没有测过，重新打开前要先测。
- **开关**：`MCP_RESOURCE_URL`（fly.toml），改成空 = 路由不存在。没有迁移，撤回直接 revert。
- **否决**：让用户把自己的 API key 填给我们（普通用户很少有，还要负责保管）；自己实现 OAuth 授权服务器（Clerk 已有）；手写 JSON-RPC 协议（版本更新快，用官方 `mcp` SDK）。
- **简历素材**：「把应用数据以 MCP 只读接口开放给第三方 AI：OAuth 资源服务器按 audience 和 token 类型隔离权限，Postgres 只读事务兜底，查询工具与协议解耦，供 App 内助手复用」。

---

## R 系列 — 菜谱内容决策

### D-R1 — 反向推荐：纯查询 + 宽松匹配 ✅ Week 8 实现

- **纯查询, 不用 AI**：库存能做哪些【已有可见菜谱做法】= 集合运算(菜谱所需食材 ⊆ 库存)
  —— 与 Week 7 "AI 从库存现编" 互补(一个找现成的, 一个 AI 编新的)
- **variant 级**：配料挂在 variant 上, 推的是"某菜谱的某做法", 最准
- **宽松匹配**：缺 ≤max_missing(默认 2)也推荐并列出缺啥; 缺太多过滤; 按缺料数升序
- **只看有没有(不看克数)**：第一版按食材种类匹配, 精确到克留进阶
- **无 N+1**：库存集合 1 查 + JOIN 拉全菜谱配料 1 查 + 内存聚合(对齐 compute_shortfall)
- `GET /recipes/recommendations?max_missing=2`(注册在 /{recipe_id} 前避免路由遮蔽)

### D-R2 — 菜谱同名策略：允许同名(A) + 引导用 variant(D, 暂不实现)

- **决策 A：允许同名**。菜谱天然会重名(每家的番茄炒蛋), 强行唯一(唯一约束)或
  自动改名("(2)" 后缀)都别扭 —— 菜谱是内容不是文件, 系统擅自改名体验差
- **"同一道菜的不同做法" = 同一菜谱的多个 variant**, 不是建两个菜谱(模型本意)
- **愿景 D(暂不实现, 记录意图)**：创建菜谱时若检测到同名, 提示用户
  "给现有菜谱『X』加一个新做法(variant), 还是确实建一个独立新菜谱?" —— 引导用 variant
- **关联**：与 I11 "AI 去重"、D-AI 愿景同类(内容去重/引导), 依赖创建流程交互提示,
  属产品成熟期
- **当前**：不拦截同名; recommend_recipes 如实推荐(recipe_id 不同即不同菜谱)
- **注**：现有两条同名 "Chicken rice bowl"(id 1/2)是 Week 2 测试误建的重复数据, 已清理

## P 系列 — 性能与缓存决策（Week 9）

### D-P1 — 每日营养汇总缓存：Cache-Aside + Redis ✅ Week 9 实现

- **问题**：`GET /daily-summary` 每次请求都聚合(查当天所有餐次 + 各 variant 营养 ×
  份数 + 查目标)。同一天数据不变时重复算是浪费, 用户多/数据大时成为热点。
- **Cache-Aside(旁路缓存)**：先查 Redis, 命中直接返回; 未命中才聚合, 算完写回 Redis。
  业务逻辑零改动, 只在端点头尾包一层。
- **key 设计**：`summary:{user_id}:{date}` —— 带 user_id(隔离+隐私)、date(按天)。
  **存与删用同一个 `summary_key()` 生成**, 避免拼错对不上删不掉。
- **TTL 兜底**：默认 1 小时过期 —— 即便主动失效漏了某处, 最坏也只旧 1 小时。

### D-P2 — 缓存失效策略：写操作精准失效 ✅ Week 9 实现

- **原则**：任何改变"某天营养"的写操作, 成功后主动删对应天的缓存 key, 下次请求重算。
- **覆盖的 6 个写操作 → 失效的天**：
  - quick-log / add-entry / complete-entry → 那餐的 `scheduled_date`(单天)
  - delete-entry → 被删餐日期(**删前记录**, 删后取不到)
  - generate(AI 周计划) / delete-plan → 计划覆盖的每一天(`_dates_in` 展开; delete 删前记范围)
- **难点(记录, 第一版未做)**：改一道 variant 的配料/营养 → 它被排进的**所有天**缓存都该失效,
  需反查"该 variant 被哪些天用了"。当前 variant 营养改动少 + TTL 兜底, 暂缓; 是下一步优化点。

### D-P3 — 优雅降级：缓存永不拖垮业务 ✅ Week 9 实现

- **Redis 是可丢的加速副本, 真相在 Postgres**。故 `cache.py` 所有操作 try/except 兜底:
  get 出错当未命中(退回查库)、set/delete 出错静默忽略。
- **效果**：Redis 挂了 → daily-summary 仍 200(退回聚合), 写操作仍成功(只是没删成缓存)。
  缓存是锦上添花, 绝不因它引入新崩溃点。

### D-P4 — 附带修复：路由遮蔽(FastAPI 静态 vs 动态) ✅ Week 9

- **bug**：`GET /daily-summary` 返回 422 "unable to parse 'daily-summary' as integer"
  —— 被先注册的 `GET /{plan_id}` 当成 plan_id。之前无数据未测到, 加缓存时才暴露。
- **修**：`/{plan_id}` → `/{plan_id:int}`(动态路由只匹配整数)+ 静态路径前置。双保险。
- **教训**：静态路由永远放动态路由前; 路径参数能加类型约束就加, 比纯靠顺序健壮。

### 测试(fakeredis, 不依赖真容器)

- 用 `fakeredis` + FastAPI `dependency_overrides[get_redis]` 注入假 redis(同 mock Gemini 思路)。
- 6 个测试: 路由不遮蔽 / 未命中存缓存 / 命中读缓存 / 写失效 / 失效后重算 / Redis 挂了降级。
- `cache_redis` fixture 暴露 api_client 用的同一假 redis 供断言; api_client 返回值不变(不破坏旧测试)。

### D-P5 — 性能基准：本地合成数据 + 进程内真实应用 ✅ 2026-12-13（第 3 批）

- **问题**：第 3 批要做性能优化，需要「改前 / 改后」能对比的数字，而且要能复现。
- **决定**：`scripts/bench/`（手动运行，不进 CI）。
  - `seed.py`：独立的 bench 库（库名必须带 bench，防误清空），固定随机种子生成 10 万双语食材 + 一个用户的菜谱 / 计划 / 库存 / 清单。
  - `run.py`：进程内跑真实 FastAPI 应用（httpx ASGITransport）+ 真实 Postgres / Redis；鉴权换成按 clerk id 查用户；14 个场景，参数照搬前端；预热 20 次 + 测 200 次，报 p50 / p95 / p99（最近秩法）；`--explain` 抓搜索端点实际发出的 SQL 跑 `EXPLAIN (ANALYZE, BUFFERS)`。
  - 结果追加到 `docs/BENCHMARKS.md`，原始 JSON 在 `docs/bench/`。
- **为什么不测生产**：生产只有 15 个食材，暴露不出数据量问题；免费机器 + 跨服务网络的抖动比优化本身还大；云端开发环境也访问不了 fly.dev。
- **代价（如实写进简历）**：数字是「10 万食材数据集下的服务端处理时间」，不含网络和 Clerk 验签；本地 asyncpg 会缓存 prepared statement，生产（Neon pooled）不缓存。
- **备选（否决）**：locust / k6 压测生产（测的是吞吐和网络，不是要优化的查询本身，且打到真实库）；pytest-benchmark 进 CI（CI 机器数字不稳定，门禁会被噪声误伤）。
- **基线结论**：搜索命中少时整表扫描约 175 ms（#21，且规范名 btree 在非 `C` 排序规则下也用不上）；多个接口 p95 被 Python GC 拉高 4–6 倍（#24）；daily-summary 缓存只省约 2 ms。

### D-P6 — 食材搜索：生成列 `search_text` + pg_trgm ✅ 2026-12-13（第 3 批）

- **问题**（D-P5 基线）：`规范名 LIKE '词%' OR EXISTS(jsonb_each_text(译名) LIKE '词%')` 走不了索引，10 万食材下命中少 / 按名排序时整表扫描约 180 ms；规范名的普通 btree 在非 `C` 排序规则下也用不上（技术债 #21）。而且只能前缀匹配，搜 breast 找不到 chicken breast。
- **决定**：
  - 生成列 `search_text = ingredient_search_text(name_normalized, name_i18n)`（STORED）：规范名 + 所有译名，各自小写、折叠空白，去重，**换行分隔**；IMMUTABLE SQL 函数，迁移 `d7e3a9f1c2b4` 与模型各存一份定义，测试核对一致。
  - `search_text` 上建 pg_trgm GIN 索引；查询改成 `search_text LIKE '%词%'`（包含匹配）。
  - 排序：完全相同 > 某个名字以词开头 > 只是包含，再按用户选的排序（Logan 2026-12-13 确认）。
  - 拼写容错只做兜底：包含匹配 0 条、第一页、≥4 个字符的纯 ASCII 词时，`词 <% search_text`（word_similarity ≥ 0.5），按相似度排；响应头 `X-Search-Mode: fuzzy`（CORS expose），前端提示「以下是相近结果」并仍提供「创建 xxx」。
  - 直连数据库时 `plan_cache_mode=force_custom_plan`，与生产 pooled 端点（无语句缓存）的规划行为一致。
- **为什么存一列，而不是表达式索引**：原型里表达式索引让「鸡胸」反而变慢（182 → 554 ms）。两个汉字凑不出完整三元组，索引筛不掉行，只能逐行复查，表达式索引每复查一行都要重新展开 JSONB；存好的列复查只是一次字符串比较（约 12 ms）。代价：每行多存一份名字（10 万行索引约 10 MB），写入时数据库多算一次（可忽略）。
- **为什么换行分隔**：用户输入经 `normalize_name` 不可能含换行，所以搜索词不会跨两个名字拼出假匹配（「beef 猪」不会因 beef + 猪肉 命中）；同时 `'\n' || search_text` 里有 `\n词` 就等于「某个名字以词开头」，排序不需要再展开 JSONB。
- **为什么容错只做兜底**：一直开着结果杂（搜 egg 会混进拼写相近但无关的词）且每次多一次相似度查询；中文 / 短词的三元组相似度没有意义。
- **备选（否决）**：表达式 GIN 索引（短词慢，见上）；规范名 / 译名两支 UNION + `text_pattern_ops` btree（仍只能前缀，做不了包含和容错）；Postgres 全文检索 tsvector（按词切分，中文需要分词扩展，Neon 不一定有，且做不了词中间匹配）；外部搜索引擎（Meilisearch 等，多一个服务，15 → 10 万行的量级用不着）。
- **效果**（D-P5 同一脚本）：搜索最坏 p95 195 → 17 ms；命中少 / 无结果约 40–50 倍；常见英文词 5 → 9 ms（换来相关性排序）。见 `docs/BENCHMARKS.md` 第 2 节。

### D-P7 — 启动后 `gc.freeze()` 消除 GC 尾延迟 ✅ 2026-12-13（第 3 批）

- **问题**（D-P5 基线，技术债 #24）：库存预留 p50 17 ms、p95 75–97 ms；关掉 GC 后 p95 13.6 ms。Python 分代 GC 做全量（第 2 代）回收时，要遍历启动时加载的几十万个长期对象（FastAPI 路由、Pydantic / SQLAlchemy 元数据、模块），正好撞上的请求就多出几十毫秒。分配对象多的接口（库存预留、反向推荐、采购缺口）更容易触发。
- **决定**：FastAPI lifespan 启动时 `gc.collect()` + `gc.freeze()`（`app/main.py` 的 `freeze_startup_heap`）。冻结后这些对象移到「永久代」，以后的回收跳过它们；请求中产生的新对象照常回收。
- **效果**：库存预留 p95 78.8 → 21.5 ms、反向推荐 70.0 → 18.1 ms、库存列表 / 采购缺口 p99 约 70 → 16 ms；p50 不变。见 `docs/BENCHMARKS.md` 第 3 节。
- **备选**：`gc.set_threshold` 调高阈值（实测效果相近，但推迟真正垃圾的回收、内存峰值更高，阈值也难解释）；`gc.disable()`（循环引用永不回收，内存泄漏风险）；多 worker 分摊（掩盖问题，免费机器内存不够）。
- **代价**：启动时已存在的对象永不被回收（它们本来就活到进程结束）；启动后才加载的模块不受益（量很小）。
- **基准脚本**：`run.py` 现在进入 `app.router.lifespan_context`，和 uvicorn 一样执行启动逻辑。

## 技术债

| # | 债务 | 来源 | 状态 |
| --- | --- | --- | --- |
| 1 | ~~`inventory_items.quantity_grams` 缺 `CHECK >= 0`~~ | 修订 3 | ✅ 2026-07-23（`7ce8329404eb`） |
| 2 | ~~`inventory_transactions` 缺 `created_at`（补录时间错位）~~ | 修订 4 | ✅ 2026-07-23（`e43bb8446f56`） |
| 3 | ~~ERD 第 11/12 节与实现约 10 处字段级不一致~~ | 修订 5 | ✅ 2026-07-23 已同步 |
| 4 | ERD 中 Phase 2 表（shopping / notes / meal_logs）`user_id` 仍为 BIGINT 草图 | Week 2 defer | ⏳ 做到那张表时校准 |
| 5 | ~~`ingredients.created_by_user_id` 类型不匹配（BigInteger vs UUID）~~ | Week 2 defer | ✅ Week 6（I11 实现时已改为 UUID） |
| 6 | 零余量批次与 90 天前流水的定期清理任务 | I2 | ⏳ Week 7（引入后台任务时） |
| 7 | `quick-log` 返回的 entry 不含 `meal_plan_id`，无法直接 complete | Week 5 测试发现 | ⏳ 低（Week 10 前端时补） |
| 8 | ~~`location` / `notes` 未实现~~ | Week 5 | ✅ 2026-07-23 定案：`location` 已加，`notes` 不做 |
| 9 | ~~Python 版本未锁定（`.python-version` 缺失 → 本地 3.14.5 / CI 3.12 长期漂移）~~ | Week 1 | ✅ 2026-08-13（DEP0） |
| 10 | ~~`.env.example` 缺 4 个 config 项（CORS 一项 + Gemini 三项）~~ | Week 7、Week 10 | ✅ 2026-08-13（DEP8） |
| 11 | ~~`create_async_engine` 无 `connect_args`，接 Neon 需加 `statement_cache_size=0`~~ | DEP3 | ✅ Week 11 Step 2 |
| 12 | ~~全仓 lint 欠账（CI 仅覆盖 shopping/ingredients/recipes/ai/meal_plans/tests）~~ | Week 7+ | ✅ 2026-09-24（DEP10：ruff 全仓清零 + 前端 eslint 0 error，均进 CI） |
| 13 | 缓存失效第二版：variant 营养变更 → 反查受影响天精准失效 | D-P2 | ⏳ 暂无触发点（2026-12-13 核实：variant 建好后没有任何接口改它的营养 / 配料）。做菜谱编辑时一起做：改完营养后 `SELECT DISTINCT user_id, scheduled_date FROM meal_plan_entries JOIN meal_plans … WHERE recipe_variant_id = :id AND scheduled_date >= 今天 - 缓存 TTL 覆盖的天数`，逐用户 `invalidate_summary`；全局菜谱会影响多个用户，所以按 (user, date) 反查而不是只查当前用户 |
| 14 | ~~README 严重过期：写"Week 4 of 12"，技术栈误列 TypeScript / Celery / Claude API~~ | Week 1 | ✅ Week 11 Step 10 重写（成品定位，真实技术栈，删坏 badge） |
| 15 | `VITE_API_URL` 缺失时静默退回 `http://127.0.0.1:8000`，生产构建应直接失败 | DEP4 | ⏳ 低（Step 6 已在 Cloudflare 配好该变量规避；代码层加固待后续迭代） |
| 16 | ~~`frontend/` 无 `.env.example`（构建期变量无清单）~~ | DEP8 | ✅ 2026-08-14 |
| 17 | `frontend/index.html` 的 `<title>` 仍为脚手架默认值 `frontend` | Week 10 | ⏳ 待做（一行） |
| 18 | 前端取数用「useEffect 里调 reload()」，React Compiler 规则 `set-state-in-effect` 报 12 处（已降为 warn） | 2026-09-24 | ✅ 2026-12-13 换成 React Query 取数，12 处清零，规则恢复为 error（D-F9；原误编为 #13，第 2 批更正） |
| 19 | ~~默认计划（Quick Log）无唯一约束，并发首请求可能建出两条 → 之后 `scalar_one_or_none` 报错~~ | 2026-09-24 审查 | ✅ 2026-12-13（部分唯一索引 `a4c7e2b9d1f0` + `ON CONFLICT DO NOTHING`，见修订 2026-12-13 第 6 条） |
| 20 | ~~`alembic/env.py` 未复用 `_build_connect_args`；若迁移走 Neon pooled 地址会缺 SSL / statement cache 设置~~ | 2026-09-24 审查 | ✅ 2026-12-13（DEP12：线上确认是 pooled 地址；迁移改走推导出的直连地址 + 复用连接参数） |
| 21 | ~~食材搜索 `规范名 LIKE … OR EXISTS(译名)` 无法走索引（整表扫描，每行跑 `jsonb_each_text`）~~ | I18N-3 | ✅ 2026-12-13（D-P6：生成列 + pg_trgm，最坏 p95 195 → 17 ms） |
| 22 | ~~中文按库排序规则排（取决于库的 collation，通常是码位序），不是拼音序~~ | I18N-3 | ✅ 2026-12-14（I18N-5：ICU 排序规则 `zh_pinyin`，迁移 `e6b2d9a4c815`） |
| 23 | ~~AI 新建的食材 `name` 是生成时的语言，但没记是哪种语言（`name_i18n` 为空）~~ | I18N-3 | ✅ 2026-12-13（D-AI8：AI 同时给中英名，至少记 `{生成语言: name}`） |
| 24 | ~~多个接口 p95 / p99 比 p50 高 4–6 倍（库存预留 17 → 75 ms），关掉 GC 后消失 → Python 分代 GC 全量回收造成的尾延迟~~ | D-P5 | ✅ 2026-12-13（D-P7：启动后 `gc.freeze()`，库存预留 p95 79 → 22 ms） |
| 25 | 食材「按名字排序」不搜索时要对全部可见食材按 `coalesce(lower(译名), 规范名)` 排序，10 万行约 33 ms | D-P6 | ⏳ 低：生产只有十几个全局食材；量大时为常用语言建表达式索引 |

---

## 流程笔记

### Alembic migration 验证清单（本项目踩过三次的坑）

1. **`--autogenerate` 不检测 CheckConstraint 增删** → 这类约束必须手写 migration
   （加列 / 加表能检测；约束、索引名变更、CHECK 不行）
2. **`alembic upgrade` 输出没有 `Running upgrade X -> Y` 那行 = 什么都没执行**
   - 空 migration（model 未被 `alembic/env.py` import）会静默"成功"
   - 版本已记录为 applied 时，改文件内容也**不会**重跑
3. **apply 前先 `grep -A8 "def upgrade" <文件>`** 确认里面不是 `pass`
4. 版本记录与实际库状态不一致时用 **`alembic stamp <rev>`** 修正指针（不执行 DDL）；
   不要用 `downgrade`（会尝试 DROP 不存在的对象而报错）
5. 加约束前先查现有数据是否满足（`SELECT COUNT(*) WHERE <违反条件>` 应为 0）
6. 删 migration 文件前先看 `alembic current`：在 current 之后可直接删；
   是/早于 current 必须先 downgrade，否则 `alembic_version` 指向不存在的 revision
7. 新建域后记得在 `alembic/env.py` 加 `from app.<domain> import models  # noqa: F401`，
   否则 model 不进 `Base.metadata`，autogenerate 检测不到

### 其他易踩点

- **FastAPI 路由顺序敏感**：静态路径（`/daily-summary`）必须注册在动态路径（`/{plan_id}`）之前，
  否则被捕获为参数并返回 422，且**不会** fallthrough 到后面的路由
- **`lru_cache` 缓存的 settings**：改 `.env` 后需完全重启进程，`--reload` 不一定生效
- **"假 CORS"**：后端 500 时无法附加 CORS 响应头，浏览器报的 CORS 是表象，
  真因要看后端 Traceback（I18N-6 之后 500 已带 CORS 头和 `request_id`；
  若仍看到「假 CORS」，说明异常发生在中间件之外或流式响应中途）
- **`localhost` ≠ `127.0.0.1`**：origin 层面是不同源，同时影响 CORS 白名单与 Clerk `azp`，
  两处都须与浏览器地址栏一致
- **排序必须全序**：可空/可重复的排序键需补唯一列（如 `id`）兜底，否则结果不确定
  —— 这类 bug 时对时错，测试极难发现
- **中文标点混入代码**：全角顿号 `、` 等会导致 `SyntaxError: invalid character`，
  粘贴后扫一眼行尾
- **测试脚本不要硬编码会被删除的 id**：应在脚本内先创建再操作，保证可重复运行
- **测试里的「今天」要和服务器一致**：API 不带 `X-Timezone` 时按 UTC 算今天；测试用 `date.today()`（本机时区）
  在纽约晚 8 点后会差一天 → 预留 / 手选测试时对时错。测试统一用 `tests/factories.utc_today()`（= `today_in(None)`），
  服务层 `today=None` 的兜底也从 `date.today()` 改为 `today_in(None)`（第 2 批修复）


---

## F 系列 — 前端决策(Week 10)

### D-F1 — 技术栈:React+Vite+纯JS + Tailwind+shadcn/ui ✅ Week 10
- **纯 JS 不上 TS**:降复杂度,作品集重点是全栈闭环非类型体操。
- **shadcn/ui(复制源码模式)**:组件源码进项目 = 拥有代码可改;AI 生成友好;业界主流。
- **不用 shadcn Select,用原生 `<select>`**:简单可靠,少配置。
- 坑:`DialogTrigger asChild` 内必须用 `<span role="button">` 不用 `<button>`(否则 button 套 button)。

### D-F2 — api 统一封装 + useApi hook ✅ Week 10
- 所有请求走 `lib/api.js`(base URL + JSON + token + ApiError)。页面不直接 fetch。
- `useApi().call(apiFn, path, opts)` 自动从 Clerk 取 token 注入。
- `extractDetail`:FastAPI 错误 detail 可能是数组/对象,统一提成可读字符串(避免 `[object Object]`)。
- api 方法:get/post/put/patch/del(put 曾漏,body-metrics 需要)。

### D-F3 — 库存三区渐变(方案B) ✅ Week 10
- location(pantry/fridge/freezer)→ 三竖区,响应式 grid 3→2→1 列(竖排堆叠不横滑)。
- 卡片背景按剩余天数连续渐变:0天红→14天绿(HSL hue 0→120),无过期日中性灰排最后。
- **不加"调料区"**:分区维度是存储温度,混入食材类型会破坏一致性;需冷藏的调料归冷藏区。
- **未指定区**:location 为 null/其他的落这里(采购回流未选区的);卡片可编辑改区归位。
- 过期标签前端算(daysUntil<0=已过期红/≤3天=临期橙),不依赖后端 expiry_status(它只有临期无过期)。

### D-F4 — 加库存两步式 + 库存编辑 ✅ Week 10
- 加:视图1 选食材(后端 `?name=` 前缀搜索 + visibility 分"我的/公共" + 搜不到可创建)→ 视图2 填详情。弹窗内两视图切换(step state),不做整页路由。防抖 useDebounce 300ms。
- 编辑:卡片点击 → PATCH /inventory/{id} 改数量(盘点,可为0)/过期日/区域。

### D-F5 — 餐计划多视图 + 多plan ✅ Week 10 / 月视图 backlog
- 视图:天(竖)+ 周(横/竖),共 4 种。切换器两个开关 [天|周][竖|横](横竖仅周视图)。月视图不做。
- 架构预留:viewMode state / 数据层(/entries 按范围取)与视图解耦 / MealEntryCard 复用 / dateRange 工具。加月视图=加渲染分支,不碰数据。
- 多 plan 层次C:默认合并显示所有 plan + PlanBar 可筛选单个。plan 只填 name(description 需改 model+迁移,记 backlog),日期用今天+排餐自动扩展。删除 plan 移到选中后右上角红按钮(防误触)。
- AI 生成建新 plan;手动排餐用 `POST /{plan_id}/entries` 选 plan(非 quick-log)。

### D-F6 — 采购结算流程 ✅ Week 10
- 清单项 = 勾选 + 输入买入量(非逐个"买了")。底部一次性"结算"。
- 结算弹窗:勾选项列出,每样分配储存区(默认冷藏)+ 可填过期日 → 逐个 purchase 回流(前端组织批量,后端逐项端点)。
- 后端 purchase 加 location/expires_at 透传 → 回流批次直接归区带过期日(修复原"回流无 location 落未指定区")。
- 缺口预览项可"加入清单"(可调量,默认缺口量)。

### D-F7 — 营养目标页 ✅ Week 10
- 流程:PUT /users/me/body-metrics(存身体数据)→ POST /users/me/nutrition-goal/compute(算 TDEE,身体数据没填齐后端 422)。
- **端点前缀提醒**:nutrition router prefix = `/users/me`(非 `/nutrition`);shopping = `/shopping-lists`(非 `/shopping`)。前端拼路径前务必确认后端 prefix。

### D-F8 — 前端按路由懒加载 + 稳定的第三方库 chunk ✅ 2026-12-13（第 3 批）

- **问题**：整个应用打成一个 605 kB（gzip 180 kB）的 JS，登录页也要全部下载；每次部署哪怕只改一个页面，文件名都会变，回访用户又得重新下载整整 605 kB。
- **决定**（Logan 2026-12-13 确认的四件事）：
  1. 8 个页面 `React.lazy` 懒加载（`src/pages/lazyPages.js` 集中管理），`AppLayout` 里用 `Suspense` 包住 `<Outlet />`：加载时侧栏不动，内容区显示 `t('common.loading')`。
  2. `vite.config.js` 的 `codeSplitting.groups` 分出四个稳定 chunk：`react`（react / react-dom / scheduler / react-router）、`clerk`、`i18n`（i18next + `src/i18n/`）、`shared`（lucide / clsx / tailwind-merge / cva + `src/lib/utils.js`）。
  3. 外壳挂载后空闲时预取其余页面（Safari 没有 `requestIdleCallback`，退回 2 秒后）。
  4. `vite:preloadError` 时自动刷新一次（sessionStorage 记时间，10 秒内不重复）：Cloudflare Pages 只保留最新版本的文件，部署后旧标签页去拉旧 chunk 会 404 → 白屏。
- **为什么分 `i18n` / `shared` 两组**：只分 react / clerk 时，页面 chunk 还会从入口 chunk 里 import 共用的东西（图标工厂、`cn`、i18n 实例），而入口里写着所有页面的文件名 → 改一个页面，入口 hash 变，所有页面 hash 跟着变（实测改 InventoryPage 一行要重新下载 215 kB）。把这些共用模块挪出入口后，同样的改动只变入口 + 该页面两个文件（30 kB）。
- **为什么 `shared` 只放这几个**：试过把整个 `src/lib` / `src/hooks` 放进去，登录页从 439 kB 涨到 512 kB（把只有页面才用的代码也拉进了首屏）。
- **效果**（`frontend/scripts/bundle-report.mjs`，按构建清单算首屏 JS）：登录页 605 → 439 kB（gzip 180 → 139，−23%）；首页 605 → 519 kB（gzip 180 → 167）；部署后只改一个页面时，回访用户重新下载 605 → 30 kB（gzip 180 → 9，−95%）。剩下的大头是 React（229 kB）和 Clerk（91 kB），所有页面都离不开。
- **备选（否决）**：不拆 vendor（缓存收益没有）；把所有 node_modules 打成一个 vendor（UI 组件库 / dialog 会进首屏）；按语言懒加载翻译文件（两份合计 35 kB，gzip 后约 10 kB，不值得多一次请求和闪烁）。


### D-F9 — 客户端数据缓存：React Query + 写后全部失效 ✅ 2026-12-13

- **问题**：每个页面一进入就在 `useEffect` 里重新请求后端，数据只存在组件 state 里，离开就丢。在 iPad 上切页面每次都要先看一下「加载中」（Logan 发现）；这和 D-F8 的拆包无关，页面代码早已预取。
- **决定**（Logan 2026-12-13 确认）：
  1. 读数据全部改用 `@tanstack/react-query` v5：通用 GET 走 `useApiQuery(path, params)`，缓存 key = `[path, params]`（同接口同参数的不同页面共用一份，比如首页和库存页都用 `/inventory`）；食材搜索走 `useIngredientSearch`（要读 `X-Search-Mode` 响应头）。
  2. `staleTime` 30 秒、`gcTime` 默认 5 分钟、切回标签页时刷新；4xx 不重试，网络错误 / 5xx 重试一次。
  3. 显示规则：只有「还没有任何数据」时显示加载中；有缓存时后台刷新失败继续显示缓存，不切到错误页。餐计划切换周 / 天用 `keepPreviousData`，和以前一样不闪。
  4. **写后失效（方案 A）**：`useApi().call` 里，任何非 GET 请求结束后（成功或失败，失败可能已部分写入）`invalidateQueries()` 全部失效，并等当前页面的数据重拉完再返回，弹窗关掉时页面已经是新数据。
  5. 换账号 / 退出登录时 `queryClient.clear()`，同一台设备换人登录不会先闪出上一个人的数据。
  6. 4 个弹窗（编辑库存、添加餐次、加入购物清单）原来在 effect 里重置表单：表单拆成弹窗内容里的子组件，每次打开重新挂载（Base UI 的 Dialog 关闭后卸载内容），初始值直接从 props 算。
  7. eslint 的 `set-state-in-effect` 从 warn 恢复为 error（12 处清零，技术债 #18 ✅）。
- **为什么写后全部失效，而不是精确失效（方案 B）**：MealForge 的数据耦合很重，完成一餐会同时改库存、今日营养、采购缺口、餐次列表；B 要维护一张「写操作 → 影响哪些 key」的表，漏一个就显示错的数据，且以后每加一个写操作都要记得更新。A 多出来的请求只发生在「下次进入其他页面」时，而且在后台；当前页面的重拉和以前的 `reload()` 一样多。真出现性能问题再细化成 B。
- **为什么失效放在 `call` 里，而不是每个页面自己调**：写操作分散在十几个页面和弹窗里，集中在一处就不会漏。页面原来的 `reload` / `refreshKey` 全部删掉；`onAdded` / `onSaved` 等回调保留为可选（给以后要在写后做别的事的地方用）。
- **代价**：首屏 JS +34 kB（gzip +10 kB，约 +7%），见 `docs/BENCHMARKS.md`。
- **备选（否决）**：自己写一个 Map 缓存（要自己处理去重、过期、窗口聚焦、竞态，等于重写一个简化版 React Query）；SWR（体积小一些，但失效 / 占位数据 / 缓存共享的 API 不如 React Query 完整，生态和面试认知度也较低）；React 19 的 `use()` + Suspense（没有内置缓存和失效，还要配一层缓存库）。
- **没做**：乐观更新（写操作要等后端算库存扣减、营养，前端猜不准）；devtools（多一个依赖，单人项目用不上）。

### D-F10 — iPhone 用 PWA（添加到主屏幕），不做原生 App；手机布局改底部标签栏 ✅ 2026-12-14

- **问题**：Logan 想在 iPhone 上像 App 一样用 MealForge。原来没有 manifest / 图标（favicon 还是 Vite 默认图标），在手机上 240px 侧栏常驻，390px 宽的屏幕只剩 150px 给内容。
- **决定**（Logan 2026-12-14 选方案 1，并授权直接做完合并）：
  1. **PWA，不上架**：`public/manifest.webmanifest`（`display: standalone`）+ `apple-touch-icon.png`（180）+ `pwa-192/512.png`（512 同时标 `maskable`）+ 新 `favicon.svg`；`index.html` 加 iOS meta（`apple-mobile-web-app-capable`、标题、`status-bar-style=default`、`theme-color`）和 `viewport-fit=cover`。图标源文件 `frontend/scripts/icons/icon.svg`，`node scripts/gen-icons.mjs` 用 Playwright 渲染出 PNG。
  2. **不加 service worker**：iOS「添加到主屏幕」全屏打开不需要它。MealForge 每个操作都要登录态 + 后端实时数据，离线能力价值很低；反而 SW 缓存会让用户部署后拿不到新版本，还要和 D-F8 的 `vite:preloadError` 自动刷新、D-F9 的 React Query 缓存协调。以后要做推送通知（iOS 16.4+ 的 Web Push 需要 SW）时再加，届时用 network-first + 新版本立即接管。
  3. **手机布局（md 以下）**：隐藏侧栏，改成顶栏（应用名 + 账户入口 + 头像）+ 底部 6 个标签（账户页放顶栏，底栏放 7 个太挤）；导航项抽到 `layout/navItems.js` 两处共用。平板 / 电脑布局不变。
  4. **iPhone 细节**：外壳 `h-screen` → `h-dvh`（Safari 的 100vh 含地址栏）；底栏留 `env(safe-area-inset-bottom)`，横屏左右留安全区；状态栏选 `default`（白底黑字，内容从状态栏下开始，不用处理顶部安全区），没选 `black-translucent`。
  5. **顺手修的窄屏问题**：弹窗限高 `100dvh - 2rem` 可滚动（建菜谱 / 加库存弹窗在小屏会超出屏幕）；周视图「横版」7 列在手机上保持最小宽度、左右滑动；餐计划顶部按钮可换行；菜谱详情营养 4 列 → 手机 2 列；AI 草稿确认条抬到底栏之上；触屏设备输入框字号 16px（iOS 聚焦小于 16px 的输入框会自动放大页面）。
- **为什么不做原生 App**：Capacitor 套壳要 $99/年开发者账号 + Mac 编译 + 审核，功能上和 PWA 没区别（没有用到相机、HealthKit 等原生能力）；React Native 要重写前端。对作品集来说，招聘官点开链接就能用比「要去 App Store 下载」更重要。
- **代价**：App Store 搜不到；iOS 上 PWA 的存储和 Safari 隔离，添加到主屏幕后要重新登录一次。


### D-F11 — 界面少写说明：默认不加，只留影响决定的 ✅ 2026-12-30

- **问题**：功能一个个加，每个弹窗都带了几行解释，Logan 觉得用户看着太复杂。
- **决定**：删 12 条不看也会用的说明，缩短 24 条。以后新界面默认不写解释，按钮和标签本身要说得清。
- **必须保留**：报错、删除前的后果提醒、「AI 估算」标记（影响用户信不信这个数字）。
- **代价**：营养目标页不再写明用 Mifflin-St Jeor 公式；扫小票页不再列支持的格式，选错格式时由报错说明。
- **备选（否决）**：引入 better-microcopy skill（为几十条文案多一套流程，不值）；说明收进「?」图标（还是多一个元素）。

### D-F12 — iPhone 日期框按普通输入框排版 ✅ 2026-12-31

- **问题**：iPhone Safari 上日期框伸出弹窗右边，还比别的框高。
- **根因**：iOS WebKit 把日期框当按钮排版，强制 `content-box` 和最小宽度，`w-full` 再加内边距就超宽（[WebKit bug 301648](https://bugs.webkit.org/show_bug.cgi?id=301648)，iOS 26.5 仍未修）。电脑版 Chrome 不重现，截图检查发现不了。
- **决定**：`index.css` 里对所有 `type="date"` 设 `appearance: none`，只对 iOS 生效；日期靠左，没填时留一行高度。点开仍是系统的日期选择器。
- **采购入库的日期框**不是 `w-full`，没填日期时会缩得很窄，另加 `min-w-40`。
- **没选**：只改一个弹窗（6 处都有同样问题）；换自己做的日期组件（不如系统的好用，还多依赖）。

---

## DEP 系列 — 部署决策（Week 11）

> 目标：把 MealForge 部署上线，产出面试可用的公网链接。
> 编号 DEP0–DEP8，按"准备 → 平台 → 数据层 → 前端 → 认证 → 运维"顺序排列。

### DEP0 — Python 版本收敛：双层约束锁定 3.12 ✅ 2026-08-13

**审计发现（部署前环境一致性检查，与预期不符）**

原以为的问题是"`.python-version` 锁了 3.14，改成 3.12 即可"。读代码后发现实情不同：

1. **`.python-version` 从未存在**（`.gitignore` 中也未排除）。
   `pyproject.toml` 写的是 `requires-python = ">=3.12"`，只有下界没有上界，
   uv 遂挑选系统上可用的最新版本 —— 3.14.5。
   **问题不是"锁错了版本"，而是"根本没锁"**，因此修复方式是补上缺失的约束而非改一个值。
2. **CI 一直硬编码 `uv python install 3.12`**。
   即：**本地跑 3.14.5、CI 跑 3.12，已漂移数周而未被察觉**。
3. **`uv.lock` 因上界开放而生成两套 resolution-markers**
   （`python_full_version >= '3.14'` 与 `< '3.14'`）。实测：

   | 指标 | 数量 |
   | --- | --- |
   | cp312 wheel 条目 | 137 |
   | **cp314 wheel 条目** | **280** |

   含 3.14 专属 wheel 的 14 个包全是 C 扩展依赖：
   `asyncpg` / `cffi` / `charset-normalizer` / `coverage` / `cryptography` /
   `greenlet` / `httptools` / `markupsafe` / `pydantic-core` / `pyyaml` /
   `sqlalchemy` / `uvloop` / `watchfiles` / `websockets`
   —— **asyncpg、pydantic-core、sqlalchemy、cryptography 正是数据层与认证层的地基**，
   本地与 CI 装的是不同的编译产物。

**为什么它一直没炸**：这些依赖在两个版本上行为恰好一致，且 CI 长期绿灯，
间接提供了"代码能在 3.12 上运行"的证据。**但这是运气，不是设计。**

**决策：双层约束，两处都做**

| 机制 | 管什么 | 单独使用的漏洞 |
| --- | --- | --- |
| `.python-version` = `3.12` | uv 本地建 venv 用哪个解释器 | **不影响依赖解析**，lock 中 3.14 分支仍在 |
| `requires-python = ">=3.12,<3.13"` | uv 解析依赖时考虑哪些版本 | 不指定具体版本，uv 仍需别处得知装哪个 |

**这与 `quantity_grams` 的处理同构**：应用层 FEFO `min()` + DB 层 `CHECK >= 0` 双重保障。
关键不变量在两层固化，不依赖单点或人为约定。

**配套：CI 改为读 `.python-version`**

`uv python install 3.12` → `uv python install`（不带参数，自动读文件）。
版本号在全仓只剩一个来源，消除"改了本地忘了 CI"这一漂移成因
—— 同 `summary_key()` 统一生成缓存 key、`line_demand` 抽单一真相源的思路。
同时新增 `uv run python -V` 步骤，让实际版本在 CI 日志中可见，使未来漂移显性化而非隐形。

**为什么是 3.12 而非 3.13**

部署阶段的首要指标是**可重现性**，不是版本新。
3.12 生态最成熟，全部 C 扩展依赖均有预编译 wheel，`python:3.12-slim` 官方镜像稳定；
3.13 的 free-threading 仍在铺开，部分 wheel 覆盖不完整。
用新版本换来的性能提升在本项目负载下测不出来，换来的构建失败风险却是实打实的。

**验收标准（可量化，优于"测试绿了"）**

```
grep -c cp314 uv.lock    # 重建前 280 → 重建后应为 0
```

依赖树真正收敛到单一版本的硬证据。

**改动面（四处）**：新建 `.python-version` / `pyproject.toml` 加上界 /
删除并重建 `uv.lock` / CI 改为读文件。

**副作用（事后发现，必须记录）：重建 lock 顺带升级了 26 个依赖**

`rm uv.lock` 不只是"换 Python 重新解析"，而是**丢弃所有已固定版本，
重新解析到当前约束允许的最新版**。本项目依赖全用 `>=` 下界约束，故全线上浮。
包总数未变（57 → 57，无新增/移除），但 26 个版本变动，其中高风险的六个：

| 包 | 旧 | 新 | 风险点 |
| --- | --- | --- | --- |
| `cryptography` | 48.0.0 | **50.0.0** | 跨两个大版本；`pyjwt[crypto]` 依赖它做 JWKS 验签 —— 认证链路地基 |
| `starlette` | 1.2.0 | **1.6.0** | 跨四个小版本；CORS 中间件与 TestClient 都在这层 |
| `ruff` | 0.15.15 | **0.16.3** | lint 规则随版本增删（尤其 `UP`），CI lint 步骤可能新报错 |
| `fastapi` | 0.136.3 | 0.141.1 | 跟随 starlette |
| `pytest` | 9.0.3 | 9.1.1 | 测试框架自身 |
| `uvicorn` | 0.48.0 | 0.52.3 | 运行时 |

其余为补丁级（sqlalchemy 2.0.50→2.0.52、alembic 1.18.4→1.19.1、
redis 8.0.0→8.1.0、google-genai 2.16.0→2.18.1 等）。

**教训（流程层面）**：`rm uv.lock` 把两个逻辑变更捆进了一次改动 ——
「Python 版本收敛」+「全依赖升级」，违反本项目 one logical change per commit 的约定。
更精细的做法是：先只加约束跑 `uv lock`（uv 会尽量保留已有版本），
确认通过后再单独做一次依赖升级，两次 commit 分开。

**为何不回退**：部署前把依赖刷到最新本身合理，回退反而引入新的不确定性。
正确应对是**认真验证**（本地 pytest + 本地跑一次 CI 同款 ruff 命令 + 看 CI），
并在 commit message 中如实写明升级范围，而非当作单纯的 Python 版本变更。

**测试覆盖的盲区**：测试用 `dependency_overrides` 绕过 Clerk，
故"93 测试全绿"**不能**证明 cryptography 50 下的真 token 验签无问题。
该风险只能在 Step 5 部署后用真 token 端到端验证。

**备选**：留在 3.14（部分库需现场编译，`google-genai` 已报 DeprecationWarning）；
升到 3.13（生态仍在追赶）；只建 `.python-version` 不加上界（lock 仍双分支，治标不治本）。

### DEP1 — 后端平台：Fly.io

- Docker 原生（本项目已容器化）、region 可选（需与 Neon 对齐）、CLI 体验好、按秒计费。
- **备选**：Railway（更简单但免费额度收紧）、Render（冷启动更慢）、
  自建 VPS（运维面过大，单人项目承担不起）。

### DEP2 — 对象存储：本周不做，推迟 ⏸

- **理由：项目当前没有任何文件上传功能**（菜谱图片在 Brief 中列出但从未实现）。
  为不存在的功能选型是过度设计，违背既定的"演进式设计，推迟复杂度"原则。
- **若将来做则选 Cloudflare R2**：零 egress 费（图片读多写少，egress 是主要成本）；
  S3 兼容 API 意味着迁回 S3 只改 endpoint，供应商锁定风险低。
- **面试点**：能说清"为什么现在不做"和"做的话怎么选"，
  比硬塞一个用不上的集成更有说服力。

### DEP3 — 数据库：Neon Free（非 Fly Postgres）

- **选定 Neon Free**：$0，0.5 GB 存储 + 100 CU-hours/月，scale-to-zero。
  本项目数据量（USDA 食材子集 + 用户数据）远低于上限。
- **备选一 Fly Managed Postgres**：$38/月起 —— 作品集场景成本不合理。
- **备选二 Fly 非托管 Postgres**：约 $2–7/月，但官方已标 legacy 且明确不提供支持，
  备份 / 版本升级 / 灾备全部自理 —— 单人项目承担不起这个运维面。
- **代价（必须处理）**：
  1. scale-to-zero 冷启动 300–500 ms。
  2. **pooled 连接走 PgBouncer 事务模式，不支持 prepared statements**；
     asyncpg 默认开 statement cache，需在 `app/core/database.py` 的
     `create_async_engine` 加 `connect_args={"statement_cache_size": 0}`，
     否则报 `prepared statement "__asyncpg_stmt_N__" does not exist`。
     **当前该调用无 `connect_args`（只有 `echo` 与 `pool_pre_ping`），Step 2 需修改。**
  3. Neon region 需与 Fly app region 对齐，否则每次查询多几十毫秒，
     `daily-summary` 这类多查询端点会被放大。

### DEP4 — 前端托管：Cloudflare Pages

- 免费 + 全球 CDN + push 自动构建；首屏速度直接影响招聘官第一印象。
- **备选**：在 Fly 上起第二个 app 反代 `/api` 做同源（可彻底消灭 CORS/azp 配置），
  但多一台机器成本 + nginx 配置；而 CORS 本项目 Week 5 已调通，不构成新增成本。
- **必须配 SPA fallback 到 `index.html`** —— react-router 是客户端路由，
  否则用户直接访问 `/recipes/12` 会 404。
- **构建期变量（已核对实际代码，非 `VITE_API_BASE_URL`）**：
  - `VITE_API_URL` —— 后端根地址，见 `frontend/src/lib/api.js`
  - `VITE_CLERK_PUBLISHABLE_KEY` —— 见 `frontend/src/main.jsx`
  两者均为 **build-time** 注入（`npm run build` 时字面替换进 bundle），
  **非运行时读取**。后端域名变更必须重新 build 重新部署，改环境变量无效。
- **⚠️ 静默失效隐患（技术债 #15）**：`api.js` 现写法为
  `import.meta.env.VITE_API_URL || 'http://127.0.0.1:8000'`。
  生产构建若漏配该变量，**构建成功、页面正常打开**，
  但所有请求指向 localhost 失败 —— 报错表现为网络错误，
  会误导排查方向到后端日志，而后端其实健康。
  **与 DEP8 中 `GEMINI_API_KEY` 默认空值是同一类失效模式**：
  启动不报错，只在用户操作时暴露。Step 6 改为生产构建缺变量即失败。
  对照 `VITE_CLERK_PUBLISHABLE_KEY` 缺失时 `main.jsx` 直接 throw ——
  那才是正确的失效方式。

### DEP5 — Clerk：分两阶段切换，不与首次部署同时进行

- **阶段一（Step 0–10）**：沿用 dev instance + 免费域名（`*.fly.dev` / `*.pages.dev`），
  先把部署链路整体跑通。
- **阶段二（Step 11）**：买域名 → 开 Clerk production instance → 切 issuer / key / azp。
- **理由：一次只改一个变量**。首次部署时新变量已有 5 个
  （镜像 / Neon 连接 / Upstash / CORS / 前端域名），
  若同时更换认证（issuer 变、JWKS 变、key 变、用户库清空），
  登录返回 401 时无法定位是哪一层。
  参照 Week 5 的"假 CORS"教训 —— 表象与真因分离的问题必须靠隔离变量排查。
- **待验证前提**：dev instance 是否允许非 localhost origin。
  须在 Step 6 之前于 Clerk Dashboard 确认；
  若不允许，则 Step 11 需提前至 Step 6，域名要提早购买。

### DEP6 — 迁移执行：Fly `release_command` 自动 `alembic upgrade head`

- 保证代码与 schema 永远同步，不会出现"代码上线了但表没建"。
- **代价**：坏迁移会阻断整次部署；失败不会自动 downgrade。
- **缓解**：沿用既有 Alembic 验证清单（apply 前 `grep -A8 "def upgrade"` 确认非 `pass`；
  确认输出含 `Running upgrade X -> Y` 那行），
  并保留 `fly ssh console` 手动跑迁移的兜底路径。

### DEP7 — 后端常驻：`min_machines_running = 1`，不启用 scale-to-zero

- 省下的几美元 < 招聘官点开链接白屏 8 秒、误以为项目已挂的损失。
- **这是面向真实用户（招聘官）的决策，不是纯技术最优解** ——
  与项目一贯的"先从真实用户视角推理"原则一致。

### DEP8 — `.env.example` 补齐为部署配置清单 ✅ 2026-08-13

审计发现 4 个配置项在 `app/core/config.py` 中存在但 `.env.example` 未记录：
`CORS_ALLOWED_ORIGINS_RAW` / `GEMINI_API_KEY` / `GEMINI_MODEL` / `AI_MAX_TOKENS`。

**为何是部署阻塞项而非洁癖**：`.env.example` 是"线上必须配哪些变量"的唯一清单，
灌 `fly secrets` 时照它执行。缺项导致的两种失效**都不会在启动时报错**：

- `gemini_api_key` 有默认空值 → 服务正常启动，用户点"AI 生成"时才炸
- `cors_allowed_origins_raw` 有 localhost 默认值 → 服务正常启动，前端全部请求被浏览器拦

**启动即失败远优于运行时静默失效** —— 这类"只在用户操作时暴露"的配置缺失最难排查。
补齐时按"本地专用 / 部署需改"分组，并就地标注两条既有教训：
`localhost` ≠ `127.0.0.1`（CORS 与 azp 两处都敏感）、模型串号必须可配置（模型会下线）。

**前端侧同一问题（2026-08-14 补）**：后端有 `.env.example` 而 `frontend/` 没有，
但前端有两个必需的构建期变量（`VITE_CLERK_PUBLISHABLE_KEY` / `VITE_API_URL`）。
Step 6 在 Cloudflare Pages 配置构建环境变量时需要这份清单，故补建
`frontend/.env.example`，并在其中写明 build-time 注入语义与
`VITE_` 前缀会进 bundle（只放公开值）这两条约束。
`frontend/.gitignore` 的 `*.local` 规则已能挡住 `.env.local`，密钥不会误提交。

### Week 11 部署顺序（执行清单）

| # | 步骤 | 完成标志 |
| --- | --- | --- |
| 0 | Python 3.12 收敛（DEP0）+ `.env.example` 补齐（DEP8） | `grep -c cp314 uv.lock` = 0；93 测试全绿；CI 绿 |
| 1 | Dockerfile 多阶段构建，本地连本地 PG/Redis 跑通 | 容器内 `/health` 与 `/docs` 可访问 |
| 2 | Neon 建库；加 `statement_cache_size=0`；从本地 `alembic upgrade head` | `\dt` 看到全部表 |
| 3 | **灌 seed 数据到生产库**（USDA 食材） | 线上库食材表非空 |
| 4 | Upstash 建 Redis，本地用线上 `REDIS_URL` 验证 | daily-summary 命中缓存 |
| 5 | `fly launch` + `fly secrets set` + deploy | 公网 `/health` 返回 200 |
| 6 | 前端 build + 部署 Pages | 页面可打开（此时 API 因 CORS 失败属正常） |
| 7 | 回填 CORS + azp，后端重新 deploy | 登录打通 |
| 8 | 端到端冒烟：登录→加库存→AI生成→排餐→扣库存→采购→回流→概览 | 全链路走通 |
| 9 | CD：push main → 自动 deploy | push 后线上自动更新 |
| 10 | Sentry + README + demo 账号 | 招聘官点开即可看 |
| 11 | 买域名 + Clerk production instance（DEP5 阶段二） | 自定义域名 + prod key 下登录正常 |

**易漏点**：第 3 步（线上空库会让反向推荐 / AI / 采购全部失效）；
第 8 步 Gemini 免费层有速率限制，连测多次可能撞 429，需确认错误提示可读；
第 10 步招聘官不会注册账号，必须准备 demo 账号或演示 GIF。

### Week 11 待采集的简历数据

- `uv.lock` 中 cp314 条目 **280 → 0**（依赖树收敛的量化证据，已采集）
- Docker 镜像体积：**单阶段 vs 多阶段**（Step 1 必须先构建单阶段版本量一次，否则无对照组）
- 线上 `daily-summary` 缓存命中 vs 未命中的 p50/p95 延迟
- Neon scale-to-zero 唤醒实测耗时
- 月总成本（"一个全栈 + AI 的生产应用，$X/月"—— 成本意识是面试加分项）
- **优雅降级实证**：切断 Redis 后 API 仍返回 200 的线上日志（D-P3 的真实环境验证）
- CI/CD 时长：`git push` 到线上生效的秒数

### DEP9 — CI/CD：测试门禁后自动部署 ✅ 2026-08-23（Step 9）

**决策**：`.github/workflows/fly-deploy.yml` 单一 workflow，push `main` →
先跑全套 93 测试（against ephemeral Postgres service）→ **通过才部署 Fly**。

- **测试门禁**：`deploy` job 声明 `needs: test`，测试红则部署不执行。
  这是"质量门禁"——坏代码进不了生产。方案 A（部署依赖测试）优于方案 B（并行互不干扰），
  代价是部署慢几分钟，作品集场景完全值得，且本身是面试亮点。
- **`concurrency: cancel-in-progress`**：连续两次 push 时取消旧部署，只跑最新，防版本踩踏。
- **`flyctl deploy --remote-only`**：在 Fly 侧构建镜像，不占 GitHub runner，行为对齐本地 `fly deploy`。
- **`FLY_API_TOKEN`** 存 GitHub repo Secrets（`fly tokens create deploy`），不落代码 ——
  同 DEP8「密钥只走 secrets」红线。
- **删除冗余 `ci.yml`**：测试逻辑并入 deploy workflow，避免一次 push 跑两遍测试、两个真相源。
- **前端 CD 已在 Step 6 完成**：Cloudflare Pages 连 GitHub，push 自动 build+部署。
  故 DEP9 只补后端这一半，前后端 CD 至此都自动化。

**踩坑（顺带发现）**：本次 commit 才把 `fly.toml` 加进 git —— 此前它只在本地，
意味着此前的自动部署读不到精心配的 `fly.toml`（`min_machines_running` / 健康检查 / release_command），
用的是 Fly 侧缓存的旧配置。**教训：部署配置文件必须进版本控制**，否则 CD 与本地配置漂移。

---

### DEP10 — CI 质量门禁补齐：lint + 迁移校验 + 前端 ✅ 2026-09-24（第 1 批）

- **问题**：CI 只跑后端测试 —— ruff 从未进 CI（全仓 84 个问题）；测试用 `create_all` 建表，**迁移链从没在 CI 里跑过**；前端没有任何检查
- **后端 job 新增**：`uv sync --locked`（锁文件与 pyproject 不一致即失败）→ `ruff check .` → `alembic upgrade head` + `alembic check`
  （迁移能从零跑到 head，且模型与迁移无漂移）→ 测试。迁移步骤与测试共用同一个 CI 库：测试会 drop_all 重建，互不影响（本地按同顺序验证过）
- **前端 job 新增**：`npm ci` → `npm run lint` → `npm run build`；`deploy` 改为 `needs: [test, frontend]`
- **ruff 豁免**：`alembic/versions/*` 豁免 E501 / I001 / F401 —— 已上线执行的迁移是历史记录，不为格式改它们（改了不会重跑，只制造 diff）
- **eslint**：`set-state-in-effect` 降为 warn（见技术债 #18；2026-12-13 D-F9 后恢复为 error）；`src/components/ui/**` 关闭 `only-export-components`（shadcn 官方写法同时导出 variants）

### DEP11 — PR 也跑门禁；CI 前端构建带占位 Clerk key ✅ 2026-12-13

- **问题**：workflow 只在 push 到 main 时触发，PR 合并前没有任何自动检查（第 2 批 3 个 PR 全靠云端手动跑）；
  且 CI 前端构建缺 `VITE_CLERK_PUBLISHABLE_KEY`，`main.jsx` 直接 throw，整个应用被 tree-shake 掉（348 kB），页面代码没被真正编译
- **做法**：同一个 `fly-deploy.yml` 加 `pull_request`（目标 main）触发；`deploy` 加 `if: push 到 main`，PR 上只跑 test + frontend；
  workflow 级 `concurrency` 按 PR 号分组、取消旧运行（main 上按 run_id 分组互不取消，部署并发仍由 deploy job 管）；
  前端 build 步骤给占位 `pk_test_` key 和占位 API 地址（非秘密，产物不部署），真实产物约 604 kB
- **备选（否决）**：拆成 `ci.yml` + `deploy.yml` —— `needs` 不能跨文件，部署就不再保证「门禁先过」（`workflow_run` 能串但更绕）
- **待 Logan 设置**：分支保护里把 `test`、`frontend` 设为合并前必须通过

### DEP12 — 迁移走 Neon 直连地址 + 复用连接参数 ✅ 2026-12-13（BACKLOG F4）

- **问题**（技术债 #20）：`alembic/env.py` 自己建引擎，不带 `_build_connect_args`（SSL、关语句缓存），而线上诊断显示 `DATABASE_URL` 是 Neon **pooled** 地址，即 Fly `release_command` 的迁移一直走 PgBouncer 事务模式。能跑通是因为 asyncpg 默认 `ssl=prefer` 会先试 SSL，且每个迁移在一个事务里完成；但 Neon 官方建议迁移用直连（会话级 SET / advisory lock / prepared statement 在事务池里不可靠，长 DDL 占住池子）。另一个潜在问题：`config.set_main_option` 走 configparser，密码含 `%` 时直接报 `invalid interpolation syntax`（本地复现）。
- **决定**：`app/core/database.py` 新增 `migration_database_url()`：优先 `DATABASE_URL_DIRECT`（可选）；否则 Neon pooled 主机名去掉 `-pooler` 推导直连地址；其余（本地 / 非 Neon）原样。`env.py` 用它 `create_async_engine(..., connect_args=_build_connect_args(url))`，不再经过 configparser。
- **为什么自动推导而不是新加 secret**：Neon 的直连 / pooled 是同一个库、同一套账号密码，只差主机名；推导规则是 Neon 文档写明的命名约定。少一个要手动同步的 secret（换密码时不会只改一处）。保留 `DATABASE_URL_DIRECT` 覆盖，防止 Neon 改命名。
- **风险兜底**：直连失败 → `release_command` 失败 → Fly 中止部署，旧版本继续跑（DEP6），不会出现半迁移状态。
- **验证**：线上只读诊断新增「migration url」一行，显示推导后的主机类型。

### DEP13 — 生产环境 azp 白名单为空时拒绝启动（fail-closed）✅ 2026-12-13（BACKLOG F3）

- **问题**：auth「`CLERK_AUTHORIZED_PARTIES_RAW` 留空则跳过 azp」是给本地裸 token 调试的。生产上一旦漏配 / 误删，azp 校验悄悄失效，没有任何报错（2026-12-13 诊断前线上确实一直是空的）。
- **决定**：`Settings` 加 `model_validator`：`APP_ENV=production` 且白名单为空 → 配置加载直接报错。白名单本身放 `fly.toml` `[env]`（公开域名，进 git）。
- **为什么在配置加载时而不是请求时**：`release_command`（alembic）也会加载配置，所以漏配会让部署在迁移这一步就失败，Fly 中止部署、旧版本继续跑；请求时才拒绝的话，部署「成功」但所有人登录失败。
- **顺序**：先上线白名单（PR #13）并确认登录正常，再上本条，否则线上会直接起不来。
- **非生产**：`local` / `prod-test` / CI 保持「留空跳过」。

### DEP14 — 构建工具链钉到不可变版本 + Dependabot 自动升级 ✅ 2026-12-14（BACKLOG F7）

- **问题**：`uv.lock` 锁住了 Python 包，但构建链上 4 处「每次拿最新」：Dockerfile `uv:latest`；部署 job `superfly/flyctl-actions/setup-flyctl@master`（跟着第三方分支走）；该 action 默认装最新 flyctl CLI；CI `setup-uv@v5` 默认装最新 uv（CI 与 Docker 的 uv 可能不是同一版本）。同一个 commit 今天能部署、明天可能因上游发版变红，且分不清是自己代码还是上游的问题。
- **决定**：
  - Docker：`FROM ghcr.io/astral-sh/uv:0.13.15@sha256:9e1a…0027 AS uv`，再 `COPY --from=uv`。标签给人看，digest 给 Docker 用（两者都写时以 digest 为准）。单独成 FROM 阶段是为了让 Dependabot 识别
  - 第三方 action（`astral-sh/setup-uv`、`superfly/flyctl-actions`）钉 **commit SHA**，行尾注释写版本（`# v5.4.2`、`# v1.6`）；`setup-uv` 保留 v5 系列，不顺带跨大版本
  - 工具本身也固定：CI uv `version: "0.13.15"`（与 Docker 一致）；flyctl `version: "0.5.33"`（部署与只读诊断两个 workflow 一致）
  - `.github/dependabot.yml`：每月检查 github-actions + docker，action 升级合成一个 PR；`python` 基础镜像只接受 3.12 补丁（DEP0）
- **为什么 SHA / digest 而不是版本标签**：标签可以被改指（2025 年 tj-actions/changed-files 被入侵，攻击者把已有标签改指到恶意 commit，所有按标签引用的仓库都执行了恶意代码）；SHA / digest 是内容哈希，不可变。这也是 GitHub 安全加固指南与 OpenSSF Scorecard 的建议
- **为什么 GitHub 官方 action（`actions/checkout`、`actions/setup-node`）保持 `@v4`**：GitHub 自己维护，风险低一档；一次只改一件事。Dependabot 已覆盖，以后想统一钉 SHA 只是改引用
- **代价**：钉死的版本会变旧、漏掉安全修复 → 由 Dependabot 补；SHA 不可读 → 注释补；flyctl 太旧时 Fly 可能要求升级 → 合 Dependabot PR 即可
- **备选（否决）**：只钉版本标签（可读但仍可变）；不加 Dependabot、手动升级（个人项目一定会忘）；`[tool.uv] required-version`（只约束本地，不解决 Docker / CI 拿最新）
- **验证**：容器内用 uv 0.13.15 跑 `uv sync --locked`（锁文件未变）+ Docker 同款 `uv sync --frozen --no-dev --no-install-project` + ruff + 迁移 + 308 测试；digest 由 ghcr.io 清单接口取得；部署步骤只在 main 上跑，合并后确认

### DEP15 — 开发流程写成仓库内的 skill（改写自 Superpowers）✅ 2026-12-30

- **问题**：工作规则（先方案后代码、文档随 PR、自动合并但可撤回等）散在聊天和项目记忆里，每个云端线程理解不一；写测试、查 bug、审查没有固定做法。
- **决定**：`.claude/skills/` 放 6 个中文 skill（`mf-plan` / `mf-tdd` / `mf-debug` / `mf-verify` / `mf-review` / `mf-ship`），改写自 obra/superpowers v7.1.0（MIT，来源和许可证见 `.claude/skills/THIRD_PARTY.md`），根目录 `CLAUDE.md` 写明什么阶段读哪个。
- **和上游不同的地方**：
  - 方案只确认一次（上游要确认方案、设计文档、实现计划），决策进本文件，不另建设计文档目录
  - CI 全绿自动合并（上游每次都问）；删数据、不可逆迁移、生产操作仍先问
  - 先写测试只管后端；先写了代码时补「改坏会变红」的验证，不要求删掉重来
  - 平时自查 diff；只有迁移、鉴权 / 数据隔离、删改数据的 PR 派 1 个独立审查子代理
  - 预留给以后升级的代码保留，不按 YAGNI 删
- **为什么不直接装插件**：它的 SessionStart hook 要求「1% 可能适用就必须用」，并默认推荐每个小任务一写一审两个子代理，用量大；几处规则和本项目直接冲突；上游更新会改变行为。
- **为什么要有 `CLAUDE.md` 索引**：云端项目线程不从仓库目录启动，仓库里的 skill 不一定被自动识别；索引让 Claude 直接按路径读文件，不依赖识别。
- **代价**：上游的改进要手动搬；规则改了要同步改 skill。
- **备选（否决）**：原样装插件（见上）；全部写进一个 `CLAUDE.md`（每次都整份加载，太长）；addyosmani/agent-skills（26 个，更重）。

## Week 11 部署收尾（2026-08-23）

**全部完成**：后端 Fly（https://mealforge.fly.dev）+ 前端 Cloudflare Pages
（https://mealforge.pages.dev）+ Neon（Postgres）+ Upstash（Redis）+ Clerk（认证）+
GitHub Actions（CI/CD 门禁）。全链路生产可用，冒烟全通。

**执行顺序与踩坑详见 `docs/PROGRESS.md` 的 Week 11 段**（DECISIONS 记决策，PROGRESS 记执行）。

**关键实操教训汇总**（决策层）：
- **Neon secrets 格式**：DATABASE_URL 去 `?sslmode=require&channel_binding=require` + 加 `postgresql+asyncpg://`
  前缀（asyncpg 不认这些参数，channel_binding 尤其会直接报错）；SSL 由 `database.py` 的 `ssl=True` 处理（见 DEP3）。
- **Clerk azp 化解**：auth 代码「`CLERK_AUTHORIZED_PARTIES_RAW` 留空则跳过 azp」，Fly 不设它 = 跳过，
  首部署少一个变量。那个"dev instance 能否加非 localhost origin"的悬置问题就此不需要答案（不走 azp）；
  实测 Clerk dev instance 对 `*.pages.dev` 宽松，登录直接通（DEP5 阶段一验证）。
  **2026-12-13 补上**：`fly.toml` `[env]` 设 `CLERK_AUTHORIZED_PARTIES_RAW = "https://mealforge.pages.dev"`，生产开始校验 azp（BACKLOG F3 前置步骤；放 `[env]` 而非 secret，因为它是公开域名，进 git 可追溯）。
- **CORS 只放正式域名**：`fly secrets set CORS_ALLOWED_ORIGINS_RAW="https://mealforge.pages.dev"`，
  不放 Cloudflare 每次部署生成的预览 hash 域名（会被拦）；https + 无尾斜杠。
- **SPA fallback**：`frontend/public/_redirects` = `/* /index.html 200`，否则直访 `/recipes/12` 会 404（DEP4 已预警）。

**暂缓项**：DEP5 阶段二（自定义域名 + Clerk production instance）非必需，dev + pages.dev 已可演示；
demo 账号等软件迭代稳定后再做。