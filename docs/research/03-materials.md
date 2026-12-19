# 03 · 资料解析、归类与检索

**先让每条命中都能回到原件。** 保留 PDFium、RapidOCR 和 Office 直读，给清洗后的正文加来源区间。学生搜索「矩阵」，应能从第二处命中直接看对应 PDF 页或课件张次，并把原句带入错题。

## 选型依据

2026-12-19 核对。下表数字取自 GitHub 对应包的 Dependents → Repositories 近似数，反映依赖关系，星标只反映关注度。版本日期取自 PyPI，均为 2026 年，另注年份除外。

| 包与下游仓库 | 发布与代码许可 | 在本项目的用途 |
| --- | --- | --- |
| [pypdfium2 · 25,714](https://github.com/pypdfium2-team/pypdfium2/network/dependents?package_id=UGFja2FnZS0yOTM2MjczMjM4) | [5.15.2 · 11-09](https://pypi.org/project/pypdfium2/5.15.2/) · [Apache-2.0 / BSD-3-Clause](https://github.com/pypdfium2-team/pypdfium2#licensing) | 沿用逐页文字提取与渲染。分发二进制时保留 PDFium 和附带依赖的许可。 |
| rapidocr-onnxruntime · [Docling 旧版实际调用](https://github.com/docling-project/docling/blob/v2.8.3/docling/models/rapid_ocr_model.py#L26) | [1.4.4 · 2025-01-17](https://pypi.org/project/rapidocr-onnxruntime/1.4.4/) · Apache-2.0 | 当前锁定包，支持 Python <3.13。[新版 rapidocr 的 1,825 个下游](https://github.com/RapidAI/RapidOCR/network/dependents?package_id=UGFja2FnZS01ODU1MTY0ODkw) 仅属另一包，[3.10.1 · 12-08](https://pypi.org/project/rapidocr/3.10.1/) 迁移前先测断网启动和中文识别。 |
| [paddleocr · 7,034](https://github.com/PaddlePaddle/PaddleOCR/network/dependents?package_id=UGFja2FnZS0xMzk2NTk1NjI1) | [3.8.0 · 12-03](https://pypi.org/project/paddleocr/3.8.0/) · Apache-2.0 | 公式密集页可选 [PP-FormulaNet-S](https://github.com/PaddlePaddle/PaddleOCR/blob/v3.8.0/docs/version3.x/pipeline_usage/formula_recognition.en.md)，单模型存储 224 MB，另需推理引擎和版面检测。LaTeX 候选与原图并列核对。 |
| [docling · 4,139](https://github.com/docling-project/docling/network/dependents?package_id=UGFja2FnZS01MTc1NjE5MjIz) | [2.159.1 · 12-16](https://pypi.org/project/docling/2.159.1/) · MIT | 多栏、复杂表格可选。借鉴 [ProvenanceItem](https://docling-project.github.io/docling/reference/docling_document/#docling_core.types.doc.ProvenanceItem) 的页码、框和字符区间。标准本地模型需 [Torch](https://github.com/docling-project/docling/blob/v2.159.1/pyproject.toml#L250) 和[预下载权重](https://docling-project.github.io/docling/usage/advanced_options/)。 |
| [markitdown · 4,214](https://github.com/microsoft/markitdown/network/dependents?package_id=UGFja2FnZS01NTQ2NjA5NTUz) | [0.1.10 · 12-03](https://pypi.org/project/markitdown/0.1.10/) · MIT | Office 直读失败时可按格式选装。[转换结果](https://github.com/microsoft/markitdown/blob/v0.1.10/packages/markitdown/src/markitdown/_base_converter.py#L5-L28) 以 Markdown 为主，不能保证页码。默认关闭联网和视觉插件。 |

[服务器](../server.md)单进程，内存软限 440 MiB、硬限 560 MiB，CPU 1.5 核。保持单批串行、事务外 OCR、每带最多 60 万像素。PDF 仍读前 200 页，最多识别 8 个低文字量页，正文截到 12 万码点。公式与复杂版面仅在资源充足的本机按需离线运行，单独记录进程峰值和耗时，模型体积不能代替内存实测。

## 接入与验收

1. **出处。** [extract.py](../../server/extract.py) 按块清洗再拼接，记录 `{start,end,label,page}`。区间从零起，按 Unicode 码点计，右端不含。PDF 保留从 1 起的物理页序，空页不挤号。PPTX 沿 [sldIdLst 和关系表](https://learn.microsoft.com/en-us/office/open-xml/presentation/how-to-get-all-the-text-in-all-slides-in-a-presentation) 定序，备注单列。Word、未补齐位置的旧库和关系缺失的片段只标段落。旧 PDF、PPTX 和 PPTM 可从资料详情手动补齐位置。重新解析与原文逐字一致才会写入，原件、已有摘录与日程不变。正文与区间同事务写入，按资料级联删除。若以后重识别改变正文，需同步重建索引并把正文版本纳入排期草稿校验。
2. **纠正。** [classify.py](../../server/classify.py) 保留词表与同账号中文双字相似度。只用人工指定和独立规则命中的资料举例，相似推断不再传播。批量确认先核验全部资料和目标科目，任一越权或示例即整批回滚。保留手动指定、手动待归类两种选择，恢复自动后再判断。两个同名科目线索相当时留待归类。
3. **查找。** [SQLite 3.55.0 · 12-07](https://sqlite.org/releaselog/3_55_0.html) 属[公有领域](https://sqlite.org/copyright.html)，[sqlite-utils 的全文索引默认采用 FTS5](https://sqlite-utils.datasette.io/en/stable/python-api.html#enabling-full-text-search-for-a-table)。运行时探测 [FTS5 trigram](https://sqlite.org/fts5.html#the_trigram_tokenizer)，其 MATCH 无法命中一、二字。「树」「矩阵」或缺扩展时走参数化 `instr`，「行列式」可用转义短语查候选再核实。先按会话过滤 `workspace_materials` 再返回摘要。React 将码点换算到 UTF-16 后定位，保留上一处、下一处。

用夹空页的扫描件、重排且带备注的课件、含表情的重复引文验页码。再用两个账号上传同名资料，验证人工纠正互不影响，跨账号混选无部分写入，删除后无旧摘录或来源记录。
