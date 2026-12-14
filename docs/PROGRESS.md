# MealForge 进度（PROGRESS）

> 本文件只保留**当前状态 + 最近 2-3 段**开发总结（回答"我做到哪了"）。
> - 完整架构决策（D/I/N/P/AI/R/F/I18N 系列）→ `DECISIONS.md`
> - 更早的逐 chat 历程 → `CHANGELOG.md`
> - 数据模型 → `docs/ERD.md`
> - 性能基准（改前 / 改后数字）→ `docs/BENCHMARKS.md`

---

## 当前状态

- **Week 12 进行中** —— 软件迭代 + 国际化 + AI 周计划增强。
- **线上**：前端 https://mealforge.pages.dev · 后端 API https://mealforge.fly.dev/docs（已部署，CI/CD 自动上线）。
- **i18n 前端全部完成**：6 页 + 所有弹窗 + 单位标签 + 日期，全部可中英切换。
- **AI 周计划增强完成**（阶段 A / A′ / B）：草稿→预览→确认入库、可现编新菜谱/新食材、跟随界面语言。
- **A4 库存预留完成**：库存页按「食材 + 储存区」合并、展开看每批被哪顿饭预留；可为每顿饭手选批次。
- **A5/A6 完成**：删除已完成的餐次 / 计划时可选退回库存；用到 0 的批次保留但默认隐藏。
- **A4.1/A4.2 完成**：「今天」按用户时区算；采购缺口不再把过期库存算作「有」。
- **A8 采购去重完成**：引入「在途量」，跨清单 / 重算 / 缺口页加入都不再重复采购。原始 8 条需求除 A7（缺描述）外全部完成。
- **第 1 批（代码审查 + 工程清理）完成**：修 3 类安全 / 正确性问题、CI 补 lint / 迁移校验 / 前端门禁、前后端 lint 清零。
- **第 2 批（i18n 收尾）完成**：后端错误全部改错误码、前端按界面语言翻译；内置食材中英双语（JSONB，可扩展任意语言），搜索 / 排序 / AI 都认译名。
- **后端测试**：396 passed。
- **第 3 批（性能与简历数据）进行中**：① 测速脚本 + 基线 ✅（`docs/BENCHMARKS.md`）、② pg_trgm 搜索 ✅（包含匹配 + 拼写容错，最坏 p95 195 → 17 ms）、③ GC 尾延迟 ✅（`gc.freeze()`，p95 79 → 22 ms；原定的缓存失效第二版暂无触发点，只记设计，见技术债 #13）、④ 前端拆包 ✅（登录页 JS 605 → 439 kB，部署后回访重新下载 605 → 30 kB）—— **第 3 批完成**
- **前端数据缓存完成**（D-F9）：React Query，回到看过的页面直接显示缓存、后台刷新，不再每次闪「加载中」；前端 lint 0 警告。
- **生产稳健性小修完成**（BACKLOG F2 / F3 / F4）：线上只读诊断、默认计划唯一约束、生产开启 azp 校验且留空拒绝启动、迁移走 Neon 直连。
- **第 4 批（AI 语言收尾）完成**：① F11 单菜谱生成跟随界面语言 ✅（D-AI7）；② F10 AI 新建食材带中英名 ✅（D-AI8，技术债 #23 ✅）；③ 单菜谱支持「不限库存」✅（D-AI9，顺带修 F1 单菜谱部分）；④ F1 剩余部分 ✅（D-AI10：AI 新食材查重只复用按克计量的食材）；⑤ E2 新食材营养优先用 USDA ✅（D-AI11，需线上配 `USDA_API_KEY`）；⑥ B4.4 查重命中但热量差太多时 USDA 仲裁 ✅（D-AI12）—— **第 4 批完成**。
- **构建依赖固定完成**（BACKLOG F7，DEP14）：Docker 的 uv 镜像钉 digest，第三方 action 钉 commit SHA，uv / flyctl 版本固定，Dependabot 每月自动开升级 PR。
- **框架报错也带错误码**（BACKLOG F12，I18N-4）：没带 token 的 401、未知路由 404、方法不对的 405 也返回错误码并按界面语言翻译。
- **中文按拼音排序**（BACKLOG F9，I18N-5）：中文界面「按名字」排序改为拼音序（ICU 排序规则）。
- **服务器 500 前端可读**（BACKLOG F13，I18N-6）：后端未捕获异常返回带 CORS 头的错误码和错误编号，前端显示「服务器出错了（错误编号 xxxx）」；真断网时显示「无法连接服务器」。
- **去重重构完成**（BACKLOG F6，见 DECISIONS 修订 2026-12-14 第 7 条）：需求构建、variant 构建、储存区列表、完成 / 撤销处理各收成一份，行为不变。
- **食材多单位（BACKLOG E1）完成**（DECISIONS 修订 8 / D-E1）：① 后端 + 迁移 ✅ —— 新表 `ingredient_units` 存换算系数，用户可给任何食材（含内置）加私人单位，填换算量或填「1 碗的营养」按热量反推；g / ml 食材自动支持斤、两、kg 等；存储与计算路径不变。② 前端 ✅ —— 加库存 / 建菜谱的单位下拉显示单位大小和「≈ 换算量」，原地「添加单位」（填换算量或营养，对不上时可建成新食物）。③ AI ✅ —— palette 列出食材的其他单位，AI 可写「1.5 碗」；「块」食材有 g 换算时 AI 查重也复用（修订 D-AI10）。**E1 完成**。
- **加库存选食材按「最近使用」排序**（DECISIONS I20）：最近入库或做饭用掉的食材排最前，内置食材也一样；读现有库存流水，不加表不迁移。
- **采购结算可选单位**（BACKLOG E5，DECISIONS I21）：清单上勾选后可按「斤」「碗」等填买入量，预填的缺口量跟着换算，入库时换成规范单位；「已买」显示用户填的单位。
- **iPhone 可当 App 用**（DECISIONS D-F10）：PWA（manifest + 图标 + iOS meta），Safari「添加到主屏幕」后全屏打开；手机上改为顶栏 + 底部标签栏，弹窗 / 周视图等窄屏问题一并修好。没加 service worker（部署后拿到新版本更重要）。
- **库存按常用单位显示**（BACKLOG E3，DECISIONS I22）：库存页按「最近一次入库用的单位」显示（米饭「共 4 碗（≈ 600 克）」），批次、预留、缺口一起换；编辑批次可选单位。只改显示，存储和计算不变，没有迁移。
- **自定义单位可以改大小**（BACKLOG E4，DECISIONS 修订 9）：「我加的单位」旁边多了编辑，可以改换算量或改填营养；只改大小不改名，历史数据不变，按这个单位显示的库存会按新大小重新折算。没有迁移。
- **USDA 份量导成内置单位**（BACKLOG E6，DECISIONS 修订 10）：USDA 的 cup / tbsp / tsp / slice / large / medium / small 份量（鸡蛋「大个 50 克」）写成内置单位；内置种子和已有的 AI 食材用手动 workflow 导（默认 dry-run），以后 AI 新建 USDA 食材时自动导；同名时用户自己的单位优先。线上已导入 17 个单位（鸡蛋、洋葱、胡萝卜、老豆腐、牛奶）。没有迁移。**E6 完成**。
- **库存流水 90 天清理**（DECISIONS I23）：每周定时清掉 90 天前的库存流水（GitHub Actions + Fly 机器内运维命令，默认 dry-run，打开仓库变量才真删）；一餐的流水整组删，撤销完成不会算错。「最近使用」排序改读新表 `ingredient_last_used`（迁移从流水回填），清理后久没用的食材也不会沉底，打开弹窗 p50 6.7 → 5.0 ms。
- **下一步**：待定（见 `BACKLOG.md`）。

