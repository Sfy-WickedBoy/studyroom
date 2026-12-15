import { useState, type FormEvent } from 'react'
import { Eye, EyeOff, KeyRound, LockKeyhole, LogOut, Sparkles, Trash2 } from 'lucide-react'
import { accountChannel, api, errorText, useStudy } from './data'
import { Modal, Spinner, Status } from './ui'

function syncOtherTabs() {
  accountChannel?.postMessage('account-changed')
}

export function AuthDialog({ login = false }: { login?: boolean }) {
  const { go, plans, refresh, message, materials, configure, hosted } = useStudy()
  const [signIn, setSignIn] = useState(login)
  const [keep, setKeep] = useState(false)
  const [name, setName] = useState('')
  const [pw, setPw] = useState('')
  const [visible, setVisible] = useState(false)
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const save = async (event: FormEvent) => {
    event.preventDefault()
    setError('')
    setBusy(true)
    try {
      await api('/auth/' + (signIn ? 'login' : 'register'), 'POST', {
        name: name.trim(),
        password: pw,
        keep_examples: keep,
      })
      configure(null)
      await refresh()
      go('overview')
      syncOtherTabs()
      message(signIn ? '登录成功' : '账号已创建，个人计划与资料已保留')
    } catch (err) {
      setError(errorText(err))
    } finally {
      setBusy(false)
    }
  }
  const samples = plans.some((p) => p.sample) || materials.some((f) => f.sample)
  return (
    <Modal
      title={signIn ? '登录 Studyroom' : '创建个人账号'}
      busy={busy}
      subtitle={
        hosted
          ? '账号、资料和学习进度保存在本站服务器。换设备时可登录同一账号。'
          : '使用本机账号，单独保存每位同学的计划、资料与进度。'
      }
    >
      <form onSubmit={save}>
        <div className="modal-body">
          <label className="field">
            用户名
            <input
              required
              minLength={2}
              maxLength={24}
              value={name}
              onChange={(e) => setName(e.target.value)}
              placeholder="2 至 24 个字符"
              autoComplete="username"
            />
          </label>
          <div className="field">
            <label htmlFor="account-password">密码</label>
            <div className="secret">
              <input
                id="account-password"
                type={visible ? 'text' : 'password'}
                minLength={8}
                maxLength={256}
                required
                value={pw}
                onChange={(e) => setPw(e.target.value)}
                placeholder="至少 8 位"
                autoComplete={signIn ? 'current-password' : 'new-password'}
              />
              <button
                type="button"
                aria-label={visible ? '隐藏密码' : '显示密码'}
                className="icon-button"
                onClick={() => setVisible(!visible)}
              >
                {visible ? <EyeOff /> : <Eye />}
              </button>
            </div>
          </div>
          {!signIn && samples && (
            <label className="checkbox">
              <input type="checkbox" checked={keep} onChange={(e) => setKeep(e.target.checked)} />
              保留体验空间的示例计划与资料
            </label>
          )}
          <p className="helper">
            {signIn
              ? '登录后将打开该账号的个人空间。当前体验资料仍保留在本浏览器的访客空间。'
              : '注册将保留你自己创建的计划和上传的资料。请记好密码，当前版本不支持找回。'}
          </p>
          {error && <Status error>{error}</Status>}
        </div>
        <footer className="modal-actions">
          <button
            className="text-button left"
            type="button"
            onClick={() => {
              setSignIn(!signIn)
              setError('')
            }}
          >
            {signIn ? '还没有账号？注册' : '已有账号？登录'}
          </button>
          <button className="button primary" disabled={busy}>
            {busy ? <Spinner /> : <LockKeyhole />}
            {signIn ? '登录' : '注册并进入'}
          </button>
        </footer>
      </form>
    </Modal>
  )
}
export function AccountDialog() {
  const { user, plans, materials, configure, go, refresh, message, hosted } = useStudy()
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const exit = async () => {
    setBusy(true)
    try {
      await api('/auth/logout', 'POST')
      configure(null)
      await refresh()
      go('overview')
      syncOtherTabs()
      message('已退出账号，返回体验空间')
    } catch (err) {
      setError(errorText(err))
    } finally {
      setBusy(false)
    }
  }
  return (
    <Modal title="我的账号" busy={busy}>
      <div className="modal-body">
        <div className="account-card">
          <div className="avatar">{Array.from(user.name)[0]}</div>
          <div>
            <h3>{user.name}</h3>
            <p>
              {plans.length} 个计划 · {materials.length} 份资料
            </p>
          </div>
        </div>
        <Status>
          资料保存在{hosted ? '本站服务器' : '这台电脑的 Studyroom 服务'}
          中。使用其他账号登录时，无法查看你的个人空间。
        </Status>
        {error && <Status error>{error}</Status>}
      </div>
      <footer className="modal-actions">
        <button className="button secondary" disabled={busy} onClick={exit}>
          <LogOut />
          退出登录
        </button>
      </footer>
    </Modal>
  )
}

