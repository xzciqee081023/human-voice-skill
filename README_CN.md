# human-voice

**[English](./README.md) | [简体中文](./README_CN.md)**

> **让 AI 写得像“一个真实的人”，而不是像“公关部、教科书或油腻营销号”。**
> 一套零第三方依赖的**写作 ESLint + 自动闭环改写引擎 + Fact/Term-Lock 校验 + 原生 MCP Server + 在线工作台**（`SKILL.md` + Python 3.10+ + Pyodide 零安装网页版）。

[![Release v3.3.0](https://img.shields.io/badge/Release-v3.3.0_Marketplace-111827?style=flat-square&logo=github)](https://github.com/xzciqee081023/human-voice-skill/releases/tag/v3.3.0)
[![PyPI](https://img.shields.io/pypi/v/human-voice?style=flat-square&logo=pypi&logoColor=white&color=3776ab)](https://pypi.org/project/human-voice/)
[![Live Playground](https://img.shields.io/badge/Playground-在线免装试玩-2457f5?style=flat-square&logo=googlechrome&logoColor=white)](https://xzciqee081023.github.io/human-voice-skill/)
[![CI](https://github.com/xzciqee081023/human-voice-skill/actions/workflows/ci.yml/badge.svg)](https://github.com/xzciqee081023/human-voice-skill/actions/workflows/ci.yml)
[![Zero Dependency](https://img.shields.io/badge/Python-3.10%2B_零依赖-10b981?style=flat-square)](./hv.py)
[![MCP Ready](https://img.shields.io/badge/MCP-Stdio_原生支持-7c3aed?style=flat-square)](./tools/mcp_server.py)
[![License: MIT](https://img.shields.io/badge/License-MIT-slate?style=flat-square)](./LICENSE)

市面上常见的“去 AI 味 Prompt”（包括不少开源热门模板）大多只有一张禁词表：删掉“值得注意的是”，模型就换成“不可否认的是”；用力过猛时，甚至把技术复盘或学术段落洗成“家人们谁懂啊🔥”的营销号腔，顺手把版本号和实验指标也改丢了。

`human-voice` 把文本与演示文稿打磨做成**“带单元测试的自动化质检流水线”**——**6 维量化打分（含情感真实度与情绪弧线）+ 4 维整体篇章结构诊断 + PPT 视觉与叙事诊断**，配合防油腻护栏和代码级事实锁/术语锁，不达标自动打回重改。

<p align="center">
  <img src="./docs/assets/workbench-hero.png" alt="Human-Voice Inspector 本地/在线工作台实机截图" width="94%" />
</p>

<p align="center">
  <img src="./docs/assets/audit-card-demo.svg" alt="Human-Voice Before/After 战报卡" width="84%" />
</p>

---

## 3 秒直观对比：同一段话，三种改写结局

| 版本 | 片段效果 | 体检结论 |
| :--- | :--- | :--- |
| **AI 原稿** | “值得注意的是，2025 年从 `v1.4` 升级到 `v2.0` 本质上赋能了团队构建端到端闭环，不仅提升了效率，更重新定义了……” | **FAIL (`55.3`)** · 高频套话与固定对偶 |
| **普通去 AI 味 Prompt** | “家人们谁懂啊！这次更新真的绝绝子🔥，用起来丝滑到飞起！！” | **FAIL (油腻 `100.0`)** · 丢掉 `v1.4 -> v2.0` 与 `2025` |
| **`human-voice` 闭环版** | “2025 年我们把服务从 `v1.4` 升到了 `v2.0`，砍掉两次同步跳转后 p99 延迟降到 110 ms，不过回滚脚本目前还得人工核对。” | **PASS (`5.9`)** · 油腻 `0.0` · **Fact/Term-Lock 100%** |

---

## 为什么选 `human-voice`（vs 纯 Prompt 禁词清单）

| 能力维度 | 纯 Prompt 禁词表 | `human-voice` v3.3 |
| :--- | :--- | :--- |
| **免安装在线 / 离线自托管工作台** | 自己复制 Prompt 来回贴 | [**自托管 Pyodide 网页工作台**](https://xzciqee081023.github.io/human-voice-skill/)（支持 `--bundle-pyodide` 离线无外网 CDN）+ 首页同屏成品对比 |
| **6 维情感与隐蔽专栏诊断** | 抓不到伪抒情和流畅 AI 腔 | 检出标贴式伪抒情、强制正能量升华、段落情感起伏弧线，以及元叙事报幕、通稿枚举和子句均质度 |
| **4 维整体篇章结构诊断** | 只盯单句、不看全文结构 | 零依赖检测开篇清晰度、段落过渡、密度起伏与结尾呼应，输出 `[第N段]` 锚点、依据与优点保留清单 |
| **PPT 叙事与画面质感诊断** | 仅看纯文本 | `hv.py ppt [--render]` + Tab 5：支持分组图形/表格解析、并集留白、可选本机 COM/PyMuPDF 像素质感质检 |
| **普通版 / 专业版提示词 & Auto-Loop** | 改一次听天由命 | `hv.py fix` 自动闭环保留 Best-of-N；工作台支持 **普通版（发任意 AI）/ 专业版** 切换并一键跳转 AI 对话 |
| **防油腻、硬锁与原生生态集成** | 容易丢失事实或变油腻 | `over_humanization_score` 护栏、代码级 **Fact/Term-Lock**、`hv.py mcp`、**GitHub Action (`v3.3.0`)** 与战报卡 |

---

## 4 种开箱即用方式

### 1. 在线免装工作台 & 本地工作台（同一份代码双模运行）
直接打开 [**Online Playground**](https://xzciqee081023.github.io/human-voice-skill/)，或在本地运行 `python hv.py serve --lan`（Windows 可双击 [`tools/launch_workbench.cmd`](./tools/launch_workbench.cmd)）：
- 原文逐句红/黄病灶高亮 + **4 维篇章结构诊断** + **普通版 / 专业版提示词切换**并一键发送给 DeepSeek/豆包/Kimi/ChatGPT 等
- 首页独立 **AI 改写成品同屏对比与二轮精修**、**Auto-Loop 闭环改写**，以及 **Tab 5 PPT 视觉与叙事诊断**
- 一键导出 **暗夜极客风 SVG / 2x 高清 PNG 战报卡** 与 **个人文风 DNA**

### 2. 统一命令行 `hv.py`（文本功能 Python 3.10+ 零第三方依赖）
```bash
# 从 PyPI 一键安装（文本功能零第三方依赖；需要 PPT 视觉诊断可加 [ppt]）
pip install human-voice
# 可选：pip install "human-voice[ppt]"

# 单文件或目录扫描体检（>25 分返回退出码 1，可直接做 CI 门禁，同时输出篇章结构摘要）
python hv.py check benchmarks/zh_stealth_ai_before.md --preset essay --with-fix-prompt

# PPT 分项内容、叙事弧线与画面质感诊断（--render 可选像素级渲染质检）
python hv.py ppt deck.pptx --render --report ppt-report.md

# Auto-Loop 自动闭环改写，直到 AI 风险分 <= 25 且 Fact/Term-Lock 全过
export HV_API_BASE="https://api.deepseek.com/v1"
export HV_API_KEY="sk-..."
python hv.py fix draft.md --preset tech --lock-terms "v2.0,p99" --output clean.md

# Before / After 对比验收与术语硬锁
python hv.py compare before.md after.md --preset academic --lock-terms "注意力机制,消融实验,F1分数"

# 导出可分享 SVG 战报卡
python hv.py card before.md --after after.md --preset essay --output scorecard.svg

# 从历史真迹提取个人 Voice DNA（句长 CV + 话语标记 + 原句锚点）
python hv.py voice sample1.md sample2.md --name "My Voice" --output voice-profile.md
```

### 3. 原生 MCP Server（Cursor / Claude Desktop / Antigravity）
零依赖标准输入输出模式，直接暴露 `audit_text`、`compare_rewrite`、`extract_voice_dna`、`render_audit_card_svg` 四个工具：
```json
{
  "mcpServers": {
    "human-voice": {
      "command": "python",
      "args": ["/path/to/human-voice-skill/hv.py", "mcp"]
    }
  }
}
```

### 4. GitHub Action 文档写作门禁
```yaml
name: Human-Voice Quality Gate
on: [pull_request]

jobs:
  prose-lint:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: xzciqee081023/human-voice-skill@v3.3.0
        with:
          paths: "docs/,README.md"
          preset: "tech"
          fail-above: "25"
          comment-pr: "true"
```

---

## 实测 Benchmarks 对比（10 组对照 + 2 组纯人类零误杀验证）

基于 [`benchmarks/`](./benchmarks) 实测（`AI Risk <= 25` 且 `Greasy <= 25` 为 `PASS`）：

| 测试样本 (`Preset`) | Before (风险 / 油腻) | After (风险 / 油腻) | 降幅 / 结论 |
| :--- | :---: | :---: | :---: |
| 中文技术复盘 (`tech`) | **55.3** / 0.0 (FAIL) | **5.9** / 0.0 (PASS) | `-49.4` (0 热点) |
| 中文深度观点 (`essay`) | **52.4** / 0.0 (FAIL) | **2.4** / 0.0 (PASS) | `-50.0` (0 热点) |
| 中文职场复盘 (`workplace`) | **47.8** / 0.0 (FAIL) | **0.7** / 0.0 (PASS) | `-47.1` (0 热点) |
| 英文技术博 (`tech`) | **65.9** / 0.0 (FAIL) | **1.5** / 0.0 (PASS) | `-64.4` (0 热点) |
| 中文学术论文 (`academic`, 锁4术语) | **50.4** / 0.0 (FAIL) | **4.2** / 0.0 (PASS) | `-46.2` (`Term-Lock PASS`) |
| 中文社媒体验 (`social`, 豆包油腻体) | 11.9 / **100.0** (FAIL) | **4.6** / 0.0 (PASS) | 油腻清零 (0 热点) |
| **Gen-2 隐蔽专栏 AI** (`essay`, 锁6法学术语) | **46.1** / 0.0 (FAIL) | **9.3** / 0.0 (PASS) | `-36.8` (`Fact/Term-Lock PASS`) |
| **DeepSeek 公众号体** (`essay`, 锁4术语) | **37.1** / 0.0 (WARN) | **2.7** / 0.0 (PASS) | `-34.4` (`Fact/Term-Lock PASS`) |
| **GPT/Claude 破折号技术复盘** (`tech`, 锁4术语) | **55.0** / 0.0 (FAIL) | **3.7** / 0.0 (PASS) | `-51.3` (`Fact/Term-Lock PASS`) |
| **WP:AISIGNS 英文学术体** (`academic`, 锁4术语) | **55.2** / 0.0 (FAIL) | **2.9** / 0.0 (PASS) | `-52.3` (`Fact/Term-Lock PASS`) |
| **人类控制组：中文读书随笔** (`essay`) | — | **3.4** / 0.0 (PASS) | **零误杀** (`CV=0.417`) |
| **人类控制组：英文工程评论** (`essay`) | — | **2.2** / 0.0 (PASS) | **零误杀** (`CV=0.503`) |

---

## 安装为 Agent Skill

兼容 Antigravity / Codex / Claude Code / Cursor：

- **Windows (PowerShell)**：`powershell -ExecutionPolicy Bypass -File .\install.ps1 -Target shared`
- **macOS / Linux**：`bash ./install.sh shared`

更多方法论、贡献指南、安全策略与演进路线见 [docs/methodology.md](./docs/methodology.md)、[CONTRIBUTING.md](./CONTRIBUTING.md)、[SECURITY.md](./SECURITY.md)、[CHANGELOG.md](./CHANGELOG.md) 与 [ROADMAP.md](./ROADMAP.md)。

## License

[MIT](./LICENSE)
