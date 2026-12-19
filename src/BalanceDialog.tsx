import { useEffect, useRef, useState, type FormEvent } from 'react'
import { CalendarClock, Check, ChevronDown, Clock3, RotateCcw } from 'lucide-react'
import { api, errorText, fullDate, shortDate, subjectName, useStudy, type Plan, type Task } from './data'
import { Empty, Modal, Spinner, Status } from './ui'
import './balance.css'

type Session = Pick<Task, 'id' | 'plan_id' | 'subject_id' | 'day' | 'title' | 'minutes'> & {
  previous_day?: string
  previous_minutes?: number
  review?: boolean
}
type Proposal = {
  id: string
  today: string
  daily_minutes: number
  plans: (Pick<Plan, 'id' | 'title' | 'daily_minutes' | 'deadline'> & {
    minutes: number
    moved: number
    recovered: number
    shortened_minutes: number
    covered: number
    required: number
    reviews: number
  })[]
  tasks: Session[]
  days: { day: string; done: number; reserved: number; minutes: number; total: number }[]
  omitted: (Pick<Session, 'plan_id' | 'subject_id' | 'title' | 'minutes'> & { day: string | null })[]
  warnings: string[]
}

function PlanName({ plan }: { plan: Plan }) {
  const subjects = plan.subjects.map((s) => s.name).join('、')
  return (
    <>
      <strong>{plan.title}</strong>
      {subjects !== plan.title && (
        <small>
          {subjects}
          {plan.subjects.length > 1 && ' · 共用时长'}
        </small>
      )}
    </>
  )
}

function ProposalView({ draft }: { draft: Proposal }) {
  const { plans } = useStudy()
  const [visibleDays, showDays] = useState(7)
  const [visibleGaps, showGaps] = useState(8)
  const sessions = new Map<string, Session[]>()
  for (const task of draft.tasks) {
    if (!sessions.has(task.day)) sessions.set(task.day, [])
    sessions.get(task.day)!.push(task)
  }
  const recovered = draft.plans.reduce((n, p) => n + p.recovered, 0)
  const shortened = draft.plans.reduce((n, p) => n + p.shortened_minutes, 0)
  const dateLabel = (date: string) =>
    date.slice(0, 4) === draft.today.slice(0, 4) ? shortDate(date) : fullDate(date)
  return (
    <>
      <section className="balance-summary">
        <h3>
          {draft.plans.length} 份计划 · 安排 {draft.tasks.length} 项 · 补排 {recovered} 项
        </h3>
        <p>采用后保存每日总上限。仅调整下列计划，已完成和未选计划的任务不变。</p>
        {(shortened > 0 || draft.omitted.length > 0) && (
          <strong className="balance-gap">
            {shortened > 0 && `旧任务合计缩短 ${shortened} 分钟。`}
            {draft.omitted.length > 0 && `还有 ${draft.omitted.length} 项未排入，请核对下方明细。`}
          </strong>
        )}
        <p>覆盖数包括待完成任务和新章节，额外练习单独统计。</p>
      </section>
      <div className="balance-list">
        {draft.plans.map((p) => {
          const plan = plans.find((plan) => plan.id === p.id)
          return (
            <div className="balance-row" key={p.id}>
              <div>
                {plan ? <PlanName plan={plan} /> : <strong>{p.title}</strong>}
                <small>
                  {dateLabel(p.deadline)} 截止 · 每天最多 {p.daily_minutes} 分钟
                </small>
                <small>
                  {p.moved > 0 && `改期 ${p.moved} 项（含补排 ${p.recovered} 项） `}
                  {p.shortened_minutes > 0 && (
                    <span className="balance-gap">缩短 {p.shortened_minutes} 分钟</span>
                  )}
                </small>
              </div>
              <div className="balance-figure">
                <b>{p.minutes} 分钟</b>
                <small className={p.covered < p.required ? 'balance-gap' : ''}>
                  {p.required ? `覆盖 ${p.covered}/${p.required}` : '无待排任务'}
                  {!!p.reviews && ` · 加练 ${p.reviews} 项`}
                </small>
              </div>
            </div>
          )
        })}
      </div>
      {draft.warnings.map((warning) => (
        <Status key={warning}>{warning}</Status>
      ))}
      {draft.omitted.length > 0 && (
        <details className="balance-omitted">
          <summary>查看未排入的 {draft.omitted.length} 项</summary>
          {draft.omitted.slice(0, visibleGaps).map((item, i) => (
            <p key={i}>
              {subjectName(plans, item)} · {item.title}
              <small>
                {item.day ? `保留在 ${dateLabel(item.day)} · ${item.minutes} 分钟` : '新章节待安排'}
              </small>
            </p>
          ))}
          {draft.omitted.length > visibleGaps && (
            <button type="button" className="link-button" onClick={() => showGaps(visibleGaps + 30)}>
              显示更多未排项目
            </button>
          )}
        </details>
      )}
      {draft.days.length > 0 && (
        <section>
          <h3 className="balance-heading">
            每日分配 <small>展开查看任务与改动</small>
          </h3>
          {draft.days.slice(0, visibleDays).map((d) => {
            const items = sessions.get(d.day) ?? []
            const totals = new Map<string, number>()
            for (const task of items) {
              const name = subjectName(plans, task)
              totals.set(name, (totals.get(name) ?? 0) + task.minutes)
            }
            return (
              <details className="balance-day" key={d.day}>
                <summary>
                  <span>
                    <b>
                      {d.day === draft.today ? '今天 · ' : ''}
                      {dateLabel(d.day)}
                    </b>
                    <b>
                      {d.total} / {draft.daily_minutes} 分钟
                    </b>
                    <ChevronDown size={15} />
                  </span>
                  <progress value={d.total} max={draft.daily_minutes} aria-label="当日已占用时间" />
                  <small>
                    {[...totals].map(([name, minutes]) => `${name} ${minutes} 分钟`).join(' · ') ||
                      '本次不新增'}
                  </small>
                  {(d.done > 0 || d.reserved > 0) && (
                    <small>
                      已完成 {d.done} 分钟 · 未选计划占用 {d.reserved} 分钟
                    </small>
                  )}
                </summary>
                {items.map((task) => (
                  <div className="balance-row" key={task.id}>
                    <div>
                      <span>
                        {subjectName(plans, task)} · {task.title}
                      </span>
                      <small>
                        {task.previous_day
                          ? `${task.previous_day < draft.today ? '补排' : '原安排'} · ${dateLabel(task.previous_day)} · ${task.previous_minutes} 分钟`
                          : task.review
                            ? '新增练习'
                            : '新增任务'}
                      </small>
                    </div>
                    <b className="balance-figure">{task.minutes} 分钟</b>
                  </div>
                ))}
                {!items.length && <p className="helper">保留当天已有日程。</p>}
              </details>
            )
          })}
          {draft.days.length > visibleDays && (
            <button type="button" className="link-button" onClick={() => showDays(visibleDays + 14)}>
              继续查看后面的日程
            </button>
          )}
        </section>
      )}
    </>
  )
}

