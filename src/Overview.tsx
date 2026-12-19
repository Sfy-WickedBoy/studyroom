import { useState } from 'react'
import {
  CalendarDays,
  CalendarRange,
  CheckCheck,
  ChevronRight,
  CloudUpload,
  NotebookPen,
  Play,
  Plus,
  RotateCcw,
  Sparkles,
  UserRound,
} from 'lucide-react'
import { ago, api, errorText, fullDate, progress, timeText, useStudy, weekDay } from './data'
import { PlanForm } from './PlanForm'
import { Empty, More, PlanGrid, Spinner, TaskRow, TypeIcon } from './ui'
import './study-actions.css'

function StudyActions() {
  const { today, plans, tasks, daily_limit, review_summary, open, go } = useStudy()
  const active = plans.filter((p) => !p.sample && p.deadline >= today)
  const showBalance = !!active.length || !!daily_limit
  if (!showBalance && !review_summary.due) return null
  const ids = new Set(active.map((p) => p.id))
  const personal = tasks.filter((t) => ids.has(t.plan_id))
  const overdue = personal.filter((t) => !t.done && t.day < today).length
  const scheduled = personal.reduce((n, t) => n + (t.day === today ? t.minutes : 0), 0)
  return (
    <section className="card study-actions" aria-label="复习安排">
      {showBalance && (
        <button onClick={() => open({ kind: 'balance' })}>
          <CalendarRange size={19} />
          <span>
            <strong>全科统筹</strong>
            <small>
              {daily_limit
                ? `今天已排 ${scheduled} / ${daily_limit} 分钟`
                : scheduled
                  ? `今天已排 ${timeText(scheduled)}，设置每日总时长`
                  : '按各科截止日期分配每天的复习时间'}
              {overdue > 0 && <em> · {overdue} 项待补</em>}
            </small>
          </span>
          <ChevronRight size={17} />
        </button>
      )}
      {review_summary.due > 0 && (
        <button onClick={() => go('reviews')}>
          <NotebookPen size={19} />
          <span>
            <strong>错题自测</strong>
            <small>{review_summary.due} 道题到了复习时间</small>
          </span>
          <ChevronRight size={17} />
        </button>
      )}
    </section>
  )
}

function GuestActions() {
  const { open, refresh, message, materials } = useStudy()
  const [busy, setBusy] = useState(false)
  async function examples() {
    setBusy(true)
    try {
      await api('/examples', 'POST')
      await refresh()
    } catch (err) {
      message(errorText(err), true)
    } finally {
      setBusy(false)
    }
  }
  return (
    <div className="guest-actions">
      <button
        className="button primary hero-action"
        onClick={() => open({ kind: 'auth', login: true })}
        disabled={busy}
      >
        <UserRound />
        登录 / 注册
      </button>
      {!materials.length && (
        <button className="link-button" onClick={examples} disabled={busy}>
          {busy && <Spinner />}查看示例
          <ChevronRight size={15} />
        </button>
      )}
    </div>
  )
}

