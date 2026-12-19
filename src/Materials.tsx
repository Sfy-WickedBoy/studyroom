import { useState } from 'react'
import { ChevronRight, CloudUpload, FolderInput, FolderOpen, RotateCw, Search } from 'lucide-react'
import { ago, api, errorText, owner, sizeText, useStudy, useTextSearch, type Material } from './data'
import { Empty, Modal, Spinner, Status, Tag, TypeIcon } from './ui'
import './material-sources.css'

const batchLimit = 500

export function classifyBatch(ids: string[], target: string) {
  return api<{ updated: number }>('/materials/batch-classify', 'POST', {
    material_ids: ids,
    subject_id: target === 'auto' || target === 'inbox' ? null : target,
    automatic: target === 'auto',
  })
}

export function ClassificationTarget({
  target,
  onChange,
  busy,
  file,
}: {
  target: string
  onChange: (value: string) => void
  busy: boolean
  file?: Material
}) {
  const { plans } = useStudy()
  return (
    <>
      <label className="field">
        目标计划与科目
        <select
          aria-label="目标计划与科目"
          value={target}
          disabled={busy}
          onChange={(e) => onChange(e.target.value)}
        >
          {!file && (
            <option value="" disabled>
              请选择归类方式
            </option>
          )}
          <option value={file ? '' : 'inbox'}>移至待归类</option>
          {(!file || !!file.manual) && <option value="auto">恢复自动归类</option>}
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
      <p className="helper">
        {target === 'auto'
          ? '将取消手动设置，按现有计划重新匹配。'
          : '手动选择会保留，重新分析时不会覆盖。'}
        更换科目后，原任务和错题仍保留，相关资料链接和错题中的原文摘录可能会移除。
      </p>
    </>
  )
}

export function FileRows({
  files,
  results = {},
  query,
  selection,
}: {
  files: Material[]
  results?: Record<string, string>
  query?: string
  selection?: { ids: Set<string>; toggle: (id: string) => void }
}) {
  const { open, plans } = useStudy()
  return (
    <div className="file-rows">
      {files.map((f) => {
        const content = (
          <>
            <TypeIcon format={f.format} />
            <div className="file-info">
              <strong title={f.name}>{f.name}</strong>
              {results[f.id] && <small className="excerpt">{results[f.id]}</small>}
              <div>
                {sizeText(f.size)} <span>·</span> {ago(f.created_at)}
                {f.status === 'filename' && <span className="muted-warning">仅文件名</span>}
                {f.status === 'ocr' && <span className="ocr-label">OCR</span>}
                {!!f.manual && <span className="manual-label">手动</span>}
              </div>
            </div>
            <div className="file-where">
              <Tag item={f} />
              <small title={f.reason}>{owner(plans, f)?.title || f.reason}</small>
            </div>
          </>
        )
        if (selection && !f.sample) {
          const checked = selection.ids.has(f.id)
          return (
            <label className="file-row material-option" key={f.id}>
              <input
                type="checkbox"
                aria-label={'选择 ' + f.name}
                checked={checked}
                disabled={!checked && selection.ids.size >= batchLimit}
                onChange={() => selection.toggle(f.id)}
              />
              {content}
            </label>
          )
        }
        return (
          <button
            className="file-row"
            key={f.id}
            onClick={() => open({ kind: 'file', id: f.id, match: query?.trim() })}
          >
            {content}
            <ChevronRight size={17} />
          </button>
        )
      })}
    </div>
  )
}

function BatchClassification({
  files,
  cancel,
  done,
}: {
  files: Material[]
  cancel: () => void
  done: () => void
}) {
  const { refresh, message } = useStudy()
  const [target, setTarget] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const manual = files.filter((f) => f.manual).length
  const save = async () => {
    if (!target || busy) return
    setBusy(true)
    setError('')
    try {
      const { updated } = await classifyBatch(
        files.map((f) => f.id),
        target,
      )
      await refresh()
      done()
      message('已更新 ' + updated + ' 份资料，并检查了相似资料')
    } catch (err) {
      setError(errorText(err))
    } finally {
      setBusy(false)
    }
  }
  return (
    <Modal
      title="批量归类"
      busy={busy}
      onClose={cancel}
      subtitle={'已选 ' + files.length + ' 份资料' + (manual ? '，其中 ' + manual + ' 份已有手动选择' : '')}
    >
      <div className="modal-body">
        <ul className="material-confirm-list">
          {files.map((f) => (
            <li key={f.id}>
              <span>{f.name}</span>
              {!!f.manual && <small>手动</small>}
              <Tag item={f} />
            </li>
          ))}
        </ul>
        <ClassificationTarget target={target} onChange={setTarget} busy={busy} />
        {error && <Status error>{error}</Status>}
      </div>
      <footer className="modal-actions">
        <button className="button secondary" onClick={cancel} disabled={busy}>
          取消
        </button>
        <button className="button primary" onClick={save} disabled={!target || busy}>
          {busy && <Spinner />}确认归类
        </button>
      </footer>
    </Modal>
  )
}

