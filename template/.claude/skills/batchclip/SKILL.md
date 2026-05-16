---
name: batchclip
description: 批量 clip 多个 URL，支持直接传 URL 列表或文本文件路径，全自动无交互
---

批量将多个 URL 归档到 raw/ 对应目录，不 ingest，完成后汇报并保存报告。

**输入：** $ARGUMENTS

---

## 输入格式解析

按以下顺序判断 $ARGUMENTS 的类型：

1. **文件路径**：若 $ARGUMENTS 是一个存在的文件路径（`.txt` 或 `.md`），读取文件后按下方规则提取 URL
2. **内联 URL 列表**：若 $ARGUMENTS 包含多个 URL（空格或换行分隔），直接解析
3. **单个 URL**：退回到 `/clip` 的单条处理逻辑

**URL 提取规则（按优先级匹配每一行）：**
- 忽略：空行、`#` 开头的注释行、markdown 标题行（`##`、`###` 等）
- 裸 URL：`https://...` → 直接使用
- markdown 无序列表 + 裸 URL：`- https://...` 或 `* https://...` → 去掉前缀
- markdown link 格式：`- [任意标题](https://...)` → 提取括号内 URL，标题可选用作文件命名参考
- 其他格式行：跳过，不报错

支持的文件格式示例：
```markdown
## GRPO 相关论文
- https://arxiv.org/pdf/2501.12948
- [DeepSeek-R1 Paper](https://arxiv.org/abs/2501.12948)

## 技术博客
* https://example.com/some-article

# YouTube 讲座（# 注释行，跳过）
- https://youtube.com/watch?v=xxxxx
```

---

## 处理逻辑

对每个 URL，按 `/clip` 的路由规则逐条处理：

- `arxiv.org` → fetch abs 页，保存占位文件到 `raw/01-papers/`（秒级，不 fetch 全文）
- `youtube.com` / `youtu.be` → yt-dlp 提取字幕到 `raw/04-transcripts/`
- `github.com` → fetch raw README 到 `raw/03-github/`
- `.pdf` URL（非 arxiv）→ curl 下载 + pdftotext 提取；失败则 pending-download 占位
- 其他网页 → WebFetch 到 `raw/02-articles/`；403/反爬时自动用 Jina Reader 重试（`https://r.jina.ai/{url}`）

**顺序处理，失败不中断**：某条 URL 失败（网络错误、反爬等）记录失败原因，继续处理下一条。

**去重**：若目标文件已存在（同 arxiv ID 或同 URL），跳过并标记 `skipped: already exists`。

---

## 完成后汇报 + 保存报告

### 1. 输出汇总表（对话中展示）

```
## Batchclip 结果

| # | URL | 保存路径 | Status |
|---|-----|---------|--------|
| 1 | arxiv.org/abs/... | raw/01-papers/2026-05-2501.12948-xxx.md | clipped |
| 2 | youtube.com/... | raw/04-transcripts/2026-05-xxx.md | clipped |
| 3 | example.com/... | raw/02-articles/2026-05-xxx.md | clipped |
| 4 | paywalled.com/... | — | failed: 403 |

共 3 成功，1 失败。建议 /batch 处理所有 clipped 文件。
```

失败条目附上失败原因（403、无字幕、无法解析 ID 等）。

### 2. 保存报告文件

将完整汇总表写入 `wiki/reports/batchclip-{YYYY-MM-DD}-{source-slug}.md`：

```markdown
---
type: batchclip-report
source: {输入文件路径或"inline"}
date: YYYY-MM-DD
total: N
succeeded: N
failed: N
pending_download: N
---

# Batchclip Report: {source-slug}

{完整汇总表}

## 后续建议
- `/batch raw/01-papers/` 处理所有 clipped 论文
- pending-download 条目需手动下载后再 `/ingest`
```

目录 `wiki/reports/` 不存在时自动创建。

### 3. 更新 wiki/log.md

追加一条 batchclip 记录：
```
## [YYYY-MM-DD] batchclip | {source} (N files)
批量归档。成功 N 条，失败 N 条，pending N 条。报告：[[batchclip-{date}-{slug}]]
```
