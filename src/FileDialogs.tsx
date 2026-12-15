import { useEffect, useRef, useState } from 'react'
import {
  ArrowRight,
  Check,
  CircleAlert,
  CloudUpload,
  Download,
  FileText,
  FolderInput,
  Plus,
  Trash2,
} from 'lucide-react'
import { api, errorText, owner, sizeText, subjectName, useStudy, type Material } from './data'
import { Modal, Spinner, Status, Tag, TypeIcon } from './ui'

type UploadRow = { name: string; id?: string; duplicate?: boolean; error?: string }

function groupFiles(list: File[]) {
  const groups: File[][] = []
  let batch: File[] = []
  let size = 0
  for (const file of list) {
    const isolated = /\.zip$/i.test(file.name) || !file.size || file.size > 50 * 1024 * 1024
    if (batch.length && (isolated || size + file.size > 50 * 1024 * 1024 || batch.length >= 30)) {
      groups.push(batch)
      batch = []
      size = 0
    }
    if (isolated) groups.push([file])
    else {
      batch.push(file)
      size += file.size
    }
  }
  if (batch.length) groups.push(batch)
  return groups
}

export function UploadDialog({ files = [] }: { files?: File[] }) {
  const { user, plans, materials, open, close, go, refresh, hosted, quota_mib } = useStudy()
  const input = useRef<HTMLInputElement>(null)
  const start = useRef(false)
  const [running, setRunning] = useState('')
  const [results, setResults] = useState<UploadRow[]>([])
  const [mode, setMode] = useState<'files' | 'text'>('files')
  const [name, setName] = useState('')
  const [body, setBody] = useState('')
  const [error, setError] = useState('')
  const [drag, highlight] = useState(false)
  const destinations = new Set(
    results.map((row) => materials.find((m) => m.id === row.id)?.plan_id).filter(Boolean),
  )
  const matchedPlan = destinations.size === 1 ? plans.find((plan) => destinations.has(plan.id)) : undefined
  const importFiles = async (list: File[]) => {
    if (!list.length || running) return
    setError('')
    const groups = groupFiles(list)
    for (const [i, batch] of groups.entries()) {
      const file = batch[0]
      setRunning(
        `${i + 1}/${groups.length} · ${file.name}${batch.length > 1 ? ' 等 ' + batch.length + ' 份资料' : ''}`,
      )
      try {
        if (file.size > 50 * 1024 * 1024) throw new Error('文件超过 50 MB')
        if (!file.size) throw new Error('文件内容为空')
        const form = new FormData()
        for (const item of batch) form.append('file', item)
        const result = await api<{ files: UploadRow[] }>('/materials', 'POST', form)
        setResults((rows) => [...rows, ...result.files])
      } catch (err) {
        setResults((rows) => [
          ...rows,
          ...batch.map((item) => ({ name: item.name, error: errorText(err) })),
        ])
      }
    }
    try {
      await refresh()
    } catch (err) {
      setError(errorText(err))
    }
    setRunning('')
    if (input.current) input.current.value = ''
    setBody('')
    setName('')
  }
  useEffect(() => {
    if (files.length && !start.current) {
      start.current = true
      void importFiles(files)
    }
  }, [])
  const paste = () =>
    void importFiles([new File([body], (name.trim() || '课堂笔记') + '.txt', { type: 'text/plain' })])
  return (
    <Modal
      title="上传资料"
      busy={!!running}
      subtitle={
        hosted
          ? '资料将保存在本站服务器，系统会自动匹配你的复习计划。'
          : '无需选择科目，系统会自动匹配你的复习计划。'
      }
    >
      <div className="modal-body">
        <div className="tabs fit">
          <button
            className={mode === 'files' ? 'selected' : ''}
            onClick={() => setMode('files')}
            disabled={!!running}
          >
            上传文件
          </button>
          <button
            className={mode === 'text' ? 'selected' : ''}
            onClick={() => setMode('text')}
            disabled={!!running}
          >
            粘贴文字
          </button>
        </div>
        {mode === 'files' ? (
          <>
            <input
              ref={input}
              type="file"
              multiple
              hidden
              onChange={(e) => void importFiles([...(e.target.files ?? [])])}
            />
            <button
              type="button"
              className={`drop-zone ${drag ? 'drag' : ''}`}
              onDragOver={(e) => {
                e.preventDefault()
                highlight(true)
              }}
              onDragLeave={() => highlight(false)}
              onDrop={(e) => {
                e.preventDefault()
                e.stopPropagation()
                highlight(false)
                void importFiles([...e.dataTransfer.files])
              }}
              onClick={() => input.current?.click()}
              disabled={!!running}
            >
              <CloudUpload size={34} />
              <strong>{results.length ? '继续选择文件' : '点击选择文件，或拖动到这里'}</strong>
              <span>支持多选和 ZIP 批量导入，单文件最大 50 MB</span>
            </button>
            <p className="helper">
              可读取 PDF、Word、PPT、Excel、图片、文本和代码等。图片与扫描件在
              {hosted ? '本站服务器' : '本地'}识别。其他格式会保留原件，按文件名分析。
            </p>
          </>
        ) : (
          <>
            <label className="field">
              笔记标题
              <input
                value={name}
                onChange={(e) => setName(e.target.value)}
                maxLength={100}
                placeholder="例如 第三章课堂笔记（选填）"
              />
            </label>
            <label className="field">
              笔记正文
              <textarea
                rows={6}
                value={body}
                onChange={(e) => setBody(e.target.value)}
                maxLength={120000}
                placeholder="粘贴需要整理的文字内容…"
              />
            </label>
          </>
        )}
        {hosted && quota_mib && (
          <p className="helper">
            {user.guest ? '体验空间' : '个人空间'}已用{' '}
            {sizeText(materials.reduce((sum, file) => sum + (file.sample ? 0 : file.size), 0))}，共{' '}
            {quota_mib} MiB，最多保存 500 份个人资料。
          </p>
        )}
        {!plans.length && (
          <Status>当前没有复习计划，资料会先进入待归类区。创建计划后会自动重新分析。</Status>
        )}
        {!!user.guest && (
          <p className="helper">
            体验空间与当前浏览器绑定，访客会话有效期为 30 天。注册账号后可继续使用个人资料。
          </p>
        )}
        {results.length > 0 && (
          <div className="upload-results" aria-live="polite">
            {results.map((row, i) => {
              const file = materials.find((m) => m.id === row.id)
              return (
                <div className="upload-row" key={i}>
                  {row.error ? <CircleAlert className="text-red" /> : <Check className="text-green" />}
                  <div>
                    <span title={row.name}>{row.name}</span>
                    <small className={row.error ? 'text-red' : ''}>
                      {row.error ||
                        (row.duplicate
                          ? '内容相同，已跳过'
                          : file?.status === 'filename'
                            ? file.note
                            : file?.reason)}
                    </small>
                  </div>
                  {file && <Tag item={file} />}
                </div>
              )
            })}
          </div>
        )}
        {!!running && (
          <div className="loading" aria-live="polite">
            <Spinner />
            <span>正在读取并分析 {running}</span>
          </div>
        )}
        {error && <Status error>{error}</Status>}
      </div>
      <footer className="modal-actions">
        <button className="button secondary" disabled={!!running} onClick={close}>
          {results.length ? '完成' : '取消'}
        </button>
        {results.some((r) => r.id) && !running && !plans.length && (
          <button className="link-button" onClick={() => open({ kind: 'plan' })}>
            新建计划
          </button>
        )}
        {matchedPlan && !running && (
          <button
            className="link-button"
            title={matchedPlan.title}
            onClick={() => go('plan/' + matchedPlan.id)}
          >
            查看计划
          </button>
        )}
        {mode === 'text' && (!!body || !results.length) ? (
          <button className="button primary" disabled={!body.trim() || !!running} onClick={paste}>
            <FileText />
            保存并归类
          </button>
        ) : results.some((r) => r.id) ? (
          <button className="button primary" disabled={!!running} onClick={() => go('materials')}>
            查看资料库
            <ArrowRight />
          </button>
        ) : mode === 'files' ? (
          <button className="button primary" disabled={!!running} onClick={() => input.current?.click()}>
            <Plus />
            选择文件
          </button>
        ) : null}
      </footer>
    </Modal>
  )
}

