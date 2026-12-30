# MealForge 工作约定

AI 膳食规划 + 营养追踪。后端 FastAPI + SQLAlchemy async + Postgres（`app/`），前端 React + Vite（`frontend/`）。

开始任务先读 `docs/PROGRESS.md`。决策查 `docs/DECISIONS.md`，它很长，按关键词搜。

## 必守

- 用中文和 Logan 交流。
- 先出方案，他确认后再写代码；纯文档小修除外。一次只做一件事。
- 新 UI 文案都走 `t()`，en 和 zh 一起加。
- 以后升级可能用到的预留代码保留。
- 文档随同一个 PR 改。CI 全绿自动合并（merge commit）；删数据、不可逆迁移、生产运维操作先问。

## 流程 skill

到了对应阶段，先读对应文件再做。Skill 工具里没有列出时，直接读文件，效果一样。只读当前需要的，不用一次全读。

| 什么时候 | 读 |
|---|---|
| 新功能、改行为、重构，动手之前 | `.claude/skills/mf-plan/SKILL.md` |
| 改后端行为或写测试 | `.claude/skills/mf-tdd/SKILL.md` |
| bug、测试失败、CI 变红 | `.claude/skills/mf-debug/SKILL.md` |
| 准备说「完成」或提交之前 | `.claude/skills/mf-verify/SKILL.md` |
| 开 PR 前自查、收到审查意见 | `.claude/skills/mf-review/SKILL.md` |
| 更新文档、开 PR、合并、撤回 | `.claude/skills/mf-ship/SKILL.md` |

简单问答不用读 skill。Logan 当下说的话优先于这里和各个 skill。
