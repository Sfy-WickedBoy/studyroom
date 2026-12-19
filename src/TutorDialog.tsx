import { useEffect, useRef, useState } from 'react'
import {
  ArrowUpRight,
  BookOpen,
  FileText,
  MessageCircle,
  NotebookPen,
  PenLine,
  Sparkles,
} from 'lucide-react'
import { api, errorText, subjectName, useStudy } from './data'
import { Modal, Spinner, Status } from './ui'
import './tutor.css'

type Source = {
  material_id: string
  subject_id: string | null
  name: string
  label: string
  ocr: boolean
  quote: string
  offset: number
}
type Item = { question: string; answer: string; source: Source }
type Result = { mode: 'local' | 'ai'; items: Item[]; message: string }
type Preview = Result & { sources: Source[]; preview: string }

const actions = {
  ask: { label: '问答', icon: MessageCircle, submit: '查找原文', hint: '例如，中序遍历先访问什么？' },
  explain: {
    label: '讲解',
    icon: BookOpen,
    submit: '查看导读',
    hint: '输入想弄懂的概念，留空从资料开头读起',
  },
  quiz: { label: '出题', icon: PenLine, submit: '生成自测题', hint: '输入想练的知识点，留空从资料中选题' },
}
type Action = keyof typeof actions

function Citation({ source }: { source: Source }) {
  const { open } = useStudy()
  const { material_id, quote, offset, name, label, ocr } = source
  return (
    <div className="tutor-citation">
      <blockquote>{quote}</blockquote>
      <button
        className="tutor-source"
        type="button"
        onClick={() => open({ kind: 'file', id: material_id, match: quote, offset })}
      >
        <FileText size={15} />
        <span>
          {name} · {label || `正文第 ${offset + 1} 字`}
        </span>
        <span>查看原文</span>
        <ArrowUpRight size={15} />
      </button>
      {ocr && <small>含 OCR 识别内容，公式和手写文字请对照原件核查。</small>}
    </div>
  )
}

function StudyItem({ item, index, local }: { item: Item; index: number; local: boolean }) {
  const { open } = useStudy()
  const { source, question, answer } = item
  const [revealed, reveal] = useState(false)
  const [response, respond] = useState('')
  const save = () => {
    const { material_id, subject_id, quote, offset } = source
    open({ kind: 'review', seed: { question, answer, material_id, subject_id, quote, offset } })
  }
  return (
    <article className="tutor-item">
      {question && (
        <>
          <h3>第 {index + 1} 题</h3>
          <p>{question}</p>
          <label className="field">
            <textarea
              rows={2}
              aria-label={`第 ${index + 1} 题作答`}
              placeholder="写下思路，或在纸上作答"
              maxLength={2000}
              value={response}
              onChange={(e) => respond(e.target.value)}
            />
          </label>
          <div className="tutor-row">
            <button className="button secondary small" type="button" onClick={() => reveal(!revealed)}>
              {revealed ? '收起答案' : '查看答案'}
            </button>
            {revealed && (
              <button className="link-button" type="button" onClick={save}>
                <NotebookPen size={16} />
                加入错题本
              </button>
            )}
          </div>
        </>
      )}
      {(!question || revealed) && (
        <>
          {answer && (
            <p>
              {question ? <strong>参考答案　</strong> : local && <strong>阅读提示　</strong>}
              {answer}
            </p>
          )}
          <Citation source={source} />
        </>
      )}
    </article>
  )
}