---

## Week 12 — 软件迭代 + 双语 i18n（进行中）

一批 bug/功能迭代，"一个一个改、给完整文件替换"的协作方式。已完成：

### 1. 手动创建菜谱
- 新增 `CreateRecipeDialog`（菜名 + 做法 + 配料≥1 → POST /recipes），与"AI 生成"并列。
- 配料的食材可从库里搜或**现场创建**（内嵌 `CreateIngredientForm`，避免嵌套弹窗）。

### 2. 单位系统 —— A2「单位本位」模型 ⭐（决策）
用户自建食材时可从 ~35 个单位里选一个（个/块/瓣/杯…），**按该单位填营养、按该单位计量**，不强转克。
- **落地**：Ingredient 加 `nutrition_basis_amount` + `nutrition_basis_unit` 两列；营养 = 每基准值 × 数量 / 基准量；规范单位 = `nutrition_basis_unit`。食材库/USDA 仍是克本位 `(100,'g')`，用户单位本位是 `(1,'块')`。
- **`allowed_units`** 计算属性：库存/菜谱里该食材只能选这个单位（除非当初选的就是克/ml）。`resolve_quantity()`（原 `resolve_grams`）按此换算。
- **trade-off（简历素材）**：选 A2 而非 A1（全量 quantity_grams 重命名）——在**保持营养诚实**（用户单位的营养不被伪造成克）的前提下，把改动面和回归风险降到最小。104 个后端测试全绿 + 迁移在全新库验证。

### 3. 选食材界面改 tab
加库存的选食材步骤分「全部食物 / 我的食物」两 tab + 排序（最近添加 / 字母）+ 营养预览 + **常驻"创建新食物"按钮**（不必先搜不到才创建）。后端 `list_ingredients` 加 `sort` / `scope` 参数。

### 4. 国际化 i18n —— 双语 EN/中 可切换 ⭐（决策）
**方案 C（双语可切换），默认英文。**
- **架构**：react-i18next + `en.json`/`zh.json`，key-based；语言存 `localStorage(mf_lang)`；新增账户页（Account）放语言切换开关。
- **单位标签**：value（规范单位，多为中文如"块"）**存进数据库不动**，只在 `units.js` 用英文标签表按语言显示（个/只/颗/枚 → piece）。斤/两保留罗马音。
- **日期**：`dateRange.js` 的 `weekdayLabel`/`fullDate` 改 `toLocaleDateString(locale)`，全局跟随语言。
- **翻译边界（trade-off / 简历素材）**：UI 文案 key-based 翻译 + localStorage 持久化；**明确区分"UI 文案 vs 用户/AI 生成数据"**——用户自建食材名、AI 菜谱正文保留创建语言，规避数据层双语化的成本与翻译准确性风险。
- **进度**：前端 6 页（Dashboard/Inventory/Recipes/Meal Plans/Shopping/Nutrition）+ 全部弹窗 + 单位 + 日期已全部本地化，每批 `vite build` 通过后交付。

### 5. 默认计划（Quick Log）保护
- 问题：用户删掉默认计划后，排餐下拉框变空。
- 后端 `GET /meal-plans` 列表前 `get_or_create_default_plan` **自动确保存在**；`DELETE` 遇 `plan_type='default'` 返回 400。
- 前端隐藏默认计划的删除按钮，统一显示为「Quick Log」；排餐默认选中计划。+3 测试。

### 6. 撤销已完成餐次（+ 退回库存）
- 新端点 `PATCH /meal-plans/{plan_id}/entries/{entry_id}/uncomplete`：`is_completed=False` + `restock_for_entry` + 精准失效缓存。
- **幂等设计（简历素材）**：不逐条反转，而是**按 `source_entry_id` 对流水净额聚合**，净消耗为负才回补，回补记 `reason='meal_reversal'` 反向流水。完成→撤销→再完成→再撤销循环不会重复回补；依赖 I1「零余量批次保留」才能退回原批次。+4 测试。

### 7. AI 周计划增强 ⭐（决策，见 DECISIONS D-AI5 / D-AI6）
- **阶段 A — 草稿 / 确认两步**：`POST /meal-plans/generate` 只返回草稿（除 AI 成功日志外不写库）；`POST /meal-plans/generate/commit` 才追加进目标计划（未选则新建 ai_generated 计划）。新增**食材来源**选项：任意 / 只用库存（只用库存时不硬凑，排不满就少排）。
- **阶段 A′ — 预览内嵌**：草稿直接铺进周/天视图，显示为**闪烁的绿色虚线卡片**，只能删（不改份数）；底部确认条显示「放弃 / 确认加入（N）」；目标计划在生成弹窗里**事先选好**；离开页面草稿自动抹掉。
- **阶段 B — 现编新菜谱 / 新食材**：新增**菜谱来源**选项：只用已有 / 允许现编。AI 可混用已有 variant 与 `new_recipe`，新菜谱**只在确认时入库**。
  - Grounding：给 AI 一份「可用食材 palette」（id + 名 + 规范单位，上限 80；只用库存时限定库存食材），AI 按 id 引用已有食材 → 直接用库里的准确营养。
  - 真·新食材：AI 估每 100g 营养；commit 时**按规范化名去重**（全局或本人私有），命中就复用库里的准确数据、不用 AI 估的；未命中才新建（`source='ai_generated'`，私有，克本位）。
  - 语言：prompt 要求菜名、做法、新食材名都用界面语言 —— i18n Phase 3 的「AI 按界面语言生成」已完成。
  - 草稿卡片：新菜谱带琥珀色 **New / 新** 标记。无 schema 变更，不需要迁移。+3 测试（新菜谱草稿 / commit 建食材+菜谱 / commit 按名去重）。
