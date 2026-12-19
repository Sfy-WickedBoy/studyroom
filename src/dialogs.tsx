import { useState } from 'react'
import {
  Bell,
  CalendarClock,
  CheckSquare,
  ChevronRight,
  FolderSearch,
  Inbox,
  NotebookPen,
  Search,
} from 'lucide-react'
import { countdown, daysUntil, shortDate, useStudy, useTextSearch, type ModalState } from './data'
import { AccountDialog, AIDialog, AuthDialog, RemoveExamples } from './AccountDialogs'
import { BalanceDialog } from './BalanceDialog'
import { FileDialog, UploadDialog } from './FileDialogs'
import { PdfReader } from './PdfReader'
import { ScheduleDialog, TaskDialog } from './PlanDialogs'
import { PlanForm } from './PlanForm'
import { ReviewDialog } from './Reviews'
import { TutorDialog } from './TutorDialog'
import { CourseIcon, Empty, Modal, Spinner, TypeIcon } from './ui'

function SearchDialog() {
  const { plans, materials, tasks, go, open } = useStudy()
  const [query, setQuery] = useState('')
  const key = query.trim().toLocaleLowerCase()
  const { results, searching } = useTextSearch(query)
  const hits = (s: string) => s.toLocaleLowerCase().includes(key)
  const ps = plans.filter((p) => hits(p.title) || p.subjects.some((s) => hits(s.name))).slice(0, 6)
  const ms = materials.filter((m) => hits(m.name) || results[m.id]).slice(0, 10)
  const ts = key ? tasks.filter((t) => hits(t.title) || hits(t.detail)).slice(0, 8) : []
  return (
    <Modal title="全局搜索">
      <div className="modal-body">
        <div className="search-field">
          <Search size={18} />
          <input
            autoFocus
            value={query}
            maxLength={100}
            onChange={(e) => setQuery(e.target.value)}
            type="search"
            placeholder="搜索计划、科目、资料正文或任务"
            aria-label="搜索内容"
          />
          {searching && <Spinner />}
        </div>
        <div className="results">
          {ps.length > 0 && <h3>复习计划</h3>}
          {ps.map((p) => (
            <button key={p.id} onClick={() => go('plan/' + p.id)}>
              <CourseIcon plan={p} />
              <span>{p.title}</span>
              <ChevronRight />
            </button>
          ))}
          {ms.length > 0 && <h3>{key ? '资料' : '最近资料'}</h3>}
          {ms.map((f) => (
            <button key={f.id} onClick={() => open({ kind: 'file', id: f.id, match: query.trim() })}>
              <TypeIcon format={f.format} />
              <span>
                {f.name}
                {results[f.id] && <small className="excerpt">{results[f.id]}</small>}
              </span>
              <ChevronRight />
            </button>
          ))}
          {ts.length > 0 && <h3>复习任务</h3>}
          {ts.map((t) => (
            <button key={t.id} onClick={() => open({ kind: 'task', id: t.id })}>
              <CheckSquare />
              <span>{t.title}</span>
              <small>{shortDate(t.day)}</small>
            </button>
          ))}
          {!searching && !ps.length && !ms.length && !ts.length && (
            <Empty title="没有找到相关内容" icon={<FolderSearch />} />
          )}
        </div>
      </div>
    </Modal>
  )
}
function Notifications() {
  const { plans, tasks, today, materials, go, review_summary } = useStudy()
  const exams = plans.filter((p) => p.deadline >= today && daysUntil(p.deadline, today) <= 7)
  const waiting = materials.filter((f) => !f.plan_id)
  const overdue = plans.filter((p) => tasks.some((t) => t.plan_id === p.id && !t.done && t.day < today))
  return (
    <Modal title="复习提醒">
      <div className="modal-body">
        <div className="results">
          {review_summary.due > 0 && (
            <button onClick={() => go('reviews')}>
              <NotebookPen />
              <span>{review_summary.due} 道错题到期，去自测</span>
              <ChevronRight />
            </button>
          )}
          {!!waiting.length && (
            <button onClick={() => go('materials/inbox')}>
              <Inbox />
              <span>{waiting.length} 份资料待归类</span>
              <ChevronRight />
            </button>
          )}
          {exams.map((p) => (
            <button key={p.id} onClick={() => go('plan/' + p.id)}>
              <CalendarClock />
              <span>{p.title}</span>
              <small>{countdown(daysUntil(p.deadline, today))}</small>
              <ChevronRight />
            </button>
          ))}
          {overdue.map((p) => (
            <button key={p.id} onClick={() => go('plan/' + p.id)}>
              <Bell />
              <span>{p.title} 有往期任务未完成</span>
              <ChevronRight />
            </button>
          ))}
          {!exams.length && !waiting.length && !overdue.length && !review_summary.due && (
            <Empty title="暂时没有提醒" icon={<Bell />} />
          )}
        </div>
      </div>
    </Modal>
  )
}

function ActiveDialog({ state }: { state: ModalState }) {
  const { plans, materials, tasks, close } = useStudy()
  switch (state.kind) {
    case 'auth':
      return <AuthDialog login={state.login} />
    case 'account':
      return <AccountDialog />
    case 'ai':
      return <AIDialog />
    case 'balance':
      return <BalanceDialog />
    case 'review':
      return <ReviewDialog seed={state.seed} />
    case 'tutor':
      return <TutorDialog id={state.id} planId={state.planId} query={state.query} />
    case 'plan':
      return <PlanForm plan={plans.find((p) => p.id === state.id)} />
    case 'upload':
      return <UploadDialog files={state.files} />
    case 'removeExamples':
      return <RemoveExamples />
    case 'notifications':
      return <Notifications />
    case 'search':
      return <SearchDialog />
    case 'schedule': {
      const plan = plans.find((p) => p.id === state.id)
      if (plan) return <ScheduleDialog plan={plan} />
      break
    }
    case 'file': {
      const file = materials.find((f) => f.id === state.id)
      if (file) return <FileDialog file={file} match={state.match} offset={state.offset} />
      break
    }
    case 'pdf': {
      const file = materials.find((f) => f.id === state.id && f.format === 'pdf')
      if (file) return <PdfReader file={file} page={state.page} />
      break
    }
    case 'task': {
      const task = tasks.find((t) => t.id === state.id)
      if (task) return <TaskDialog task={task} />
      break
    }
  }
  return (
    <Modal title="内容已更新">
      <div className="modal-body">
        <button className="button secondary" onClick={close}>
          关闭
        </button>
      </div>
    </Modal>
  )
}

export function Dialogs({ modals }: { modals: ModalState[] }) {
  return modals.map((state, i) => <ActiveDialog key={state.kind + i} state={state} />)
}
