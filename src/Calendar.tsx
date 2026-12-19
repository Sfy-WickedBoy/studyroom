import { useEffect, useRef, useState } from 'react'
import { CalendarCheck, CalendarClock, ChevronLeft, ChevronRight, Download, Flag } from 'lucide-react'
import {
  addDays,
  api,
  byDay,
  errorText,
  shortDate,
  timeText,
  toUTC,
  useStudy,
  weekDay,
  type Plan,
  type Task,
} from './data'
import { Empty, Modal, Spinner, Status, TaskRow } from './ui'
import './calendar-tools.css'

function CalendarExport({ count }: { count: number }) {
  const { user, message } = useStudy()
  const [busy, setBusy] = useState(false)
  const pending = useRef<AbortController | null>(null)
  useEffect(() => () => pending.current?.abort(), [user.id])
  async function download() {
    const request = new AbortController()
    pending.current = request
    setBusy(true)
    try {
      // api() parses JSON. Keep the account check for this binary download too.
      const response = await fetch('/api/calendar.ics', {
        signal: request.signal,
        credentials: 'same-origin',
        headers: { 'X-Studyroom': '1', 'X-Studyroom-User': user.id },
      })
      if (!response.ok || !response.headers.get('content-type')?.startsWith('text/calendar')) {
        const error = await response.json().catch(() => null)
        message(error?.detail || '未能导出日历，请刷新后重试', true)
        return
      }
      const url = URL.createObjectURL(await response.blob())
      const link = document.createElement('a')
      link.download = 'studyroom.ics'
      link.href = url
      link.click()
      window.setTimeout(() => URL.revokeObjectURL(url), 1000)
    } catch {
      if (!request.signal.aborted) message('未能导出日历，请检查连接后重试', true)
    } finally {
      pending.current = null
      setBusy(false)
    }
  }
  return (
    <div className="study-calendar-export">
      <button className="button secondary" disabled={busy || !count} onClick={download}>
        {busy ? <Spinner /> : <Download />}
        导出日历 .ics
      </button>
      <p className="helper">
        {count
          ? `全部 ${count} 项未完成的个人任务，含逾期，不含示例。导出后不会自动同步，重复导入可能产生重复日程。`
          : '暂无未完成的个人任务。示例任务不导出。'}
      </p>
    </div>
  )
}

function minutes(tasks: Task[]) {
  return tasks.reduce((sum, task) => sum + task.minutes, 0)
}

