# 错题本与间隔复习

**首版由 FastAPI 在本地调用 Py-FSRS，React 19 负责出题、遮答与反馈。** 现有 [排期器](../../server/planner.py) 只给出“闭卷自测”“错题复盘”等任务说明，[打卡接口](../../server/api.py) 只改 `tasks.done`。学生可能完成练习却答错三道题，也可能没打卡就先订正。每道题需要自己的作答记录。

## 哪些项目实际在用

核验于 2026-12-19。下表按 GitHub 依赖图选中**对应生态的包**，取 Repositories 栏。公开依赖图有遗漏，数字不代表用户数，也不能相加推算算法的采用量。星数仅反映仓库关注度。

| 项目与许可 | 包的下游仓库 | 仓库星数 | 近期正式发布（UTC） |
| --- | ---: | ---: | --- |
| [Py-FSRS · MIT](https://github.com/open-spaced-repetition/py-fsrs) | [PyPI fsrs · 175](https://github.com/open-spaced-repetition/py-fsrs/network/dependents) | 549 | [6.3.4 · 2026-11-29](https://github.com/open-spaced-repetition/py-fsrs/releases/tag/v6.3.4) |
| [ts-fsrs · MIT](https://github.com/open-spaced-repetition/ts-fsrs) | [npm ts-fsrs · 655](https://github.com/open-spaced-repetition/ts-fsrs/network/dependents?package_id=UGFja2FnZS0zNjA3OTc3NDMw) | 922 | [6.0.1 · 2026-11-22](https://github.com/open-spaced-repetition/ts-fsrs/releases/tag/v6.0.1) |
| [fsrs-rs · BSD-3-Clause](https://github.com/open-spaced-repetition/fsrs-rs) | [Cargo fsrs · 234](https://github.com/open-spaced-repetition/fsrs-rs/network/dependents?package_id=UGFja2FnZS00NTMyNDM5ODE0) | 481 | [7.0.0 · 2026-11-10](https://github.com/open-spaced-repetition/fsrs-rs/releases/tag/v7.0.0) |

Anki 从 [23.10](https://github.com/ankitects/anki/releases/tag/23.10) 起内置可选 FSRS，[25.07](https://github.com/ankitects/anki/releases/tag/25.07) 引入 FSRS-6。[26.11 的答题代码](https://github.com/ankitects/anki/blob/26.11/rslib/src/scheduler/answering/mod.rs#L485-L519) 在启用时调用 Rust 的 `next_states`，[锁定 6.6.2](https://github.com/ankitects/anki/blob/26.11/Cargo.lock#L1350-L1352)。这证明了算法和 Rust 实现的采用，不能算入 Python 包的下游，也不能按上游最新版本推断 Anki 已升级。

[Py-FSRS 6 引入 FSRS-6](https://github.com/open-spaced-repetition/py-fsrs/releases/tag/v6.0.0)，[基础依赖](https://github.com/open-spaced-repetition/py-fsrs/blob/v6.3.4/pyproject.toml#L20-L28) 只有 `typing-extensions`。已锁定 6.3.4，使用默认参数，关闭间隔随机扰动以便复测。单进程、560 MiB 硬限制、1.5 CPU 下按次计算一张卡，避开含 PyTorch 的训练选项和常驻队列。已有本机 Python 服务可断网运行。浏览器独立调度适合纯前端应用，本项目用后端统一时间与并发写入，省去双端同步和 Rust 构建。

## 从答错到重做

1. 从任务、资料原文或已核对的 AI 题目预填，也可手写。保存题干、参考解法和科目，可按概念混淆、审题、计算等标错因，写一句下次要检查的步骤。重做先隐藏解法、错因和上次作答，允许纸笔推导，再揭晓核对。
2. 按 [Anki 评分语义](https://docs.ankiweb.net/manual/deck-options#fsrs)，答错或没想起选 Again，勉强答对选 Hard，正常答对选 Good，轻松答对选 Easy。展示下次时间，错题可按科目、错因、到期情况再练。打卡、撤销、翻看答案都不生成评分。
3. SQLite 用账号和独立题目 UUID 定位，一题多次事件，保存作答时间、评分、错因、算法版本及新到期时间。客户端每次提交带唯一请求号和卡片版本。短事务内核对归属、查重、追加事件、更新状态。重试返回原结果，另一标签页的旧版本提示刷新。
4. 重排会替换任务，拆计划会保留科目 ID。通过科目查当前计划，资料 ID、原文片段与字符位置仅用于溯源。资料被删或转科时断开失效引用，个人题与历史保留，示例随示例清除。

## 考前边界与验收

[调度器](https://github.com/open-spaced-repetition/py-fsrs/blob/v6.3.4/fsrs/scheduler.py#L259-L273) 用带时区的 UTC 时刻。按实际时刻判断到期，按 `Asia/Shanghai` 计算考试日，含截止日全天。首版沿用提醒页的 7 天范围，先做已到期题，再选临考薄弱题提前练习。提前评分会重算间隔，改截止日只改变冲刺清单。单独展示考后到期时间，避免把长期间隔压到截止日。若以后接入日程，从 `_available_minutes` 的剩余额度内预留时间，避免重复计时。

[错题页](../../src/Reviews.tsx) 每次取 20 题，揭答后可看最近 10 条记录。[后端](../../server/reviews.py) 保留完整历史，编辑沿用原调度，换题宜另建。删除题目会一并删除其作答记录。[专项测试](../../tests/test_reviews.py) 覆盖以下边界。

- 断网建题，答错后再答对，重载能看见两次记录。重复提交一次只推进一次，打卡与重排不改记录。
- 北京时间 23:59 答错，跨零点仍按实际间隔到期。截止日改早或延后只改变冲刺清单，原到期时间不变。
- 拆计划后题随科目走。删除资料仍可作答，切账号读写均不可见，清除示例不影响个人题。
