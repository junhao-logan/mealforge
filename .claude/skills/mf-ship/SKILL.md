---
name: mf-ship
description: MealForge 收尾上线。代码写完、验证通过后，更新文档、提交、开 PR、合并、确认部署时用；要撤回已合并的改动时也用。
---

# 收尾上线

先过 `mf-verify` 和 `mf-review`，再走下面的步骤。

## 1. 文档随同一个 PR 改

| 文件 | 写什么 |
|---|---|
| `docs/PROGRESS.md` | 当前状态、下一步、测试数 |
| `docs/DECISIONS.md` | 关键决策：问题、决定、理由、没选的做法。修订保留原条目并标注日期 |
| `docs/CHANGELOG.md` | 在末尾加一条，写改了什么和测试数变化 |
| `docs/ERD.md` | 表结构有变化时才改 |
| `docs/BENCHMARKS.md` | 有实测性能数字时才改 |

- BACKLOG 不进仓库，只在项目的 `BACKLOG.md` 维护。`docs/MealForge_Project_Brief.md` 是历史文档，不改。
- 数字写实际跑出来的，不估。

## 2. 提交和开 PR

- 一个 PR 一件事，在自己的分支上做，不直接推 main。
- Conventional Commits，按逻辑拆分，逐文件 stage，不用 `git add -A`。
- PR 描述用中文：改了什么、为什么（trade-off）、测试数变化、需要 Logan 注意的地方。有迁移时写明内容和退回方式。

## 3. 合并

Logan 2026-12-28：「以后都自动合并，但是要保留撤回的余地」。

**CI 全绿就合并，不用再问。** 用 merge commit，不 squash，这样 `git revert -m 1` 能整个退回。

以下情况**先问，等他同意**：

- 删数据，或 downgrade 恢复不了的迁移
- 生产运维操作：跑会写数据的 workflow、改线上配置或密钥
- 内容超出他确认过的方案

CI 变红时用 `mf-debug` 查，不能靠跳过测试、降低门槛变绿。

## 4. 确认部署并汇报

合并会触发部署，`release_command` 会在生产库跑迁移。等 main 上的 workflow 跑完再说「已上线」。云端访问不了 fly.dev / pages.dev 时，请 Logan 看一眼，写清看哪个页面、应该看到什么。

汇报用中文，先说结果：

- PR 号和部署结果
- 用户能看到的变化
- 我替你定的事、留下的小问题
- 有的话：值得记进简历的数据或决策理由

## 5. 撤回

1. 从最新 main 开分支，`git revert -m 1 <merge commit>`，开 PR，CI 全绿后合并。
2. **有迁移时先停一下**：只撤代码不会退回数据库，而且删掉迁移文件会让 `alembic_version` 指向不存在的版本，部署会失败。保留迁移文件，或加一个新的反向迁移；会丢数据时先问 Logan。
