import { useEffect, useState } from 'react'
import {
  ArrowRight,
  Check,
  ChevronRight,
  Clock3,
  ListChecks,
  Pause,
  Play,
  RotateCcw,
  Settings2,
  Sparkles,
} from 'lucide-react'
import {
  api,
  byDay,
  daysUntil,
  errorText,
  shortDate,
  subjectName,
  useStudy,
  weekDay,
  type Draft,
  type Plan,
  type Task,
} from './data'
import { Modal, Spinner, Status, Tag, TypeIcon } from './ui'

export function ScheduleDialog({ plan }: { plan: Plan }) {
  const { close, refresh, go, message, ai, providers, materials, today, open } = useStudy()
  const [mode, setMode] = useState<'ai' | 'local'>(ai ? 'ai' : 'local')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [draft, setDraft] = useState<Draft>()
  const [limit, setLimit] = useState(7)
  const [expanded, expand] = useState('')
  const files = materials.filter((f) => f.plan_id === plan.id)
  const readable = files.filter((f) => f.chars > 0).length
  const days = daysUntil(plan.deadline, today) + 1
  const provider = providers.find((p) => p.id === ai?.provider)
  const preview = async () => {
    setBusy(true)
    setError('')
    try {
      const result = await api<Draft>('/plans/' + plan.id + '/preview', 'POST', {
        mode,
        ...(mode === 'ai' ? ai : null),
      })
      setDraft(result)
      setLimit(7)
    } catch (err) {
      setError(errorText(err))
    } finally {
      setBusy(false)
    }
  }
  const apply = async () => {
    if (!draft) return
    setBusy(true)
    setError('')
    try {
      await api('/plans/' + plan.id + '/apply', 'POST', { draft_id: draft.id })
      await refresh()
      go('plan/' + plan.id)
      message(`已安排 ${draft.tasks.length} 项复习任务`)
    } catch (err) {
      setError(errorText(err))
    } finally {
      setBusy(false)
    }
  }
  const grouped = byDay(draft?.tasks ?? [])
  return (
    <Modal
      title={draft ? '日程预览' : '生成复习日程'}
      wide
      busy={busy}
      subtitle={`${plan.title} · ${days} 天（含截止日） · 每天 ${plan.daily_minutes} 分钟`}
    >
      <div className="modal-body" key={draft?.id ?? 'form'}>
        {draft ? (
          <>
            <div className="draft-heading">
              <span className="total">{draft.source === 'ai' ? 'AI 规划' : '规则排期'}</span>
              <strong>
                {grouped.length} 天 · {draft.tasks.length} 项任务
              </strong>
              <small>参考 {draft.used} 份资料</small>
            </div>
            <p className="helper">{draft.summary}</p>
            {draft.warnings.map((s) => (
              <Status key={s}>{s}</Status>
            ))}
            <div className="draft-list">
              {grouped.slice(0, limit).map(([day, tasks]) => (
                <div className="draft-day" key={day}>
                  <h3>
                    {shortDate(day)} <small>{weekDay(day)}</small>
                  </h3>
                  {tasks.map((t) => (
                    <button
                      key={t.id}
                      className="draft-item"
                      onClick={() => expand(expanded === t.id ? '' : t.id)}
                    >
                      <div>
                        <Tag item={t} />
                        <strong>{t.title}</strong>
                        <small>{t.minutes} 分钟</small>
                        <ChevronRight size={15} />
                      </div>
                      {expanded === t.id && (
                        <p>
                          {t.detail}{' '}
                          {t.material_id && (
                            <small>参考资料 · {files.find((f) => f.id === t.material_id)?.name}</small>
                          )}
                        </p>
                      )}
                    </button>
                  ))}
                </div>
              ))}
              {limit < grouped.length && (
                <button className="link-button" onClick={() => setLimit(limit + 14)}>
                  继续查看后面的日程
                </button>
              )}
            </div>
            <p className="helper">采用后会替换此计划未完成的日程，保留打卡记录。</p>
          </>
        ) : (
          <>
            <div className="schedule-scope">
              <span>仅使用此计划内的 {files.length} 份资料</span>
              <div className="chips">
                {plan.subjects.map((s) => (
                  <span key={s.id}>
                    {s.name} · {files.filter((f) => f.subject_id === s.id).length} 份
                  </span>
                ))}
              </div>
            </div>
            <div className="choices">
              <button
                className={mode === 'local' ? 'chosen' : ''}
                onClick={() => {
                  setMode('local')
                  setError('')
                }}
                disabled={busy}
              >
                <ListChecks />
                <strong>规则排期</strong>
                <span>按资料和科目安排梳理、练习与回顾，不需要密钥。</span>
              </button>
              <button
                className={mode === 'ai' ? 'chosen' : ''}
                onClick={() => {
                  setMode('ai')
                  setError('')
                }}
                disabled={busy}
              >
                <Sparkles />
                <strong>AI 规划</strong>
                <span>从正文提炼考点、排序并生成针对性练习。</span>
              </button>
            </div>
            {mode === 'ai' && (
              <>
                <button className="provider-link" disabled={busy} onClick={() => open({ kind: 'ai' })}>
                  <Settings2 size={17} />
                  {ai ? `${provider?.name} · ${ai.model}` : '配置 AI 服务和 API Key'}
                  <ChevronRight size={16} />
                </button>
                {readable ? (
                  <Status>
                    生成时会把 {Math.min(readable, 60)} 份资料的文件名、科目、正文摘录及排期要求发送给
                    {provider?.name ?? '所选模型服务'}，可能产生费用。原文件、其他计划和待归类资料不会发送。
                  </Status>
                ) : (
                  <Status error>本计划还没有可读取正文的资料。请先上传资料，或选择规则排期。</Status>
                )}
              </>
            )}
            {busy && (
              <div className="loading">
                <Spinner />
                {mode === 'ai' ? 'AI 正在分析本计划资料并安排学习顺序…' : '正在生成日程…'}
              </div>
            )}
            {!files.length && mode === 'local' && (
              <p className="helper">尚未归入资料，将先按科目生成通用任务。添加资料后可重新规划。</p>
            )}
          </>
        )}
        {error && <Status error>{error}</Status>}
      </div>
      <footer className="modal-actions">
        <button
          className="button secondary"
          disabled={busy}
          onClick={() => {
            if (draft) {
              setDraft(undefined)
              setError('')
            } else close()
          }}
        >
          {draft ? '返回调整' : '取消'}
        </button>
        <button
          className="button primary"
          disabled={busy || (!draft && mode === 'ai' && (!ai || !readable))}
          onClick={draft ? apply : preview}
        >
          {busy ? <Spinner /> : draft ? <Check /> : <Sparkles />}
          {draft ? '采用日程' : mode === 'ai' ? '发送并生成预览' : '生成预览'}
        </button>
      </footer>
    </Modal>
  )
}

