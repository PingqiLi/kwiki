---
name: clip
description: 抓取 URL 内容，自动识别类别，归档到对应 raw/ 子目录，不 ingest
---

将以下 URL 的内容抓取并归档到 raw/ 对应目录（不 ingest，只存档）：

**URL：** $ARGUMENTS

如果 $ARGUMENTS 为空，提示用户提供 URL。

---

## 路由规则（按 URL 类型分支处理）

### 1. YouTube 视频

检测条件：`youtube.com/watch`、`youtu.be/`、`youtube.com/shorts/`

执行步骤：
1. 用 yt-dlp 提取视频元数据和字幕：
   ```bash
   yt-dlp --write-auto-sub --sub-lang en,zh-Hans --skip-download \
     --sub-format vtt --no-playlist \
     --output "/Users/patrick/Documents/wiki/raw/04-transcripts/%(upload_date)s-%(id)s.%(ext)s" \
     "<URL>"
   ```
2. 找到生成的 .vtt 文件，用 python3 清洗为纯文本：
   ```python
   import re, sys
   content = open(sys.argv[1]).read()
   # 去掉 WEBVTT 头、时间戳行、HTML 标签
   content = re.sub(r'WEBVTT\n', '', content)
   content = re.sub(r'\d{2}:\d{2}:\d{2}\.\d{3} --> .*\n', '', content)
   content = re.sub(r'<[^>]+>', '', content)
   lines = [l.strip() for l in content.split('\n') if l.strip()]
   # 去重连续重复行（VTT 常见）
   deduped = [lines[0]] + [lines[i] for i in range(1, len(lines)) if lines[i] != lines[i-1]]
   print('\n'.join(deduped))
   ```
3. 获取视频标题（从 yt-dlp 输出或元数据中提取）
4. 生成目标文件名：`YYYY-MM-{title-slug}.md`（日期取上传日期）
5. 写入最终 .md 文件（见下方 frontmatter 格式），删除临时 .vtt 文件
6. 保存到 `raw/04-transcripts/`

**注意：** 若视频无任何字幕（自动或人工），告知用户该视频无可提取文字稿，clip 终止。

---

### 2. arxiv 论文

检测条件：URL 包含 `arxiv.org`

**Clip 只做轻量归档，不 fetch 全文。** 全文留给 `/ingest` 或 `/batch` 处理。

执行步骤：
1. 提取 arxiv ID（从 abs/、pdf/、html/ 任意格式 URL 中解析，统一为纯 ID）
2. Fetch `https://arxiv.org/abs/{id}` 获取摘要页（快，只含标题/作者/abstract）
3. 写入占位文件到 `raw/01-papers/`，frontmatter 中记录 arxiv ID 和原始 URL
4. 文件命名：`YYYY-MM-{arxiv-id}-{title-slug}.md`
5. 正文只写 abstract，加注释说明全文在 ingest 时获取

占位文件示例：
```markdown
---
source_url: https://arxiv.org/abs/{id}
arxiv_id: {id}
clipped_at: YYYY-MM-DD
title: {论文标题}
authors: {作者列表}
category: 01-papers
status: clipped
---

## Abstract

{abstract 原文}

<!-- 全文将在 /ingest 时从 arxiv.org/html/{id} 获取 -->
```

---

### 3. 其他 PDF URL（非 arxiv）

检测条件：URL 以 `.pdf` 结尾，且不含 `arxiv.org`

执行步骤：
1. 用 curl 下载到临时文件：
   ```bash
   curl -L --max-time 60 -A "Mozilla/5.0" -o /tmp/clip_download.pdf "{URL}"
   ```
2. 用 pdftotext 提取正文：
   ```bash
   pdftotext /tmp/clip_download.pdf -
   ```
3. **成功**（提取到有效文本）：
   - 清洗文本，去除页眉页脚等杂音
   - 保存到 `raw/01-papers/{YYYY-MM}-{title-slug}.md`，`status: clipped`
   - 删除 `/tmp/clip_download.pdf`
4. **失败**（curl 超时、403、或 pdftotext 输出为空）：
   - 生成 pending-download 占位文件，记录来源 URL 和失败原因
   - `status: pending-download`，正文加 curl 下载命令供用户手动操作
   - 删除可能存在的 `/tmp/clip_download.pdf`

占位 frontmatter（仅 pending-download 时）：
```yaml
---
source_url: {URL}
download_url: {URL}
clipped_at: YYYY-MM-DD
title: {从 URL 推断的标题}
category: 01-papers
status: pending-download
---
```

---

### 4. GitHub

检测条件：URL 包含 `github.com`

执行步骤：
1. 若是仓库根路径，转换为 README raw 地址：
   `https://raw.githubusercontent.com/{user}/{repo}/main/README.md`
   （main 失败则尝试 master）
2. 若是具体文件路径，直接转换为 raw 地址
3. WebFetch 获取内容，保存到 `raw/03-github/`
4. 文件命名：`YYYY-MM-{repo-name}-readme.md`

---

### 5. 通用网页（博客 / 知乎 / Substack / 技术文章）

检测条件：其他 HTTP/HTTPS URL

执行步骤：
1. WebFetch 获取内容
2. 成功 → 保存到 `raw/02-articles/`，文件命名 `YYYY-MM-{title-slug}.md`
3. 失败（403 / 反爬）→ **自动用 Jina Reader 重试**：
   WebFetch `https://r.jina.ai/{原始URL}`
4. Jina 成功 → 正常保存，frontmatter 加注 `fetched_via: jina`
5. Jina 也失败 → 告知用户使用 Obsidian Web Clipper 手动 clip

---

## 所有文件统一 frontmatter 格式

```yaml
---
source_url: {原始 URL}
clipped_at: {今天日期 YYYY-MM-DD}
title: {标题}
category: {01-papers | 02-articles | 03-github | 04-transcripts}
status: clipped | partial | pending-download
---
```

---

## 完成后汇报

- 保存路径
- 类别判断理由（一句话）
- status 说明（clipped = 全文，partial = 仅摘要，pending-download = 需手动操作）
- 建议：适合立即 `/ingest` 精读，还是攒着等 `/batch`