export function Materials() {
  const { plans, materials, page, open, go, refresh, message } = useStudy()
  const inbox = page === 'materials/inbox'
  const [plan, setPlan] = useState('')
  const [subject, setSubject] = useState('')
  const [search, setSearch] = useState('')
  const { results, searching } = useTextSearch(search)
  const [busy, setBusy] = useState(false)
  const [batch, setBatch] = useState<Set<string> | null>(null)
  const [confirming, setConfirming] = useState<Material[]>()
  const waiting = materials.filter((f) => !f.subject_id)
  const selected = plans.find((p) => p.id === plan)
  const filtered = (inbox ? waiting : materials).filter(
    (f) =>
      (inbox || !plan || f.plan_id === plan) &&
      (inbox || !subject || f.subject_id === subject) &&
      (f.name.toLowerCase().includes(search.trim().toLowerCase()) || results[f.id]),
  )
  const editable = filtered.filter((f) => !f.sample)
  const chosen = editable.filter((f) => batch?.has(f.id))
  const allSelected = chosen.length > 0 && chosen.length === Math.min(editable.length, batchLimit)
  const toggle = (id: string) => {
    const next = new Set(batch)
    if (!next.delete(id)) next.add(id)
    setBatch(next)
  }
  const clearSelection = () => {
    if (batch) setBatch(new Set())
  }
  const switchPage = (path: string) => {
    setBatch(null)
    go(path)
  }
  const match = async () => {
    setBusy(true)
    try {
      const { matched } = await api<{ matched: number }>('/materials/rematch', 'POST')
      await refresh()
      message(matched ? `已更新 ${matched} 份资料的归属` : '已重新分析，当前归类没有变化')
    } catch (error) {
      message(errorText(error), true)
    } finally {
      setBusy(false)
    }
  }
  return (
    <div className="stack">
      <div className="section-title toolbar">
        <div className="tabs">
          <button className={!inbox ? 'selected' : ''} onClick={() => switchPage('materials')}>
            全部资料 {materials.length}
          </button>
          <button className={inbox ? 'selected' : ''} onClick={() => switchPage('materials/inbox')}>
            待归类 {waiting.length}
          </button>
        </div>
        {batch ? (
          <button className="button secondary" onClick={() => setBatch(null)}>
            取消选择
          </button>
        ) : (
          <div className="actions material-tools">
            {editable.length > 0 && (
              <button
                className="button secondary"
                disabled={busy || searching}
                onClick={() => setBatch(new Set())}
              >
                <FolderInput />
                批量归类
              </button>
            )}
            <button className="button secondary" disabled={busy} onClick={match}>
              {busy ? <Spinner /> : <RotateCw />}重新分析
            </button>
          </div>
        )}
      </div>
      {inbox && (
        <p className="inbox-text">
          新增科目或上传相似资料后，系统会再次分析。手动移到这里的资料会保留，直到你重新指定科目或恢复自动归类。
        </p>
      )}
      <section className="card file-panel">
        <div className="filters">
          <div className="search-field">
            <Search size={17} />
            <input
              type="search"
              placeholder="搜索文件名或正文"
              aria-label="搜索文件名或正文"
              maxLength={100}
              value={search}
              onChange={(e) => {
                clearSelection()
                setSearch(e.target.value)
              }}
            />
            {searching && <Spinner />}
          </div>
          {!inbox && (
            <select
              aria-label="筛选计划"
              value={plan}
              onChange={(e) => {
                clearSelection()
                setPlan(e.target.value)
                setSubject('')
              }}
            >
              <option value="">所有计划</option>
              {plans.map((p) => (
                <option value={p.id} key={p.id}>
                  {p.title}
                </option>
              ))}
            </select>
          )}
          {!inbox && selected && selected.subjects.length > 1 && (
            <select
              value={subject}
              aria-label="筛选科目"
              onChange={(e) => {
                clearSelection()
                setSubject(e.target.value)
              }}
            >
              <option value="">所有科目</option>
              {selected.subjects.map((s) => (
                <option key={s.id} value={s.id}>
                  {s.name}
                </option>
              ))}
            </select>
          )}
        </div>
        {batch && (
          <div className="material-batch">
            <button
              className="link-button"
              disabled={searching || !editable.length}
              onClick={() =>
                setBatch(new Set(allSelected ? [] : editable.slice(0, batchLimit).map((f) => f.id)))
              }
            >
              {allSelected ? '取消全选' : editable.length > batchLimit ? '选择前 500 份' : '全选当前结果'}
            </button>
            <span aria-live="polite">已选 {chosen.length} 份</span>
            <button
              className="button primary small"
              disabled={searching || !chosen.length}
              onClick={() => setConfirming(chosen)}
            >
              调整归类
            </button>
          </div>
        )}
        {filtered.length ? (
          <FileRows
            files={filtered}
            results={results}
            query={search}
            selection={batch ? { ids: batch, toggle } : undefined}
          />
        ) : searching ? (
          <div className="empty">
            <Spinner />
          </div>
        ) : (
          <Empty
            title={
              search || plan ? '没有找到匹配的资料' : inbox ? '没有待归类的资料' : '把你的复习资料放到这里'
            }
            icon={<FolderOpen />}
            action={
              <button className="button secondary" onClick={() => open({ kind: 'upload' })}>
                <CloudUpload />
                上传资料
              </button>
            }
          >
            {inbox
              ? '无法确定归属的资料会出现在这里。'
              : '上传讲义、课件、笔记或照片，系统会自动匹配你的计划。'}
          </Empty>
        )}
      </section>
      {confirming && (
        <BatchClassification
          files={confirming}
          cancel={() => setConfirming(undefined)}
          done={() => {
            setConfirming(undefined)
            setBatch(null)
          }}
        />
      )}
    </div>
  )
}
