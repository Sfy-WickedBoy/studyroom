import { useEffect, useMemo, useSyncExternalStore } from 'react'
import { BellRing, ChevronRight, Clock3, Pause, Play, RotateCcw } from 'lucide-react'
import { useStudy, type Task } from './data'
import './calendar-tools.css'

type Timer = { taskId: string; end: number; left: number }
const timers = new Map<string, Timer | null>()
const listeners = new Set<() => void>()

function subscribe(listener: () => void) {
  listeners.add(listener)
  return () => listeners.delete(listener)
}

function read(key: string) {
  if (!timers.has(key)) {
    let timer: Timer | null = null
    try {
      const data = JSON.parse(sessionStorage.getItem(key) || 'null')
      if (
        typeof data?.taskId === 'string' &&
        Number.isSafeInteger(data.end) &&
        data.end >= 0 &&
        Number.isSafeInteger(data.left) &&
        data.left >= 0
      ) {
        const { taskId, end, left } = data
        timer = { taskId, end, left: end ? Math.max(0, end - Date.now()) : left }
      }
    } catch {
      // Storage may be unavailable in a private browser session.
    }
    timers.set(key, timer)
  }
  return timers.get(key) ?? null
}

function update(key: string, timer: Timer | null, persist = true) {
  timers.set(key, timer)
  if (persist) {
    try {
      if (timer) sessionStorage.setItem(key, JSON.stringify(timer))
      else sessionStorage.removeItem(key)
    } catch {
      // The in-memory timer still works across dialogs and routes.
    }
  }
  listeners.forEach((listener) => listener())
}

function useFocus() {
  const { user, tasks } = useStudy()
  const key = 'studyroom:focus:' + user.id
  const timer = useSyncExternalStore(subscribe, () => read(key))
  const taskId = timer?.taskId
  const task = useMemo(
    () => (taskId ? tasks.find((t) => t.id === taskId && !t.done) : undefined),
    [tasks, taskId],
  )
  return { key, timer, task }
}

function clockText(ms: number) {
  const seconds = Math.ceil(ms / 1000)
  return String(Math.floor(seconds / 60)).padStart(2, '0') + ':' + String(seconds % 60).padStart(2, '0')
}

export function FocusBar() {
  const { open, message } = useStudy()
  const { key, timer, task } = useFocus()
  const end = timer?.end
  const taskId = timer?.taskId
  useEffect(() => {
    if (!taskId) return
    if (!task) {
      update(key, null)
      return
    }
    if (!end) return
    // One clock for the whole tab. Only user actions and expiry write to storage.
    let timeout: number
    const tick = () => {
      clearTimeout(timeout)
      const current = read(key)
      if (current?.taskId !== taskId || current.end !== end) return
      const left = Math.max(0, end - Date.now())
      if (!left) {
        update(key, { taskId, end: 0, left: 0 })
        message('本轮计时结束，回到任务确认是否完成')
        return
      }
      update(key, { taskId, end, left }, false)
      timeout = window.setTimeout(tick, left % 1000 || 1000)
    }
    tick()
    document.addEventListener('visibilitychange', tick)
    window.addEventListener('pageshow', tick)
    return () => {
      clearTimeout(timeout)
      document.removeEventListener('visibilitychange', tick)
      window.removeEventListener('pageshow', tick)
    }
  }, [key, task, taskId, end, message])

  if (!timer || !task) return null
  const Icon = !timer.left ? BellRing : end ? Clock3 : Pause
  return (
    <div className="study-focus-space">
      <button
        className="study-focus-bar"
        onClick={() => open({ kind: 'task', id: task.id })}
        title={task.title}
      >
        <Icon size={18} />
        <span>
          <strong aria-live="polite">{!timer.left ? '本轮计时结束' : end ? '专注中' : '已暂停'}</strong>
          <span className="ellipsis">返回任务 · {task.title}</span>
        </span>
        <b>{clockText(timer.left)}</b>
        <ChevronRight size={16} />
      </button>
    </div>
  )
}

export function FocusTimer({ task }: { task: Task }) {
  const { key, timer, task: active } = useFocus()
  const current = active?.id === task.id ? timer : null
  const left = current?.left ?? task.minutes * 60000
  const switching = active && !current && !!timer?.left
  let action = switching ? '切换计时' : '开始计时'
  if (current) action = current.end ? '暂停' : left ? '继续' : '重新计时'
  const toggle = () => {
    if (current?.end) {
      update(key, { taskId: task.id, end: 0, left: Math.max(0, current.end - Date.now()) })
    } else {
      const duration = left || task.minutes * 60000
      update(key, { taskId: task.id, end: Date.now() + duration, left: duration })
    }
  }
  return (
    <div className="study-focus-controls">
      <div className="timer">
        <div>
          <span role="status">
            <Clock3 size={15} />
            {!left ? '本轮计时结束' : current && !current.end ? '已暂停' : '专注计时'}
          </span>
          <strong role="timer">{clockText(left)}</strong>
        </div>
        <button
          className="icon-button"
          aria-label="重置计时"
          title="重置计时"
          disabled={!current}
          onClick={() => update(key, null)}
        >
          <RotateCcw size={18} />
        </button>
        <button className="button secondary" onClick={toggle}>
          {current?.end ? <Pause /> : <Play />}
          {action}
        </button>
      </div>
      {switching && <p className="helper">切换计时将重置「{active.title}」的专注进度。</p>}
    </div>
  )
}
