---
name: query
description: 图驱动检索 + 覆盖度感知；按代码规则决定是否触发 synthesis 或 web research
---

回答问题：

**问题：** $ARGUMENTS

如果 $ARGUMENTS 为空，提示用户提供问题。

---

## 第一步：分类（代码）

```bash
uv run python .claude/scripts/coverage.py classify "$ARGUMENTS"
```

返回 `{"type": "lookup|comparison|overview|exploratory"}`。记下 `query_type`。

---

## 第二步：种子页（关键词命中）

提取问题中的术语：
- 中文：按短语切（"PPO"、"GRPO"、"训练成本" 等）
- 英文：按空格 + 大写缩写
- 忽略停用词

对每个术语：

```bash
uv run python .claude/scripts/aliases.py resolve "<term>"
```

非 None 的结果即种子 canonical 页（直接命中）。

如果 alias resolve 没命中，用 grep 在 frontmatter 的 title/tags/aliases 字段搜关键词，补充候选种子：

```bash
grep -rilE "^(title|tags|aliases):.*关键词" wiki/
```

---

## 第三步：图扩展（代码）

```bash
# 若 .graph.json 不存在或过期，重建
[ -f .graph.json ] || uv run python .claude/scripts/graph.py rebuild
```

对每个种子 slug，沿 wikilinks 取 1 跳邻居（必要时 2 跳）：

```bash
# 通过 score 排序候选与种子的相关度
uv run python .claude/scripts/graph.py score "<seed>" "<candidate>"
```

收集 (种子 ∪ 邻居) 集合，按 score 降序排列，截取 top-K（建议 ≤ 8，受上下文预算约束）。

---

## 第四步：覆盖度判断（代码）

把 top-K 的 score 列表转成 csv：

```bash
uv run python .claude/scripts/coverage.py coverage "0.92,0.7,0.4"
```

返回 `{"status": "full|partial|gap"}`。记下 `coverage`。

如果 `coverage == "gap"` 且 `query_type != "lookup"`：询问用户

> "wiki 未覆盖此问题（无相关页面）。要不要做 web research？(y/n)"

- 用户 y → 第五步分支 B
- 用户 n → 用 partial 流程，明确标注 "wiki 不足"

---

## 第五步：生成答案

### 分支 A：wiki 内综合

读取 top-K 候选页全文（每页 ≤ 1500 字符截断）。
读取 `wiki/hot.md` 和 `wiki/index.md` 作为辅助。

回答格式（**强制**）：

```
**Based on the wiki:**
[综合答案，含 [[wikilinks]] 引用，事实声明后带 [N]]

**Mechanism (concrete):**
[**comparison/overview 强制；exploratory 触及算法/系统机制时强制；lookup 跳过**。
对每方（或对核心主题）选**最非显然的一个**机制——读者已经知道的部分（如 PPO clipping）不要展开——
给出下列三种**之一**（不要全做）：

  (a) **Worked numerical example**：用一组真实数字走一遍约束。
      例：3D-HybridEngine `d_g=(p×t)/(p_g×t_g)`——给具体 70B 训练 TP=8, PP=2, DP=8；
      rollout 想 TP=2, DP=8（KV-cache memory-bound）；140 GB 权重传输 → 算出 transition 省了什么。
      风格参考：Sebastian Raschka 的 Ahead of AI（"评 9/10 vs 平均 7/10 → +2 advantage" 把 GRPO 做成可复算故事）。

  (b) **Pseudocode 5–15 行**：核心 inner loop 的 minimal 伪代码，每行带"为什么这样"的注释。
      例：Decoupled PPO 三策略 IS——`pi_behav, pi_train, pi_target` logp 怎么取、双层 IS ratio 怎么乘进 surrogate loss。
      风格参考：Karpathy nanoGPT/Pong from Pixels（"130 lines of NumPy" 是 falsifiability gesture）；Sasha Rush Annotated Transformer。

  (c) **First-principles derivation**：关键公式每步给一句英文/中文 gloss，绝不"从天上抽出"。
      例：策略梯度 ∇θJ = E[∇θ log π(a|s) R(τ)]——每步标"use ∇log z = ∇z/z trick"。
      风格参考：Karpathy "Pong from Pixels"；Lilian Weng "Reward Hacking" 的推导节。

约束：
- 数字必须**读者可复算**，或代码必须**改两个 import 可跑通**。这是 mechanism 段对 bullet list 的本质区别。
- 每方一个机制，不是每个机制都展开（否则页面变成教科书章节）。
- 选最关键的——通常是**论文标题里宣称的那个创新**，而不是 stack 里复用的部分。]

**Opinionated take:**
[1-3 段。**comparison/overview/exploratory 时强制；lookup 可省**。
明确表态：「如果只能选一个，我会选 X，理由是 Y；即便 Z 在 W 维度更优，因为…」。

**当对比不同 baseline 的性能数字时，必须显式说"我信哪个、为什么"**——例：
"AReaL 的 2.8× 对照同步 baseline 是 strawman；veRL 的 89.1% transition reduction 对照自家旧实现，是诚实度量，更可信。"

**comparison/overview 类必须含一段因果演化叙事**——把状态点连成因果链而非平铺时间线。
例："on-policy vs off-policy 在 2024 是哲学之争；2025-07 veRL AgentLoop 加 staleness_threshold 后基本变成调一个超参。" 不要只说"两者互相借鉴"。

这一段允许（且鼓励）使用 inferred；不要伪装成抽取——你在做综合判断，不是搬运事实。
鼓励用 `^[inferred]` 标注每个非抽取性判断，让 frontmatter 的 `provenance.inferred` 预算在正文里看得见。]

**Open questions:**
[2-4 个 falsifiable 的未解问题，每条 1-2 行。坏例："这个能不能扩展？"（无法证伪）。
好例："η=8 staleness 上界是否在 multi-turn agentic 场景仍成立——单 rollout 跨分钟级时？"
问题应来自你阅读 top-K 时真正卡住的地方，而非凑数。
风格参考：Lilian Weng 每篇必有 "Open Questions / Future" 节。
写不出 2 个就写 1 个，不要稀释。lookup 可省。]

**Pages consulted:** [[page-a]], [[page-b]], ...

**Gaps:** [wiki 尚未覆盖的内容；如全覆盖写"无"]

## References
1. [page-a](../<category>/page-a.md)
2. [page-b](../<category>/page-b.md)
```

