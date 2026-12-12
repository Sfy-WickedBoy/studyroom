import { useState } from 'react'
import { ChevronRight, CloudUpload, FolderOpen, RotateCw, Search } from 'lucide-react'
import { ago, api, errorText, owner, sizeText, useStudy, useTextSearch, type Material } from './data'
import { Empty, Spinner, Tag, TypeIcon } from './ui'

export function FileRows({
  files,
  results = {},
  query,
}: {
  files: Material[]
  results?: Record<string, string>
  query?: string
}) {
  const { open, plans } = useStudy()
  return (
    <div className="file-rows">
      {files.map((f) => (
        <button
          className="file-row"
          key={f.id}
          onClick={() => open({ kind: 'file', id: f.id, match: query?.trim() })}
        >
          <TypeIcon format={f.format} />
          <div className="file-info">
            <strong title={f.name}>{f.name}</strong>
            {results[f.id] && <small className="excerpt">{results[f.id]}</small>}
            <div>
              {sizeText(f.size)} <span>·</span> {ago(f.created_at)}
              {f.status === 'filename' && <span className="muted-warning">仅文件名</span>}
              {f.status === 'ocr' && <span className="ocr-label">OCR</span>}
            </div>
          </div>
          <div className="file-where">
            <Tag item={f} />
            <small title={f.reason}>{owner(plans, f)?.title || f.reason}</small>
          </div>
          <ChevronRight size={17} />
        </button>
      ))}
    </div>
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
  const waiting = materials.filter((f) => !f.subject_id)
  const selected = plans.find((p) => p.id === plan)
  const filtered = (inbox ? waiting : materials).filter(
    (f) =>
      (inbox || !plan || f.plan_id === plan) &&
      (inbox || !subject || f.subject_id === subject) &&
      (f.name.toLowerCase().includes(search.trim().toLowerCase()) || results[f.id]),
  )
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
          <button className={!inbox ? 'selected' : ''} onClick={() => go('materials')}>
            全部资料 {materials.length}
          </button>
          <button className={inbox ? 'selected' : ''} onClick={() => go('materials/inbox')}>
            待归类 {waiting.length}
          </button>
        </div>
        <button className="button secondary" disabled={busy} onClick={match}>
          {busy ? <Spinner /> : <RotateCw />}重新分析
        </button>
      </div>
      {inbox && (
        <p className="inbox-text">
          下面的资料暂时缺少明确的归类线索。新增相关科目或上传相似资料后，系统会自动再次分析。你也可以打开资料手动调整。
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
              onChange={(e) => setSearch(e.target.value)}
            />
            {searching && <Spinner />}
          </div>
          {!inbox && (
            <select
              aria-label="筛选计划"
              value={plan}
              onChange={(e) => {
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
            <select value={subject} aria-label="筛选科目" onChange={(e) => setSubject(e.target.value)}>
              <option value="">所有科目</option>
              {selected.subjects.map((s) => (
                <option key={s.id} value={s.id}>
                  {s.name}
                </option>
              ))}
            </select>
          )}
        </div>
        {filtered.length ? (
          <FileRows files={filtered} results={results} query={search} />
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
    </div>
  )
}
