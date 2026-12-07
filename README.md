# human-voice

> **让 AI 写得像“一个真实的人”，而不是像“公关部、教科书或油腻营销号”。**
> A quantified AI-writing diagnostic, over-humanization guardrail, Fact-Lock/Term-Lock verifier & Voice DNA Agent Skill (`SKILL.md` + zero-dependency Python tools) — Chinese-first & English bilingual.

市面上常见的“去 AI 味 Skill/Prompt”（包括不少开源热门模板）大多只有一份禁词表：删掉“值得注意的是”，模型就换成“不可否认的是”；或者为了降 AI 味用力过猛，直接滑向“家人们谁懂啊”“绝绝子🔥”的油腻营销号腔，甚至把论文术语和代码版本号改丢。

`human-voice` 用一套**零依赖可验证工程闭环**解决上述盲区：

---

## 与纯 Prompt 方案（如 `blader/humanizer`）的核心差异

| 能力维度 | 纯 Prompt 禁词清单 | `human-voice` v2 |
| :--- | :--- | :--- |
| **量化体检与门槛** | 无，改得好不好全凭肉眼盲猜 | `audit.py` 5 维打分（0–100），`<= 25` 才准交稿 |
| **防矫枉过正（防油腻）** | 无，常把书面腔洗成营销号/微商腔 | 内置 `over_humanization_score` 护栏，拦截油腻词/Emoji/学术感叹号 |
| **事实与术语保真** | 靠 Prompt 口头叮嘱 | `--compare` 代码级 **Fact-Lock Diff** + `--lock-terms` 术语硬锁 |
| **中文与国产模型适配** | 偏英文或简单翻译 | 针对中文翻译腔、DeepSeek 金句癖、豆包社媒腔专项校准，且中性句式偶发免误杀 |
| **个人文风克隆** | 直接塞长文，模型易抓主题忘节奏 | `voice_extract.py` 提取句长 CV + 话语标记偏好 + 原句风格锚点（Exemplars） |
| **源头起草模式** | 仅支持“已有草稿润色” | 内置 **4 种工作流**：外科改写 / 反向采访起草 / 口述笔记转成稿 / Voice DNA+Critic |

---

## 5 步工程闭环与 4 种工作模式

```mermaid
flowchart LR
    A["1. audit.py 量化体检<br/>定位 L1-L5 病灶与油腻信号"] --> B["2. 路由工作模式 & 声音锚定<br/>Mode A/B/C/D + Voice DNA / 5大预设"]
    B --> C["3. 一手取材 Grounding<br/>反向采访或保留口述毛边"]
    C --> D["4. 4-Pass 分层重写<br/>拆八股 -> 注实感 -> 调呼吸 -> 保真"]
    D --> E["5. 双门禁回归验收<br/>AI Risk <=25 & 油腻<=25 & Fact/Term-Lock"]
```

- **5 大非虚构预设**：`tech`（技术博客/复盘）、`essay`（深度长文）、`workplace`（职场汇报）、`academic`（学术论文润色，含学术诚信声明与 `--lock-terms`）、`social`（知乎/小红书真实体验）。
- **深度方法论**：详见 [docs/methodology.md](./docs/methodology.md) 与 [ROADMAP.md](./ROADMAP.md)。

---

## 实测 Benchmarks 对比（7 组对照 + 2 组纯人类零误杀验证）

使用仓库内置 [`benchmarks/`](./benchmarks) 实际运行 `audit.py`（`AI Risk Score <= 25` 且 `Over-Humanization <= 25` 为 `PASS`）：

