import { createContext, useContext, useEffect, useState } from 'react'

export type Color = 'blue' | 'green' | 'orange' | 'violet' | 'pink' | 'cyan'
export const colors: Record<Color, string> = {
  blue: '蓝色',
  green: '绿色',
  orange: '橙色',
  violet: '紫色',
  pink: '粉色',
  cyan: '青色',
}
export type Subject = { id: string; name: string }
export type Plan = {
  id: string
  title: string
  deadline: string
  daily_minutes: number
  color: Color
  sample: number
  subjects: Subject[]
  source: 'local' | 'ai' | null
  summary: string
  changed: number
}
export type Task = {
  id: string
  title: string
  detail: string
  day: string
  minutes: number
  done: number
  subject_id: string | null
  material_id: string | null
  plan_id: string
}
export type Material = {
  id: string
  name: string
  format: string
  size: number
  status: 'text' | 'ocr' | 'filename'
  chars: number
  note: string
  reason: string
  manual: number
  sample: number
  subject_id: string | null
  plan_id: string | null
  created_at: number
}
export type Provider = { id: string; name: string; model: string; url: string }
export type AI = { provider: string; model: string; api_key: string }
export type Workspace = {
  user: { id: string; name: string; guest: number }
  hosted: boolean
  quota_mib?: number
  today: string
  plans: Plan[]
  tasks: Task[]
  materials: Material[]
  providers: Provider[]
  daily_limit: number | null
  review_summary: { total: number; due: number }
  review_due_in_ms: number | null
}
export type Draft = {
  id: string
  tasks: Task[]
  summary: string
  warnings: string[]
  source: 'ai' | 'local'
  used: number
}

export type ReviewSeed = {
  question?: string
  answer?: string
  reason?: string
  material_id?: string | null
  subject_id?: string | null
  quote?: string
  /** Start of the exact quote in extracted text, counted in Unicode code points. */
  offset?: number
}

export type ModalState =
  | { kind: 'plan'; id?: string }
  | { kind: 'upload'; files?: File[] }
  | { kind: 'schedule' | 'task'; id: string }
  | { kind: 'file'; id: string; match?: string; offset?: number }
  | { kind: 'pdf'; id: string; page?: number }
  | { kind: 'review'; seed?: ReviewSeed }
  | { kind: 'balance' }
  | { kind: 'tutor'; id?: string; planId?: string; query?: string }
  | { kind: 'account' | 'ai' | 'search' | 'notifications' | 'removeExamples' }
  | { kind: 'auth'; login?: boolean }

export type Study = Workspace & {
  page: string
  open: (state: ModalState) => void
  close: () => void
  go: (page: string) => void
  refresh: () => Promise<Workspace>
  message: (text: string, error?: boolean) => void
  toggle: (task: Task) => Promise<boolean>
  ai: AI | null
  configure: (settings: AI | null) => void
}
export const Context = createContext<Study | null>(null)
export function useStudy() {
  const value = useContext(Context)
  if (!value) throw new Error('Studyroom 数据未加载')
  return value
}

let account = ''
export const accountChannel = 'BroadcastChannel' in window ? new BroadcastChannel('studyroom-auth') : null
export function bindAccount(id: string) {
  account = id
}

export async function api<T = void>(url: string, method = 'GET', payload?: unknown): Promise<T> {
  const headers: Record<string, string> = { 'X-Studyroom': '1' }
  if (account && url != '/bootstrap') headers['X-Studyroom-User'] = account
  let body: BodyInit | undefined
  if (payload instanceof FormData) body = payload
  else if (payload !== undefined) {
    body = JSON.stringify(payload)
    headers['Content-Type'] = 'application/json'
  }
  let response: Response
  try {
    response = await fetch('/api' + url, { method, headers, body, credentials: 'same-origin' })
  } catch {
    throw new Error('暂时无法连接 Studyroom，请检查网络或稍后重试')
  }
  const result = await response.json().catch(() => null)
  if (response.status === 429 && !result?.detail) throw new Error('请求过于频繁，请稍后重试')
  if (!response.ok) throw new Error(result?.detail || `请求失败（${response.status}）`)
  if (!result) throw new Error('服务返回了无法读取的内容')
  return result as T
}
export function errorText(error: unknown) {
  return error instanceof Error ? error.message : '操作失败，请重试'
}

export function useTextSearch(query: string) {
  const { message, user, materials } = useStudy()
  const [results, setResults] = useState<Record<string, string>>({})
  const [searching, setSearching] = useState(false)
  const text = query.trim().slice(0, 100)
  useEffect(() => {
    setResults({})
    setSearching(!!text)
    if (!text) return
    let active = true
    const debounce = window.setTimeout(() => {
      api<Record<string, string>>('/search', 'POST', { query: text })
        .then((matches) => {
          if (active) setResults(matches)
        })
        .catch((err) => {
          if (active) message(errorText(err), true)
        })
        .finally(() => {
          if (active) setSearching(false)
        })
    }, 180)
    return () => {
      active = false
      window.clearTimeout(debounce)
    }
  }, [text, user.id, materials, message])
  return { results, searching }
}

const dayMs = 86400000
export const toUTC = (value: string) => new Date(value + 'T00:00:00Z')
export const addDays = (value: string, count: number) =>
  new Date(+toUTC(value) + count * dayMs).toISOString().slice(0, 10)
export const daysUntil = (date: string, today: string) => Math.round((+toUTC(date) - +toUTC(today)) / dayMs)
export const shortDate = (value: string) => `${Number(value.slice(5, 7))}月${Number(value.slice(8))}日`
export const fullDate = (value: string) => `${value.slice(0, 4)}年${shortDate(value)}`
export const weekDay = (value: string) => '星期' + '日一二三四五六'[toUTC(value).getUTCDay()]
export const timeText = (min: number) =>
  min >= 60 ? `${Math.floor(min / 60)} 小时${min % 60 ? ' ' + (min % 60) + ' 分钟' : ''}` : `${min} 分钟`
export const countdown = (days: number) =>
  days < 0 ? '已截止' : days === 0 ? '今天截止' : `还剩 ${days} 天`
export const sizeText = (bytes: number) =>
  bytes < 1024
    ? `${bytes} B`
    : bytes < 1048576
      ? `${(bytes / 1024).toFixed(1)} KB`
      : `${(bytes / 1048576).toFixed(1)} MB`
export function ago(seconds: number) {
  const minutes = Math.floor((Date.now() / 1000 - seconds) / 60)
  if (minutes < 1) return '刚刚'
  if (minutes < 60) return `${minutes} 分钟前`
  if (minutes < 1440) return `${Math.floor(minutes / 60)} 小时前`
  return `${Math.floor(minutes / 1440)} 天前`
}
export const progress = (tasks: Task[]) => {
  const done = tasks.filter((t) => t.done).length
  return { done, count: tasks.length, percent: tasks.length ? Math.round((done * 100) / tasks.length) : 0 }
}
export const owner = (plans: Plan[], item: { plan_id: string | null }) =>
  plans.find((p) => p.id === item.plan_id)
export function subjectName(plans: Plan[], item: { plan_id: string | null; subject_id: string | null }) {
  const plan = owner(plans, item)
  return plan?.subjects.find((s) => s.id === item.subject_id)?.name || plan?.title || '待归类'
}
export function byDay(tasks: Task[]) {
  const groups = new Map<string, Task[]>()
  for (const t of tasks) {
    if (!groups.has(t.day)) groups.set(t.day, [])
    groups.get(t.day)!.push(t)
  }
  return [...groups]
}
