import { useEffect, useId, useRef, useState } from 'react'
import { BookOpenText, Check, ChevronRight, Clock3, Pencil, Plus, Search, Trash2 } from 'lucide-react'
import { api, errorText, owner, shortDate, subjectName, useStudy, type ReviewSeed } from './data'
import { Empty, Modal, Spinner, Status } from './ui'
import './reviews.css'

type CardInfo = {
  id: string
  version: number
  question: string
  subject_id: string | null
  plan_id: string | null
  sample: number
  deadline: string | null
  due: boolean
  due_at: string
}
type ListItem = CardInfo & { last_rating: number | null; after_deadline: boolean }
type Results = {
  items: ListItem[]
  has_more: boolean
  next_due: string | null
  total: number
  due: number
}
type ReviewCard = CardInfo & {
  answer: string
  reason: string
  material_id: string | null
  quote: string
  offset: number | null
  history: { rating: number; response: string; reason: string; reviewed_at: string }[]
}
type Scheduled = { due_at: string; after_deadline: boolean }

const modes = { all: '全部', due: '已到期', weak: '需巩固', sprint: '考前冲刺' }
const grades = [
  ['忘记', '答错或没想起'],
  ['困难', '勉强答对'],
  ['良好', '正常答对'],
  ['轻松', '很快答对'],
]
const clock = new Intl.DateTimeFormat('zh-CN', {
  timeZone: 'Asia/Shanghai',
  year: 'numeric',
  month: 'numeric',
  day: 'numeric',
  hour: '2-digit',
  minute: '2-digit',
  second: '2-digit',
  hourCycle: 'h23',
})
const time = (iso: string) => clock.format(new Date(iso))
const requestId = () => crypto.getRandomValues(new Uint32Array(4)).join('-')

function Subjects({ sample }: { sample?: number }) {
  const { plans } = useStudy()
  return plans
    .filter((p) => sample === undefined || p.sample === sample)
    .map((p) => (
      <optgroup key={p.id} label={p.title + (p.sample ? ' · 示例' : '')}>
        {p.subjects.map((s) => (
          <option key={s.id} value={s.id}>
            {s.name}
          </option>
        ))}
      </optgroup>
    ))
}

function Reason({ value, change }: { value: string; change: (reason: string) => void }) {
  const list = useId()
  return (
    <label className="field">
      错因与订正（选填）
      <input
        list={list}
        value={value}
        onChange={(e) => change(e.target.value)}
        maxLength={300}
        placeholder="例如，审题时漏看了定义域"
      />
      <datalist id={list}>
        {['概念混淆', '审题疏漏', '计算失误', '记忆模糊', '思路不清'].map((s) => (
          <option key={s} value={s} />
        ))}
      </datalist>
    </label>
  )
}

function Source({ id, quote, offset }: { id: string; quote: string; offset?: number | null }) {
  const { open, materials } = useStudy()
  const file = materials.find((m) => m.id === id)
  if (!file) return <p className="helper">来源资料已移除</p>
  return (
    <button
      className="link-button review-source"
      type="button"
      onClick={() => open({ kind: 'file', id, match: quote || undefined, offset: offset ?? undefined })}
    >
      <BookOpenText size={16} /> <span>查看原文 · {file.name}</span>
    </button>
  )
}

export function ReviewDialog({ seed }: { seed?: ReviewSeed }) {
  const { close } = useStudy()
  return <Editor seed={seed} dismiss={close} />
}

