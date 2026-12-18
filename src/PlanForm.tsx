import { useRef, useState, type FormEvent } from 'react'
import {
  ArrowRight,
  Atom,
  BookOpenText,
  Brain,
  ChartNoAxesColumn,
  Check,
  Code2,
  Cpu,
  Database,
  Dna,
  FlaskConical,
  Globe,
  Grid2X2,
  Languages,
  Landmark,
  Monitor,
  Network,
  RefreshCw,
  Scale,
  Sigma,
  Trash2,
  TrendingUp,
  X,
} from 'lucide-react'
import { addDays, api, colors, errorText, useStudy, type Color, type Plan } from './data'
import { Modal, Spinner, Status } from './ui'

const suggestions = [
  ['高等数学', Sigma, 'blue'],
  ['大学英语', Languages, 'orange'],
  ['线性代数', Grid2X2, 'violet'],
  ['数据结构', Network, 'green'],
  ['大学物理', Atom, 'cyan'],
  ['概率论', ChartNoAxesColumn, 'pink'],
  ['计算机网络', Globe, 'violet'],
  ['操作系统', Monitor, 'blue'],
  ['C语言', Code2, 'green'],
  ['微观经济学', TrendingUp, 'green'],
  ['会计学', Landmark, 'blue'],
  ['民法', Scale, 'violet'],
  ['心理学', Brain, 'pink'],
  ['现代汉语', BookOpenText, 'orange'],
  ['生理学', Dna, 'cyan'],
  ['有机化学', FlaskConical, 'green'],
  ['数据库系统', Database, 'blue'],
  ['电路分析', Cpu, 'orange'],
] as const

