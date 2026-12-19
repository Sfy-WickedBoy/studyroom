import { useCallback, useEffect, useRef, useState } from 'react'
import {
  Bell,
  BookOpen,
  CalendarDays,
  CheckCircle2,
  ChevronRight,
  CircleAlert,
  CloudUpload,
  FolderClosed,
  LayoutDashboard,
  Menu,
  MessagesSquare,
  NotebookPen,
  NotebookTabs,
  Plus,
  RotateCcw,
  Search,
  SlidersHorizontal,
  Sparkles,
  UserRound,
  X,
} from 'lucide-react'
import {
  accountChannel,
  api,
  bindAccount,
  Context,
  daysUntil,
  errorText,
  useStudy,
  type AI,
  type ModalState,
  type Task,
  type Workspace,
} from './data'
import { Calendar } from './Calendar'
import { FocusBar } from './Focus'
import { Materials } from './Materials'
import { Overview, Plans } from './Overview'
import { PlanDetail } from './PlanDetail'
import { Reviews } from './Reviews'
import { Dialogs } from './dialogs'
import { Spinner } from './ui'

const nav = [
  { id: 'overview', name: '复习总览', icon: LayoutDashboard },
  { id: 'plans', name: '复习计划', icon: NotebookTabs },
  { id: 'materials', name: '资料库', icon: FolderClosed },
  { id: 'calendar', name: '复习日历', icon: CalendarDays },
  { id: 'reviews', name: '错题本', icon: NotebookPen },
]
function getPage() {
  return location.hash.slice(1) || 'overview'
}

