---
name: retry
description: 重跑 manifest 中所有 pending 条目，clip 成功后自动 ingest
---

读取 manifest 中所有 `status: pending` 的条目，重新 clip，成功后自动 ingest。

**输入：** $ARGUMENTS（可选，指定单个 URL 强制重试；为空则处理所有 pending）

---

## 第一步：找出 pending 条目

```bash
uv run python .claude/scripts/manifest.py list-pending
```

返回 JSON 数组 `[{url, path, error}, ...]`。

若 $ARGUMENTS 非空，只处理该 URL（强制重试，无视当前 status）。
若无 pending 条目，告知用户并停止。

---

## 第二步：逐条 clip

对每个 pending URL：

```bash
uv run python .claude/scripts/clip.py "{url}"
```

| 返回 status | 处理 |
|------------|------|
| `clipped` | 加入待 ingest 队列 |
| `needs_webfetch` | WebFetch → Jina fallback → 写文件 → `manifest.py add` → 加入待 ingest 队列 |
| `pending` | 保持 pending，更新 error；继续下一条 |
| `skip` | 说明已是 clipped/ingested，加入待 ingest 或跳过 |

失败不中断，继续处理下一条。

---

## 第三步：自动 ingest 成功条目

对待 ingest 队列中每个文件，执行完整 `/ingest` 流程（含两步分析+生成、alias 改写、citations 校验、safe_write 备份）。

**所有写操作经 `safe_write.py`，出错可从 `.wiki-history/` 回滚。**

完成后：
```bash
uv run python .claude/scripts/manifest.py update "{url}" \
  --status ingested \
  --compute-hash-from "{raw文件路径}" \
  --pages-created '["..."]' \
  --pages-updated '["..."]'
```

---

## 第四步：更新 log.md 和 hot.md

**log.md** 追加：
```
## [YYYY-MM-DD] retry | N pending 条目
重试 N 条：成功 N，仍失败 N。Ingest N 篇。
```

---

## 完成汇报

```
## /retry 完成

Pending 总数：N
本轮成功 clip：N 条
仍然失败：N 条（原因见下）
自动 ingest：N 篇

仍然失败：
- {URL} — {error原因}
```