function Editor({
  seed = {},
  card,
  dismiss,
}: {
  seed?: ReviewSeed
  card?: ReviewCard
  dismiss: () => void
}) {
  const { plans, materials, message, refresh } = useStudy()
  const initial = card ?? seed
  const [request] = useState(requestId)
  const [question, setQuestion] = useState(initial.question ?? '')
  const [answer, setAnswer] = useState(initial.answer ?? '')
  const [reason, setReason] = useState(initial.reason ?? '')
  const [material, setMaterial] = useState(initial.material_id ?? '')
  const source = materials.find((m) => m.id === material)
  const [subject, setSubject] = useState(source?.subject_id ?? initial.subject_id ?? '')
  const [quote, setQuote] = useState(initial.quote ?? '')
  const [offset, setOffset] = useState(initial.offset ?? undefined)
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const [deleting, setDeleting] = useState(false)
  const subjectPlan = (id: string) => plans.find((p) => p.subjects.some((s) => s.id === id))
  const plan = subjectPlan(subject)
  const sample = source?.sample || plan?.sample
  const selectFile = (id: string) => {
    setMaterial(id)
    setQuote('')
    setOffset(undefined)
    const file = materials.find((m) => m.id === id)
    if (file?.subject_id || (file && plan?.sample !== file.sample)) setSubject(file.subject_id ?? '')
  }
  const save = async () => {
    if (busy) return
    setBusy(true)
    setError('')
    try {
      const content = {
        question,
        answer,
        reason,
        subject_id: subject || null,
        material_id: material || null,
        quote: material ? quote : '',
        offset: material && quote ? offset : undefined,
      }
      if (card && deleting) await api(`/reviews/${card.id}?version=${card.version}`, 'DELETE')
      else if (card) await api('/reviews/' + card.id, 'PUT', { ...content, version: card.version })
      else await api('/reviews', 'POST', { ...content, request_id: request })
      dismiss()
      message(deleting ? '错题已删除' : card ? '错题已更新' : '已加入错题本，可以开始自测')
      void refresh().catch((e) => message(errorText(e), true))
    } catch (e) {
      setError(errorText(e))
      setBusy(false)
    }
  }
  return (
    <Modal
      title={deleting ? '删除错题' : card ? '编辑错题' : '添加错题'}
      busy={busy}
      onClose={dismiss}
      wide
    >
      <form
        className="review-editor"
        onSubmit={(e) => {
          e.preventDefault()
          void save()
        }}
      >
        <div className="modal-body">
          {deleting ? (
            <>
              <strong className="review-text">{card?.question}</strong>
              <p>这道题和所有作答记录将一并删除，原资料和任务不受影响。</p>
            </>
          ) : (
            <>
              <label className="field">
                题目
                <textarea
                  required
                  autoFocus
                  rows={3}
                  maxLength={4000}
                  value={question}
                  onChange={(e) => setQuestion(e.target.value)}
                  placeholder="写下要重新解答的问题"
                />
              </label>
              <label className="field">
                参考答案
                <textarea
                  required
                  rows={3}
                  maxLength={6000}
                  value={answer}
                  onChange={(e) => setAnswer(e.target.value)}
                  placeholder="写下正确答案或关键解题步骤"
                />
              </label>
              <Reason value={reason} change={setReason} />
              <div className="form-line">
                <label className="field">
                  科目
                  <select
                    value={subject}
                    onChange={(e) => {
                      const id = e.target.value
                      if (
                        source &&
                        ((source.subject_id && source.subject_id !== id) ||
                          (id && subjectPlan(id)?.sample !== source.sample))
                      )
                        selectFile('')
                      setSubject(id)
                    }}
                  >
                    <option value="">待归类</option>
                    <Subjects sample={card?.sample} />
                  </select>
                </label>
                <label className="field">
                  来源资料（选填）
                  <select value={material} onChange={(e) => selectFile(e.target.value)}>
                    <option value="">无来源资料</option>
                    {materials
                      .filter(
                        (m) =>
                          (!card || m.sample === card.sample) &&
                          (!subject ||
                            (m.sample === plan?.sample && (!m.subject_id || m.subject_id === subject))),
                      )
                      .map((m) => (
                        <option key={m.id} value={m.id}>
                          {m.name}
                          {m.sample ? ' · 示例' : ''}
                        </option>
                      ))}
                  </select>
                </label>
              </div>
              {material && (
                <>
                  <label className="field">
                    原文摘录（选填）
                    <textarea
                      rows={2}
                      maxLength={3000}
                      value={quote}
                      placeholder="粘贴原文中的一段话，方便回看"
                      onChange={(e) => {
                        setQuote(e.target.value)
                        setOffset(undefined)
                      }}
                    />
                  </label>
                  <Source id={material} quote={quote} offset={offset} />
                  {source?.subject_id && <p className="helper">更换科目会解除当前原文关联。</p>}
                </>
              )}
              {!!sample && <Status>这道题关联了示例，清除示例或注册时会一起移除。</Status>}
            </>
          )}
        </div>
        {error && (
          <div className="review-error">
            <Status error>{error}</Status>
          </div>
        )}
        <footer className="modal-actions">
          {card && !deleting && (
            <button
              className="text-button text-red left"
              type="button"
              disabled={busy}
              onClick={() => {
                setError('')
                setDeleting(true)
              }}
            >
              <Trash2 size={15} />
              删除
            </button>
          )}
          <button
            type="button"
            className="button secondary"
            disabled={busy}
            onClick={() => (deleting ? setDeleting(false) : dismiss())}
          >
            取消
          </button>
          <button
            className={'button ' + (deleting ? 'danger' : 'primary')}
            disabled={busy || (!deleting && (!question.trim() || !answer.trim()))}
          >
            {busy && <Spinner />}
            {deleting ? '确认删除' : card ? '保存修改' : '保存错题'}
          </button>
        </footer>
      </form>
    </Modal>
  )
}