type FileTextData = { body: string; chapters: string[]; concepts: string[] }

function MaterialText({ data, match }: { data: FileTextData; match: string }) {
  const [term, setTerm] = useState(match)
  const mark = useRef<HTMLElement>(null)
  const { body, chapters, concepts } = data
  const index = term ? body.toLowerCase().indexOf(term.toLowerCase()) : -1
  useEffect(() => {
    const highlight = mark.current
    if (highlight && highlight.parentElement) {
      const pane = highlight.parentElement
      pane.scrollTop = highlight.offsetTop - pane.clientHeight / 3
    }
  }, [term, index])
  return (
    <div className="preview">
      {concepts.length > 0 && (
        <div className="concepts" aria-label="正文知识点">
          {concepts.map((c) => (
            <button key={c} aria-pressed={term === c} onClick={() => setTerm(c === term ? '' : c)}>
              {c}
            </button>
          ))}
        </div>
      )}
      <div className="section-title">
        <h3>提取正文</h3>
        {chapters.length > 0 && (
          <select
            aria-label="定位章节"
            value={chapters.includes(term) ? term : ''}
            onChange={(e) => setTerm(e.target.value)}
          >
            <option value="">定位章节（{chapters.length}）</option>
            {chapters.map((c) => (
              <option key={c}>{c}</option>
            ))}
          </select>
        )}
      </div>
      <pre>
        {index === -1 ? (
          body || '没有可预览的正文，请下载原件查看。'
        ) : (
          <>
            {body.slice(0, index)}
            <mark ref={mark}>{body.slice(index, index + term.length)}</mark>
            {body.slice(index + term.length)}
          </>
        )}
      </pre>
    </div>
  )
}

