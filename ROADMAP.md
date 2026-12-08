# Roadmap — `human-voice` 长期演进规划

本项目将作为持续维护的长期开源工程迭代，当前规划如下：

## Phase 1：基础闭环与规则校准（已完成 v2.0–v2.2）
- [x] L1–L5 量化诊断引擎 + 防油腻护栏（`over_humanization_score`）
- [x] 代码级 `Fact-Lock` 事实核对与 `--lock-terms` 学术/专名术语锁
- [x] 5 大非虚构场景 × 4 种人机协同工作流 + Gen-2 隐蔽专栏 AI 味规则
- [x] 本地离线 Web 检验工作台 + `hv.py` 统一 CLI
- [x] 7 组中英对照 Benchmark + 2 组纯人类零误杀阴性测试

## Phase 2：工程化放大与生态入口（已完成 v3.0）
- [x] Auto-Loop 测试驱动闭环改写引擎（`hv.py fix` + `/api/autofix` + Best-of-N 回退保护）
- [x] 零依赖 stdio MCP Server（`hv.py mcp`）与 GitHub Action PR 质量门禁（`action.yml`）
- [x] 浏览器零安装在线工作台（GitHub Pages + Pyodide 单一数据源）+ 可分享 SVG/PNG 战报卡
- [x] 双语 README（英文主入口 + 中文版）与 Python 3.10–3.14 CI 矩阵

## Phase 3：真实语料训练与持续校准（进行中）
- [ ] 接入用户真实历史长文与多体裁测试语料，逐篇跑通诊断与重写并沉淀误报/漏报 Regression Case
- [ ] 打磨真实个人 `voice-profile.md` 模板在长文生成中的抗漂移表现
- [ ] 支持 `npx skills add` 生态索引与可选 `pyproject.toml` 独立分发
