---
name: batch
description: 批量处理目录下所有未 ingest 的文件，全自动无交互，完成后汇报
---

按 CLAUDE.md「Ingest 工作流 → 批量流程（6 步）」处理以下目录：

**目录：** $ARGUMENTS

如果 $ARGUMENTS 为空，默认处理 raw/01-papers/。

执行顺序：
1. 扫描目标目录，与 .manifest.json 对比，找出未处理文件
2. 逐篇处理：提取知识 → 写/更新 wiki 页面（全自动，不中断询问）
3. 补充所有新建/更新页面的 [[wikilinks]]
4. 更新 wiki/index.md 和 wiki/log.md
5. 更新 .manifest.json
6. 汇报：新建 N 页，更新 M 页，涉及的 entity/concept 列表