- **推迟到 Phase 2**（见 BACKLOG E1/E2）：食材多单位（unit_options）、USDA API 按名补准确营养。

### 8. A4 库存预留视图 + 手选批次 ⭐（决策，见 DECISIONS I14）
- **库存页**：同一储存区的同一食材合并成一张卡片（总量 / 预留 / 可用 / 最早过期）；展开按过期顺序列批次，每批拆成「未预留」+「被哪个计划哪一餐预留多少」，带「手选」「跨 N 批」标记；「未预留在前/在后」排序开关；顶部缺口提示 + 去采购。
- **餐次弹窗**：一顿饭用到的全部食材及每种来自哪几批（可跨储存区）；「选择批次」只能选未被其他餐预留的余量，按勾选顺序取够，不够的自动补；过期批次只能手选；可恢复自动。
- **后端**：`GET /inventory/reservations`（读时两阶段分配：手选硬预留 → 按餐次先后 FEFO 自动分配，跳过过期批次）；`PUT /meal-plans/{plan_id}/entries/{entry_id}/picks`；新表 `entry_batch_picks`（迁移 `a4b7c2d9e813`）。
- **扣减同步改**：完成餐次先扣手选批次，再按 FEFO 扣未过期批次，并让开其他餐的手选量 —— 显示什么就扣什么。原 FEFO 测试的过期日从 1 月改到未来日期（规则变了，测的内容不变）。
- **顺带修**：库存页食材名只取了 `/ingredients` 前 20 条（第 21 种起显示 Food #id）→ 名字和单位改由预留接口返回；编辑弹窗数量按食材规范单位显示、保留两位小数。
- **简历素材**：预留「自动部分不存状态、手选部分持久化」的混合模型；显示与扣减共用同一排序和需求公式并有测试互相印证；一次请求 5 条查询、无 N+1。+21 测试（116 → 137）。

### 9. A5 删除时退回库存 + A6 零数量批次隐藏（决策，见 DECISIONS I15）
- **删除已完成的餐次**：弹窗三选一「取消 / 只删记录 / 删除并退回库存」（餐计划页、今日概览共用 `useEntryDelete`）；未完成的照旧普通确认。
- **删除计划**：先查计划里有几顿已完成，有则统一问一次是否全部退回。
- **退不回去的部分**（原批次已被手动删）：跳过，记一条 `reversal_lost` 冲销流水让净额归零（反复撤销不会重复提示），并在操作后提示用户。撤销完成同样提示。
- **A6**：用到 0 的批次保留在数据库（退回原批次要用，保留过期日 / 储存区），`GET /inventory` 默认不返回，`?include_empty=true` 可查看。首页临期提醒也不再出现 0 数量批次。
- **接口变化**：删除餐次 / 计划 204 → 200，返回 `{unrestorable}`；撤销完成返回 `{entry, unrestorable}`。
- **顺带修**：新建计划名为空时的提示缺翻译 key（`mealPlans.errPlanName`）。
- **简历素材**：退回必须在删除之前、同一事务内完成（删后流水的 `source_entry_id` 被置空就找不到了）；退不回去的也记冲销流水，保证净额回补幂等。+10 测试（137 → 147）。

### 10. A4.2「今天」按用户时区 + A4.1 采购不算过期库存（决策，见 DECISIONS I16）
- **问题**：服务器按 UTC 取日期，纽约晚 8 点后已算成第二天 —— 当天到期的批次被当成过期、当天晚餐被当成「已过日期」不占预留。
- **做法**：前端 `api.js` 每个请求带 `X-Timezone`（浏览器 IANA 时区）；后端 `app/core/dates.py` 的 `get_today` 依赖按它算当地日期，缺失 / 无效一律退回 UTC、不报错。原先 8 处 `date.today()` 全部改走这个依赖（临期状态、预留、完成扣减、手选校验、采购预览 / 生成 / 重算 / 入库日期、AI 排餐起始日、Quick Log、默认计划）。
- **依赖**：新增 `tzdata` —— 新版 `python:3.12-slim` 不带系统时区数据，没有它线上会静默退回 UTC。`uv add` 只加这一个包（`uv.lock` +11 行，其他版本不动，吸取 Week 11 DEP0 的教训）。
- **A4.1**：采购缺口（I7）与预扣视图（I6）计算「现有库存」时排除过期批次（当天到期仍算），与库存预留（I14）口径一致 —— 库存页提示缺的，采购页也会让买。
- **验证**：CORS 预检带 `x-timezone` 在线上域名下通过；测试用 UTC+14 / UTC−11 两个时区证明日期由请求头决定。+10 测试（147 → 157）。
- **简历素材**：部署后才暴露的时区 bug —— 请求头带时区 + 服务端统一依赖、无效退回 UTC 不中断请求、用 `tzdata` 兜底精简镜像。

### 11. A8 采购去重 —— 在途量（决策，见 DECISIONS I17）
- **四个重复入口**：①多张清单同一缺口各出现一次 ②缺口页「加入清单」后缺口不变、可反复加 ③同清单同食材 auto + manual 两行 ④重算不扣手动加的量。
- **在途量** = 所有进行中清单里未购、买了要入库的量（按食材合计）。缺口先扣在途量才是「还需要加」：
  生成新清单 / 重算清单时 auto 只加差额；缺口预览多返回 `in_list_grams` / `to_add_grams`，已安排够的显示「已在清单中」。
- **加入清单**：同清单已有该食材未购 manual 行则并入（改量），不新建；auto 行不并（重算会删未购 auto，并进去的量会丢）。
- **显示**：同清单同食材 auto + manual 合成一行（标「自动 X + 手动 Y」），数据库仍多行；结算代表行时后端 `close_sibling_items` 一并标记已购，只入库一批。
- **顺带修**：采购页数量按食材规范单位显示；单位本位食材结算原先前端写死 `g` 会被 422 → 改传规范单位；食材名 / 单位由后端随条目返回（不再依赖 `/ingredients` 前 100 条）。
- **简历素材**：用库存 / 采购系统里的标准概念「在途量（on-order quantity）」一处解决三个入口的重复采购，同时保留 I8 的 auto / manual 双来源、不改表结构。+12 测试（157 → 169）。