export function AIDialog() {
  const { ai, providers, configure, close, hosted } = useStudy()
  const [provider, setProvider] = useState(providers.find((p) => p.id === ai?.provider) ?? providers[0])
  const [model, setModel] = useState(ai?.model ?? provider.model)
  const [key, setKey] = useState(ai?.api_key ?? '')
  const [visible, setVisible] = useState(false)
  const [error, setError] = useState('')
  const save = (event: FormEvent) => {
    event.preventDefault()
    if (!/^[!-~]{1,1024}$/.test(key.trim())) return setError('请输入有效的 API Key')
    if (!/^[A-Za-z0-9_/.:+-]{1,120}$/.test(model.trim())) return setError('请核对模型名称')
    configure({ provider: provider.id, model: model.trim(), api_key: key.trim() })
    close()
  }
  return (
    <Modal title="AI 设置" subtitle="为计划生成基于资料正文的个性化复习日程。">
      <form onSubmit={save}>
        <div className="modal-body">
          <label className="field">
            模型服务
            <select
              value={provider.id}
              onChange={(e) => {
                const service = providers.find((p) => p.id === e.target.value)!
                setProvider(service)
                setModel(service.model)
                setKey('')
                setError('')
              }}
            >
              {providers.map((p) => (
                <option value={p.id} key={p.id}>
                  {p.name}
                </option>
              ))}
            </select>
            <small>{provider.url}</small>
          </label>
          <label className="field">
            模型名称
            <input
              type="text"
              autoComplete="off"
              value={model}
              maxLength={120}
              required
              onChange={(e) => setModel(e.target.value)}
            />
          </label>
          <div className="field">
            <label htmlFor="secret-key">API Key</label>
            <div className="secret">
              <input
                type={visible ? 'text' : 'password'}
                autoComplete="off"
                spellCheck={false}
                id="secret-key"
                value={key}
                maxLength={1024}
                placeholder="输入所选服务的密钥"
                required
                onChange={(e) => setKey(e.target.value)}
              />
              <button
                type="button"
                className="icon-button"
                onClick={() => setVisible(!visible)}
                aria-label={visible ? '隐藏密钥' : '显示密钥'}
              >
                {visible ? <EyeOff /> : <Eye />}
              </button>
            </div>
          </div>
          <Status>
            <span className="info-title">
              <KeyRound size={16} />
              仅本次打开页面时有效
            </span>
            刷新页面或退出登录会清除密钥。确认生成 AI 日程时，{hosted ? '本站服务器' : '本机服务'}
            会使用密钥请求所选模型，可能产生费用。密钥不会写入数据库。
          </Status>
          <p className="helper">
            设置后，进入复习计划，点击“生成日程”或“重新规划”，选择“AI 规划”。不配置密钥也可以使用规则排期。
          </p>
          {error && <Status error>{error}</Status>}
        </div>
        <footer className="modal-actions">
          {!!ai && (
            <button
              className="text-button text-red left"
              type="button"
              onClick={() => {
                configure(null)
                close()
              }}
            >
              <Trash2 size={16} />
              清除设置
            </button>
          )}
          <button className="button secondary" type="button" onClick={close}>
            取消
          </button>
          <button className="button primary">
            <Sparkles />
            应用设置
          </button>
        </footer>
      </form>
    </Modal>
  )
}

export function RemoveExamples() {
  const { close, refresh, go, message } = useStudy()
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const remove = async () => {
    setBusy(true)
    try {
      await api('/examples', 'DELETE')
      await refresh()
      go('overview')
      message('示例已移除，个人资料和计划已保留')
    } catch (err) {
      setError(errorText(err))
    } finally {
      setBusy(false)
    }
  }
  return (
    <Modal title="移除示例内容" busy={busy}>
      <div className="modal-body">
        <p className="helper">
          确定移除示例计划、示例资料及相应的任务进度吗？你自己创建的计划和上传的文件都会保留，原本归入示例计划的个人文件将重新分析。
        </p>
        {error && <Status error>{error}</Status>}
      </div>
      <footer className="modal-actions">
        <button className="button secondary" disabled={busy} onClick={close}>
          取消
        </button>
        <button className="button danger" disabled={busy} onClick={remove}>
          {busy && <Spinner />}确认移除
        </button>
      </footer>
    </Modal>
  )
}
