---
name: add
description: 批量全流程入库：解析输入 → clip all → ingest all → 自动 lint（error only）
---

批量将多个来源完整入库到 wiki，全自动无交互。

**输入：** $ARGUMENTS

---

## 第一步：解析输入 → 待处理队列

### A. 无参数 或 `raw/inbox/`
处理 inbox 中所有未追踪文件：
```bash
uv run python .claude/scripts/inbox.py process-all
```
返回 JSON 数组，每项含 `path`、`url_key`。将所有 `path` 加入待 ingest 队列（已 clipped，跳过 clip）。

### B. 目录路径（如 `raw/02-articles/`）
扫描目录中不在 manifest 的文件：
```bash
uv run python .claude/scripts/manifest.py list-untracked "{目录}"
```
将返回的文件列表加入待 ingest 队列。

### C. 内容文件（位于 `raw/` 下的 .md，或文件内无 `https://` URL）
直接加入待 ingest 队列（跳过 clip）。若不在 manifest，先注册：
```bash
uv run python .claude/scripts/manifest.py add "file:{path}" --path "{path}" \
  --category "{02-articles|01-papers|...}" --status clipped
```

### D. URL 列表文件（.md 或 .txt，含 `https://` 行）
读取文件，提取 URL，进入 E。

**URL 提取规则：** 忽略空行、`#` 注释、`##` 标题；裸 URL 直接用；`- https://...` 去前缀；`[标题](URL)` 取括号内。

### E. URL 或 URL 列表（直接传入）
对每个 URL：
```bash
uv run python .claude/scripts/clip.py "{url}"
```

| 返回 status | 处理 |
|------------|------|
| `skip` (already_ingested) | 跳过 |
| `skip` (already_clipped) | 加入待 ingest 队列 |
| `clipped` | 加入待 ingest 队列 |
| `needs_webfetch` | WebFetch → Jina fallback → 写文件 → `manifest.py add` → 加入待 ingest 队列（均失败则 pending，继续下一条） |
| `pending` | 记录失败，继续下一条 |

**失败不中断**：某条失败后继续处理下一条。

---

## 第二步：批量 Ingest

对待 ingest 队列中每个文件，执行 `/ingest` 完整流程（含 Stage 1 分析、Stage 2 生成、alias 改写、citations 校验、safe_write 备份、graph 跨链建议）。

处理完每篇，立即更新 manifest：
```bash
uv run python .claude/scripts/manifest.py update "{url_key}" \
  --status ingested \
  --compute-hash-from "{raw文件路径}" \
  --pages-created '["wiki/sources/...", ...]' \
  --pages-updated '["wiki/entities/...", ...]'
```

---

## 第三步：更新 index.md、log.md、hot.md

**log.md** 追加（通过 safe_write）：
```
## [YYYY-MM-DD] add | {输入来源} (N files)
批量入库。新 clip N 条，ingest N 篇，pending N 条。
新建：[[X]], [[Y]]。更新：[[A]], [[B]]。
```

**hot.md**：更新 Recent Activity（通过 safe_write）。

---

## 第四步：自动 Lint（Error only）

```bash
uv run python .claude/scripts/aliases.py rebuild
uv run python .claude/scripts/graph.py rebuild
```

执行断链检查 + index.md 一致性检查（lint Error 级）：
- 有 Error → 输出错误列表，追加 log.md
- 无 Error → 显示 "✓ No errors found"

---

## 第五步：批次结束 dedup 扫描（代码）

对本批次新建的页面，扫描全 wiki 是否引入了重复：

```bash
uv run python .claude/scripts/dedup.py detect > /tmp/dedup_candidates.json
```

如果 `confidence: high` 的候选对**包含本批新建的页面**，在汇报里列出。**不自动合并**——合并入口在 `/lint --merge`，避免 `/add` 里出现破坏性操作。

```
## 本批次重复警告（如有）

发现 N 对疑似重复（confidence: high），均涉及本批新建页面：
- [[A]] ↔ [[B]] (alias_overlap)
- [[C]] ↔ [[D]] (source_overlap_0.85)

建议下一步：`/lint` 查看完整报告，对真重复用 `/lint --merge`，对误报用 `/lint --not-dup`。
```

---

## 完成汇报

```
## /add 完成

Clip：新增 N 条，pending N 条
Ingest：成功 N 篇，wiki 新建 N 页，更新 N 页

新增 entities：[[X]], [[Y]]
新增 concepts：[[A]], [[B]]

Pending（需处理）：
- {URL} — {error原因}

[如有重复警告，见上节]
```