### 12. 第 1 批：全仓代码审查 + 工程清理（决策，见 DECISIONS DEP10 / I11 补充）
- **方法**：三路并行审查（后端两块 + 前端）→ 逐条核实 → 修复 → 另起一个没参与修改的 agent 只看 diff 找回归（又抓出 3 个问题）。
- **安全 / 正确性**：
  - 写入口统一可见性校验（不能引用别人的私有食材 / 菜谱）
  - 完成 / 撤销完成 / 删除餐次对 entry 行加锁（双击不再重复扣库存 / 重复回补）；扣减 / 回补的批次锁改为一条 `IN ... ORDER BY id FOR UPDATE`（去 N+1、固定加锁顺序防死锁），并 `populate_existing` 读最新余量（修复并发时丢一次扣减）
  - 扣减需求量化到 0.01（修「完成 → 撤销」每轮凭空 +0.01）
  - `X-Timezone: America` 之类目录名 → 500（捕获 OSError）
  - 库存 PATCH 能清空过期日 / 储存区（`exclude_unset`）；营养目标改了失效所有天的汇总缓存；Redis 1 秒超时
- **以前会 500 的输入改为 422**：AI 确认草稿缺来源 / 餐段非法 / day_offset 越界、营养的活动量 / 性别取值、超大数量（`resolve_quantity` 统一拦截）、按计划生成清单日期倒挂、`/entries` 日期倒挂
- **前端**：菜谱详情页全部 i18n + 食材名随接口返回；今日概览名字不再受 `/ingredients` 100 条上限影响；加餐弹窗 1+N 个请求 → 1 个；菜谱 / 计划列表不再只取前 20；AI 排餐弹窗重开时按当前周重置；配料行稳定 key；结算中途失败只移除已成功项；天视图按餐段预选；共享 `lib/meals.js`（餐段、计划名、餐次标题）
- **清理**：删未用的 `components/button.jsx`、`App.css`、模板图片、仓库根 6 个已应用的 `.patch`；`PurchaseDialog` 保留（单项购买的快捷入口）并修单位
- **CI**：见 DEP10。前后端 lint 都是 0 error。+23 测试（169 → 192）
- **推迟**（需设计，已记 BACKLOG F 组）：AI 生成菜谱对单位本位食材按克给量、默认计划唯一约束、生产环境 azp 强制校验、取数换 React Query 等
- **简历素材**：CI 从「只跑测试」扩成「锁文件 + lint + 迁移可重放 + 模型漂移检测 + 前端 lint/build」五道门禁；审查流程里用独立 agent 复核 diff 抓到 3 个测试覆盖不到的回归。

### 13. 第 2 批：i18n 收尾 —— 后端错误码 + 食材多语言名（决策，见 DECISIONS I18N-2 / I18N-3）
> 第 2 批代码于 2026-12-12 重新实现（原 2026-09-25 的实现未推送）。拆两个 PR：错误码（PR #1）、食材多语言名（带迁移）。
- **错误码**：后端 38 处报错全部改 `AppError(status, code, message, **params)`（32 个码），响应 `detail = {code, message, params}`；前端 `lib/apiErrors.js` 按 `errors.<code>` 翻译 + 参数按语言加工（字段标签、单位、列表写法），缺翻译退回英文 message。页面 35 处 `e.message` 一行没改。
- **契约测试**：每个码 en / zh 都有翻译、源码里的码都已登记且无死码（静态扫描）、两份 locale 键完全一致 —— 加错误忘了翻译，CI 直接红。
- **食材多语言名**：`name_i18n` JSONB（`{"en": ..., "zh": ...}`），`name` 仍是规范名；15 个内置食材回填中英名（迁移 `c2d8f4a61b93`）；所有带食材名的接口附带译名，前端 `localName` 挑；搜索任一语言都能命中；按名排序按界面语言；AI 去重 / grounding 也认译名。
- **为什么 JSONB**：加语言不改表（`name_zh` 列每种语言一次迁移）；搜索和 AI 用得上（前端字典做不到）。
- **顺手修**：测试「今天」统一 UTC（纽约晚 8 点后 2 个预留测试对时错）；技术债编号重复更正。
- +33 测试（192 → 207 → 225），另有 18 处已有断言补上错误码检查。
- **前端真实产物**：604 kB（gzip 182 kB），单 chunk —— 第 3 批拆包的「优化前」数据（已拆包，见第 17 节）（CI 构建没有 Clerk key 时应用被 tree-shake 掉，只有 348 kB，不能拿来对比）。
- **简历素材**：「用错误码 + 前后端契约测试把后端错误本地化，零调用点改动」；「JSONB 多语言名：加语言不迁移，搜索 / AI 去重跨语言」。

### 14. 第 3 批 ①：测速脚本 + 基线（决策，见 DECISIONS D-P5 / `docs/BENCHMARKS.md`）
- **工具**：`scripts/bench/seed.py` 生成 10 万双语食材的合成库（固定种子，约 5 秒）；`scripts/bench/run.py` 进程内跑真实应用，14 个场景，报 p50 / p95 / p99，`--explain` 附搜索的执行计划。手动运行，不进 CI。
- **基线发现**：
  - 食材搜索命中少 / 按名排序时整表扫描，p95 约 180–195 ms（每行跑 `jsonb_each_text`）；规范名的普通 btree 在 `C.UTF-8` 下也用不上 `LIKE '前缀%'` —— 第 2 项要解决。
  - 库存预留 / 反向推荐的 p95 比 p50 高 4–6 倍，关掉 GC 后消失 → Python GC 尾延迟（技术债 #24）。
  - daily-summary 缓存在这个量级只省约 2 ms（4.1 → 2.0 ms），简历上不夸大。
- **简历素材**：「搭建可复现的性能基准（10 万条合成数据、14 个接口场景、p50/p95/p99 + EXPLAIN），先量后改，定位到搜索整表扫描与 GC 尾延迟两个瓶颈」。

### 15. 第 3 批 ②：pg_trgm 食材搜索（决策，见 DECISIONS D-P6）
- **行为**：前缀匹配 → 包含匹配（任一语言的名字，搜 breast 找到 chicken breast、搜「胸」找到鸡胸肉）；排序「完全相同 > 开头 > 包含」；一条都没搜到时英文词拼写容错（chiken → chicken），两个弹窗都提示「以下是相近结果」并保留「创建 xxx」。
- **实现**：迁移 `d7e3a9f1c2b4`：`pg_trgm` + IMMUTABLE 函数 + 生成列 `search_text`（规范名 + 译名，换行分隔）+ GIN 索引；`create_all` 前用 DDL 钩子建扩展和函数，测试库结构与迁移一致（`alembic check` 无漂移）。
- **数据**（10 万食材）：搜索最坏 p95 195 → 17 ms（约 11 倍）；命中少 / 无结果 180 → 4 ms（40–50 倍）；常见英文词 5 → 9 ms（换来相关性排序）。
- **踩坑**：表达式索引让短中文词更慢（554 ms）→ 改存生成列；本地 prepared statement 第 6 次起走通用计划，「鸡胸」93 ms → 直连设 `plan_cache_mode=force_custom_plan` 对齐生产。
- +18 测试（225 → 243）。
- **简历素材**：「用 pg_trgm + 生成列重做双语模糊搜索，10 万条数据下最坏 p95 从 195 ms 降到 17 ms，并支持词中匹配与拼写容错；排查出 prepared statement 通用计划导致的 6 倍退化」。