export function BalanceDialog() {
  const { plans, today, daily_limit, tasks, close, refresh, message } = useStudy()
  const active = plans
    .filter((p) => !p.sample && p.deadline >= today)
    .sort((a, b) => a.deadline.localeCompare(b.deadline))
  const [selected, select] = useState(() => active.map((p) => p.id))
  const [limit, setLimit] = useState(String(daily_limit ?? 90))
  const [draft, setDraft] = useState<Proposal>()
  const [clearing, setClearing] = useState(false)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const errorRef = useRef<HTMLDivElement>(null)
  const included = active.filter((p) => selected.includes(p.id))
  const cap = included.reduce((n, p) => n + p.daily_minutes, 0)
  const minutes = Number(limit)
  const valid = Number.isInteger(minutes) && minutes >= 15 && minutes <= 480
  const loads = new Map<string, { pending: number; missed: number }>()
  for (const task of tasks) {
    if (task.done) continue
    const load = loads.get(task.plan_id) ?? { pending: 0, missed: 0 }
    load.pending++
    if (task.day < today) load.missed++
    loads.set(task.plan_id, load)
  }
  useEffect(() => {
    if (error) errorRef.current?.scrollIntoView({ block: 'nearest' })
  }, [error])
  function back() {
    setDraft(undefined)
    setClearing(false)
    setError('')
  }
  async function submit(event: FormEvent) {
    event.preventDefault()
    if (busy) return
    setBusy(true)
    setError('')
    try {
      if (clearing) {
        await api('/balance/clear', 'POST', { daily_minutes: daily_limit, confirm: '解除上限' })
      } else if (draft) {
        await api('/balance/apply', 'POST', { draft_id: draft.id })
      } else {
        const result = await api<Proposal>('/balance/preview', 'POST', {
          daily_minutes: minutes,
          plan_ids: included.map((p) => p.id),
        })
        setDraft(result)
        return
      }
      close()
      message(draft ? `每日总上限已设为 ${draft.daily_minutes} 分钟` : '已解除每日总上限，原日程不变')
      await refresh().catch(() => message('设置已保存，请刷新页面查看最新日程', true))
    } catch (err) {
      back()
      setError(errorText(err))
      await refresh().catch(() => {})
    } finally {
      setBusy(false)
    }
  }
  return (
    <Modal
      wide
      busy={busy}
      title={clearing ? '解除每日总上限？' : draft ? '全科统筹预览' : '全科统筹'}
      subtitle={draft ? `每日总上限 ${draft.daily_minutes} 分钟 · 含截止日当天` : undefined}
    >
      <form className="balance-dialog" onSubmit={submit}>
        <div className="modal-body" key={draft?.id ?? (clearing ? 'clear' : 'form')}>
          {error && (
            <div ref={errorRef}>
              <Status error>{error}</Status>
            </div>
          )}
          {clearing ? (
            <Status>
              当前上限为每天 {daily_limit}{' '}
              分钟。解除后保留已有日程和打卡，之后单独排期时只受各计划自己的上限约束。
            </Status>
          ) : draft ? (
            <ProposalView draft={draft} />
          ) : (
            <>
              <div className="balance-limit">
                <label className="field">
                  <span>每日总上限（分钟）</span>
                  <input
                    type="number"
                    min={15}
                    max={480}
                    step={1}
                    value={limit}
                    required
                    disabled={busy}
                    onChange={(e) => setLimit(e.target.value)}
                  />
                </label>
                <div>
                  <span>
                    <Clock3 size={15} />
                    每天可设 15 至 480 分钟
                  </span>
                  <small>已完成的任务和未选计划也计入总时长。</small>
                  {daily_limit !== null && (
                    <button
                      type="button"
                      className="link-button"
                      disabled={busy}
                      onClick={() => {
                        setError('')
                        setClearing(true)
                      }}
                    >
                      解除当前上限（{daily_limit} 分钟）
                    </button>
                  )}
                </div>
              </div>
              {active.length ? (
                <section>
                  <h3 className="balance-heading">
                    参与统筹的计划
                    <button
                      type="button"
                      className="link-button"
                      disabled={busy}
                      onClick={() =>
                        select(included.length === active.length ? [] : active.map((p) => p.id))
                      }
                    >
                      {included.length === active.length ? '取消全选' : '全选'}
                    </button>
                  </h3>
                  <div className="balance-list">
                    {active.map((plan) => {
                      const load = loads.get(plan.id)
                      const checked = selected.includes(plan.id)
                      return (
                        <label key={plan.id} className={`balance-row tone-${plan.color}`}>
                          <input
                            type="checkbox"
                            checked={checked}
                            disabled={busy}
                            onChange={() =>
                              select(
                                checked ? selected.filter((id) => id !== plan.id) : [...selected, plan.id],
                              )
                            }
                          />
                          <div>
                            <PlanName plan={plan} />
                            <small>
                              {load
                                ? `待完成 ${load.pending} 项`
                                : plan.source
                                  ? '检查未覆盖章节'
                                  : '待生成日程'}
                              {!!load?.missed && (
                                <span className="balance-gap"> · 漏学 {load.missed} 项</span>
                              )}
                            </small>
                          </div>
                          <div className="balance-figure">
                            <b>{shortDate(plan.deadline)} 截止</b>
                            <small>每天 {plan.daily_minutes} 分钟</small>
                          </div>
                        </label>
                      )
                    })}
                  </div>
                </section>
              ) : (
                <Empty title="暂无可统筹的个人计划" icon={<CalendarClock />}>
                  请先新建计划，或调整已截止计划的日期。示例不参与统筹。
                </Empty>
              )}
              {active.length > 0 && (
                <div className="balance-summary">
                  <h3>
                    已选 {included.length} 份 · 各计划每日上限合计 {cap} 分钟
                  </h3>
                  {valid && cap > minutes && (
                    <p>合计超过每日总上限 {cap - minutes} 分钟，将按截止日期分配。</p>
                  )}
                  <p>
                    先保留已有任务，再补漏、排新章节。有余量时每个新章节最多加练一次。时间紧时旧任务最短可缩至
                    10 分钟，采用前可核对改动。
                  </p>
                  <p>使用本地规则，不调用 AI。示例和已截止计划不参与重排。</p>
                </div>
              )}
            </>
          )}
        </div>
        <footer className="modal-actions">
          <button
            type="button"
            className="button secondary"
            disabled={busy}
            onClick={draft || clearing ? back : close}
          >
            {draft ? '返回调整' : '取消'}
          </button>
          <button
            type="submit"
            className="button primary"
            disabled={busy || (!draft && !clearing && (!valid || !included.length))}
          >
            {busy ? <Spinner /> : clearing ? <RotateCcw /> : draft ? <Check /> : <CalendarClock />}
            {clearing ? '确认解除' : draft ? (draft.tasks.length ? '采用日程' : '仅保存上限') : '生成预览'}
          </button>
        </footer>
      </form>
    </Modal>
  )
}