function Sidebar({ hide }: { hide: () => void }) {
  const { page, user, plans, materials, open, go, ai, review_summary } = useStudy()
  const section = page.startsWith('plan/') ? 'plans' : page.split('/')[0]
  const count = materials.filter((f) => !f.plan_id).length
  const samples = plans.some((p) => p.sample) || materials.some((f) => f.sample)
  return (
    <aside className="sidebar">
      <div className="brand">
        <button onClick={() => go('overview')}>
          <img src="/book.svg" alt="" />
          Studyroom
        </button>
        <button className="icon-button mobile" onClick={hide} aria-label="关闭菜单">
          <X />
        </button>
      </div>
      <nav aria-label="主导航">
        {nav.map(({ id, name, icon: Icon }) => (
          <button
            key={id}
            className={`nav-link ${section === id ? 'selected' : ''}`}
            aria-current={section === id ? 'page' : undefined}
            onClick={() => go(id)}
          >
            <Icon size={20} />
            {name}
            {id === 'materials' && count > 0 && (
              <span className="total" title="待归类">
                {count}
              </span>
            )}
            {id === 'reviews' && review_summary.due > 0 && (
              <span className="total" title="到期错题">
                {review_summary.due}
              </span>
            )}
          </button>
        ))}
        <button className="nav-link" onClick={() => open({ kind: 'tutor' })}>
          <MessagesSquare size={20} />
          资料助教
        </button>
      </nav>
      <div className="shortcut-head">
        我的计划
        <button className="icon-button" aria-label="添加复习计划" onClick={() => open({ kind: 'plan' })}>
          <Plus size={17} />
        </button>
      </div>
      <div className="shortcuts">
        {plans.map((p) => (
          <button
            key={p.id}
            className={`shortcut ${page === 'plan/' + p.id ? 'selected' : ''}`}
            onClick={() => go('plan/' + p.id)}
            title={p.title}
          >
            <i className={'dot tone-' + p.color} />
            <span>{p.title}</span>
          </button>
        ))}
        {!plans.length && (
          <button className="shortcut muted" onClick={() => open({ kind: 'plan' })}>
            <Plus size={15} />
            选择复习科目
          </button>
        )}
      </div>
      <div className="sidebar-bottom">
        {samples && (
          <button className="nav-link subtle" onClick={() => open({ kind: 'removeExamples' })}>
            <RotateCcw size={18} />
            移除示例
          </button>
        )}
        <button className="nav-link ai-link" onClick={() => open({ kind: 'ai' })}>
          <Sparkles size={19} />
          AI 设置
          {ai ? <i className="configured" title="已配置" /> : <SlidersHorizontal size={15} />}
        </button>
        <button className="profile" onClick={() => open({ kind: user.guest ? 'auth' : 'account' })}>
          <span className="avatar">{user.guest ? <UserRound size={20} /> : Array.from(user.name)[0]}</span>
          <span className="profile-name">
            <strong>{user.guest ? '体验空间' : user.name}</strong>
            <small>{user.guest ? '登录 / 注册' : '我的账号'}</small>
          </span>
          <ChevronRight size={17} />
        </button>
      </div>
    </aside>
  )
}
function Shell({ menu, setMenu }: { menu: boolean; setMenu: (open: boolean) => void }) {
  const { page, plans, today, tasks, materials, open, review_summary } = useStudy()
  const plan = page.startsWith('plan/') ? plans.find((p) => p.id === page.slice(5)) : null
  const section = plan ? 'plan' : page.split('/')[0]
  const title = plan ? '计划详情' : nav.find((n) => n.id === section)?.name || '复习总览'
  const notify =
    review_summary.due > 0 ||
    plans.some((p) => daysUntil(p.deadline, today) <= 7 && p.deadline >= today) ||
    materials.some((f) => !f.plan_id) ||
    tasks.some((t) => !t.done && t.day < today)
  useEffect(() => {
    document.title = `Studyroom · ${plan?.title ?? title}`
  }, [title, plan])
  return (
    <div className={`layout ${menu ? 'menu-open' : ''}`}>
      {menu && <button className="menu-mask" aria-label="收起菜单" onClick={() => setMenu(false)} />}
      <Sidebar hide={() => setMenu(false)} />
      <main>
        <div className="content">
          <header className="topbar">
            <button className="icon-button mobile" aria-label="打开菜单" onClick={() => setMenu(true)}>
              <Menu />
            </button>
            <h1>{title}</h1>
            <div className="top-actions">
              <button
                className="top-search"
                aria-label="搜索计划、资料和任务"
                onClick={() => open({ kind: 'search' })}
              >
                <Search size={17} />
                <span>搜索计划、资料...</span>
                <kbd>Ctrl K</kbd>
              </button>
              <button
                className="bell icon-button"
                aria-label="提醒"
                onClick={() => open({ kind: 'notifications' })}
              >
                <Bell size={20} />
                {notify && <i />}
              </button>
              <button className="primary button upload-trigger" onClick={() => open({ kind: 'upload' })}>
                <CloudUpload size={18} />
                上传资料
              </button>
            </div>
          </header>
          {plan ? (
            <PlanDetail
              key={[
                plan.id,
                ...plan.subjects.map((s) => s.id),
                tasks.findLast((t) => t.plan_id === plan.id)?.id ?? 'new',
              ].join(':')}
              plan={plan}
            />
          ) : section === 'plans' ? (
            <Plans />
          ) : section === 'materials' ? (
            <Materials />
          ) : section === 'calendar' ? (
            <Calendar />
          ) : section === 'reviews' ? (
            <Reviews />
          ) : (
            <Overview />
          )}
        </div>
      </main>
      <FocusBar />
    </div>
  )
}