### 16. 第 3 批 ③：GC 尾延迟（决策，见 DECISIONS D-P7）
- **改动**：原定「缓存失效第二版」核实后没有触发点（variant 建好后没有接口改它的营养），Logan 决定改做技术债 #24；#13 只写好设计，等做菜谱编辑时一起实现。
- **实现**：FastAPI lifespan 启动时 `gc.collect()` + `gc.freeze()`，启动时加载的长期对象不再参与每次全量 GC。基准脚本也改为进入 lifespan。
- **数据**（10 万食材）：库存预留 p95 78.8 → 21.5 ms、反向推荐 70.0 → 18.1 ms、库存列表 / 采购缺口 p99 约 70 → 16 ms；p50 不变。
- +2 测试（243 → 245）。
- **简历素材**：「用对照实验（关 GC / freeze / 调阈值）定位 Python GC 造成的尾延迟，一行 `gc.freeze()` 把 p95 从 79 ms 降到 22 ms，p99/p50 从 5 倍收敛到 1.3 倍」。

### 17. 第 3 批 ④：前端按路由拆包（决策，见 DECISIONS D-F8）
- **实现**：8 个页面 `React.lazy` + 内容区 `Suspense`；`react` / `clerk` / `i18n` / `shared` 四个稳定 chunk；空闲时预取其余页面；`vite:preloadError` 自动刷新一次（防部署后旧标签页白屏）。
- **数据**（`frontend/scripts/bundle-report.mjs`）：登录页首屏 JS 605 → 439 kB（gzip 180 → 139）；首页 605 → 519 kB；只改一个页面再部署，回访用户重新下载 605 → 30 kB（−95%）。
- **踩坑**：只分 react / clerk 时页面仍从入口 chunk import 共用代码，改一个页面全部页面 hash 跟着变（215 kB）→ 把 i18n 实例、图标、`cn` 挪进稳定 chunk 后只变 2 个文件；把整个 `src/lib` 放进去则登录页涨到 512 kB，所以只挪真正共用的。
- **简历素材**：「按路由拆包 + 稳定 vendor chunk：登录页 JS −23%；解决 chunk hash 级联失效，每次部署回访用户的重新下载量从 605 kB 降到 30 kB（−95%）」。

### 18. 前端数据缓存：React Query（决策，见 DECISIONS D-F9）
- **起因**：Logan 在 iPad 上发现切页面总会短暂显示「加载中」——每个页面一进入就重新请求后端，没有客户端缓存。
- **实现**：新增 `lib/queryClient.js`（staleTime 30 秒）、`hooks/useApiQuery.js`（`useApiQuery` / `useIngredientSearch`）；8 个页面区块 + 添加餐次弹窗 + 两处食材搜索改用 useQuery；`useApi().call` 里任何写请求后全部失效；换账号时清空缓存。4 个弹窗的表单改为每次打开重新挂载。
- **数据**：回到看过的页面，挡住显示的请求 1–3 个 → 0 个；代价是首屏 JS +34 kB（gzip +10 kB）。
- **技术债 #18 ✅**：`set-state-in-effect` 12 处 → 0，规则恢复为 error。
- **简历素材**：「引入 React Query 做 stale-while-revalidate 缓存，回访页面的阻塞请求从 1–3 个降到 0；写操作统一失效，避免数据耦合下的脏缓存；顺带清掉 12 处 React Compiler lint 警告」。

### 19. 生产稳健性：线上只读诊断 + 默认计划唯一约束（F2，见 DECISIONS 修订 2026-12-13 第 6 条）
- **诊断**：`app/ops/check_hardening.py`，由「Prod read-only check」工作流手动触发（新增下拉选择要跑的脚本）。线上结果：2 个用户、无重复 Quick Log；`APP_ENV=production` 但 azp 白名单为空（F3）；`DATABASE_URL` 是 Neon pooled 地址（F4）。
- **F2 问题**：默认计划「先查后建」，同一用户两个首请求并发时都查到「没有」，各建一条；之后按单条取报 500。
- **实现**：迁移 `a4c7e2b9d1f0` 加部分唯一索引 `uq_meal_plans_user_default ON meal_plans(user_id) WHERE plan_type = 'default'`；`get_or_create_default_plan` 改为 `INSERT … ON CONFLICT DO NOTHING` 后再查，后到的事务等先到的提交，拿到同一条，不抛错。
- **踩坑**：`ON CONFLICT` 的部分索引谓词如果写成绑定参数（`plan_type = $1`），单测能过、全量跑就报「no unique constraint matching ON CONFLICT」：同一条语句执行 5 次后 Postgres 改用通用计划，看不到参数值，无法证明它匹配部分索引。改成字面量 `text("plan_type = 'default'")`。
- **测试**：+3（DB 拒绝第二条默认计划、普通计划不受限、两条真实连接并发首请求只建一条）；并发测试在旧代码上失败（IntegrityError），新代码通过。245 → 248。技术债 #19 ✅。
- **简历素材**：「用部分唯一索引 + `INSERT … ON CONFLICT DO NOTHING` 修复 get-or-create 竞态，由数据库保证不变量，不加应用锁；用两条真实连接写了可复现的并发测试」。

### 20. 迁移走 Neon 直连地址（F4，见 DECISIONS DEP12）
- **核实**：线上诊断显示 `DATABASE_URL` 是 pooled 地址，迁移一直走 PgBouncer 且不带 SSL / 关缓存参数；能跑通靠 asyncpg 默认先试 SSL。
- **实现**：`migration_database_url()`：`DATABASE_URL_DIRECT`（可选）> Neon 主机名去掉 `-pooler` 推导 > 原样；`alembic/env.py` 复用 `_build_connect_args`，不再经过 configparser（密码含 `%` 时旧代码直接报错，本地复现）。
- **测试**：+6（推导 / 转义字符密码 / 直连不变 / 本地不变 / 覆盖优先 / 直连仍带 SSL）。248 → 254。技术债 #20 ✅。
- **简历素材**：「上线前用只读诊断核实生产连接方式，发现迁移走连接池；按 Neon 命名约定自动推导直连地址，不新增需要同步的密钥」。

