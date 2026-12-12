import { useEffect, useRef, useState, type ReactNode } from 'react'
import {
  Atom,
  BookOpenText,
  CalendarDays,
  Check,
  ChevronRight,
  Clock3,
  Code2,
  File,
  FileArchive,
  FolderClosed,
  FunctionSquare,
  Image,
  Languages,
  ListChecks,
  LoaderCircle,
  Music,
  Network,
  NotebookPen,
  Sigma,
  Video,
  X,
} from 'lucide-react'
import {
  countdown,
  daysUntil,
  owner,
  progress,
  shortDate,
  subjectName,
  useStudy,
  type Material,
  type Plan,
  type Task,
} from './data'

export function Spinner() {
  return <LoaderCircle className="spin" aria-label="处理中" size={18} />
}
export function Modal({
  title,
  children,
  onClose,
  busy = false,
  wide = false,
  subtitle,
}: {
  title: string
  children: ReactNode
  onClose?: () => void
  busy?: boolean
  wide?: boolean
  subtitle?: string
}) {
  const ref = useRef<HTMLDialogElement>(null)
  const { close } = useStudy()
  const dismiss = onClose ?? close
  useEffect(() => {
    const dialog = ref.current!
    dialog.showModal()
    return () => dialog.close()
  }, [])
  return (
    <dialog
      ref={ref}
      aria-label={title}
      className={'modal' + (wide ? ' wide' : '')}
      onCancel={(e) => {
        e.preventDefault()
        if (!busy) dismiss()
      }}
      onMouseDown={(e) => {
        if (!busy && e.target === ref.current) {
          const rect = ref.current!.getBoundingClientRect()
          if (
            e.clientX < rect.left ||
            e.clientX > rect.right ||
            e.clientY < rect.top ||
            e.clientY > rect.bottom
          )
            dismiss()
        }
      }}
    >
      <header className="modal-heading">
        <div>
          <h2>{title}</h2>
          {subtitle && <p>{subtitle}</p>}
        </div>
        <button type="button" className="icon-button" disabled={busy} onClick={dismiss} aria-label="关闭">
          <X />
        </button>
      </header>
      {children}
    </dialog>
  )
}
export function Status({ error, children }: { error?: boolean; children: ReactNode }) {
  return (
    <div role={error ? 'alert' : 'status'} className={error ? 'callout error' : 'callout'}>
      {children}
    </div>
  )
}
export function Empty({
  icon,
  title,
  children,
  action,
}: {
  icon?: ReactNode
  title: string
  children?: ReactNode
  action?: ReactNode
}) {
  return (
    <div className="empty">
      <div className="empty-icon">{icon ?? <NotebookPen />}</div>
      <strong>{title}</strong>
      {children && <p>{children}</p>}
      {action}
    </div>
  )
}

