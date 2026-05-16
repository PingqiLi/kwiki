---
name: ingest
description: 单篇全流程入库：clip（如需）→ 两步分析+生成 → 别名解析 → 引用校验 → 跨链建议 → 更新 manifest
---

将以下来源完整入库到 wiki：

**来源：** $ARGUMENTS

如果 $ARGUMENTS 为空，提示用户提供 URL 或文件路径。

---

## 第一步：Clip（路由交给脚本）

```bash
uv run python .claude/scripts/clip.py "$ARGUMENTS"
```

根据返回的 JSON `status` 字段决定下一步：

| status | 处理方式 |
|--------|---------|
| `skip` (already_ingested) | 告知用户已入库；若 reason 含 hash_mismatch 则继续到第二步 |
| `skip` (already_clipped) | 直接跳到第二步，path 字段即文件路径 |
| `clipped` | 继续到第二步 |
| `needs_webfetch` | WebFetch + Jina fallback，写文件后 manifest add |
| `pending` | 告知失败，停止 |

**通用网页处理（needs_webfetch）：**
1. WebFetch `fetch_url`；失败则 WebFetch `jina_url`
2. 将内容写入 `suggested_path`，frontmatter 包含 source_url / clipped_at / title / category / status / fetched_via
3. `uv run python .claude/scripts/manifest.py add "{URL}" --path ... --category 02-articles --title ...`
4. 两者均失败 → `manifest.py update --status pending --error "..."`, 停止

---

## 第二步：读取全文

- arxiv 文件（frontmatter 含 `arxiv_id`）：
  1. WebFetch `https://arxiv.org/html/{arxiv_id}`
  2. 404 → WebFetch `https://ar5iv.labs.arxiv.org/html/{arxiv_id}`
  3. 均失败 → 用 abstract，sources/ 页顶部注 `> ⚠️ 全文获取失败，仅基于 abstract`
- 其他：直接 Read 文件

---

## 第三步：Stage 1 — 结构化分析（不写 wiki）

向自己输出严格的 JSON（无解释，无 markdown 代码块），schema：

```json
{
  "language": "zh|en",
  "page_to_create": {
    "slug": "<canonical 名称>",
    "category": "concepts|entities|sources|synthesis",
    "title": "<显示名>",
    "aliases": ["<其他形式 1>", "<其他形式 2>"],
    "sources": ["<raw 文件名>"]
  },
  "entities_mentioned": [
    {"slug": "<已存在 slug 或新建>", "action": "create|update", "evidence": "<原文片段>"}
  ],
  "concepts_covered": [
    {"slug": "<已存在 slug 或新建>", "action": "create|update", "evidence": "<原文片段>"}
  ],
  "contradictions": [
    {"existing_page": "<slug>", "existing_claim": "<...>", "source_claim": "<...>"}
  ],
  "key_claims": ["<声明 1>", "<声明 2>"]
}
```

**关键约束**：

- entities/concepts 的 `slug` 字段，先用 `uv run python .claude/scripts/aliases.py resolve "<候选名>"` 检查是否已存在 canonical
  - 已存在 → action: "update"，slug 用返回的 canonical
  - 不存在 → action: "create"，slug 用规范的新名（英文缩写优先于全称，已有约定中文优先）

- **别名覆盖度（按类别）**：尽量满足下列覆盖，不强制但建议 LLM 努力填：

  | 类别 | 期望 aliases 覆盖 |
  |------|------------------|
  | concepts (算法、方法 — PPO、GRPO、DPO 等) | **中英成对**（如 `["Proximal Policy Optimization", "近端策略优化"]`），否则跨语言 query 命中率低 |
  | concepts (训练范式、技术要点) | 至少 1 个等价形式（中文 OR 英文 OR 缩写） |
  | entities (机构、团队 — OpenAI、阿里通义) | 原名优先，aliases 含可能的英文/中文别称（如 OpenAI ↔ "Open AI"），不强求 |
  | entities (模型、benchmark — Qwen3-VL、MMLU) | 缩写 + 全称 至少一对（如 MMLU + Massive Multitask Language Understanding） |
  | sources (论文/文章) | 限定：arxiv ID（如 `2409.19256`）+ 关键标识标题（如 `HybridFlow EuroSys 2025`），通常 ≤ 2 条；不要堆砌"论文"、"paper" 这类无歧义价值的后缀 |
  | synthesis (跨资料综合) | **默认 `aliases: []`**。synthesis 标题是描述性短语（"X vs Y"、"X 训练流程"），不存在"同物异名"现象，且 synthesis 通过图扩展抵达，不通过 alias resolve。仅在标题确有公认别名时（极少）列 1 条 |

  常见同义形式：缩写、全称、首字母、中英、连字符变体（`chain-of-thought` ↔ `Chain of Thought` ↔ `CoT`）。代码侧已用 `aliases.normalize_alias_key()` 做格式归一化，但**跨语言同义靠 LLM 在这里显式标注**——normalize 解决不了 `chain-of-thought` ↔ `思维链`。