function ChangeDayDialog({
  task,
  plan,
  dismiss,
  saved,
}: {
  task: Task
  plan: Plan
  dismiss: () => void
  saved: (day: string) => void
}) {
  const { tasks, plans, today, daily_limit, message, refresh } = useStudy()
  const [day, setDay] = useState(() =>
    task.day < today ? today : addDays(task.day, task.day === plan.deadline ? -1 : 1),
  )
  const [swapId, setSwap] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const limit = plan.sample ? null : daily_limit
  const personal = new Set(plans.filter((p) => !p.sample).map((p) => p.id))
  function load(date: string) {
    const all = tasks.filter((t) => t.day === date)
    const own = all.filter((t) => t.plan_id === plan.id)
    const planned = minutes(own)
    const total = minutes(all.filter((t) => personal.has(t.plan_id)))
    const free = Math.min(plan.daily_minutes - planned, limit === null ? Infinity : limit - total)
    return { own, planned, total, free }
  }
  const source = load(task.day)
  const target = load(day)
  const stale = !source.own.some((t) => t.id === task.id && !t.done)
  const valid = day >= today && day <= plan.deadline && day !== task.day
  const excess = task.minutes - target.free
  const choices = target.own.filter(
    (t) => task.day >= today && !t.done && t.minutes >= excess && t.minutes - task.minutes <= source.free,
  )
  const swap = choices.find((t) => t.id === swapId)
  const canSave = valid && !stale && (excess <= 0 || !!swap)
  async function submit() {
    if (!canSave || busy) return
    setBusy(true)
    setError('')
    try {
      await api('/tasks/' + task.id + '/day', 'PATCH', {
        plan_id: plan.id,
        from_day: task.day,
        day,
        swap_id: swap?.id ?? null,
      })
    } catch (err) {
      setError(errorText(err))
      setSwap('')
      await refresh().catch(() => {})
      setBusy(false)
      return
    }
    try {
      await refresh()
      saved(day)
      message(swap ? '已交换两项任务的日期' : '任务已调整至' + shortDate(day))
    } catch {
      dismiss()
      message('已保存日期，请重新连接后刷新日历', true)
    }
  }
  return (
    <Modal
      title="调整日期"
      subtitle={plan.title + ' · ' + shortDate(task.day)}
      onClose={dismiss}
      busy={busy}
    >
      <form
        className="study-calendar-change"
        onSubmit={(e) => {
          e.preventDefault()
          void submit()
        }}
      >
        <div className="modal-body">
          <h3>
            {task.title} · {task.minutes} 分钟
          </h3>
          <label className="field">
            新日期
            <input
              type="date"
              required
              autoFocus
              value={day}
              min={today}
              max={plan.deadline}
              disabled={busy || stale}
              onChange={(e) => {
                setDay(e.target.value)
                setSwap('')
                setError('')
              }}
            />
          </label>
          {!valid ? (
            <Status>请选择今天至 {plan.deadline} 之间的另一日。</Status>
          ) : (
            <>
              <div className="study-calendar-load" aria-live="polite">
                <p>
                  当天已排 {target.planned} / {plan.daily_minutes} 分钟
                </p>
                {limit !== null && (
                  <p>
                    全科已排 {target.total} / {limit} 分钟
                  </p>
                )}
                {excess > 0 && (
                  <p>
                    直接移入还差 {excess} 分钟。
                    {choices.length
                      ? '可与当天的任务交换日期。'
                      : task.day < today
                        ? '无法将其他任务换到过去，请另选日期。'
                        : '没有合适的任务可以交换，请另选日期。'}
                  </p>
                )}
              </div>
              {!!choices.length && (
                <label className="field">
                  交换任务
                  <select
                    value={swapId}
                    onChange={(e) => {
                      setSwap(e.target.value)
                      setError('')
                    }}
                    disabled={busy || stale}
                  >
                    <option value="">{excess > 0 ? '请选择要交换的任务' : '直接移动，不交换'}</option>
                    {choices.map((t) => (
                      <option key={t.id} value={t.id}>
                        {t.minutes} 分钟 · {t.title}
                      </option>
                    ))}
                  </select>
                </label>
              )}
              {swap && (
                <p className="helper">
                  「{swap.title}」将移到 {task.day}。
                </p>
              )}
            </>
          )}
          {(error || stale) && <Status error>{error || '任务已更新，请关闭后重新选择'}</Status>}
        </div>
        <footer className="modal-actions">
          <button type="button" className="button secondary" disabled={busy} onClick={dismiss}>
            取消
          </button>
          <button className="button primary" disabled={busy || !canSave}>
            {busy && <Spinner />}
            {swap ? '确认交换' : '保存日期'}
          </button>
        </footer>
      </form>
    </Modal>
  )
}

