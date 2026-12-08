---
name: human-voice
description: >-
  Diagnose and rewrite AI-sounding prose into natural, grounded human writing
  with quantified auditing, over-humanization guardrails, Fact-Lock/Term-Lock
  verification, and personal Voice DNA extraction (Chinese-first & bilingual).
  Use this skill when the user asks to humanize text, remove AI tone ("去AI味" /
  "像人话"), avoid greasy clickbait overcorrection, polish tech blogs, essays,
  workplace updates, social posts, or academic prose, interview-draft from
  scratch, turn spoken transcripts into prose, or extract a personal voice profile.
---

# Human Voice — 量化去 AI 味与真实表达套件（v3.0）

通过「**量化体检 → 声音锚定 → 一手取材 → 5-Pass 分层重写 → Fact/Term-Lock & 防油腻双门禁**」工程闭环，不仅清除低级 AI 套话，也拦截第 2 代“专栏伪人味”（通稿枚举、元叙事报幕、语域割裂、人设打卡、替读者感慨）与“越改越油腻”。

---

## 脚本与按需参考手册（Progressive Disclosure）

- **量化体检与对比**：[audit.py](./scripts/audit.py)（零依赖 Python 3.10+）
- **个人文风 DNA 提取**：[voice_extract.py](./scripts/voice_extract.py)（零依赖 Python 3.10+）
- **按需加载参考**（只读当前任务需要的手册）：
  - 4 种协同工作流路由：[workflows.md](./references/workflows.md)
  - L1–L5 病灶与防油腻红线：[diagnosis-framework.md](./references/diagnosis-framework.md)
  - 5 大非虚构场景预设（`tech / essay / workplace / academic / social`）：[presets.md](./references/presets.md)
  - 最小干预与 5-Pass 重写规程：[rewrite-playbook.md](./references/rewrite-playbook.md)

---

## 意图路由（根据用户需求选择工作流）

1. **已有草稿 / 论文段落要去 AI 味或润色** → 走 **Mode A（外科手术式改写）**，读取 [presets.md](./references/presets.md) 对应场景 + [rewrite-playbook.md](./references/rewrite-playbook.md)。
   - 学术或强技术文本，务必提取核心术语传给 `--lock-terms "术语1,术语2"`。
2. **只给题目，想从零写出有真实观点的文章** → 走 **Mode B（反向采访式起草）**，按 [workflows.md](./references/workflows.md) 先问 3~5 个具体问题取材再动笔。
3. **发来语音口述转文字或零散笔记** → 走 **Mode C（口述转成稿）**，保留原话毛边与个人节奏，严禁漂白成公关书面语。
4. **提供过往范文要模仿个人文风，或写 >1,200 字长文** → 走 **Mode D（Voice DNA + Critic 复审）**，先跑 `voice_extract.py` 生成含原句锚点的 `voice-profile.md`。

---

## 必跑命令行门禁

```bash
# 1. 单稿体检
python ./scripts/audit.py <draft.md> --preset <tech|essay|workplace|academic|social> [--lock-terms "A,B"]

# 2. 提取个人文风 DNA（1~3 篇真实旧作）
python ./scripts/voice_extract.py sample1.md sample2.md --name "Author" --output voice-profile.md

# 3. 改写后回归对比（交付前必跑）
python ./scripts/audit.py --compare <before.md> <after.md> --preset <preset> [--lock-terms "A,B"]
```

> 若在仓库根目录工作，亦可使用统一 CLI 扩展入口：`hv.py fix`（Auto-Loop 闭环改写）、`hv.py card`（导出战报卡）与 `hv.py mcp`（stdio MCP Server）。

### 交付验收标准（Hard Gate）
必须同时满足以下条件才可交付，未过线则针对剩余热点继续微调：
1. `ai_risk_score <= 25`（`PASS`）
2. `over_humanization_score <= 25`（未触发油腻/营销号/过度拟人反弹）
3. `Fact-Lock` 无意外缺失的数字/版本号/日期/行内代码，且无凭空编造数字
4. 若指定了 `--lock-terms`，`Term-Lock` 必须 `PASS`（100% 原样保留）

---

## 交付输出格式
1. **最终成稿**（直接可复制使用）。
2. **极简体检对比**：一行交代 `AI Risk Score`（前 → 后）、`Over-Humanization`、`句长 CV` 与 `Fact-Lock / Term-Lock` 状态；若有缺失的一手细节，用 `[建议补充: ...]` 标出。