- **aliases 硬约束**（违反必须自查重写）：
  1. **不得自指**：aliases 不得包含与 title 完全相同（含大小写/连字符归一化后）的字符串
  2. **不得混入其他 wiki 页面的 title**：例如 `veRL` 的 aliases 不得含 `HybridFlow`（HybridFlow 是独立页面）。alias 表达"同一对象的不同写法"，不是"相关概念"。要表达"相关概念"用正文 wikilink
  3. **不得是 title 的纯反序/换序**：`AReaL vs veRL` 的 aliases 不得含 `veRL vs AReaL`（无 retrieval 价值，alias resolve 走 normalize 已等价处理）
  4. **不得是 title 加同义后缀**：`HybridFlow paper` 不应作为 source 页 aliases（"paper"对 source 页是冗余的）

- 矛盾必须显式列出，不能藏在叙述里

校验 Stage 1 输出（必须）：

```bash
echo '<above json>' | uv run python -c "
import json, sys
d = json.load(sys.stdin)
assert 'page_to_create' in d, 'missing page_to_create'
assert 'language' in d, 'missing language'
for k in ('entities_mentioned', 'concepts_covered', 'contradictions', 'key_claims'):
    assert k in d, f'missing {k}'
print('ok')
"
```

失败则重写 Stage 1 输出（最多 2 次重试）。Stage 1 输出**不写入 wiki**，仅作为 Stage 2 的 hidden context。

---

## 第三步.5：扶正配角概念（代码，带 3+ refs 门槛）

Stage 1 标 `action: update` 但 wiki 里没对应 canonical 的条目，**只有当该 slug 已被 ≥ 3 个不同 source 引用**时才升格成 `action: create + stub: true`。否则保持 `update` 不动，引用次数累积在 `.forward_refs.json` 里等下次。

**为什么有门槛**：参考"LLM Wiki 隐藏陷阱"实战经验——低门槛 stub-promote 会让 wiki 累积大量低价值概念页面（孤立、无 inbound link、占索引），且每个新建页都会触发下游图遍历，token 成本失控。设 3 是个保守值，可通过 `--threshold` 调。

```bash
# 把 Stage 1 输出落盘
echo '<stage1 json>' > /tmp/stage1.json

# 跑 stub 升级（默认 threshold=3；--threshold N 可调）
uv run python .claude/scripts/ingest_validate.py promote-stubs \
  --stage1 /tmp/stage1.json \
  --source-slug "<source 文件名 stem>" \
  > /tmp/stage1-augmented.json

# 检查 _promotions（已升格）与 _deferred（仍在累积）
cat /tmp/stage1-augmented.json | python3 -c "
import json, sys
d = json.load(sys.stdin)
p = d.get('_promotions', [])
df = d.get('_deferred', [])
if p:
    print(f'Promoted to stubs: {len(p)} concepts/entities')
    for x in p:
        print(f'  - {x[\"slug\"]} ({x[\"category\"]})')
if df:
    print(f'Deferred (under 3-ref gate): {len(df)} concepts/entities')
    for x in df:
        print(f'  - {x[\"slug\"]} ({x[\"category\"]}): {len(x[\"refs\"])}/3 refs, need {x[\"needed\"]} more')
"
```

Stage 2 必须用 `/tmp/stage1-augmented.json` 作 hidden context。**Deferred 条目不写 wiki 页面**——它们的 wikilink 在正文里保留为 forward ref，等够 3 个 source 后下次 ingest 自动建 stub。

`.forward_refs.json`（gitignored）持久化 deferred 计数，跨 ingest 累积。如果该 slug 后来被某次 ingest 直接 `page_to_create`，自动从 forward_refs 移除。

---

## 第四步：Stage 2 — 生成页面

基于 Stage 1 的 JSON 写出最终页面。**不要重复 Stage 1 的分析叙述**——那是上一步的工作。

为每个 `page_to_create` / action="create" 的 entities/concepts 生成完整 markdown：

```yaml
---
title: <title>
category: <category>
tags: [...]
aliases: [...]    # 来自 Stage 1
sources: [...]    # 必填
summary: ≤200字
provenance:
  extracted: 0.X
  inferred: 0.X
  ambiguous: 0.X
created: <today>
updated: <today>
---

正文，含 [[wikilinks]] 和 [N] 引用
```

**写正文规则**：
- 直接提取的声明无标记
- 推断声明用 `^[inferred]`
- 矛盾声明用 `^[ambiguous]`
- 每个事实声明后用 `[N]` 标注来源序号
- 引用其他 wiki 页面用 `[[X]]`，可以用任何形式（中文/英文/缩写），代码会改写为 canonical

