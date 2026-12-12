import { useState } from 'react'
import { CalendarCheck, ChevronLeft, ChevronRight, Flag } from 'lucide-react'
import { addDays, owner, shortDate, timeText, toUTC, useStudy, weekDay } from './data'
import { Empty, TaskRow } from './ui'

export function Calendar() {
  const { today, tasks, plans, go } = useStudy()
  const [selected, pick] = useState(today)
  const month = selected.slice(0, 7)
  const start = month + '-01'
  const offset = (toUTC(start).getUTCDay() + 6) % 7
  const move = (n: number) => {
    const d = toUTC(start)
    d.setUTCMonth(d.getUTCMonth() + n)
    pick(d.toISOString().slice(0, 10))
  }
  const list = tasks.filter((t) => t.day === selected)
  const exams = plans.filter((p) => p.deadline === selected)
  const count = list.filter((t) => !t.done).reduce((sum, t) => sum + t.minutes, 0)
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
            <button className="button secondary small" onClick={() => pick(today)}>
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
            const scheduled = tasks.filter((t) => t.day === d)
            const colors = [...new Set(scheduled.map((t) => owner(plans, t)?.color))]
            return (
              <button
                key={d}
                className={`date-cell ${selected === d ? 'selected' : ''} ${d === today ? 'today' : ''} ${d.startsWith(month) ? '' : 'other'}`}
                aria-label={`${d}，${scheduled.length} 项任务，${due.length} 项截止`}
                aria-pressed={d === selected}
                onClick={() => pick(d)}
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
            .filter((p) => tasks.some((t) => t.plan_id === p.id && t.day.startsWith(month)))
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
        {list.map((t) => (
          <TaskRow key={t.id} task={t} compact />
        ))}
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
    </div>
  )
}
