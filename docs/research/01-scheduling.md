# 全科统筹排期

**首版保留独立计划，给同一账号增加可选的每日总上限。** 高数和英语仍可分别改截止日。生成预览时先扣除已占用时间，再分配各科分钟。全程使用离线规则，用户看清补排、变动和缺口后一次采用。

## 升级前的排期边界

2026-12-19 直接给 [`planner.generate`](../../server/planner.py) 传入无全科上限的合成快照，固定当天为 12 月 19 日，不读数据库。前两例每科各有一份单章资料。

| 输入 | 实测输出 |
| --- | --- |
| 高数 19 日截止、英语 20 日截止，各 90 分钟/天 | 19 日各排 2 × 45 分钟，合计 180。20 日排英语 90。两份预览均无告警 |
| 合并后共用 90 分钟/天，统一到 20 日截止 | 每天各科 45 分钟，高数有 45 分钟落在原截止日之后 |
| 高数仅剩今天 15 分钟，资料依次为极限、导数，昨天漏学导数 15 分钟 | 有无漏学记录都只排极限，都提示覆盖 1/2 |

未设总上限时，[`_available_minutes`](../../server/planner.py) 只扣本计划的已完成分钟。[`_timetable`](../../server/planner.py) 用练习和回顾填满余量，未按漏学记录补排。把各计划生成的总时长相加，会把可选练习也算成刚需。

## 开源证据与取舍

以下数据核于 2026-12-19。GitHub 星数反映关注度，下载量也不能推算活跃用户。

- [Super Productivity](https://github.com/super-productivity/super-productivity) 约 2.48 万星，MIT，[v20.4.0](https://github.com/super-productivity/super-productivity/releases/tag/v20.4.0) 于 12 月 18 日发布，[Google Play](https://play.google.com/store/apps/details?id=com.superproductivity.superproductivity) 显示 10 万次以上下载。[依赖页](https://github.com/super-productivity/super-productivity/network/dependents) 默认统计插件 API。[Planner](https://github.com/super-productivity/super-productivity/blob/v20.4.0/docs/wiki/4.03-Planner-View.md) 展示容量占比，[Schedule](https://github.com/super-productivity/super-productivity/blob/v20.4.0/docs/wiki/4.04-Schedule-View.md) 按估时绕开固定事件，标记超量并允许拖回积压任务。[到期规则](https://github.com/super-productivity/super-productivity/blob/v20.4.0/src/app/features/tasks/util/get-deadline-auto-plan-fields.ts#L60-L80) 会尊重用户明确排在未来的任务。适合借鉴交互，跨科硬截止仍需自行校验。
- [Google OR-Tools](https://github.com/google/or-tools) 约 1.47 万星，Apache-2.0，[Python 包 9.15.6755](https://pypi.org/project/ortools/9.15.6755/) 于 1 月 14 日发布。[依赖页](https://github.com/google/or-tools/network/dependents) 默认是 Java，列表未见 Python 包。可核实 [PyJobShop](https://github.com/PyJobShop/PyJobShop#constraint-programming-solvers) 和 [CPMpy](https://github.com/CPMpy/cpmpy#-solvers) 默认使用 OR-Tools。[CP-SAT 排班示例](https://developers.google.com/optimization/scheduling/employee_scheduling) 可改为按计划、日期建整数分钟变量，约束总量、科目上限与截止日，最小化未排分钟。仍需自己定义复习需求和取舍。

[单进程服务](../server.md) 与 OCR 共享 1.5 CPU、560 MiB 硬限额。OR-Tools 的 [内存参数](https://github.com/google/or-tools/blob/v9.15/ortools/sat/sat_parameters.proto#L351-L358) 仅用于纯 SAT，无法保证 CP-SAT 峰值。等引入固定时段、先修约束后再测单线程、限时求解和 OCR 并发峰值。[超时未得解](https://developers.google.com/optimization/cp/cp_solver#cp-sat_return_values) 时回退规则，不能宣称无解。

## 增量接入与验收

1. 在总览和计划页打开 [React 19 统筹预览](../../src/BalanceDialog.tsx)，勾选个人计划，设每天 15–480 分钟。未排过的计划也可加入。多科合并计划共用一个上限。需要不同截止日时沿用 [`library.split_plan`](../../server/library.py) 按科拆分，保留科目、资料、任务 ID 与打卡，旧草稿失效，账号上限只算一次。
2. [FastAPI 统筹接口](../../server/balance.py) 在写事务外逐份读资料。按中国标准时间计至截止日当天。先扣已完成和未选计划的占用，再守住各计划上限。先为今天起的旧任务留位，再按截止日分配，同日优先补漏、轮转科目。拥挤时先尝试挪到别日，仍不足才缩短并明示改动。新章节有余量再加一次练习。
3. [单计划草稿](../../server/schema.sql) 有唯一约束，[统筹草稿](../../server/balance.sql) 按账号另存。采用仅传 ID，SQLite 同一写事务复核账号、日期、各计划、资料摘要、占用与进度。旧任务原地改期，排不下的漏学项留在原日。若今天起的旧任务连 10 分钟都无法保留，拒绝重排。解除上限需二次确认，原日程不动。
4. [专项测试](../../tests/test_balance.py) 验证总额 90、已完成 30、固定占用 15 时最多再排 45 分钟。漏学例优先导数并列出极限缺口。打卡、拆分、跨日或重复采用返回 409，整批不写入。临时库中 500 份合成资料、每份 12 章，在 366 天、每天 480 分钟内全部覆盖。该用例未测服务器峰值内存。