export function TutorDialog({ id, planId, query = '' }: { id?: string; planId?: string; query?: string }) {
  const { materials, plans, providers, hosted, ai, open, close } = useStudy()
  const [scope, setScope] = useState(id ? 'file/' + id : planId ? 'plan/' + planId : '')
  const [action, setAction] = useState<Action>('ask')
  const [text, setText] = useState(() => Array.from(query).slice(0, 300).join(''))
  const [truncated, setTruncated] = useState(() => Array.from(query).length > 300)
  const [useAI, setUseAI] = useState(false)
  const [preview, setPreview] = useState<Preview>()
  const [generated, setGenerated] = useState<Result>()
  const [error, fail] = useState('')
  const [busy, setBusy] = useState(false)
  const output = useRef<HTMLElement>(null)
  const [kind, selected] = scope.split('/')
  const files = materials.filter((m) => (kind === 'file' ? m.id === selected : m.plan_id === selected))
  const readable = !!selected && files.some((m) => m.chars > 0)
  const provider = providers.find((p) => p.id === ai?.provider)
  const stale = preview?.sources.some(
    (source) => !files.some((m) => m.id === source.material_id && m.subject_id === source.subject_id),
  )
  const result = generated ?? preview
  const confirming = useAI && !!preview?.sources.length && !generated && !stale
  const reset = () => {
    setPreview(undefined)
    setGenerated(undefined)
    fail('')
  }
  useEffect(() => {
    if (error || result) output.current?.scrollIntoView({ block: 'start' })
  }, [result, error, confirming])

  const run = async (send: boolean) => {
    if (busy || !readable || (send && (!confirming || !ai || !provider))) return
    const form = {
      ...(kind === 'file' ? { material_id: selected } : { plan_id: selected }),
      action,
      query: text.trim(),
    }
    setBusy(true)
    fail('')
    try {
      if (send) {
        setGenerated(
          await api<Result>('/tutor/ai', 'POST', {
            ...form,
            ...ai,
            confirm: true,
            preview: preview?.preview,
          }),
        )
      } else {
        reset()
        setPreview(await api<Preview>('/tutor', 'POST', form))
      }
    } catch (err) {
      reset()
      fail(errorText(err))
    } finally {
      setBusy(false)
    }
  }
  const toggleAI = (enable: boolean) => {
    setUseAI(enable)
    setGenerated(undefined)
    fail('')
  }
  const useLocal = () => {
    toggleAI(false)
    if (!preview) void run(false)
  }

  return (
    <Modal title="资料助教" wide>
      <div className="modal-body tutor">
        <label className="field">
          资料范围
          <select
            value={scope}
            disabled={busy}
            onChange={(e) => {
              setScope(e.target.value)
              reset()
            }}
          >
            <option value="">选择一份资料或一个计划</option>
            {plans.length > 0 && (
              <optgroup label="计划">
                {plans.map((plan) => (
                  <option key={plan.id} value={'plan/' + plan.id}>
                    {plan.title}
                  </option>
                ))}
              </optgroup>
            )}
            {materials.length > 0 && (
              <optgroup label="资料">
                {materials.map((file) => (
                  <option key={file.id} value={'file/' + file.id}>
                    {file.name} · {subjectName(plans, file)} · {file.chars ? `${file.chars} 字` : '无正文'}
                  </option>
                ))}
              </optgroup>
            )}
          </select>
        </label>
        {!materials.length || (scope && !readable) ? (
          <Status>
            {materials.length
              ? '这个范围内还没有可读取的正文，请换一份资料。'
              : '先导入一份讲义或笔记，就可以开始复习。'}
            <button type="button" className="link-button" onClick={() => open({ kind: 'upload' })}>
              上传资料
            </button>
          </Status>
        ) : (
          <>
            <div className="tabs" role="group" aria-label="学习方式">
              {(Object.keys(actions) as Action[]).map((key) => {
                const { label, icon: Icon } = actions[key]
                return (
                  <button
                    key={key}
                    type="button"
                    className={key === action ? 'selected' : ''}
                    aria-pressed={key === action}
                    disabled={busy}
                    onClick={() => {
                      if (key !== action) {
                        setAction(key)
                        reset()
                      }
                    }}
                  >
                    <Icon size={16} />
                    {label}
                  </button>
                )
              })}
            </div>
            <label className="field">
              <span>
                {action === 'ask' ? '你的问题' : '知识点（选填）'}
                <small>{Array.from(text).length} / 300</small>
              </span>
              <textarea
                aria-label={action === 'ask' ? '你的问题' : '知识点（选填）'}
                rows={2}
                placeholder={actions[action].hint}
                value={text}
                disabled={busy}
                onChange={(e) => {
                  const chars = Array.from(e.target.value)
                  setTruncated(chars.length > 300)
                  setText(chars.slice(0, 300).join(''))
                  reset()
                }}
              />
              {truncated && <small>已截取前 300 字，请确认问题或改用关键词。</small>}
            </label>
            <div className="tutor-row">
              <label className="checkbox">
                <input
                  type="checkbox"
                  checked={useAI}
                  disabled={busy}
                  onChange={(e) => toggleAI(e.target.checked)}
                />
                使用 AI
              </label>
              {useAI ? (
                <button
                  type="button"
                  className="link-button"
                  disabled={busy}
                  onClick={() => open({ kind: 'ai' })}
                >
                  <Sparkles size={15} />
                  AI 设置
                </button>
              ) : (
                <span className="helper">本地模式，无需密钥，不调用模型</span>
              )}
            </div>
            {useAI && !result && (
              <p className="helper">先在本站查找并预览原文。确认发送后，才会调用所选模型。</p>
            )}
            <section ref={output} className="tutor-output" aria-live="polite">
              {error && <Status error>{error}</Status>}
              {stale ? (
                <Status>来源已移除或转科，请重新查找原文。</Status>
              ) : confirming && preview ? (
                <div className="tutor-confirm">
                  <h3>确认发送内容</h3>
                  <p>
                    {ai && provider
                      ? `将向 ${provider.id === 'custom' ? provider.url : provider.name}（${ai.model}）`
                      : '请先设置模型。确认后将向所选服务'}
                    发送本次问题、学习方式和以下 {preview.sources.length} 段正文（共
                    {preview.sources.reduce((n, s) => n + Array.from(s.quote).length, 0)}{' '}
                    字），可能产生费用。
                    {hosted && '本站服务器将代转密钥和请求。'}不另发原件或文件名。
                  </p>
                  <details>
                    <summary>查看待发摘录</summary>
                    {preview.sources.map((source, i) => (
                      <Citation source={source} key={i} />
                    ))}
                  </details>
                  <div className="tutor-row">
                    <button type="button" className="link-button" disabled={busy} onClick={useLocal}>
                      切回本地
                    </button>
                    {ai && provider ? (
                      <button
                        type="button"
                        className="button primary"
                        disabled={busy}
                        onClick={() => void run(true)}
                      >
                        {busy && <Spinner />}确认并发送给 AI
                      </button>
                    ) : (
                      <button type="button" className="button primary" onClick={() => open({ kind: 'ai' })}>
                        设置 AI 服务
                      </button>
                    )}
                  </div>
                </div>
              ) : (
                result && (
                  <>
                    {result.message && <Status>{result.message}</Status>}
                    {result.items.length > 0 && (
                      <h3>
                        {result.mode === 'ai'
                          ? `AI ${actions[action].label}`
                          : action === 'quiz'
                            ? '本地自测'
                            : '本地原文摘录'}
                        {result.mode === 'ai' && <small>引文已逐字匹配，结论请对照原文核查</small>}
                      </h3>
                    )}
                    {result.items.map((item, i) => (
                      <StudyItem
                        key={`${result.mode}-${i}`}
                        item={item}
                        index={i}
                        local={result.mode === 'local'}
                      />
                    ))}
                  </>
                )
              )}
            </section>
          </>
        )}
      </div>
      {!confirming && (
        <footer className="modal-actions tutor-actions">
          {useAI && (error || generated) && (
            <button type="button" className="link-button left" disabled={busy} onClick={useLocal}>
              切回本地
            </button>
          )}
          {generated || (!useAI && result && !stale) ? (
            <button type="button" className="button primary" onClick={close}>
              完成
            </button>
          ) : (
            <button
              type="button"
              className="button primary"
              disabled={busy || !readable || (action === 'ask' && !text.trim())}
              onClick={() => void run(false)}
            >
              {busy && <Spinner />}
              {useAI ? '预览发送内容' : actions[action].submit}
            </button>
          )}
        </footer>
      )}
    </Modal>
  )
}