export function CourseIcon({ plan }: { plan: Plan }) {
  const name = plan.subjects[0]?.name ?? plan.title
  const Icon =
    plan.subjects.length > 1
      ? BookOpenText
      : /数学|高数|微积分|微分|代数|概率|几何|统计/.test(name)
        ? Sigma
        : /数据结构|算法|网络|计算机|离散/.test(name)
          ? Network
          : /英语|语文|法语|日语|外语|语言学|翻译|四级|六级|english/i.test(name)
            ? Languages
            : /python|程序|java|c语言|c\+\+/i.test(name)
              ? Code2
              : /物理|化学|力学|电子|生物|医学/.test(name)
                ? Atom
                : /金融|经济|会计/.test(name)
                  ? FunctionSquare
                  : BookOpenText
  return (
    <span className={`course-icon tone-${plan.color}`}>
      <Icon size={25} strokeWidth={2.1} />
    </span>
  )
}
export function TypeIcon({ format }: { format: string }) {
  const groups: [string[], string, string][] = [
    [['pdf'], 'PDF', 'red'],
    [['doc', 'docm', 'docx', 'odt', 'rtf'], 'W', 'blue'],
    [['ppt', 'pptx', 'pptm', 'odp'], 'P', 'orange'],
    [['xls', 'xlsx', 'xlsm', 'csv', 'ods'], 'X', 'green'],
    [['txt', 'md', 'tex', 'json', 'srt'], 'TXT', 'slate'],
  ]
  const group = groups.find(([list]) => list.includes(format))
  if (group) {
    const [, name, color] = group
    return (
      <span aria-hidden className={`file-icon file-${color}${name.length > 1 ? ' file-long' : ''}`}>
        <svg viewBox="0 0 32 38" fill="none">
          <path d="M3 5a4 4 0 0 1 4-4h12l10 10v22a4 4 0 0 1-4 4H7a4 4 0 0 1-4-4Z" fill="currentColor" />
          <path d="M19 1v6a4 4 0 0 0 4 4h6Z" fill="#fff" opacity=".48" />
        </svg>
        <b>{name}</b>
      </span>
    )
  }
  const Icon = ['jpg', 'jpeg', 'png', 'gif', 'webp', 'bmp', 'tiff'].includes(format)
    ? Image
    : ['mp4', 'mov', 'avi', 'webm', 'mkv'].includes(format)
      ? Video
      : ['mp3', 'aac', 'wav', 'flac', 'm4a'].includes(format)
        ? Music
        : ['zip', 'rar', '7z'].includes(format)
          ? FileArchive
          : File
  return (
    <span className="file-icon generic">
      <Icon size={28} />
    </span>
  )
}
export function Tag({ item }: { item: Material | Task }) {
  const { plans } = useStudy()
  const plan = owner(plans, item)
  return (
    <span title={plan?.title} className={`tag tone-${plan?.color ?? 'gray'}`}>
      {subjectName(plans, item)}
    </span>
  )
}
export function PlanCard({ plan }: { plan: Plan }) {
  const { tasks, materials, today, go } = useStudy()
  const days = daysUntil(plan.deadline, today)
  const { done, count, percent } = progress(tasks.filter((t) => t.plan_id === plan.id))
  const n = materials.filter((f) => f.plan_id === plan.id).length
  return (
    <button
      type="button"
      className={`card plan-card tone-${plan.color}`}
      onClick={() => go('plan/' + plan.id)}
      aria-label={'打开计划 ' + plan.title}
    >
      <div className="plan-heading">
        <CourseIcon plan={plan} />
        <div className="plan-name">
          <h3 title={plan.title}>{plan.title}</h3>
          <span>{shortDate(plan.deadline)} 截止</span>
        </div>
        <span className={`countdown ${days <= 7 && days >= 0 ? 'soon' : ''}`}>{countdown(days)}</span>
      </div>
      <div className="plan-progress">
        <span>复习进度</span>
        <b>{percent}%</b>
      </div>
      <div className="progress">
        <div style={{ width: percent + '%' }} />
      </div>
      <div className="plan-stats">
        <span>
          <FolderClosed />
          {n} 份资料
        </span>
        <span>
          <ListChecks />
          {count ? `${done}/${count} 项任务` : '待生成日程'}
        </span>
      </div>
    </button>
  )
}

export function TaskRow({ task, compact = false }: { task: Task; compact?: boolean }) {
  const { open, toggle } = useStudy()
  const [busy, setBusy] = useState(false)
  return (
    <div className={`task-row ${task.done ? 'done' : ''} ${compact ? 'compact' : ''}`}>
      <button
        type="button"
        className="check"
        role="checkbox"
        aria-checked={!!task.done}
        aria-label={task.title}
        disabled={busy}
        onClick={async () => {
          setBusy(true)
          await toggle(task)
          setBusy(false)
        }}
      >
        {!!task.done && <Check size={13} strokeWidth={3} />}
      </button>
      <button className="task-link" type="button" onClick={() => open({ kind: 'task', id: task.id })}>
        <span className="task-title" title={task.title}>
          {task.title}
        </span>
        <Tag item={task} />
        <span className="duration">
          <Clock3 size={14} />
          {task.minutes} 分钟
        </span>
      </button>
    </div>
  )
}

export function PlanGrid({ plans }: { plans: Plan[] }) {
  return plans.length ? (
    <div className="plan-grid">
      {plans.map((p) => (
        <PlanCard key={p.id} plan={p} />
      ))}
    </div>
  ) : (
    <div className="card">
      <Empty icon={<CalendarDays />} title="创建第一份复习计划">
        填好科目和截止日期，已有资料也会自动归类。
      </Empty>
    </div>
  )
}

export function More({ children, onClick }: { children: ReactNode; onClick: () => void }) {
  return (
    <button type="button" className="more" onClick={onClick}>
      {children}
      <ChevronRight size={15} />
    </button>
  )
}