**Contradiction callout（处理 Stage 1 `contradictions` 字段）**：

对 Stage 1 每条 `{existing_page, existing_claim, source_claim}` contradiction，**在 existing_page 的 action=update 内容里**插入 Obsidian callout，格式如下：

```markdown
> [!conflict] 与 [[<本次 source 的 page_to_create slug>]]（{YYYY-MM-DD}）
> **本页 (from earlier source)**：<existing_claim>
> **[[<source slug>]] 声称**：<source_claim>
```

约束：
- callout 必须以 `> [!conflict]` 开头，单行，紧跟一个 `[[wikilink]]` 指向 contradicting source 的 page_to_create slug
- 不要在新建的 page_to_create 里复制 callout——只放在被挑战的现有页面
- 不要 inline 解决冲突。callout 是给人看的标记，等用户/未来 ingest 决定哪一方对
- `lint_report.py` 会扫所有 `> [!conflict]` 行，归入 `unresolved_conflicts` 类别报告

Lint 把 callout 当一类公民：每条 callout 在 wiki 里持续存在直到被显式删除（即用户判定哪一方对、改写正文、移除 callout）。

**Stub 页处理（item.stub === true）：**

对每个 `stub: true` 标记的 entity/concept，**写最小骨架**：

```yaml
---
title: <slug>
category: <item.category>
tags: []
aliases: [<Stage 1 的 aliases，如有>]
sources: ["<source 文件名>"]
summary: 来自 [[<source_slug>]] 的引述，待后续 ingest 补全。
created: <today>
updated: <today>
---

> 此页由 [[<source_slug>]] ingest 时自动建立。后续相关论文 ingest 会逐步补全主体内容。

## 当前已知

{把 Stage 1 该 item 的 evidence 字段原文抄下来，1-2 句话}
```

**关键约束**：
- 不要扩写、不要推测、不要列你"知道但本 source 没说的"
- 只把 source 里关于这个概念的简短提及搬过来
- aliases 尽量从 Stage 1 提取（中英、缩写）
- 后续 ingest 别的论文时，这个骨架会被合并补全

每个 action="update" 的页面：先 Read 原文件，按合并策略修改（不追加，整合）。

---

## 第五步：代码处理（确定性写入）

对每个新生成或更新的页面 `<path>`，按顺序执行：

```bash
# A. 通过 alias 改写所有 [[X]] 为 canonical
echo '<page content>' | uv run python .claude/scripts/aliases.py rewrite-stdin > /tmp/page.md

# B. 自动追加 References 节（基于 frontmatter sources）
cat /tmp/page.md | uv run python .claude/scripts/citations.py ensure-stdin > /tmp/page2.md

# C. 校验 [N] 引用完整性（exit 1 表示失败）
cat /tmp/page2.md | uv run python .claude/scripts/citations.py validate-stdin
```

如果 C 失败：回到 Stage 2 重写这个页面（修补 [N] 标记），再走 A→B→C。最多重试 2 次。

```bash
# D. 安全写入（自动备份到 .wiki-history/）
cat /tmp/page2.md | uv run python .claude/scripts/safe_write.py "<path>" --content-from-stdin
```

---

## 第六步：跨链建议（可选，仅新建页面）

```bash
uv run python .claude/scripts/graph.py rebuild
```

对每个新建的 slug，找 4 信号 score > 3.0 的非邻居页：

```bash
uv run python .claude/scripts/graph.py score "<new_slug>" "<candidate_slug>"
```

判断：原文是否提及 candidate？提及但未链接的，在新页正文中插入 `[[candidate]]`，重新走第五步 A→B→C→D。

不强制——若 LLM 已经写得好，可跳过。

---

## 第七步：重建索引 + 更新 manifest/log/hot

```bash
uv run python .claude/scripts/aliases.py rebuild
uv run python .claude/scripts/graph.py rebuild

uv run python .claude/scripts/manifest.py update "<URL or file:path>" \
  --status ingested \
  --compute-hash-from "<raw 文件路径>" \
  --pages-created '[...]' \
  --pages-updated '[...]'
```

更新 `wiki/log.md`（追加，通过 safe_write）：

```
## [YYYY-MM-DD] ingest | <来源标题>
创建 N 页，更新 M 页。新增：[[X]], [[Y]]。
```

更新 `wiki/hot.md`（重写 Recent Activity 最近 3 条，通过 safe_write）。

---

## 完成汇报

```
## /ingest 完成

来源：<title>
新建：[[X]], [[Y]]
更新：[[A]], [[B]]
矛盾标记：N 处（页面：[[Z]]）
跨链建议：插入 N 条
备份：.wiki-history/<list>
```
