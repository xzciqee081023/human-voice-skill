# Roadmap — `human-voice` 长期演进规划

本项目将作为持续维护的长期开源工程迭代，当前规划如下：

## Phase 1：基础闭环与规则校准（已完成 v2.0）
- [x] L1–L5 量化诊断引擎 + 防油腻护栏（`over_humanization_score`）
- [x] 代码级 `Fact-Lock` 事实核对与 `--lock-terms` 学术/专名术语锁
- [x] 5 大非虚构场景 × 4 种人机协同工作流
- [x] 6 组中英对照 Benchmark + 2 组纯人类零误杀阴性测试

## Phase 2：真实语料实战校准（进行中）
- [ ] 接入用户真实历史文本（涵盖技术复盘、中文长文、学术段落、职场沟通），逐篇跑通诊断与重写并记录误报/漏报案例
- [ ] 根据真实样本反哺 `audit.py` 词库与阈值，沉淀为回归测试用例
- [ ] 打磨真实个人 `voice-profile.md` 模板在长文生成中的抗漂移表现

## Phase 3：开源生态发布与插件化（待用户确认上架后启动）
- [ ] 发布至 GitHub 公共仓库，支持 `npx skills add <owner>/human-voice-skill` 一键安装
- [ ] 增加 GitHub Actions CI（Python 3.10–3.14 矩阵自动跑 `unittest`）
- [ ] 视需求补充可选独立 CLI 打包（`pyproject.toml`）或更多小语种模板