export function Overview() {
  const { plans, tasks, materials, user, today, go, open } = useStudy()
  const first = !plans.length
  const demo = plans.some((p) => p.sample) || materials.some((f) => f.sample)
  const todays = tasks.filter((t) => t.day === today)
  const remaining = todays.filter((t) => !t.done)
  const total = remaining.reduce((s, t) => s + t.minutes, 0)
  const { done, count } = progress(todays)
  const next = remaining[0]
  const active = plans.filter((p) => p.deadline >= today)
  const needPlan = active.find((p) => !p.source || !tasks.some((t) => t.plan_id === p.id))
  const start = () => {
    if (next) open({ kind: 'task', id: next.id })
    else if (needPlan) open({ kind: 'schedule', id: needPlan.id })
    else if (!active.length) open({ kind: 'plan' })
    else go('calendar')
  }
  const heading = user.guest ? '你好，同学' : `你好，${user.name}`
  return (
    <div className="overview">
      <section className={first ? 'welcome first-welcome' : 'welcome'}>
        <div className="hero-copy">
          <div className="hero-date">
            <CalendarDays size={16} />
            {fullDate(today)}
            <span>{weekDay(today)}</span>
          </div>
          <h2>
            <span title={heading}>{heading}</span>
            <svg className="rays" viewBox="0 0 32 31" fill="none" aria-hidden>
              <path
                d="m5 12 2-8M13 16l10-9M17 24l10-1"
                stroke="#ffb326"
                strokeWidth="4.5"
                strokeLinecap="round"
              />
            </svg>
          </h2>
          <p>
            {first ? (
              user.guest ? (
                '选择复习科目和截止日期，登录后可查看自己的计划。'
              ) : (
                '这次想复习哪些科目？选好后，上传的资料会自动归类。'
              )
            ) : next ? (
              <>
                今天还有 <b>{remaining.length}</b> 项复习任务，
                <span className="remaining-time">
                  预计需要 <b>{timeText(total)}</b>
                </span>
              </>
            ) : needPlan ? (
              <>根据「{needPlan.title}」的资料，安排每天的复习任务。</>
            ) : !active.length ? (
              '添加复习科目和截止日期，开始你的期末复习。'
            ) : count ? (
              '今天的任务都完成啦，休息一下吧！'
            ) : (
              '今天没有安排任务，可以提前看看接下来的日程。'
            )}
          </p>
          {first ? (
            !!user.guest && <GuestActions />
          ) : (
            <button className="button primary hero-action" onClick={start}>
              {next ? (
                <>
                  <Play size={15} fill="currentColor" />
                  开始复习
                </>
              ) : needPlan ? (
                <>
                  <Sparkles />
                  生成日程
                </>
              ) : !active.length ? (
                <>
                  <Plus />
                  新建计划
                </>
              ) : (
                <>
                  <CalendarDays />
                  查看日历
                </>
              )}
            </button>
          )}
        </div>
        <div className="hero-art">
          <img width="1922" height="818" src="/study-cat-v1.webp" alt="" fetchPriority="high" />
        </div>
      </section>

      {demo && (
        <div className="example-note">
          <span>正在查看访客示例。示例课程、资料和进度不会保存到个人账号。</span>
          <button className="text-button" onClick={() => open({ kind: 'removeExamples' })}>
            <RotateCcw size={15} />
            移除示例
          </button>
        </div>
      )}
      <StudyActions />
      {first ? (
        <PlanForm inline />
      ) : (
        <section className="overview-plans">
          <div className="section-title">
            <h2>我的复习计划</h2>
            <div className="actions">
              {plans.length > 3 && <More onClick={() => go('plans')}>查看全部</More>}
              {plans.length > 0 && (
                <button className="link-button" onClick={() => open({ kind: 'plan' })}>
                  <Plus size={17} />
                  新建计划
                </button>
              )}
            </div>
          </div>
          <PlanGrid plans={(active.length ? active : plans).slice(0, 3)} />
        </section>
      )}
      {(!first || materials.length > 0) && (
        <div className={first ? '' : 'overview-columns'}>
          {!first && (
            <section className="card overview-panel today-panel">
              <div className="section-title">
                <h2>
                  今日任务{' '}
                  {count > 0 && (
                    <span className="total">
                      {done}/{count}
                    </span>
                  )}
                </h2>
                <More onClick={() => go('calendar')}>复习日历</More>
              </div>
              {todays.length ? (
                <div className="task-list">
                  {[...todays]
                    .sort((a, b) => a.done - b.done)
                    .slice(0, 5)
                    .map((t) => (
                      <TaskRow key={t.id} task={t} />
                    ))}
                  {todays.length > 5 && (
                    <button className="link-button" onClick={() => go('calendar')}>
                      查看全部 {todays.length} 项任务
                      <ChevronRight size={15} />
                    </button>
                  )}
                </div>
              ) : (
                <Empty
                  icon={<CheckCheck />}
                  title="今天还没有任务"
                  action={
                    active.length > 0 && (
                      <button className="link-button" onClick={start}>
                        {needPlan ? '为计划生成日程' : '查看日历'}
                        <ChevronRight size={15} />
                      </button>
                    )
                  }
                >
                  {!active.length ? '生成复习日程后，当天的任务会显示在这里。' : ''}
                </Empty>
              )}
            </section>
          )}
          <section className="card overview-panel recent-panel">
            <div className="section-title">
              <h2>最近资料</h2>
              <More onClick={() => go('materials')}>查看全部</More>
            </div>
            {materials.length ? (
              <div className="recent-files">
                {materials.slice(0, 4).map((f) => (
                  <button
                    className="recent-file"
                    key={f.id}
                    onClick={() => open({ kind: 'file', id: f.id })}
                  >
                    <TypeIcon format={f.format} />
                    <span title={f.name}>{f.name}</span>
                    <time>{ago(f.created_at)}</time>
                  </button>
                ))}
              </div>
            ) : (
              <Empty
                icon={<CloudUpload />}
                title="还没有上传资料"
                action={
                  <button className="link-button" onClick={() => open({ kind: 'upload' })}>
                    上传第一份资料
                    <ChevronRight size={15} />
                  </button>
                }
              />
            )}
          </section>
        </div>
      )}
    </div>
  )
}

export function Plans() {
  const { plans, today, open, daily_limit } = useStudy()
  const [filter, setFilter] = useState('全部')
  const filtered = plans.filter(
    (p) => filter === '全部' || (p.deadline >= today ? '进行中' : '已截止') === filter,
  )
  return (
    <div className="stack">
      <div className="section-title toolbar">
        <div className="tabs">
          {['全部', '进行中', '已截止'].map((f) => (
            <button className={filter === f ? 'selected' : ''} onClick={() => setFilter(f)} key={f}>
              {f}
              {f === '全部' ? ' ' + plans.length : ''}
            </button>
          ))}
        </div>
        <div className="actions plan-actions">
          {(!!daily_limit || plans.some((p) => !p.sample && p.deadline >= today)) && (
            <button className="button secondary" onClick={() => open({ kind: 'balance' })}>
              <CalendarRange />
              全科统筹
            </button>
          )}
          <button className="button primary" onClick={() => open({ kind: 'plan' })}>
            <Plus />
            新建计划
          </button>
        </div>
      </div>
      {filtered.length || !plans.length ? (
        <PlanGrid plans={filtered} />
      ) : (
        <div className="card">
          <Empty title={'暂无' + filter + '的计划'} />
        </div>
      )}
      {plans.some((p) => p.sample === 1) && (
        <div className="example-note">
          <span>列表含有示例课程。移除示例后，个人上传的资料将保留并重新归类。</span>
          <button className="text-button" onClick={() => open({ kind: 'removeExamples' })}>
            <RotateCcw size={15} />
            移除示例
          </button>
        </div>
      )}
    </div>
  )
}