export function PlanForm({ plan, inline = false }: { plan?: Plan; inline?: boolean }) {
  const { plans, today, close, go, refresh, message } = useStudy()
  const [title, setTitle] = useState(plan?.title ?? '')
  const [subjects, setSubjects] = useState<string[]>(plan?.subjects.map((s) => s.name) ?? [])
  const [offset, setOffset] = useState(0)
  const [combine, setCombine] = useState(false)
  const [value, setValue] = useState('')
  const [deadline, setDeadline] = useState(plan?.deadline ?? (inline ? '' : addDays(today, 14)))
  const [minutes, setMinutes] = useState(String(plan?.daily_minutes ?? 90))
  const [color, setColor] = useState<Color>(plan?.color ?? (Object.keys(colors)[plans.length % 6] as Color))
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const [remove, askRemove] = useState(false)
  const field = useRef<HTMLInputElement>(null)
  const collect = () => [
    ...new Set([
      ...subjects,
      ...value
        .split(/[、,，;；\n]+/)
        .map((s) => s.trim())
        .filter(Boolean),
    ]),
  ]
  const add = () => {
    setError('')
    setSubjects(collect())
    setValue('')
    field.current?.focus()
  }
  const save = async (event: FormEvent) => {
    event.preventDefault()
    setError('')
    const names = collect()
    if (!remove && (!names.length || names.length > 20)) {
      setError('请填写 1 至 20 门复习科目')
      field.current?.focus()
      return
    }
    setBusy(true)
    try {
      if (remove && plan) {
        await api('/plans/' + plan.id, 'DELETE')
        await refresh()
        go('plans')
        message('计划已删除，原有资料已保留并重新归类')
        return
      }
      const data = await api<{ id: string; ids?: string[]; matched: number }>(
        plan ? '/plans/' + plan.id : '/plans',
        plan ? 'PUT' : 'POST',
        { title: title.trim(), subjects: names, deadline, daily_minutes: Number(minutes), color, combine },
      )
      await refresh()
      if (data.ids && data.ids.length > 1) {
        go('plans')
        message('已分别创建 ' + data.ids.length + ' 份复习计划')
        return
      }
      go('plan/' + data.id)
      message(
        (plan ? '已更新计划' : '已创建计划') + (data.matched ? `，重新归类了 ${data.matched} 份资料` : ''),
      )
    } catch (err) {
      setError(errorText(err))
    } finally {
      setBusy(false)
    }
  }

  const inputId = inline ? 'first-course-input' : 'course-input'
  const count = collect().length
  const separate = !plan && count > 1 && !combine
  const toggle = (name: string) => {
    setError('')
    setSubjects(subjects.includes(name) ? subjects.filter((s) => s !== name) : [...subjects, name])
  }
  const choices = (
    <div className="field subject-picker">
      <div className="picker-heading">
        <label htmlFor={inputId}>{inline ? '选择复习科目' : '复习科目'}</label>
        <span aria-live="polite">{subjects.length ? '已选 ' + subjects.length + ' 门' : '可多选'}</span>
        <button
          className="link-button"
          type="button"
          onClick={() => setOffset((offset + 9) % suggestions.length)}
        >
          <RefreshCw size={14} />
          换一组
        </button>
      </div>
      <div className="suggestions">
        {suggestions.slice(offset, offset + 9).map(([name, Icon, tone]) => {
          const selected = subjects.includes(name)
          return (
            <button type="button" key={name} aria-pressed={selected} onClick={() => toggle(name)}>
              {inline && (
                <span className={'course-icon tone-' + tone}>
                  <Icon size={19} />
                </span>
              )}
              {name}
              {selected && <Check className="suggestion-check" size={14} strokeWidth={3} />}
            </button>
          )
        })}
      </div>
      <div className="subject-entry" onClick={() => field.current?.focus()}>
        {subjects.map((s) => (
          <span className="course-chip" key={s}>
            {s}
            <button type="button" aria-label={'移除' + s} onClick={() => toggle(s)}>
              <X size={14} />
            </button>
          </span>
        ))}
        <input
          id={inputId}
          ref={field}
          placeholder={subjects.length ? '继续添加…' : '输入其他科目，如材料力学'}
          value={value}
          onChange={(e) => setValue(e.target.value)}
          onKeyDown={(e) => {
            if (e.nativeEvent.isComposing) return
            if (['Enter', ',', '，', '、'].includes(e.key)) {
              e.preventDefault()
              add()
            }
            if (e.key === 'Backspace' && !value) setSubjects(subjects.slice(0, -1))
          }}
        />
        {value.trim() && (
          <button type="button" className="link-button" onClick={add}>
            添加
          </button>
        )}
      </div>

      <small>按回车添加自定义科目，多个科目可以用逗号隔开。</small>
      {!plan && count > 1 && (
        <>
          <label className="checkbox">
            <input type="checkbox" checked={combine} onChange={(e) => setCombine(e.target.checked)} />
            合并为一份计划
          </label>
          <Status>
            {separate
              ? '将创建 ' +
                count +
                ' 份独立计划，每科每天 ' +
                (Number(minutes) || 0) +
                ' 分钟，合计 ' +
                Number(minutes) * count +
                ' 分钟。创建后可分别修改截止日期。'
              : '所有科目共用一份计划和每天的复习时间。'}
          </Status>
        </>
      )}
    </div>
  )
  const titleInput = (
    <label className="field">
      <span>
        {separate ? '名称前缀' : '计划名称'}{' '}
        <small>{separate ? '选填，后面会加上科目名' : '选填，默认使用科目名'}</small>
      </span>
      <input
        maxLength={60}
        value={title}
        onChange={(e) => setTitle(e.target.value)}
        placeholder="例如 大二上学期期末复习"
      />
    </label>
  )
  const timeInputs = (
    <div className={inline ? 'plan-time' : 'form-line'}>
      <label className="field">
        截止日期
        <input
          type="date"
          required
          value={deadline}
          min={today}
          max={addDays(today, 365)}
          onChange={(e) => setDeadline(e.target.value)}
        />
      </label>
      {inline && (
        <div className="quick-dates">
          {[7, 14, 30].map((days) => (
            <button
              type="button"
              key={days}
              aria-pressed={deadline === addDays(today, days)}
              onClick={() => setDeadline(addDays(today, days))}
            >
              {days} 天后
            </button>
          ))}
        </div>
      )}
      <label className="field">
        {separate ? '每科每天时长（分钟）' : '每天复习时长（分钟）'}
        <input
          type="number"
          required
          min={15}
          max={480}
          value={minutes}
          onChange={(e) => setMinutes(e.target.value)}
        />
      </label>
    </div>
  )
  if (inline)
    return (
      <section className="first-plan">
        <h2>创建第一份复习计划</h2>
        <form className="card plan-builder" onSubmit={save}>
          {choices}
          <div className="first-settings">
            {timeInputs}
            {titleInput}
            {error && <Status error>{error}</Status>}
            <button className="button primary" disabled={busy}>
              {busy ? <Spinner /> : <ArrowRight size={17} />}创建计划
            </button>
          </div>
        </form>
      </section>
    )
  return (
    <Modal title={remove ? '删除复习计划' : plan ? '编辑复习计划' : '新建复习计划'} busy={busy}>
      <form onSubmit={save}>
        <div className="modal-body">
          {remove ? (
            <Status error>
              删除「{plan?.title}」会移除该计划的日程与打卡记录。资料原件保留，系统会尝试重新归类。
            </Status>
          ) : (
            <>
              {titleInput}
              {choices}
              {timeInputs}
              <div className="field">
                <span>计划颜色</span>
                <div className="swatches">
                  {(Object.keys(colors) as Color[]).map((c) => (
                    <button
                      type="button"
                      key={c}
                      className={`swatch tone-${c}`}
                      aria-label={colors[c]}
                      aria-pressed={c === color}
                      onClick={() => setColor(c)}
                    >
                      {c === color && <Check size={16} strokeWidth={3} />}
                    </button>
                  ))}
                </div>
              </div>

              {plan?.sample ? (
                <Status>
                  保存后会将这门示例课转为个人计划，从零开始记录进度。示例资料和任务会移出计划。
                </Status>
              ) : plan?.source ? (
                <Status>
                  修改科目、截止日期或每日时长后，未完成的日程会清除，已完成的记录会保留。保存后可重新规划。
                </Status>
              ) : (
                <Status>保存后，系统会分析资料库并把匹配的文件自动归入对应科目。</Status>
              )}
            </>
          )}
          {error && <Status error>{error}</Status>}
        </div>
        <footer className="modal-actions">
          {plan && !remove && (
            <button
              type="button"
              className="text-button text-red left"
              disabled={busy}
              onClick={() => {
                setError('')
                askRemove(true)
              }}
            >
              <Trash2 size={16} />
              删除计划
            </button>
          )}
          <button
            type="button"
            className="button secondary"
            onClick={() => (remove ? askRemove(false) : close())}
            disabled={busy}
          >
            取消
          </button>
          <button className={`button ${remove ? 'danger' : 'primary'}`} disabled={busy}>
            {busy && <Spinner />}
            {remove ? '确认删除' : plan ? '保存修改' : '创建计划'}
          </button>
        </footer>
      </form>
    </Modal>
  )
}
