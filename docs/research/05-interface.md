# 期末自习室 · 今日任务、日历与专注

学生从今天的任务开始，读完资料回到计时，再把做不完的任务挪到合适的一天。首版保留月历和当日清单，新增日期选择、任务互换和日历文件导出。原件阅读按需加载，桌面拖拽可后续补充。

## 选型依据

2026-12-19 核验，发布日期按 UTC。下游数取 GitHub 指定包的 Repositories 近似值，含各版本。应用单列商店下载量。两种指标都不能推算活跃人数，星数只反映关注度。

| 项目与近期发布 | 采用证据 | 适配与取舍 |
| --- | --- | --- |
| [FullCalendar 7.2.0 · 12-17](https://github.com/fullcalendar/fullcalendar/releases/tag/v7.2.0) | [@fullcalendar/react 69,203 个仓库](https://github.com/fullcalendar/fullcalendar/network/dependents?package_id=UGFja2FnZS00NjcxNTcxNjA%3D) | [支持 React 17–19](https://github.com/fullcalendar/fullcalendar/blob/v7.2.0/packages/react/package.json)。[标准版](https://fullcalendar.io/docs/plugin-index)含月视图与拖拽，MIT 免费。资源时间轴属 Premium，[商用需购许可](https://fullcalendar.io/license)，高校不自动享有非营利豁免。 |
| [icalendar 7.3.3 · 12-08](https://pypi.org/project/icalendar/7.3.3/) | [Python 包 12,682 个仓库](https://github.com/PyCalendar/icalendar/network/dependents?package_id=UGFja2FnZS01MjIxMDk3Ng%3D%3D) | BSD-2-Clause，Python ≥3.10。FastAPI 直接生成文件，可离线使用，免接第三方日历账号。 |
| [Super Productivity 20.4.0 · 12-18](https://github.com/super-productivity/super-productivity/releases/tag/v20.4.0) | [Google Play 下载 10 万以上](https://play.google.com/store/apps/details?id=com.superproductivity.superproductivity) | [MIT，专注功能免费](https://super-productivity.com/pricing/)。借鉴[今日清单与任务计时](https://github.com/super-productivity/super-productivity#readme)，沿用本项目 React 组件。 |
| [React-PDF 11.1.0 · 11-14](https://github.com/wojtekmaj/react-pdf/releases/tag/v11.1.0) | [react-pdf 99,681 个仓库](https://github.com/wojtekmaj/react-pdf/network/dependents?package_id=UGFja2FnZS0xODQyMzQ1Mg%3D%3D) | [MIT，React 与 React DOM 均要求 ^19](https://github.com/wojtekmaj/react-pdf/blob/v11.1.0/packages/react-pdf/package.json)，与本项目锁定的 19.3.1 匹配。评估后选用底层 PDF.js，以便直接控制分段读取和画布大小。 |

## 接入与验收

1. **今天先做哪一项**　[Overview](../../src/Overview.tsx) 在欢迎栏提供“开始复习”，今日任务优先显示未完成的前五项，更多任务可从“查看全部”进入日历。全科统筹单列漏学数量，提醒里可回到过期任务。勾选和撤销都会更新今天剩余分钟，日期按上海时间刷新。
2. **调整排满的日子**　[排期器](../../server/planner.py) 会分完每日可用分钟。[Calendar](../../src/Calendar.tsx) 的“调整日期”列出同计划可交换的未完成任务。[改期接口](../../server/calendar_tools.py) `PATCH /api/tasks/{id}/day` 在 SQLite 单事务核对账号、双方原日期、今日至截止日、两天计划与全科上限，计入已完成时长。两天各满 60 分钟时可互换 30 分钟任务，单移超额应提示缺口，过期操作回滚并刷新。任务日期参与草稿指纹，旧预览须拒绝采用。以后若加拖拽，复用同一接口，失败调用 [eventDrop 的 revert](https://fullcalendar.io/docs/eventDrop)。
3. **带走日程**　`GET /api/calendar.ics` 导出当前账号全部未完成个人任务，包含逾期，排除示例。导出后不会自动同步，重复导入可能重复显示。按 [RFC 5545](https://www.rfc-editor.org/rfc/rfc5545#section-3.6.1) 一项一个 VEVENT，以任务 ID 构造稳定 UID，写入 UTC 时间戳，起止均用 DATE，结束日取次日。[专项测试](../../tests/test_calendar_tools.py) 覆盖中文长标题、逗号、跨年和改期后 UID 不变，另应在不同时区的日历客户端验收。
4. **读完接着计时**　已将 [TaskDialog](../../src/PlanDialogs.tsx) 局部计时移至[常驻专注钟](../../src/Focus.tsx)，按账号在 sessionStorage 仅存任务 ID 与计时数值。浏览器测试模拟时钟跳过 90 秒，30 分钟倒计时显示 28 分 30 秒，暂停后再次跳过 90 秒保持不变。另测切页和同一标签页刷新恢复。到点提示由学生确认打卡。切号不可见，完成或重排删除后清理。
5. **小屏与原件**　在[升级浏览器流程](../../e2e/upgrade.py)增测 320、390 像素宽，无整页横滚，触控和键盘均能改期，计时条不挡按钮。[FileDialog](../../src/FileDialogs.tsx) 保留正文定位和下载。[原件阅读器](../../src/PdfReader.tsx)按需加载 [PDF.js](https://github.com/mozilla/pdf.js/releases/tag/v6.5.438)，将 worker、中文字符映射和字体打包到同源，仅渲染当前页。没有可靠页码映射时只定位文本。断外网验中文，损坏文件仍可下载，关闭后回到原任务。

服务器限 560 MiB、1.5 CPU。本机使用 50 MiB 模拟文件验证了[原件接口](../../server/downloads.py)的鉴权与并发分段读取，详见[测试边界](README.md)。日历分块输出，计时全在浏览器进行，服务端无需每秒写库。