export function TaskDialog({ task }: { task: Task }) {
  const { open, close, plans, materials, toggle, tasks, today } = useStudy()
  const [timer, setTimer] = useState(task.minutes * 60)
  const [end, setEnd] = useState(0)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const material = materials.find((m) => m.id === task.material_id)
  const next = tasks.find((t) => t.id !== task.id && !t.done && t.day === today)
  useEffect(() => {
    if (!end) return
    const tick = () => {
      const remaining = Math.max(0, Math.ceil((end - Date.now()) / 1000))
      setTimer(remaining)
      if (!remaining) setEnd(0)
    }
    tick()
    const interval = window.setInterval(tick, 500)
    return () => clearInterval(interval)
  }, [end])
  const finish = async () => {
    setBusy(true)
    if (await toggle(task)) close()
    else setError('未能更新任务状态，请稍后再试')
    setBusy(false)
  }
  return (
    <Modal
      title="复习任务"
      busy={busy}
      subtitle={`${shortDate(task.day)} · ${subjectName(plans, task)} · ${task.minutes} 分钟`}
    >
      <div className="modal-body">
        <h3 className="task-heading">{task.title}</h3>
        <p className="task-detail">{task.detail}</p>
        {material && (
          <button
            className="source-file"
            onClick={() => open({ kind: 'file', id: material.id, match: task.title.split(' · ')[1] })}
          >
            <TypeIcon format={material.format} />
            <span>{material.name}</span>
            <ChevronRight size={17} />
          </button>
        )}
        {!task.done && (
          <div className="timer">
            <div>
              <span>
                <Clock3 size={15} />
                {timer ? '专注计时' : '本轮计时结束'}
              </span>
              <strong>
                {String(Math.floor(timer / 60)).padStart(2, '0')}:{String(timer % 60).padStart(2, '0')}
              </strong>
            </div>
            <button
              className="icon-button"
              aria-label="重置计时"
              onClick={() => {
                setTimer(task.minutes * 60)
                setEnd(0)
              }}
            >
              <RotateCcw size={18} />
            </button>
            <button
              className="button secondary"
              onClick={() => setEnd(end ? 0 : Date.now() + timer * 1000)}
              disabled={!timer}
            >
              {end ? (
                <>
                  <Pause />
                  暂停
                </>
              ) : (
                <>
                  <Play />
                  {timer === task.minutes * 60 ? '开始计时' : '继续'}
                </>
              )}
            </button>
          </div>
        )}
        {next && task.day === today && <p className="helper ellipsis">接下来 · {next.title}</p>}
        {error && <Status error>{error}</Status>}
      </div>
      <footer className="modal-actions">
        <button className="button secondary" onClick={close}>
          关闭
        </button>
        <button className="button primary" disabled={busy} onClick={finish}>
          {busy ? <Spinner /> : task.done ? <ArrowRight /> : <Check />}
          {task.done ? '恢复为未完成' : '标记完成'}
        </button>
      </footer>
    </Modal>
  )
}
