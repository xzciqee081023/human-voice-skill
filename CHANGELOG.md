# Changelog

## v3.3.0 — 2026-12-13
### 情感真实度、4 维篇章诊断、PPT 视觉/叙事诊断与工作台全链路升级
- **第 6 维「情感真实度与情绪起伏」与同屏成品对比**（`audit.py` + `inspector_core.py` + Web 工作台）：检出标贴式伪抒情、强制鸡汤升华与段落情绪弧线，并在首页直接提供独立成品粘贴对比与二轮精修。
- **零依赖 4 维篇章结构诊断**（`tools/discourse_audit.py`，Pyodide 全端可用）：从开篇清晰度、段落过渡、信息密度起伏与结尾呼应给出 `[第N段]` 锚点、修改依据与优点保留清单。
- **PPT 叙事、版式与画面质感诊断**（`tools/ppt_audit/` + `hv.py ppt [--render]` + Web Tab 5）：支持 `python-pptx` 结构提取（含 `GROUP`/表格、并集留白与长 PPT 归一化）及可选本机 PowerPoint COM / LibreOffice + PyMuPDF + Pillow 像素质感质检（对齐抖动、画面发灰/过曝与边缘拥挤）。
- **工作台交互与自托管离线包**：支持「普通版（发任意 AI）/ 专业版」提示词一键切换与多 AI 快捷发送、`tools/build_pages.py --bundle-pyodide` 全自托管离线打包与 `--lan` 局域网绑定。

## v3.1.0 — 2026-12-08
### 2025–2026 前沿模型盲区自训练校准（3 组真实语体回归样本）
- **新增 3 组对照 Benchmark**（总计 12 组内置样本）：`zh_deepseek_essay`（DeepSeek 公众号降维打击体）、`en_stealth_tech`（GPT/Claude 高频破折号技术复盘）、`en_academic`（Wikipedia `WP:AISIGNS` 英文学术伪客观升华体）。
- **`audit.py` 规则校准**（严格保持 2 组纯人类控制集零误杀）：
  - 中文：补入 `降维打击 / 抢占用户心智 / 颗粒度 / 熵增 / 破局之道`、`说白了/说到底`、`背后折射出` 与 `不在于…而在于`（`min_hits=2` 容错）。
  - 英文：补入 `Here's the catch / Let's unpack / The real kicker / sheds light on / quietly reshaping / offers valuable insights into / notably`、扩展 `isn't just about ... it's ...`、新增 `Trailing -ing inflation` 尾随意义升华检测，以及高密度 Em-Dash（`—`）滥用告警。
- **校准成效**：3 组训练样本检出分分别从盲区 `13.8 / 9.9 / 33.7` 提升至 `37.1 / 55.0 / 55.2`，5-Pass 改写后降至 `2.7 / 3.7 / 2.9` 且 `Fact-Lock` 与 `Term-Lock` 100% 通过。

## v3.0.0 — 2026-12-08
### Auto-Loop 闭环改写、MCP/Action 原生入口与浏览器零安装工作台
- **Auto-Loop 闭环自动改写**（`tools/auto_fixer.py` + `hv.py fix` + `POST /api/autofix`）：支持任意 OpenAI 兼容端点（DeepSeek/OpenAI/Ollama），自动执行「初检 → 改写 → 复检 → Critic 定向打回」闭环并保留 Best-of-N 最优版本，支持行级 Diff 展示。
- **暗夜极客风战报卡导出**（`tools/card_svg.py` + `hv.py card` + `POST /api/card`）：纯 Python 生成单篇体检卡与 Before/After 分数跳水对比卡（SVG & 浏览器 2x PNG）。
- **零依赖原生 MCP Server & GitHub Action**（`tools/mcp_server.py` + `hv.py mcp` + `action.yml` + `tools/ci_check.py`）：暴露 `audit_text`、`compare_rewrite`、`extract_voice_dna`、`render_audit_card_svg`，并支持 PR 写作质量门禁与 shields.io 徽章 JSON。
- **双模零安装 GitHub Pages 在线工作台**（`tools/build_pages.py` + `.github/workflows/pages.yml`）：静态模式下通过 Pyodide 在浏览器沙箱直接运行同一份 Python 源码（隐私零上传）。
- **门面与 CI 升级**：切换英文主入口 [README.md](./README.md) + 完整中文 [README_CN.md](./README_CN.md)，嵌入实机截图与战报卡，新增 Python 3.10/3.12/3.14 CI 矩阵。