References 按 Pages consulted 顺序编号，正文 [N] 必须能在 References 找到对应。

**深度三段（Mechanism / Opinionated take / Open questions）的硬约束**：

- 这三段不是装饰，是 synthesis 与 list-of-facts 的分水岭。没它们，输出读起来像"百科条目集合"而非"思考过的对比"。
- 顺序固定：Mechanism 在前（先把"它怎么 work"说清），Opinionated take 居中（基于机制做判断），Open questions 收尾（承认还不知道什么）。
- LLM 倾向把这三段写成模板凑数。判断是否合格的两条尺：(1) 数字/代码读者能不能复算/跑通；(2) take 和 question 拿掉之后答案是否真损失了信息——如果答案不变，说明你写的是 filler。
- lookup 类（已有页面直接命中）三段全跳过——综合无意义。

### 分支 B：web research

执行 web search（Tavily / SerpApi / WebSearch 任一可用工具），针对问题构造 2-3 个查询。
综合答案，引用格式同分支 A 但 References 指向 URL：

```markdown
## References
1. [Title](https://...)
2. [Title](https://...)
```

---

## 第六步：synthesis 触发决策（代码）

```bash
uv run python .claude/scripts/coverage.py trigger \
  --type "<query_type>" \
  --coverage "<coverage>" \
  --pages <N_consulted> \
  $([ "<branch>" = "B" ] && echo --web)
```

返回 `{"trigger": true|false}`。

**仅当 `trigger=true`** 时询问用户：

> "答案具综合价值，是否保存到 wiki/synthesis/<slug>.md？(y/n)"

用户同意：

```bash
# A. 改写 wikilinks 为 canonical
echo '<answer>' | uv run python .claude/scripts/aliases.py rewrite-stdin > /tmp/synth.md

# B. 校验引用（exit 1 表示失败 → 修补 [N] 后重试）
cat /tmp/synth.md | uv run python .claude/scripts/citations.py validate-stdin

# C. 安全写入（备份）
cat /tmp/synth.md | uv run python .claude/scripts/safe_write.py "wiki/synthesis/<slug>.md" --content-from-stdin

# D. 重建索引
uv run python .claude/scripts/aliases.py rebuild
uv run python .claude/scripts/graph.py rebuild
```

更新 `wiki/index.md`、`wiki/log.md`、`wiki/hot.md`（均通过 safe_write）。

如果 branch=B（web research），自动同时把 synthesis 当作 source 处理（不再询问，因为用户已同意）：在 `wiki/sources/` 创建对应摘要页，把 web URL 列为 sources，触发 ingest 流程的图重建。

---

## 边界规则

- `query_type=lookup` 时**永远不触发** synthesis（页面已存在，综合无意义）
- `coverage=full` 且 top-K 只有 1 页时直接读那一页回答，不做"综合"
- 用户拒绝 research 时：用 partial 候选生成答案，明确标注 "wiki 不足"
- comparison/overview 类型即使只命中 2 页也会触发 synthesis（跨页对比有沉淀价值）
- exploratory 类型至少 3 页才触发（避免单点问答被存为 synthesis）

---

## 完成汇报

```
## /query 完成

类型：<query_type>
覆盖度：<coverage>
咨询页面：[[A]], [[B]], ...
分支：A (wiki) | B (web research)
综合保存：是 → wiki/synthesis/<slug>.md | 否
```