export function App() {
  const [data, setData] = useState<Workspace>()
  const [failed, fail] = useState('')
  const [page, setPage] = useState(getPage)
  const [menu, setMenu] = useState(false)
  const [modals, show] = useState<ModalState[]>([])
  const [toast, setToast] = useState<{ text: string; error?: boolean }>()
  const [ai, configure] = useState<AI | null>(null)
  const [dragging, setDragging] = useState(false)
  const active = useRef('')
  const serial = useRef(0)
  const refresh = useCallback(async () => {
    const rank = ++serial.current
    const next = await api<Workspace>('/bootstrap', 'POST')
    if (rank === serial.current) {
      if (active.current && active.current !== next.user.id) {
        configure(null)
        show([])
        setMenu(false)
      }
      active.current = next.user.id
      bindAccount(next.user.id)
      setData(next)
      fail('')
    }
    return next
  }, [])
  const open = useCallback((dialog: ModalState) => {
    setMenu(false)
    show((all) => [...all, dialog])
  }, [])
  const close = useCallback(() => show((all) => all.slice(0, -1)), [])
  const message = useCallback((text: string, error?: boolean) => setToast({ text, error }), [])
  const go = useCallback((id: string) => {
    setMenu(false)
    show([])
    if (getPage() !== id) location.hash = id
    setPage(id)
    window.scrollTo({ top: 0 })
  }, [])
  const toggle = useCallback(
    async (task: Task) => {
      try {
        await api('/tasks/' + task.id, 'PATCH', { done: !task.done })
        await refresh()
        message(task.done ? '任务已恢复' : '任务完成，继续加油！')
        return true
      } catch (error) {
        message(errorText(error), true)
        return false
      }
    },
    [message, refresh],
  )
  useEffect(() => {
    void refresh().catch((err) => fail(errorText(err)))
  }, [refresh])
  useEffect(() => {
    const sync = () => window.location.reload()
    accountChannel?.addEventListener('message', sync)
    return () => accountChannel?.removeEventListener('message', sync)
  }, [])
  useEffect(() => {
    const change = () => {
      setPage(getPage())
      show([])
      setMenu(false)
      window.scrollTo({ top: 0 })
    }
    const key = (event: KeyboardEvent) => {
      if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === 'k') {
        event.preventDefault()
        if (!modals.length) open({ kind: 'search' })
      }
      if (event.key === 'Escape') setMenu(false)
    }
    const drag = (e: DragEvent) => {
      if (e.dataTransfer?.types.includes('Files')) {
        e.preventDefault()
        if (!modals.length) setDragging(true)
      }
    }
    const leave = (e: DragEvent) => {
      if (!e.relatedTarget) setDragging(false)
    }
    const drop = (e: DragEvent) => {
      e.preventDefault()
      setDragging(false)
      if (!modals.length && e.dataTransfer?.files.length)
        open({ kind: 'upload', files: [...e.dataTransfer.files] })
    }
    window.addEventListener('hashchange', change)
    window.addEventListener('keydown', key)
    window.addEventListener('dragover', drag)
    window.addEventListener('dragleave', leave)
    window.addEventListener('drop', drop)
    return () => {
      window.removeEventListener('hashchange', change)
      window.removeEventListener('keydown', key)
      window.removeEventListener('dragover', drag)
      window.removeEventListener('dragleave', leave)
      window.removeEventListener('drop', drop)
    }
  }, [modals.length, open])
  useEffect(() => {
    if (!toast) return
    const t = window.setTimeout(() => setToast(undefined), 3400)
    return () => clearTimeout(t)
  }, [toast])
  useEffect(() => {
    // One timer for the sidebar, the dashboard, the bell and the review list.
    // The existing date check below reloads longer intervals each day.
    const delay = data?.review_due_in_ms
    if (delay == null || delay > 86400000) return
    let active = true
    const update = () => {
      void refresh().catch(() => {
        if (active) timer = window.setTimeout(update, 60000)
      })
    }
    let timer = window.setTimeout(update, delay + 100)
    return () => {
      active = false
      window.clearTimeout(timer)
    }
  }, [data, refresh])
  useEffect(() => {
    if (!data) return
    const checkDate = () => {
      const local = new Intl.DateTimeFormat('sv-SE', { timeZone: 'Asia/Shanghai' }).format(new Date())
      if (local !== data.today && !modals.length) void refresh().catch(() => {})
    }
    const id = window.setInterval(checkDate, 60000)
    return () => clearInterval(id)
  }, [data, modals.length, refresh])
  if (!data)
    return (
      <div className="splash">
        <BookOpen size={42} />
        <h1>Studyroom</h1>
        {failed ? (
          <>
            <p>{failed}</p>
            <button className="button primary" onClick={() => window.location.reload()}>
              重新连接
            </button>
          </>
        ) : (
          <Spinner />
        )}
      </div>
    )
  const value = { ...data, page, open, close, go, refresh, message, toggle, ai, configure }
  return (
    <Context.Provider value={value}>
      <Shell key={data.user.id} menu={menu} setMenu={setMenu} />
      <Dialogs modals={modals} />
      {dragging && (
        <div className="drag-overlay">
          <CloudUpload size={50} />
          <b>松开即可上传并自动归类</b>
        </div>
      )}
      {toast && (
        <div role="status" className={`toast ${toast.error ? 'bad' : ''}`}>
          {toast.error ? <CircleAlert /> : <CheckCircle2 />}
          {toast.text}
        </div>
      )}
    </Context.Provider>
  )
}