export function Calendar() {
  const { today, tasks, plans, go } = useStudy()
  const [selection, pick] = useState<string | null>(null)
  const [editing, edit] = useState<Task | null>(null)
  const selected = selection ?? today
  const planById = new Map(plans.map((p) => [p.id, p]))
  const editingPlan = editing && planById.get(editing.plan_id)
  const schedule = new Map(byDay(tasks))
  const exportCount = tasks.filter((t) => !t.done && planById.get(t.plan_id)?.sample === 0).length
  const month = selected.slice(0, 7)
  const inMonth = new Set(tasks.filter((t) => t.day.startsWith(month)).map((t) => t.plan_id))
  const start = month + '-01'
  const offset = (toUTC(start).getUTCDay() + 6) % 7
  const move = (n: number) => {
    const d = toUTC(start)
    d.setUTCMonth(d.getUTCMonth() + n)
    pick(d.toISOString().slice(0, 10))
  }
  const list = schedule.get(selected) ?? []
  const exams = plans.filter((p) => p.deadline === selected)
  const count = minutes(list.filter((t) => !t.done))
  const days = Array.from({ length: 42 }, (_, i) => addDays(start, i - offset))
  if (!days[35].startsWith(month)) days.splice(35)
  return (
    <div className="calendar-layout">
      <section className="card calendar">
        <div className="section-title">
          <h2>
            {month.slice(0, 4)}年{Number(month.slice(5))}月
          </h2>
          <div className="actions">
            <button className="icon-button" aria-label="上个月" onClick={() => move(-1)}>
              <ChevronLeft />
            </button>
            <button className="button secondary small" onClick={() => pick(null)}>
              今天
            </button>
            <button className="icon-button" aria-label="下个月" onClick={() => move(1)}>
              <ChevronRight />
            </button>
          </div>
        </div>
        <div className="date-grid">
          {['一', '二', '三', '四', '五', '六', '日'].map((d) => (
            <span className="weekday" key={d}>
              {d}
            </span>
          ))}
          {days.map((d) => {
            const due = plans.filter((p) => p.deadline === d)
            const scheduled = schedule.get(d) ?? []
            const colors = [...new Set(scheduled.map((t) => planById.get(t.plan_id)?.color))]
            return (
              <button
                key={d}
                className={`date-cell ${selected === d ? 'selected' : ''} ${d === today ? 'today' : ''} ${d.startsWith(month) ? '' : 'other'}`}
                aria-label={`${d}，${scheduled.length} 项任务，${due.length} 项截止`}
                aria-pressed={d === selected}
                onClick={() => pick(d === today ? null : d)}
              >
                <span>{Number(d.slice(-2))}</span>
                {due.length > 0 && <Flag size={13} fill="currentColor" />}
                <div>
                  {colors.slice(0, 4).map((c) => (
                    <i key={c} className={'dot tone-' + c} />
                  ))}
                </div>
              </button>
            )
          })}
        </div>
        <div className="calendar-key">
          {plans
            .filter((p) => inMonth.has(p.id))
            .map((p) => (
              <button key={p.id} onClick={() => go('plan/' + p.id)}>
                <i className={'dot tone-' + p.color} />
                {p.title}
              </button>
            ))}
          <span>
            <Flag size={13} fill="currentColor" />
            计划截止日
          </span>
        </div>
        <CalendarExport count={exportCount} />
      </section>
      <section className="card day-panel">
        <h2>
          {selected === today ? '今天 · ' : ''}
          {shortDate(selected)} <small>{weekDay(selected)}</small>
        </h2>
        <p>
          {list.length} 项任务 · {count ? `还需 ${timeText(count)}` : list.length ? '全部完成' : '暂无安排'}
        </p>
        {exams.map((p) => (
          <button key={p.id} className="exam-alert" onClick={() => go('plan/' + p.id)}>
            <Flag size={16} />
            {p.title} 截止
          </button>
        ))}
        {list.map((t) => {
          const plan = planById.get(t.plan_id)
          const adjustable =
            !t.done && plan && plan.deadline >= today && (t.day !== today || plan.deadline > today)
          return (
            <div key={t.id} className="study-calendar-task" role="group" aria-label={t.title}>
              <TaskRow task={t} compact />
              {adjustable && (
                <button className="link-button" aria-haspopup="dialog" onClick={() => edit(t)}>
                  <CalendarClock size={15} />
                  调整日期
                </button>
              )}
            </div>
          )
        })}
        {!list.length && (
          <Empty
            title="当天没有复习任务"
            icon={<CalendarCheck />}
            action={
              <button className="link-button" onClick={() => go('plans')}>
                管理复习计划
              </button>
            }
          />
        )}
      </section>
      {editing && editingPlan && (
        <ChangeDayDialog
          task={editing}
          plan={editingPlan}
          dismiss={() => edit(null)}
          saved={(day) => {
            edit(null)
            pick(day === today ? null : day)
          }}
        />
      )}
    </div>
  )
}
