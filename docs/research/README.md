# 期末自习室 · 五项升级的选型与验证

2026-12-19 核验。目标是让学生给多门课分配同一份时间，从资料找到依据，做题订正，按时复练。首版沿用 React、FastAPI 和 SQLite。除了按需确认的模型请求，下面的学习流程都可在本机离线使用。

![浏览器实测，两门课当天合计 60 分钟，另有一道到期错题。使用临时库和合成讲义。](workspace.png)

## 首版采用了什么

| 专题 | 学生从哪里开始 | 方案与取舍 |
| --- | --- | --- |
| [一、统筹排期](01-scheduling.md) | 总览或复习计划 → 全科统筹 | 参考 [Super Productivity 的容量规划](https://github.com/super-productivity/super-productivity/blob/v20.4.0/docs/wiki/4.03-Planner-View.md)，在原排期器上增加跨计划的预留、补排和截止日约束。现阶段按天分配分钟，不引入 [OR-Tools](https://github.com/google/or-tools) 求解器，也不保证数学最优。 |
| [二、错题与间隔复习](02-review.md) | 错题本 → 添加错题或开始自测 | 实际调用 [Py-FSRS 6.3.4](https://github.com/open-spaced-repetition/py-fsrs/releases/tag/v6.3.4)。服务端按次计算四档评分，保留作答历史，独立于每日任务和打卡。 |
| [三、资料、归类与检索](03-materials.md) | 资料库 → 批量归类或资料详情 | 沿用 PDFium 与 RapidOCR。SQLite 支持时启用 [FTS5 trigram](https://sqlite.org/fts5.html#the_trigram_tokenizer)，对一两个字的查询保留逐字查找。浏览器用 [PDF.js](https://github.com/mozilla/pdf.js) 逐页看原件。首版不增加复杂版面或公式模型。 |
| [四、带出处的资料助教](04-ai.md) | 资料助教 → 问答、讲解或出题 | 参考 [DeepTutor](https://github.com/HKUDS/DeepTutor)、[Open Notebook](https://github.com/lfnovo/open-notebook) 的学习流程和 [LlamaIndex 的来源编号](https://github.com/run-llama/llama_index/blob/v0.14.26/llama-index-core/llama_index/core/query_engine/citation_query_engine.py#L322-L352)。复用本地正文和现有模型接口，无常驻模型或向量库。 |
| [五、日历与专注](05-interface.md) | 开始复习 → 开始计时，复习日历 → 调整日期或导出 | 复用现有月历，加上键盘和触屏都能操作的日期选择与同计划互换。[icalendar 7.3.3](https://pypi.org/project/icalendar/7.3.3/) 生成全天事件快照。计时器仅在当前浏览器标签页恢复。 |

## 如何判断开源方案成熟度

GitHub 的依赖图按具体包选择 **Repositories** 栏。下表为核验日的公开下游仓库近似数，覆盖所有版本，不能推算活跃用户或特定版本使用量。星数只说明关注度。对完整应用，另核对发布、实际代码调用、商店或镜像数据，详见各专题。不同生态的数据分别计数。

| 首版直接依赖 | GitHub 下游仓库 | 核对的版本和许可 | 采用理由 |
| --- | ---: | --- | --- |
| [pdfjs-dist](https://github.com/mozilla/pdf.js) | [189,990](https://github.com/mozilla/pdf.js/network/dependents?package_id=UGFja2FnZS0xODIxODgyNg%3D%3D) | [6.5.438，11 月 1 日](https://github.com/mozilla/pdf.js/releases/tag/v6.5.438) · Apache-2.0 | 可与同源受鉴权的分段读取接口配合，只需当前页画布。直接使用底层库，省去 React 包装层。 |
| [icalendar](https://github.com/PyCalendar/icalendar) | [12,682](https://github.com/PyCalendar/icalendar/network/dependents?package_id=UGFja2FnZS01MjIxMDk3Ng%3D%3D) | [7.3.3，12 月 8 日](https://pypi.org/project/icalendar/7.3.3/) · BSD-2-Clause | 复用 Python 服务生成、折行和转义中文日历事件，不接入日历账号。 |
| [fsrs](https://github.com/open-spaced-repetition/py-fsrs) | [175](https://github.com/open-spaced-repetition/py-fsrs/network/dependents) | [6.3.4，11 月 29 日](https://github.com/open-spaced-repetition/py-fsrs/releases/tag/v6.3.4) · MIT | 在 Python 内完成调度，方便原子写入与处理重复提交。选用前也核对了 [Anki 26.11 的 Rust 调用](https://github.com/ankitects/anki/blob/26.11/rslib/src/scheduler/answering/mod.rs#L485-L519)，该证据仅说明算法及 Rust 实现的采用。 |

直接运行依赖的锁定版本见 [package-lock.json](../../package-lock.json) 和 [uv.lock](../../uv.lock)。开发构建另外使用 `@types/node`。上面的参考应用与备选框架均未作为整套服务安装。

## 最短验收路径

1. 用[本机版](../../README.md)创建高数和数据结构两份独立计划，时长各 90 分钟。上传一份含重复关键词的两页 PDF 及两份文本，将筛选出的两份文本批量归入高数。
2. 从资料库搜索“二叉树”，点击“下一处”。确认标签为第 2 页，打开原件核对。摘录该处并记错题。对缺少位置的历史 PDF 可手动补齐页码，正文有差异时保留原状。
3. 在资料助教查“中序遍历”，查看导读，做填空题并保存错因。回到错题本遮答自测，点击出处，确认重复摘录仍指向第 2 页。评分后查看下次复习时间。
4. 打开全科统筹，设每天合计 60 分钟。先检查各日占用、缺口，再采用。开始计时，切换到日历并刷新，返回原任务暂停。调整日期后导出 `.ics`。

## 验证范围

- 本机运行 `npm run check`，TypeScript 和 Ruff 检查通过，pytest 共 149 项通过。`npm run build` 和两组浏览器流程均通过。Windows 下还在无依赖的临时项目副本中使用本机缓存运行 `start.cmd` 和 `stop.cmd` 两轮，第二次启动复用了前端构建。打包后在独立目录中核对了旧库升级、示例导入和静态文件。
- [原有流程](../../e2e/smoke.py)与[升级流程](../../e2e/upgrade.py)使用临时数据库、浏览器和回环地址上的模拟模型。升级流程还检查 320 和 390 像素宽的页面、PDF 按需加载与缩放、历史文件补页码、发出模型请求前的确认以及停留在日历页时的到期提醒。测试不需要真实密钥。
- 浏览器以超过 1 MiB 的两页中文 PDF 验证了分段响应和跨页定位。损坏的 PDF 仍可按原字节下载。对两天各排满 60 分钟的计划，前端阻止直接移入 30 分钟的任务，互换后两天仍各 60 分钟。使用虚拟时钟检查了跳过 90 秒、暂停和到点后自行确认打卡。
- [跨功能测试](../../tests/test_integrations.py)覆盖旧库初始化、缺少全文检索扩展、原件分段权限、单计划与总上限冲突，以及历史 PDF 和 PPTX 的原件、摘录、任务保留。各专题还有独立的 [后端测试](../../tests/)。
- 检索实测使用 Windows、Python 3.11.9 和 SQLite 3.45.1，在内存库中生成 240 份约 236 万字的资料，两账号分别有 220 和 20 份。首次建索引增加约 4.92 MiB。排除首次查询后取 11 次中位数，“二叉树”命中 13 份，用时从 22.65 ms 变为 2.12 ms。“矩阵”“积分”等短词继续使用逐字查询。7 组查询前后的 ID、顺序和摘要完全相同。常见词和磁盘库的实际耗时会随数据分布变化。
- 在 Windows 本机启用服务器模式，上传 50 MiB 合成二进制文件，重启后同时发出 2 次完整读取和 2 次分段读取。返回内容全部核对通过，另一账号读取返回 404，越界返回 416。上传时服务进程工作集峰值约 215 MiB，重启后并发读取时峰值约 77 MiB。该试验未运行 OCR，不能据此推算 Linux 生产环境容量。

## 仍需留意

规则排期允许在预览中缩短原有未完成任务。没有空间的旧漏学项保留在原日期，新章节可能暂不排入。首版只导出日历快照，重复导入可能重复显示。模型引用能核对原文出处，生成的解释和题目仍需人工判断。本次本地验证未向真实模型商发送资料，未部署到服务器。
