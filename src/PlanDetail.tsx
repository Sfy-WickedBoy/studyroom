import { useState } from 'react'
import {
  ArrowLeft,
  CalendarDays,
  Clock3,
  CloudUpload,
  FolderOpen,
  MessagesSquare,
  NotebookPen,
  Pencil,
  Sparkles,
} from 'lucide-react'
import {
  byDay,
  api,
  errorText,
  countdown,
  daysUntil,
  fullDate,
  progress,
  shortDate,
  useStudy,
  weekDay,
  type Plan,
} from './data'
import { FileRows } from './Materials'
import { CourseIcon, Empty, Status, TaskRow } from './ui'

export function PlanDetail({ plan }: { plan: Plan }) {
  const { materials, tasks, go, open, today, refresh, message } = useStudy()
  const [splitting, setSplitting] = useState(false)
  const split = async () => {
    if (
      !window.confirm(
        '拆成 ' +
          plan.subjects.length +
          ' 份独立计划？每科保留原截止日期，每科每天 ' +
          plan.daily_minutes +
          ' 分钟。资料和打卡记录随科目保留，原计划的日程草稿会清除。',
      )
    )
      return
    setSplitting(true)
    try {
      await api('/plans/' + plan.id + '/split', 'POST')
      await refresh()
      go('plans')
      message('已按科目拆分计划')
    } catch (err) {
      message(errorText(err), true)
    } finally {
      setSplitting(false)
    }
  }
  const files = materials.filter((f) => f.plan_id === plan.id)
  const all = tasks.filter((t) => t.plan_id === plan.id)
  const { count, done, percent } = progress(all)
  const [library, setLibrary] = useState(!all.length)
  const [subject, setSubject] = useState('')
  const [history, setHistory] = useState(false)
  const [limit, setLimit] = useState(14)
  const grouped = byDay(
    all.filter((t) => (!subject || subject === t.subject_id) && (history || t.day >= today || !t.done)),
  )
  const subjects = plan.subjects
  const days = daysUntil(plan.deadline, today)
  const edit = () => open({ kind: 'plan', id: plan.id })
  const schedule = () => open({ kind: 'schedule', id: plan.id })
  const visible = files.filter((f) => !subject || f.subject_id === subject)
  return (
    <div className="stack">
      <div className="section-title plan-context">
        <button className="text-button back" onClick={() => go('plans')}>
          <ArrowLeft size={17} />
          全部计划
        </button>
        <button className="link-button" onClick={() => open({ kind: 'tutor', planId: plan.id })}>
          <MessagesSquare size={17} />
          资料助教
        </button>
      </div>
      <section className={`card plan-banner tone-${plan.color}`}>
        <div className="plan-top">
          <CourseIcon plan={plan} />
          <div>
            <h2>
              {plan.title} {!!plan.sample && <span className="sample-label">示例</span>}
            </h2>
            <div className="meta">
              <span>
                <CalendarDays />
                {fullDate(plan.deadline)} 截止
              </span>
              <span>
                <Clock3 />
                每天 {plan.daily_minutes} 分钟
              </span>
              <span className="accent">{countdown(days)}</span>
            </div>
          </div>
          <div className="actions">
            {subjects.length > 1 && !plan.sample && (
              <button className="button secondary" disabled={splitting} onClick={split}>
                按科目拆分
              </button>
            )}
            <button className="button secondary" onClick={edit}>
              <Pencil />
              编辑计划
            </button>
            {days >= 0 && (
              <button className="button primary" onClick={schedule}>
                <Sparkles />
                {all.length ? '重新规划' : '生成日程'}
              </button>
            )}
          </div>
        </div>
        <div className="plan-progress">
          <span>
            已完成 {done} / {count} 项任务
          </span>
          <b>{percent}%</b>
        </div>
        <div className="progress">
          <div style={{ width: percent + '%' }} />
        </div>
        {plan.summary && (
          <p className="strategy">
            <strong>{plan.source === 'ai' ? 'AI 规划' : '规则排期'}</strong>
            {plan.summary}
          </p>
        )}
        {!!plan.changed && days >= 0 && (
          <Status>计划或资料发生了变化，可以重新规划日程。已完成的任务会保留。</Status>
        )}
      </section>
      <div className="section-title toolbar">
        <div className="tabs">
          <button className={!library ? 'selected' : ''} onClick={() => setLibrary(false)}>
            复习日程 {all.length}
          </button>
          <button className={library ? 'selected' : ''} onClick={() => setLibrary(true)}>
            计划资料 {files.length}
          </button>
        </div>
        {library ? (
          <button className="link-button" onClick={() => open({ kind: 'upload' })}>
            <CloudUpload size={18} />
            上传资料
          </button>
        ) : (
          <label className="checkbox">
            <input type="checkbox" checked={history} onChange={(e) => setHistory(e.target.checked)} />
            显示往期已完成任务
          </label>
        )}
      </div>
      <div className="chips">
        {subjects.length > 1 && (
          <button className={!subject ? 'active' : ''} onClick={() => setSubject('')}>
            所有科目
          </button>
        )}
        {subjects.map((s) => (
          <button
            key={s.id}
            className={s.id === subject || subjects.length === 1 ? 'active' : ''}
            onClick={() => setSubject(s.id === subject ? '' : s.id)}
          >
            {s.name}
            <span>{files.filter((f) => f.subject_id === s.id).length} 份</span>
          </button>
        ))}
      </div>
      {library ? (
        <section className="card file-panel">
          {visible.length ? (
            <FileRows files={visible} />
          ) : (
            <Empty
              icon={<FolderOpen />}
              title="还没有匹配到资料"
              action={
                <button className="button primary" onClick={() => open({ kind: 'upload' })}>
                  <CloudUpload />
                  上传资料
                </button>
              }
            >
              系统会分析文件名和正文，把匹配到的资料整理到对应科目。
            </Empty>
          )}
        </section>
      ) : (
        <section className="card schedule-list">
          {grouped.length ? (
            grouped.slice(0, limit).map(([day, items]) => (
              <div key={day} className="day">
                <h3>
                  {shortDate(day)}
                  <small>{weekDay(day)}</small>
                  {day === today && <span className="total">今天</span>}
                  {day < today && items.some((t) => !t.done) && (
                    <span className="muted-warning">有未完成任务</span>
                  )}
                </h3>
                {items.map((t) => (
                  <TaskRow key={t.id} task={t} />
                ))}
              </div>
            ))
          ) : (
            <Empty
              icon={<NotebookPen />}
              title={all.length ? '暂无符合条件的任务' : '还没有复习日程'}
              action={
                <button className="button secondary" onClick={days < 0 ? edit : schedule}>
                  {days < 0 ? '调整截止日期' : '生成复习日程'}
                </button>
              }
            >
              {days < 0
                ? '此计划已截止，可以调整日期后重新安排。'
                : '可按排期规则或使用 AI 生成每天的复习任务。'}
            </Empty>
          )}
          {grouped.length > limit && (
            <button className="button secondary load-more" onClick={() => setLimit(limit + 14)}>
              显示更多日期
            </button>
          )}
        </section>
      )}
    </div>
  )
}