export function FileDialog({ file, match = '' }: { file: Material; match?: string }) {
  const { plans, open, close, refresh, message } = useStudy()
  const [data, setData] = useState<FileTextData>()
  const [error, setError] = useState('')
  const [action, act] = useState<'move' | 'delete' | ''>('')
  const [target, select] = useState(file.subject_id ?? '')
  const [busy, setBusy] = useState(false)
  const plan = owner(plans, file)
  useEffect(() => {
    let alive = true
    api<FileTextData>('/materials/' + file.id)
      .then((r) => {
        if (alive) setData(r)
      })
      .catch((err) => {
        if (alive) setError(errorText(err))
      })
    return () => {
      alive = false
    }
  }, [file.id])
  const save = async () => {
    setBusy(true)
    try {
      if (action === 'delete') await api('/materials/' + file.id, 'DELETE')
      else
        await api('/materials/' + file.id, 'PATCH', {
          subject_id: target === 'auto' ? null : target || null,
          automatic: target === 'auto',
        })
      await refresh()
      close()
      message(action === 'delete' ? '资料已删除' : '已更新归类，并检查了相似资料')
    } catch (err) {
      setError(errorText(err))
    } finally {
      setBusy(false)
    }
  }
  return (
    <Modal title="资料详情" wide busy={busy}>
      <div className="modal-body">
        <div className="file-banner">
          <TypeIcon format={file.format} />
          <div>
            <h3>{file.name}</h3>
            <p>
              {sizeText(file.size)} · {file.chars.toLocaleString()} 字 · {file.note}
            </p>
          </div>
        </div>
        <div className="classification">
          <div>
            <Tag item={file} />
            {plan && plan.title !== subjectName(plans, file) && <small>所属计划 · {plan.title}</small>}
            {!action && !file.sample && (
              <button className="link-button" onClick={() => act('move')}>
                <FolderInput size={15} />
                调整归类
              </button>
            )}
          </div>
          <p>{file.reason}</p>
        </div>
        {action === 'move' && (
          <div className="stack small-stack">
            <label className="field">
              目标计划与科目
              <select value={target} onChange={(e) => select(e.target.value)}>
                <option value="">移至待归类</option>
                {!!file.manual && <option value="auto">恢复自动归类</option>}
                {plans
                  .filter((p) => !p.sample)
                  .map((p) => (
                    <optgroup key={p.id} label={p.title}>
                      {p.subjects.map((s) => (
                        <option key={s.id} value={s.id}>
                          {p.title} / {s.name}
                        </option>
                      ))}
                    </optgroup>
                  ))}
              </select>
            </label>
            <p className="helper">手动调整后，系统将保留你的选择。需要时可以恢复自动归类。</p>
            {!plans.some((p) => !p.sample) && (
              <button className="link-button" onClick={() => open({ kind: 'plan' })}>
                <Plus size={16} />
                新建计划
              </button>
            )}
          </div>
        )}
        {action === 'delete' ? (
          <Status error>确定删除这份资料及其原件吗？此操作无法撤销，关联任务会保留。</Status>
        ) : !data ? (
          !error && <Spinner />
        ) : (
          <MaterialText data={data} match={match} />
        )}
        {error && <Status error>{error}</Status>}
      </div>
      <footer className="modal-actions">
        {action ? (
          <>
            <button className="button secondary" onClick={() => act('')} disabled={busy}>
              取消
            </button>
            <button
              className={`button ${action === 'delete' ? 'danger' : 'primary'}`}
              disabled={busy}
              onClick={save}
            >
              {busy && <Spinner />}
              {action === 'delete' ? '确认删除' : '保存归类'}
            </button>
          </>
        ) : (
          <>
            <button className="text-button text-red left" onClick={() => act('delete')}>
              <Trash2 size={16} />
              删除
            </button>
            <a className="button secondary" href={`/api/materials/${file.id}/download`} download>
              <Download />
              下载原件
            </a>
            <button className="button primary" onClick={close}>
              完成
            </button>
          </>
        )}
      </footer>
    </Modal>
  )
}