### 21. 生产 azp 校验 fail-closed（F3，见 DECISIONS DEP13）
- **顺序**：先把白名单写进 `fly.toml` `[env]`（PR #13，诊断确认生效、Logan 确认登录正常），再上本条。
- **实现**：`Settings` 的 `model_validator`：`APP_ENV=production` 且白名单为空 → 配置加载失败。迁移（release_command）和应用启动都会加载配置，所以漏配会在部署时失败、旧版本继续跑，而不是上线后所有人登录失败。
- **测试**：+7（生产空 / 空白 / 只有逗号都拒绝；生产有值通过；local / prod-test / ci 可留空）。254 → 261。
- **简历素材**：「把安全检查从 fail-open 改为 fail-closed：生产配置缺失时在部署阶段就失败、自动保留旧版本，而不是上线后静默跳过校验」。

### 22. AI 单菜谱生成跟随界面语言（F11，见 DECISIONS D-AI7）
- **问题**：`/recipes/generate` 没有语言参数；给 AI 的库存清单是英文规范名，提示词是中文，输出语言随缘；做法名写死「AI 生成」，英文界面也显示中文。
- **实现**：请求加可选 `language`，前端生成弹窗传界面语言；库存清单按语言给名字；提示词写「简体中文 / English」（与周计划共用 `language_instruction()`）；做法名改「AI」。
- **测试**：+6（语言名映射、不传语言时提示词不变、周计划共用、清单名字跟随语言、端到端提示词 + 做法名、接口参数校验）。261 → 267。
- **简历素材**：「把 LLM 输出语言从"随提示词语言漂移"改为显式跟随用户界面语言：grounding 数据与指令同语言，减少模型在两种语言间混写」。

### 23. AI 新建食材带中英名（F10，见 DECISIONS D-AI8）
- **问题**：周计划现编时 AI 新建的食材 `name_i18n` 为空：中文建的食材在英文界面也只显示中文，换语言生成同一种食材会重复建。
- **实现**：工具 schema 加 `names: {en, zh}`；草稿带回生成语言，确认时写 `name_i18n`（AI 没给译名时退回 `{生成语言: 名字}`）；去重时所有名字都参与；不合规的译名清洗掉而不是报错。
- **测试**：+9（名字合并 / 清洗、工具与提示词、建食材写双语、旧客户端不变、译名对规范名去重、译名对译名去重、不命中别人的私有食材、草稿 → 确认的语言往返）。267 → 276。技术债 #23 ✅。
- **简历素材**：「在 LLM 结构化输出里顺带产出双语实体名，零额外调用实现数据层 i18n，并用多语言名做跨语言去重，避免中英文各建一份同一食材」。

### 24. 单菜谱 AI 生成支持「不限库存」（见 DECISIONS D-AI9）
- **起因**：Logan 验证 F11 时发现库存为空就无法生成单菜谱。
- **实现**：请求加 `ingredient_source`（API 默认只用库存，前端默认不限）；单菜谱改走周计划现编的 palette + 配料行 schema + `build_ai_recipe`，只用库存时不允许新建、限定库存食材；弹窗加「食材来源」切换，`SrcBtn` 抽成共用组件。
- **顺带修复**：F1 单菜谱部分 —— 用量按食材单位给，「块」本位食材不再被当成克。
- **测试**：+9（两个 schema 共用配料行、提示词、空库存 + 不限可生成且新食材带中英名、不限也去重、只用库存拒绝新建 / 拒绝库存外食材 / 空库存报错、「块」本位用量、接口参数）。276 → 285。
- **简历素材**：「把两条 AI 生成路径统一成一套 grounding + 结构化输出 + 落库流程，新增"不限库存"模式的同时修复按单位计量的 bug；新用户空库存也能用 AI 生成」。

### 25. AI 新食材不再命中「块」本位食材（F1 剩余部分，见 DECISIONS D-AI10）
- **问题**：AI 新建食材按克给用量，查重命中自建的「块」本位食材时，200 克被存成 200 块。
- **实现**：查重只在按克计量的食材里找；只命中单位本位食材时按克新建。
- **测试**：+4（命中块本位规范名 / 译名时新建、块和克同名并存时复用克的、端到端配料存 200 g）；4 个新测试在旧代码上都失败。285 → 289。BACKLOG F1 ✅。
- **简历素材**：「定位 LLM 输出单位与库内单位不一致导致的营养放大 bug（200 g 被存成 200 块），在查重层按计量单位过滤，修复后用回归测试锁住」。

### 26. AI 新食材的营养优先用 USDA 数据（E2，见 DECISIONS D-AI11）
- **实现**：新模块 `app/ai/usda.py`（FoodData Central 搜索 + 解析 + Redis 缓存 + 降级）；`build_ai_recipe` 先查重，没命中的新食材按英文名并行查 USDA；FDC 编号对上内置种子或自己的旧食材就复用，否则用 USDA 营养新建；查不到退回 AI 估算。
- **迁移** `b8e1f4c2a7d3`：`ingredients` 加 `nutrition_source`、`nutrition_ref_fdc_id`（可空，回填）；`IngredientRead` 返回 `nutrition_source`。
- **配置**：`USDA_API_KEY`（可空 = 关闭）。线上需要在 Fly 加 secret。
- **测试**：+11（解析与热量优先级、查询词选择、没 key 不查、命中和「搜不到」都缓存、出错不缓存且下次重试、用 USDA 营养新建、FDC 对上种子时复用、FDC 对上自己的旧食材时复用、搜不到保留 AI 估算、库内命中和纯中文名不查、接口返回来源）。289 → 300。外部 API 全部 mock。
- **简历素材**：「AI 估算 + 权威数据源校正的双层营养策略：用 LLM 产出的英文名查 USDA FoodData Central，FDC 编号对上内置食材时跨语言复用；外部 API 带超时、30 天缓存与降级，失败不影响生成」。

### 27. 查重命中但热量差太多：USDA 仲裁（B4.4，见 DECISIONS D-AI12）
- **实现**：查重返回最多 5 个候选；命中但每 100 g 热量和 AI 估算差超过 50% 且超过 60 kcal 时，查 USDA 仲裁：USDA 和库里一致就复用，否则跳过该候选、看下一个，都不行就新建。
- **测试**：+7（阈值的相对 / 绝对两条、接近时不查 USDA 直接复用、没 USDA 时新建、USDA 支持库里时复用、USDA 支持 AI 时用 USDA 营养新建、跳到第二个一致的同名候选、按 50 g 基准换算）。300 → 307。CI 没有 Redis，测试里用内存缓存。
- **简历素材**：「为 LLM 实体匹配加营养一致性校验：名字命中但热量偏差过大时，用权威数据源仲裁，避免同名不同物导致的营养错误；外部调用只在可疑时触发」。