| 测试样本（Preset） | Before 风险 / 油腻分 | After 风险 / 油腻分 | 降幅 / 结论 |
| :--- | :---: | :---: | :---: |
| 中文技术复盘 (`tech`) | **55.3** / 0.0 (FAIL) | **5.9** / 0.0 (PASS) | `-49.4` (0 热点) |
| 中文深度观点 (`essay`) | **52.4** / 0.0 (FAIL) | **2.4** / 0.0 (PASS) | `-50.0` (0 热点) |
| 中文职场复盘 (`workplace`) | **47.8** / 0.0 (FAIL) | **0.7** / 0.0 (PASS) | `-47.1` (0 热点) |
| 英文技术博 (`tech`) | **65.9** / 0.0 (FAIL) | **1.5** / 0.0 (PASS) | `-64.4` (0 热点) |
| 中文学术论文 (`academic`, 锁4术语) | **50.4** / 0.0 (FAIL) | **4.2** / 0.0 (PASS) | `-46.2` (`Term-Lock PASS`) |
| 中文社媒体验 (`social`, 豆包油腻体) | 11.9 / **100.0** (FAIL) | **4.6** / 0.0 (PASS) | 油腻清零 (0 热点) |
| **Gen-2 隐蔽专栏 AI** (`essay`, 锁6法学术语) | **46.1** / 0.0 (FAIL) | **9.3** / 0.0 (PASS) | `-36.8` (`Fact/Term-Lock PASS`) |
| **人类控制组：中文读书随笔** (`essay`) | — | **3.4** / 0.0 (PASS) | **零误杀** (`CV=0.417`) |
| **人类控制组：英文工程评论** (`essay`) | — | **2.2** / 0.0 (PASS) | **零误杀** (`CV=0.503`) |

---

## 快速使用：本地 Web 检验工作台 & 统一 CLI（零依赖）

除了安装为 Agent Skill，本仓库本身就是一个离线可用的 **AI 味文本检验工作台**：

### 1. 启动本地 Web 检验工作台（推荐）
- **Windows**：直接双击 [`launch_inspector.bat`](./launch_inspector.bat)
- **任意平台终端**：
  ```bash
  python hv.py serve
  ```
  自动在浏览器打开 `http://127.0.0.1:8765`，支持：
  - **原文逐句高亮病灶**（点击高亮句查看精确病因与改写建议）
  - **一键复制精准 AI 修改指令（Copy Fix Prompt）**（基于实际病灶 + Term-Lock + Fact-Lock 动态生成）
  - **Before / After 对比**（含 Fact-Lock 数字/版本/日期/代码核对与 Term-Lock 术语锁）
  - **个人文风 DNA 提取**（含话语标记偏好与原句锚点）与 **9 组仓库内置样例一键加载**

### 2. 统一命令行工具 `hv.py`（支持单文件 / 目录批量检验 & CI 门禁）

```bash
# 单文件检验（带自动生成的修复指令），超过 25 分返回退出码 1
python hv.py check benchmarks/zh_stealth_ai_before.md --preset essay --with-fix-prompt

# 批量扫描整个目录并导出 Markdown 报告
python hv.py check ./docs --preset tech --fail-above 25 --report report.md

# Before / After 对比与学术术语硬锁
python hv.py compare benchmarks/zh_academic_before.md benchmarks/zh_academic_after.md \
  --preset academic --lock-terms "注意力机制,消融实验,F1分数,基线模型"

# 提取个人 Voice DNA
python hv.py voice benchmarks/zh_tech_blog_after.md benchmarks/human_control_zh.md \
  --name "My Voice" --output voice-profile.md
```

---

## 快速安装为 Agent Skill（Antigravity / Codex / Claude Code / Cursor）

只需 Python 3.10+（**零第三方依赖**），目录结构兼容通用 Agent Skills 标准（未来上架后亦支持 `npx skills add xzciqee081023/human-voice-skill`）。

### Windows (PowerShell)
```powershell
powershell -ExecutionPolicy Bypass -File .\install.ps1 -Target shared
```

### macOS / Linux
```bash
bash ./install.sh shared
```

`-Target` 支持：`shared`（默认，安装到 `~/.agents/skills/human-voice`，Antigravity 与 Codex 自动共享）、`antigravity`、`codex`、`claude`、`cursor`、`all`。

---

## 命令行独立用法（CLI Quick Start）

如果只单独运行 Skill 内置脚本：
```bash
# 对单篇文章做 L1-L5 量化体检
python skills/human-voice/scripts/audit.py benchmarks/zh_social_before.md --preset social
```

---

## License

[MIT](./LICENSE)
