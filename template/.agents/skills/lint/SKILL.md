---
name: lint
description: wiki 健康自动修复——确定性规则改写 alias 冲突/孤立 source 页/年份变体，仅汇报真知识缺口
---

执行 wiki 健康检查，**自动修复**所有有确定性规则的小问题，**只输出**真正需要你处理的知识缺口。

无参数。无子命令。

---

## 执行流程

```bash
# 1. 重建索引和图（确保规则跑在最新数据上）
uv run python .claude/scripts/aliases.py rebuild
uv run python .claude/scripts/graph.py rebuild

# 2. 跑确定性自动修复（输出 JSON 总结）
uv run python .claude/scripts/auto_fix.py > /tmp/lint-fixes.json

# 3. 重建索引和图（auto_fix 改写了 frontmatter）
uv run python .claude/scripts/aliases.py rebuild
uv run python .claude/scripts/graph.py rebuild

# 4. 计算 residue（auto_fix 解决不了的部分）+ 渲染 markdown
uv run python -c "
import json, sys
sys.path.insert(0, '.claude/scripts')
from lint_report import generate_residue, render_markdown
fix = json.load(open('/tmp/lint-fixes.json'))
residue = generate_residue()
print(render_markdown(fix, residue))
"
```

---

## 自动修复规则（auto_fix.py）

不需要你决策的三类机械问题，跑 `/lint` 时自动改写 wiki/。每条改动经 `safe_write` 备份到 `.wiki-history/`。

| 规则 | 触发条件 | 修复 |
|---|---|---|
| **R1. Alias-conflict yield** | 同一 alias 被多页 frontmatter 声明，类别不同 | 低优先级页面（priority: concepts > entities > sources）从其 `aliases:` 移除该项 |
| **R2. Isolated source 补 referrer 链** | source 页 body 入度 ≤ 1，且其 sources frontmatter 被**唯一一个** entity/concept 引用 | 在 referrer 第一段末尾插入 `（详见 [[source-slug]]）` |
| **R3. Promote → 年份 alias** | 高频未解析 wikilink ≥ 5 次，且 target 形如 `<canonical> <YYYY>`（YYYY ∈ 2020-2030） | target 加为 canonical 的 alias |

跳过情况（surface 给用户）：
- R1：同类别冲突，或 alias 通过 title 声明（title 是用户可见的，不自动改）
- R2：source 有 0 或 ≥2 个 referrer
- R3：target 不是年份变体（如 `MMMU-Pro`、`Test-Time Scaling`）→ 真知识缺口

---

## 输出（用户视角）

`render_markdown` 产出三段：

```
## /lint

### ✓ 自动修复 (N 项)
- alias conflict: ...
- isolated source: ...
- 年份变体: ...

### ⚠ 真知识缺口 (M 项)
- [[chain-of-thought]] ×11 — 出现于 5 页
- [[MoE（混合专家）]] ×11 — 出现于 5 页
...

### ⚠ 同类别 alias 冲突 (K 项)        ← 仅当存在
### ⚠ 真孤儿 source 页 (J 项)            ← 仅当存在（无 entity/concept 引用）

_剩余 X 项低/中频未解析（多为 typo），已忽略。_
```

**关键：** "真知识缺口" 是用户**应该**响应的——通常是 `/ingest <相关 source>` 或 `/query <topic>` 后存 synthesis。不要要求用户去手编 `.md` 文件。

---

## 已删除的旧行为

不要再调用、推荐或汇报以下子命令——它们已从 skill 移除：
- ~~`/lint --merge`~~  ~~`/lint --add-alias`~~  ~~`/lint --not-dup`~~  ~~`/lint --link`~~
- ~~Sparse communities Warning~~（结构性，不可操作）
- ~~Should-be-linked pairs~~（Jaccard 噪音，历史 100% false positive）
- ~~Alias suggestions~~（词频噪音，已有 100+ 条都跳过）
- ~~Dedup medium-confidence~~（用户历史标记 28/29 为 not-dup）

底层模块（`dedup.py`、`graph.py` 的 unlinked 等）保留——其他 skill 可能仍依赖它们做内部计算。

---

## 完成后

更新 `wiki/log.md`（safe_write 追加）：

```
## [YYYY-MM-DD] lint | auto-fix
✓ Fixed: N alias conflicts, M isolated sources, K year-variants.
⚠ Surfaced: P knowledge gaps (high-freq broken wikilinks).
```

更新 `wiki/hot.md` Recent Activity 一行，格式：
```
- [YYYY-MM-DD] **lint** — 自动修 N 项；真知识缺口 M 项（top: [[X]] ×11, [[Y]] ×9）。
```

---

## 设计原则（背景）

用户 2026-05-08 反馈："我使用根本不会去看具体的 wiki 页，做手动的修改。而是去发起 query"。

含义：
1. `safe_write` 备份不是真正的安全网——用户不会事后审计具体改了什么
2. 任何自动改写**必须确定性 + 近零 false positive**（参见 R1/R2/R3 的保守阈值）
3. 输出应给"用户能用 /query/ingest 流程响应的动作"，不要给一长串"挑几条修"的清单