type StudyAction = { editing: boolean; ids: string[]; index: number }

function SelectedCard({
  action,
  dismiss,
  next,
}: {
  action: StudyAction
  dismiss: () => void
  next: () => void
}) {
  const { plans, today, refresh, message } = useStudy()
  const { editing, ids, index } = action
  const id = ids[index]
  const [card, setCard] = useState<ReviewCard>()
  const [response, setResponse] = useState('')
  const [reason, setReason] = useState('')
  const [revealed, reveal] = useState(false)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [result, setResult] = useState<Scheduled>()
  const [request] = useState(requestId)
  const solution = useRef<HTMLDivElement>(null)
  useEffect(() => {
    if (revealed) solution.current?.scrollIntoView({ block: 'nearest' })
  }, [revealed])
  useEffect(() => {
    let active = true
    api<ReviewCard>('/reviews/' + id)
      .then((item) => {
        if (active) {
          setCard(item)
          setReason(item.reason)
        }
      })
      .catch((e) => {
        if (active) setError(errorText(e))
      })
    return () => {
      active = false
    }
  }, [id])
  if (!card)
    return (
      <Modal title="错题详情" onClose={dismiss}>
        <div className="modal-body">{error ? <Status error>{error}</Status> : <Spinner />}</div>
      </Modal>
    )
  if (editing) return <Editor card={card} dismiss={dismiss} />

  const rate = async (rating: number) => {
    if (busy || result) return
    setBusy(true)
    setError('')
    try {
      const schedule = await api<Scheduled>(`/reviews/${id}/rate`, 'POST', {
        version: card.version,
        request_id: request,
        rating,
        response,
        reason,
      })
      setResult(schedule)
      void refresh().catch((e) => message(errorText(e), true))
    } catch (e) {
      setError(errorText(e))
    } finally {
      setBusy(false)
    }
  }
  const more = index + 1 < ids.length
  const subtitle =
    subjectName(plans, card) + (ids.length > 1 ? ` · 第 ${index + 1} / ${ids.length} 题` : '')
  return (
    <Modal title="错题自测" subtitle={subtitle} onClose={dismiss} busy={busy} wide>
      <div className="modal-body review-test">
        {result ? (
          <div className="review-saved" role="status">
            <Check size={22} />
            <div>
              <h3>本次作答已记录</h3>
              <p>下次复习 · {time(result.due_at)}（北京时间）</p>
              {card.deadline && card.deadline < today ? (
                <p>计划已截止，仍可按自己的进度复习。</p>
              ) : (
                result.after_deadline && <p>下次复习在计划截止日后，考前可以提前自测。</p>
              )}
            </div>
          </div>
        ) : (
          <>
            {!card.due && (
              <p className="helper">提前自测 · 原定 {time(card.due_at)} 复习，评分后会重新计算间隔。</p>
            )}
            <h3 className="review-text">{card.question}</h3>
            {!revealed ? (
              <label className="field">
                我的作答（选填）
                <textarea
                  rows={5}
                  maxLength={4000}
                  value={response}
                  onChange={(e) => setResponse(e.target.value)}
                  placeholder="先独立作答，也可以在纸上解题，再查看答案。"
                />
              </label>
            ) : (
              <>
                {response.trim() && (
                  <div className="review-text">
                    <b>我的作答</b>
                    <p>{response}</p>
                  </div>
                )}
                <div className="review-solution review-text" ref={solution}>
                  <b>参考答案</b>
                  <p>{card.answer}</p>
                  {card.material_id && (
                    <Source id={card.material_id} quote={card.quote} offset={card.offset} />
                  )}
                </div>
                <Reason value={reason} change={setReason} />
                {card.history.length > 0 && (
                  <details className="review-history">
                    <summary>最近 {card.history.length} 次作答</summary>
                    {card.history.map((event, i) => (
                      <div className="review-text" key={i}>
                        <b>{grades[event.rating - 1][0]}</b> · {time(event.reviewed_at)}
                        {event.response && <p>{event.response}</p>}
                        {event.reason && <p className="muted">错因 · {event.reason}</p>}
                      </div>
                    ))}
                  </details>
                )}
              </>
            )}
          </>
        )}
      </div>
      {error && (
        <div className="review-error">
          <Status error>{error}</Status>
        </div>
      )}
      {revealed && !result ? (
        <footer className="review-grades" aria-label="按本次回忆情况评分">
          {grades.map(([label, description], i) => (
            <button type="button" key={label} onClick={() => void rate(i + 1)} disabled={busy}>
              <strong>{label}</strong>
              <small>{description}</small>
            </button>
          ))}
        </footer>
      ) : (
        <footer className="modal-actions">
          <button className={'button ' + (result && !more ? 'primary' : 'secondary')} onClick={dismiss}>
            {result ? '结束自测' : '暂不作答'}
          </button>
          {!result && (
            <button className="button primary" onClick={() => reveal(true)}>
              查看答案
            </button>
          )}
          {result && more && (
            <button className="button primary" onClick={next}>
              下一题
              <ChevronRight />
            </button>
          )}
        </footer>
      )}
    </Modal>
  )
}