### 28. 营养来源标签（见 DECISIONS D-AI11「界面」）
- **实现**：菜谱配料响应加 `ingredient_nutrition_source`；新组件 `NutritionSourceBadge`（USDA 淡灰 / AI 估算琥珀色 / 手填不显示），用在菜谱详情配料和加库存选食材列表；菜谱含 AI 估算配料时营养总计下加一行提示；en / zh 新增 `nutritionSource` 5 个 key。
- **测试**：+1（菜谱详情配料带营养来源）。307 → 308。
- **简历素材**：「数据可信度可视化：区分权威数据源（USDA）与 LLM 估算并在界面标出，让用户知道哪些营养数字可信」。

### 29. 构建依赖固定（F7，见 DECISIONS DEP14）
- **实现**：Dockerfile uv 镜像 `0.13.15@sha256:…`（单独 FROM 阶段）；`setup-uv`、`setup-flyctl` 钉 commit SHA 并带版本注释；CI uv 固定 0.13.15，flyctl 固定 0.5.33（部署与只读诊断一致）；新增 `.github/dependabot.yml`（每月，github-actions + docker，python 只升 3.12 补丁）。
- **验证**：用 uv 0.13.15 跑 `uv sync --locked`（锁文件不变）、ruff、迁移、测试 308 passed；部署步骤合并后在 main 上确认。
- **简历素材**：「把 CI/CD 与容器构建的工具链钉到不可变的 digest / commit SHA，配合 Dependabot 自动升级，实现可复现构建并降低供应链风险」。

### 30. 框架报错也带错误码（F12，见 DECISIONS I18N-4）
- **实现**：新增 `app/core/error_handlers.py`，在 Starlette 的 `HTTPException` 上注册全局处理器：`AppError` 原样放行；字符串 detail 按状态码套码（401 `auth.not_authenticated`、404 `http.not_found`、405 `http.method_not_allowed`、其余 `http.error`），保留 `WWW-Authenticate` / `Allow` 响应头。错误码 32 → 36，en / zh 各加 4 条翻译。422 与 500 刻意不动（理由见 I18N-4）。
- **发现**：BACKLOG 原写「没带 token 返回 403」已过时，现锁定的 FastAPI 0.141 返回 401。
- **测试**：+5（缺 token 401、未知路由 404、方法不对 405、其他状态码兜底、422 保持原格式）。308 → 313。
- **简历素材**：「错误响应契约全覆盖：业务错误与框架错误统一为错误码 + 双语翻译，由契约测试保证每个码都已登记、被使用、有翻译」。

### 31. 中文按拼音排序（F9，见 DECISIONS I18N-5）
- **实现**：迁移 `e6b2d9a4c815` 建 ICU 排序规则 `zh_pinyin`（locale `zh`）；`localized_sort_key` 在中文（zh / zh-CN …）时加 `COLLATE zh_pinyin`，其他语言不变；测试库 `create_all` 前也建同一个 collation。没有新 UI 文案。
- **前提核实**：Neon 支持 ICU（2023-02 changelog）；云端 PG16 实测码位序「牛肉 < 米饭 < 豆腐 < 鸡蛋」→ ICU「豆腐 < 鸡蛋 < 米饭 < 牛肉」。
- **验证**：本地迁移升级 → 回滚 → 再升级通过，`alembic check` 无漂移；测试 313 → 314（新测试在去掉 collation 时失败）。线上需在中文界面「添加库存 → 按名字」确认。
- **简历素材**：「用数据库 ICU 排序规则实现中文拼音排序，而不是额外维护拼音列：零数据回填、无多音字问题，一条迁移 + 一行查询改动」。

### 32. 服务器 500 前端可读（F13，见 DECISIONS I18N-6）
- **实现**：`app/core/error_handlers.py` 新增纯 ASGI 中间件 `UnhandledErrorMiddleware`，挂在 CORS 内层：未捕获异常 → 日志记 `request_id` + 完整堆栈，返回 500 `server.internal_error`（params `request_id`），不回传异常原文；流式响应中途出错不改写。前端 `api.js` 在 `fetch` 失败时抛 `ApiError(status 0)` + `common.networkError`。错误码 36 → 37，en / zh 各 +2 条。
- **验证**：真实 uvicorn 对比，修复前 500 是 `text/plain` 且无 CORS 头（浏览器只见「Failed to fetch」），修复后 JSON + `access-control-allow-origin`；测试 314 → 316。
- **简历素材**：「定位到 Starlette 的 ServerErrorMiddleware 位于 CORS 之外导致 500 在浏览器中表现为网络错误；在 CORS 内层加 ASGI 兜底中间件，500 返回带 request_id 的可翻译错误码，用户可见编号与服务端日志一一对应」。

### 33. 去重重构（F6，见 DECISIONS 修订 2026-12-14 第 7 条）
- **实现**：后端 `meal_plans/services.py` 加 `ingredients_by_variant` + `entry_demand`，采购缺口 / 库存预留 / 完成扣减三处共用；`recipes/services.py` 加 `build_variant`，手动建菜谱与 AI 建菜谱共用。前端 `inventoryView.js` 加 `zoneOptions` / `PICKER_ZONE_KEYS`，三个弹窗 + 库存页的储存区列表共用；新 hook `useEntryCompletion`，今日概览与餐计划页共用完成 / 撤销处理。
- **故意保留的差异**：量化到 0.01 的时机、各处储存区顺序、两页的短缺提示文案、测试夹具 `make_variant` —— 理由见决策。没有新 UI 文案，没有迁移。
- **测试**：+8（`entry_demand` 4、`ingredients_by_variant` 2、`build_variant` 2）。316 → 324；前端 lint + build 通过。
- **简历素材**：「重构前先逐处核对"看起来重复"的代码是否真是同一规则，只合并同一规则、把有意差异参数化，配合全量测试保证零行为变化」。

