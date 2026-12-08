# human-voice

**[English](./README.md) | [简体中文](./README_CN.md)**

> **让 AI 写得像“一个真实的人”，而不是像“公关部、教科书或油腻营销号”。**
> 一套零第三方依赖的**写作 ESLint + 自动闭环改写引擎 + Fact/Term-Lock 校验 + 原生 MCP Server + 在线工作台**（`SKILL.md` + Python 3.10+ + Pyodide 零安装网页版）。

[![Live Playground](https://img.shields.io/badge/Playground-在线免装试玩-2457f5?style=flat-square&logo=googlechrome&logoColor=white)](https://xzciqee081023.github.io/human-voice-skill/)
[![CI](https://github.com/xzciqee081023/human-voice-skill/actions/workflows/ci.yml/badge.svg)](https://github.com/xzciqee081023/human-voice-skill/actions/workflows/ci.yml)
[![Zero Dependency](https://img.shields.io/badge/Python-3.10%2B_零依赖-10b981?style=flat-square)](./hv.py)
[![MCP Ready](https://img.shields.io/badge/MCP-Stdio_原生支持-7c3aed?style=flat-square)](./tools/mcp_server.py)
[![License: MIT](https://img.shields.io/badge/License-MIT-slate?style=flat-square)](./LICENSE)

市面上常见的“去 AI 味 Prompt”（包括不少开源热门模板）大多只有一张禁词表：删掉“值得注意的是”，模型就换成“不可否认的是”；用力过猛时，甚至把技术复盘或学术段落洗成“家人们谁懂啊🔥”的营销号腔，顺手把版本号和实验指标也改丢了。

`human-voice` 把文本去 AI 味做成**“带单元测试的自动化改写流水线”**——5 维量化打分（`0–100`）、防油腻护栏、代码级事实锁/术语锁，不达标自动打回重改，亮绿灯才交稿。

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

| 能力维度 | 纯 Prompt 禁词表 | `human-voice` v3.0 |
| :--- | :--- | :--- |
| **免安装在线试玩** | 自己复制 Prompt 来回贴 | [**浏览器本地 Pyodide 工作台**](https://xzciqee081023.github.io/human-voice-skill/) — 在浏览器沙箱跑同一份 Python 引擎，文本零上传 |
| **自动闭环改写 (`hv.py fix`)** | 改一次听天由命 | **体检 → 改写 → 复检 → Critic 精准打回**；自动保留 Best-of-N 最低风险版本 |
| **防矫枉过正（防油腻）** | 极易洗成微商/播客浮夸腔 | 内置 `over_humanization_score` 护栏，拦截油腻口癖、Emoji 轰炸与学术感叹号 |
| **事实与术语硬锁** | 靠 Prompt 口头嘱咐 | 代码级 **Fact-Lock（数字/版本/日期/代码）** + `--lock-terms` 术语一字不改 |
| **抓第 2 代隐蔽专栏 AI 味** | 抓不到流畅的长文伪人味 | 专项识别元叙事报幕、通稿式枚举、语域割裂、贴标人设与段末警句升华 |
| **原生 MCP & GitHub Action** | 无 | `hv.py mcp` 一键接入 Cursor/Claude/Antigravity；PR 文档门禁 + 可晒图 SVG/PNG 战报卡 |

---

## 4 种开箱即用方式

### 1. 在线免装工作台 & 本地工作台（同一份代码双模运行）
直接打开 [**Online Playground**](https://xzciqee081023.github.io/human-voice-skill/)，或在本地运行 `python hv.py serve`（Windows 可双击 [`launch_inspector.bat`](./launch_inspector.bat)）：
- 原文逐句红/黄病灶高亮 + 一键复制外科修改 Prompt
- **Auto-Loop 一键闭环改写**（支持 DeepSeek / OpenAI / 本地 Ollama），实时查看每轮分数轨迹与红绿逐行 Diff
- 一键导出 **暗夜极客风 SVG / 2x 高清 PNG 战报卡** 与 **个人文风 DNA**

### 2. 统一命令行 `hv.py`（Python 3.10+ 零第三方依赖）
```bash
# 单文件或目录扫描体检（>25 分返回退出码 1，可直接做 CI 门禁）
python hv.py check benchmarks/zh_stealth_ai_before.md --preset essay --with-fix-prompt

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
      - uses: xzciqee081023/human-voice-skill@main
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

更多方法论与演进路线见 [docs/methodology.md](./docs/methodology.md)、[CHANGELOG.md](./CHANGELOG.md) 与 [ROADMAP.md](./ROADMAP.md)。

## License

[MIT](./LICENSE)