const initialFilters = { mode: 'all', query: '', subject_id: '', page: 1 }

export function Reviews() {
  const { review_summary: summary, plans, refresh, open, message } = useStudy()
  const [filters, setFilters] = useState(initialFilters)
  const [data, setData] = useState<Results>()
  const [error, setError] = useState('')
  const [action, setAction] = useState<StudyAction>()
  const { mode, subject_id, query, page } = filters
  useEffect(() => {
    let active = true
    setError('')
    const wait = window.setTimeout(
      () => {
        api<Results>('/reviews/search', 'POST', filters)
          .then((result) => {
            if (!active) return
            if (!result.items.length && page > 1) setFilters({ ...filters, page: page - 1 })
            else setData(result)
            // A review may have become due while the student was on another page.
            if (result.total !== summary.total || result.due !== summary.due)
              void refresh().catch((e) => message(errorText(e), true))
          })
          .catch((e) => {
            if (active) setError(errorText(e))
          })
      },
      query ? 180 : 0,
    )
    return () => {
      active = false
      window.clearTimeout(wait)
    }
  }, [filters, page, query, summary, refresh, message])

  const filter = (patch: Partial<typeof initialFilters>) => {
    setData(undefined)
    setFilters({ ...filters, page: 1, ...patch })
  }
  const items = data?.items ?? []
  const study = (item: ListItem) => {
    const rest = items.filter((r) => r.id !== item.id && (r.due || mode === 'sprint' || mode === 'weak'))
    setAction({ editing: false, ids: [item.id, ...rest.map((r) => r.id)], index: 0 })
  }
  return (
    <div className="reviews stack">
      <div className="review-heading">
        <div>
          <h2>已到期 {summary.due} 题</h2>
          <p className="helper">共 {summary.total} 题 · 按北京时间安排复习</p>
        </div>
        <button className="button primary" onClick={() => open({ kind: 'review' })}>
          <Plus />
          添加错题
        </button>
      </div>
      <section className="card review-list">
        <div className="review-filters">
          <div className="tabs">
            {Object.entries(modes).map(([key, label]) => (
              <button
                key={key}
                aria-pressed={mode === key}
                className={mode === key ? 'selected' : ''}
                onClick={() => filter({ mode: key })}
              >
                {label}
              </button>
            ))}
          </div>
          <select
            aria-label="筛选科目"
            value={subject_id}
            onChange={(e) => filter({ subject_id: e.target.value })}
          >
            <option value="">所有科目</option>
            <option value="unassigned">待归类</option>
            <Subjects />
          </select>
          <div className="search-field">
            <Search size={16} />
            <input
              type="search"
              value={query}
              maxLength={100}
              placeholder="搜索题目或错因"
              aria-label="搜索题目或错因"
              onChange={(e) => filter({ query: e.target.value })}
            />
          </div>
        </div>
        {mode === 'weak' && <p className="helper">上次评分为“忘记”或“困难”的题，已到期的排在前面。</p>}
        {mode === 'sprint' && (
          <p className="helper">包含今天至 7 天后截止的科目。先复习到期题，再提前自测薄弱题。</p>
        )}
        {error ? (
          <Status error>
            {error}{' '}
            <button className="link-button" onClick={() => filter({ page })}>
              重试
            </button>
          </Status>
        ) : !data ? (
          <div className="empty">
            <Spinner />
          </div>
        ) : !items.length ? (
          <Empty
            title={
              !summary.total
                ? '记下第一道错题'
                : mode === 'due' && !summary.due
                  ? '暂时没有到期题'
                  : '没有符合条件的题'
            }
            action={
              summary.total ? (
                <button className="button secondary" onClick={() => filter(initialFilters)}>
                  查看全部
                </button>
              ) : undefined
            }
          >
            {!summary.total
              ? '手动添加，或从资料中选取原文。自测时先独立作答，再核对答案和错因。'
              : subject_id || query
                ? '试试切换科目或清空搜索。'
                : mode === 'due' && data.next_due
                  ? '下次复习 · ' + time(data.next_due)
                  : mode === 'sprint'
                    ? '今天至 7 天后截止的计划下暂无错题。'
                    : '可以从全部错题中选择要练习的题。'}
          </Empty>
        ) : (
          <>
            {items.map((item) => (
              <article key={item.id} className="review-row">
                <div className="review-brief">
                  <div className="review-meta">
                    <span
                      className={'tag tone-' + (owner(plans, item)?.color ?? 'gray')}
                      title={owner(plans, item)?.title}
                    >
                      {subjectName(plans, item)}
                    </span>
                    {!!item.sample && <span className="sample-label">示例</span>}
                    {item.deadline && mode === 'sprint' && <span>{shortDate(item.deadline)} 截止</span>}
                    <span className={item.due ? 'review-due' : ''}>
                      <Clock3 size={13} />
                      {item.due ? (item.last_rating ? '已到期' : '首次自测') : time(item.due_at)}
                    </span>
                    {item.after_deadline && <span>在截止日后</span>}
                    {item.last_rating && <span>上次 · {grades[item.last_rating - 1][0]}</span>}
                  </div>
                  <button className="review-question" onClick={() => study(item)}>
                    {item.question}
                  </button>
                </div>
                <div className="review-actions">
                  <button
                    className="icon-button"
                    aria-label="编辑错题"
                    title="编辑错题"
                    onClick={() => setAction({ editing: true, ids: [item.id], index: 0 })}
                  >
                    <Pencil size={16} />
                  </button>
                  <button
                    className={'button small ' + (item.due ? 'primary' : 'secondary')}
                    onClick={() => study(item)}
                  >
                    {item.due ? '开始自测' : '提前自测'}
                  </button>
                </div>
              </article>
            ))}
            {(page > 1 || data.has_more) && (
              <div className="review-pages">
                <button
                  className="button secondary small"
                  disabled={page <= 1}
                  onClick={() => filter({ page: page - 1 })}
                >
                  上一页
                </button>
                <span>第 {page} 页</span>
                <button
                  className="button secondary small"
                  disabled={!data.has_more}
                  onClick={() => filter({ page: page + 1 })}
                >
                  下一页
                </button>
              </div>
            )}
          </>
        )}
      </section>
      {action && (
        <SelectedCard
          key={action.ids[action.index]}
          action={action}
          dismiss={() => setAction(undefined)}
          next={() => setAction({ ...action, index: action.index + 1 })}
        />
      )}
    </div>
  )
}