### 34. 选食材按「最近使用」排序（见 DECISIONS I20）
- **问题**：加库存弹窗的「最近添加」实际是按食材 id 倒序（食材建的时间），内置食材（如白米）入库多少次都排在后面。
- **实现**：`GET /ingredients?sort=recent` 改为按当前用户库存流水里最后一次 `purchase` / `meal_consumption` 的时间倒序，没用过的排后面按 id 倒序；撤销（`meal_reversal` / `reversal_lost`）不算。搜索时仍先按匹配度。不搜索（打开弹窗）时拆两段查：先取用过的，不够一页再按主键补没用过的，避免对 10 万行排序。前端只把中文按钮「最近添加」改为「最近使用」（en 仍是 Recent）。没有迁移。
- **测速**（`docs/BENCHMARKS.md` 第 4 节，10 万食材 + 2000 条流水）：打开弹窗 p50 4.2 ms（旧，按 id）→ 一条 SQL 左连接排序 26.9 ms → 拆两段 **7.2 ms**；搜索场景在噪声内。
- **测试**：+9（入库后排最前、餐次扣减也算、撤销不算、没用过的按 id 倒序、别人的流水不影响、搜索匹配度优先、端到端走 `POST /inventory`、「我的食物」tab、跨「用过 / 没用过」边界翻页）。346 → 355。
- **简历素材**：「复用 append-only 库存流水和已有复合索引实现按使用历史的个性化排序，零迁移；发现单条 SQL 在 10 万行下要全量排序（4 → 27 ms），拆成"已用（有界）+ 未用（主键索引提前停止）"两段查询降到 7 ms，分页语义不变」。

### 35. 采购结算可选单位（BACKLOG E5，见 DECISIONS I21）
- **问题**：E1 之后加库存 / 写配方能按斤、碗填，采购结算还只能按克 / 块填。
- **实现**：清单接口每个条目带上该用户可选的单位（多一次查询）；清单行数量框旁换成 E1 的 `UnitSelect`，预填的缺口量跟着单位换算、用户自己填的数不动；结算弹窗显示「≈ 规范量」；「已买」按用户填的单位显示。购买 / 入库的换算逻辑一行没改。顺手让 `mark_item_purchased` 先入库再标记已购。
- **测试**：+3（清单带单位列表含私人单位、按斤 / 私人碗结算入库量、别人的单位不出现且结算 422 不改条目）。355 → 358；前端 lint + build 通过，临时页面 + Playwright 走查结算流程。
- **简历素材**：「E1 把单位换算收在输入边界、存储一律规范单位；E5 给采购结算加多单位输入时写入路径零改动，只给读接口加一个字段 —— 验证了这个 trade-off」。

### 36. 库存流水 90 天清理（见 DECISIONS I23）
- **问题**：I2 设计的 90 天保留期一直没实现；而 I20 排序和撤销完成餐次都读流水，直接按时间删会让排序丢历史、让撤销算错净额（只删掉一餐的一半流水时）。
- **实现**：新表 `ingredient_last_used`（迁移 `d4f8a2c6e1b3`，从流水回填），入库 / 完成餐次时同事务 upsert，`sort=recent` 改读它。清理逻辑 `app/inventory/retention.py`：入库流水按时间删，挂了餐次的按整餐删；分批 5000 行。运维命令 `app/ops/purge_inventory_ledger.py` + workflow `prod-ledger-purge.yml`（每周一定时 + 手动，默认 dry-run，仓库变量 `LEDGER_PURGE_APPLY` 打开才真删）。
- **测速**（`docs/BENCHMARKS.md` 第 5 节）：打开选食材弹窗 p50 6.7 → **5.0 ms**；搜索场景在噪声内。
- **测试**：+14（时间边界、整餐原子删除、「完成 → 撤销 → 再完成」清理后撤销仍退库存、整餐删光后撤销不退、分批 + 幂等、dry-run 统计、入库 / 扣减写最后使用时间、只短缺不算用过、撤销不改、不回退、清理后排序不变、命令行 `--days` 下限、dry-run 输出、子进程模型注册）。382 → 396。
- **简历素材**：「审计日志与派生读模型解耦：把『最后使用时间』从 append-only 流水里抽成汇总表，流水才能有独立的 90 天保留期；清理按整餐原子删除，保证撤销时按流水求净额回补不出错；顺带读路径 6.7 → 5.0 ms」。

### 协作 / 环境踩坑
- **交付方式**：完整文件打 zip。只改前端的从 `frontend/` 解压（`cp /mnt/c/Users/*/Downloads/xxx.zip ~/projects/mealforge/frontend/`）；前后端都改的从仓库根解压（`~/projects/mealforge/`）。
- **重启后启动顺序**：先开 Docker Desktop → `sudo hwclock -s` → `docker compose up -d postgres redis` → `uv run alembic upgrade head` → 后端、前端**各开一个终端**（端口被占用时 `fuser -k 8000/tcp 5173/tcp`）。
- **WSL 时钟漂移**：睡眠/重启后 Clerk 报 401「Invalid or expired token」→ `sudo hwclock -s` 对时；或 `wsl --shutdown` 重进。
- **Vite 端口回退**：5173 被占会退 5174，后端 CORS 白名单只有 5173 → CORS 报错。用 `npm run dev -- --port 5173 --strictPort` 锁死。

---

## Week 11 — 部署上线 ✅

MealForge 上线，拿到可放简历/面试的公开 URL。

- **后端**：多阶段 Dockerfile + **Fly.io**；Python 3.14 → **3.12** 收敛（部署前必做）。
- **数据**：**Neon**（托管 Postgres）+ **Upstash**（托管 Redis，作可丢加速副本，挂了退回 PG）。
- **前端**：**Cloudflare Pages**（静态 SPA + CDN），调 Fly 后端；Clerk 登录 + CORS/域名白名单打通。
- **CI/CD**：GitHub Actions —— push `main` 跑全测试（ephemeral Postgres），**测试过才部署**。
- README 重写（架构图 + 本地开发流程）；文档整合。

### 部署踩坑（简历素材）
- **Cloudflare Pages 偶发构建失败**：CF v2 构建镜像那步用 asdf 装 `.python-version`（3.12）拉插件时**网络偶发抽风**（日志 `could not read Username for github.com`），整个 build 崩、根本没到 npm/vite。**代码和配置都没问题，Retry 即可**。Root directory 已是 `frontend`。彻底根治可让前端构建不装 Python。
- 教训：**构建本地过、CF 挂 → 先看 CF build log 定位是装依赖阶段还是编译阶段**，两者修法完全不同。

---

## Week 10 — 前端 6 页全功能 ✅

React + Vite + 纯 JS + Tailwind + shadcn；6 个功能页（今日/库存/菜谱/餐计划/采购/营养目标）+ 后端配套（反向推荐三态、`/meal-plans/entries` 日历数据源、采购回流带 location/expires_at）。核心闭环（库存→AI→排餐→扣库存→采购→回流→概览）前端全打通。详见 `CHANGELOG.md` 与 `DECISIONS.md` F 系列。

---

## Backlog

完整分层待办见 `BACKLOG.md`（项目文档）。原始 8 条需求除 A7（缺描述）外已全部完成；剩余待办按「能一次做完的一批」分组处理。
