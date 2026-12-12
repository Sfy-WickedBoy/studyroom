# 数据处理与排期

## 从原始资料到课程

1. `server/accounts.py` 使用 Argon2id 密码哈希及不可预测的会话令牌。SQLite 中只存会话令牌摘要。`server/api.py` 从请求会话读取用户身份，所有文件、计划、科目和任务操作都要核对所有者。
2. `server/extract.py` 限制输入大小，在内存解包并提取文本。图片使用 RapidOCR，PDF 由 PDFium 提取文本或渲染低文字量页面。不运行上传的脚本或文档宏。`server/legacy.py` 的旧版读取逻辑参考了微软的 [Word 文本片段规范](https://learn.microsoft.com/en-us/openspecs/office_file_formats/ms-doc/01d5d8c4-cf9c-4ef9-80fd-439e763cfe01) 和 [PowerPoint 记录类型规范](https://learn.microsoft.com/en-us/openspecs/office_file_formats/ms-ppt/38fb1fa5-0a62-477a-8b14-178df22de812)。
3. `server/library.py` 在账号内按 SHA-256 去重。原件和文本在不同的表中，按需读取。耗时的 OCR、模型推理与网络调用放在数据库写事务外。
4. `server/classify.py` 对用户自己的有效科目评分。信号来自科目全名、别名、文件名、正文关键词和部分源码扩展名。课程词表在 `server/subjects.py`，可以按现有格式扩展。得分不足或候选过于接近时，先尝试参考同账号下有明确证据的材料。中文使用相邻双字，英文使用单词，以对数词频加权并计算余弦相似度。仅靠相似度归类的文件不会继续充当训练样本。
5. 新增计划、改动科目、导入资料或人工纠正会触发重新分析。手动指定保留到恢复自动归类或目标科目移除为止。截止计划继续保留已有文件，新文件只匹配有效计划。
6. `server/outline.py` 根据标题模式提取章节，从正文中找出实际出现的知识点。资料详情和本地排期使用相同的提纲。全文查询经账号过滤后返回简短上下文，浏览器渲染纯文本，支持原文定位。

## 从课程到任务

`server/planner.py` 从选中计划读取科目、已归类的文件和打卡进度。无密钥时使用本地规则，优先按章节拆分。每份资料最多提取 12 个本地排期单元，资料详情最多列出 24 个章节。没有清晰标题时按文件安排。缺少文件的科目会明确标为通用任务。

AI 规划通过服务器预设或管理员配置的兼容端点发送受限摘录。模型只返回学习目标、练习、优先级和资料序号。后端拒绝无效引用，不接受模型指定的文件路径、用户标识或跨计划资料。客户端提交的是草稿编号。模型无法直接修改已生效的日程。

排期时先扣除已完成任务的分钟数，交替覆盖不同科目和文件，再分配练习、自测与考前回顾。可用时长不足会提示覆盖情况。采用日程时核对日期、计划、科目、资料摘要和完成状态。内容有变化就要求重新生成。通过检查后才在单个事务中替换该计划未完成的任务。

## 代码入口

| 位置 | 用途 |
| --- | --- |
| `server/launch.py` | 启动、前端构建检测和本地关闭 |
| `server/api.py`、`server/main.py` | 应用工厂与 ASGI 入口 |
| `server/schema.sql`、`server/db.py` | 关系、事务、访问范围和工作台数据 |
| `src/App.tsx`、`src/data.ts` | 导航、账号切换、数据刷新和请求 |
| `src/Overview.tsx`、`src/PlanDetail.tsx`、`src/Calendar.tsx` | 总览、计划与日历 |
| `src/Materials.tsx`、`src/FileDialogs.tsx` | 上传、检索、预览和归类调整 |
| `src/PlanDialogs.tsx`、`src/AccountDialogs.tsx` | 排期预览、计时、账号和 AI 设置 |
| `tests/`、`e2e/smoke.py` | 后端测试与真实浏览器流程测试 |
