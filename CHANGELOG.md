# Changelog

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