## v2.2.0 — 2026-12-07
### 本地文本检验工作台与统一 CLI（双形态工具化）
- **本地 Web 检验工作台**（`tools/inspector_server.py` + `tools/static/index.html` + `launch_inspector.bat`）：零依赖纯标准库离线运行，支持原文逐句红/黄高亮、点击查看单句病因、**一键复制精准 AI 修复指令**、导出 Markdown 报告、Before/After Fact/Term-Lock 对比、Voice DNA 提取，以及一键加载仓库内置 9 组样例。
- **统一命令行工具 `hv.py`**：支持 `check`（单文件/递归目录批量扫描、`--fail-above` 门禁退出码、`--report` 导出）、`compare`、`voice`、`serve`。
- **服务层抽取**（`tools/inspector_core.py`）：100% 复用 `skills/human-voice/scripts/` 同一套引擎，无规则双写分叉。

## v2.1.0 — 2026-12-07
### 实战校准升级（Gen-2 隐蔽专栏 AI 味识别与 5-Pass 重构）
- **攻克第 2 代隐蔽 AI 味**：提炼并落地 5 大底层生成逻辑（全量展平枚举、元叙事脚手架/替读者感慨、语域割裂与贴标人设打卡、单段微型闭环与流水长复句、二阶专栏修辞坍缩）。
- **`audit.py` & `text_utils.py` 升级**：
  - 新增 `extract_clause_lengths`，增加超长流水句与子句均质度检查、通稿式枚举句检测、设问拐杖检测、段首承上启下率与贴标人设检测。
  - 修复 `Fact-Lock` 日期子串误报（如 `2025年12月1日` 已覆盖 `12月1日`）。
- **规程与方法论升级**：`rewrite-playbook.md` 从 4-Pass 升级为 **5-Pass（新增 Pass 0：焦点剪裁与拆脚手架）**；新增真实法学思考题实战 Benchmark `zh_stealth_ai`（原漏检 `7.1` → 精准抓出 `46.1 FAIL` → 5-Pass 重构降至 `9.3 PASS` 且 `Fact/Term-Lock` 全过）。

## v2.0.0 — 2026-12-07
### 核心升级（对标 GitHub 开源标杆并解决全网共性盲区）
- **5 大非虚构场景预设**：新增 `social`（小红书/知乎去营销号油腻体），并强化 `academic` 场景（学术诚信声明 + `--lock-terms` + 分段微创）。
- **4 种人机协同工作流**：新增 `workflows.md`，覆盖外科手术改写（Mode A）、反向采访起草（Mode B）、口述/笔记转成稿（Mode C）、个人 Voice DNA + Critic 复审循环（Mode D）。
- **`audit.py` v2 升级**：
  - 引入中性句式（如 `不是…而是`、`不仅…还`）频次宽容阈值，消除正常中文误杀。
  - L4 实感改为「正向具体锚点 + 负向空心大词密度」双向评估，堵死靠塞 1~2 个数字刷分的漏洞，同时保护纯观察散文。
  - 新增第 6 项护栏 **`over_humanization_score`**，精准拦截“家人们/绝绝子/Emoji 轰炸/学术感叹号/抖音碎句体”。
  - `--compare` 新增代码级 **Fact-Lock（数字/版本/日期/行内代码 Diff）** 与 **`--lock-terms` 术语硬锁**。
  - 补充中文翻译腔（密集“的”字长定语链/被字句）与国产大模型高频金句癖规则。
- **`voice_extract.py` v2 重做**：移除伪中文切片逻辑，改为提取**话语标记偏好（转折/因果/口语缓冲）**并自动精选 2~3 条**原句风格锚点（Few-shot Exemplars）**。
- **Benchmarks 扩充**：新增学术对照组、社媒去油腻对照组，以及中英文纯人类原稿零误杀阴性控制组。

## v1.0.0 — 2026-12-07
- 初始版本：5 层 AI 写作差距方法论、零依赖 `audit.py` / `voice_extract.py`、4 组基础 Benchmark 与跨平台安装脚本。
