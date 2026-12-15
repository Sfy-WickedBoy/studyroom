# Studyroom 服务器版

## 在已授权的电脑上使用

双击 [连接服务器版.cmd](../连接服务器版.cmd)，浏览器会打开 [服务器工作台](http://localhost:18173/)。首次使用请在左下角注册服务器账号。该账号下的计划、原件和进度保存在服务器上。本机版的账号与资料不会自动迁移。

地址里的 `localhost` 是这台电脑的入口。Windows OpenSSH 只在本机回环地址监听，经过加密连接把流量转发到服务器上的 `127.0.0.1:18173`。在别的电脑上打开同一个链接不会连接到你的服务器。关闭浏览器后隧道会继续运行，双击 [断开服务器版.cmd](../断开服务器版.cmd) 可以结束它。断开不影响远端的服务和数据库。

如果连接中断，先断开再重连。连接脚本使用 PowerShell 7 和 Windows OpenSSH。日志位于 `%LOCALAPPDATA%\Studyroom\tunnel.log`。遇到服务器指纹不匹配，请先通过云控制台核对新指纹，保留严格检查。

## 连接权限

- 项目根目录的 `studyroom.local` 只记录服务器 IPv4 地址、SSH 端口和本机端口，由 Git 忽略。格式为 `{"server":"192.0.2.10","port":22,"localPort":18173}`。文档里的 IP 是示例。
- 本机使用 `%USERPROFILE%\.ssh\studyroom_tunnel_ed25519` 作为专用私钥，`studyroom_known_hosts` 保存已核对的服务器主机公钥。不要将私钥复制进项目、聊天或云盘。换电脑时应为新设备配置独立的密钥对。
- 服务器账号 `studyroom-tunnel` 没有交互式登录权限。公钥文件为 `/etc/ssh/studyroom-tunnel.authorized_keys`。单独的 [SSH 配置](../deploy/ssh-tunnel.conf) 位于 `/etc/ssh/sshd_config.d/80-studyroom.conf`，仅允许转发到 Studyroom。权限语义参见 [OpenSSH 服务器配置](https://man.openbsd.org/sshd_config) 和 [公钥限制选项](https://man.openbsd.org/sshd)。
- 撤销一台电脑的权限时，由服务器管理员移除公钥文件中对应指纹的那一行。已经建立的隧道应同时断开。紧急情况下可用 `loginctl terminate-user studyroom-tunnel` 断开该专用账号的所有会话。其他管理员账号不受该匹配块影响。

## 服务器运行方式

| 项目 | 位置或配置 |
| --- | --- |
| 系统服务 | [studyroom.service](../deploy/studyroom.service)，由 systemd 管理，开机启动，异常退出后重启 |
| 程序 | `/opt/studyroom/current` 链接到独立版本目录，应用进程只读 |
| Python 依赖 | `/opt/studyroom/runtimes/`，每个版本内的 `.venv` 指向配套环境 |
| 配置 | `/etc/studyroom/environment`，仅管理员可读写 |
| 数据 | `/var/lib/studyroom/studyroom.sqlite3`，独立于程序版本，使用 SQLite WAL |
| 请求入口 | `127.0.0.1:18173`，单个 Uvicorn 工作进程，未开放公网应用端口 |
| 资源 | 440 MiB 软限制，560 MiB 硬限制，最多使用 1.5 个 CPU 核心 |
| 资料配额 | 访客 100 MiB，注册用户 1024 MiB，最多 500 份个人资料，单文件上限 50 MiB |

服务器一次处理一个上传请求。整页扫描件会分段识别以降低内存占用。重复文件只计一次，超额批次会整体回滚，磁盘剩余不足 1 GiB 时暂停接收新文件。可在配置中调整 `STUDYROOM_GUEST_QUOTA_MIB` 与 `STUDYROOM_QUOTA_MIB`。本机版沿用本机存储策略。

管理员可通过独立的 SSH 会话检查服务。专用转发账号无法运行以下命令。

```bash
systemctl status studyroom --no-pager
systemctl show studyroom -p MemoryCurrent -p MemoryPeak -p NRestarts
curl --fail http://127.0.0.1:18173/api/health
journalctl -u studyroom -n 50 --no-pager
```

### 备份与版本更新

管理员执行 `python3 /opt/studyroom/backup.py`。脚本会通过 SQLite 在线备份接口把已提交的数据写入 `/var/backups/studyroom/`，检查数据库一致性和外键，再生成仅管理员可读的快照。文件名使用 UTC 时间。当前采用手动备份，同盘快照不能防护整盘故障。备份含有学习资料和账号数据，异地存放时应加密。

恢复前先停止 Studyroom，并另存现有数据目录及同名的 WAL 和 SHM 文件。将校验过的快照恢复为 `studyroom.sqlite3`，保留目录所有者及文件权限。不要将旧日志文件与恢复后的数据库混用。启动后检查健康接口、账号和资料。systemd 的动态用户编号可能变化，不要把数字 UID 写死在脚本中。

更新版本时，在项目根目录执行以下命令。

```powershell
npm run check
uv run --frozen python deploy/package.py
```

打包脚本重新构建前端，把运行所需的代码、示例资料、带哈希的依赖清单和服务定义写入 `tmp/release/`。上传至服务器独立暂存目录后核对 SHA-256。用全新的版本目录解压，按清单创建或复用 Python 3.12 虚拟环境。安装时使用 `python -m pip install --only-binary=:all: --require-hashes --no-deps -r requirements.txt` 并运行 `python -m pip check`。Ubuntu 还需具备 Python venv、libGL、GLib 和 libgomp。

先用临时数据目录验证新版本，备份现有数据库，再切换 `current` 的链接并重启 Studyroom。如果服务定义有变化，先核对新版、安装到 `/etc/systemd/system/studyroom.service` 并执行 `systemctl daemon-reload`。启动失败时切回上一个可用版本，涉及数据库结构变化时先核对兼容性。

## 域名获批之后

公网入口按需单独启用。备案审核期间只通过 SSH 隧道使用，Nginx 的两个预备文件保存在 `/etc/nginx/sites-available/`，均未链接到 `sites-enabled/`。首次部署没有替换现有的默认站点。以下步骤只适用于审核通过且域名访问已恢复的情况。

1. 在[阿里云备案管理](https://beian.aliyun.com/order/index.htm)核对目标域名的最终状态、接入商与服务范围，按[备案成功后的说明](https://help.aliyun.com/zh/icp-filing/basic-icp-service/getting-started/quick-start-for-icp-filing-for-personal-websites)补充实际备案号与相关链接。检查 DNS、域名访问状态和云安全组的 80、443 端口。应用端口 18173 继续只监听回环地址。
2. 按站点的实际域名核对 [HTTP 验证配置](../deploy/nginx-challenge.conf)与 [HTTPS 配置](../deploy/nginx.conf)。服务器预备文件已经写入目标主域名。先启用 `studyroom-challenge`，准备 `/var/www/studyroom-acme/.well-known/acme-challenge/`，执行 `nginx -t` 并平滑重载。确认外部能够读取测试验证文件。
3. 使用 [Certbot 的 webroot 模式](https://eff-certbot.readthedocs.io/en/latest/using.html#webroot)或已有的可信证书，核对完整证书链及私钥路径。配置续期和续期后重载 Nginx，检查自动续期演练结果。
4. 在 `/etc/studyroom/environment` 中将 `STUDYROOM_PROXY` 改为 `--proxy-headers`，将 `FORWARDED_ALLOW_IPS` 设为 `127.0.0.1`，核对 `STUDYROOM_HOSTS`，再重启 Studyroom。切换 Nginx 的启用链接至 `studyroom`，避免两份站点配置同时生效。仅在 `nginx -t` 通过后平滑重载。
5. 使用外部网络验证 HTTPS 证书、HTTP 跳转、登录 Cookie 的 Secure 属性、资料上传下载及账号隔离。域名切换后请用已有服务器账号重新登录。访客空间绑定原浏览器入口，切换域名前请先把需保留的访客资料转成注册账号。

预备配置包含[请求频率限制](https://nginx.org/en/docs/http/ngx_http_limit_req_module.html)。当前服务适合个人及小规模试用。扩大用户范围前，需要按实际并发量复核内存与带宽、注册与访客管理、文档解析隔离、日志监控、备份保留与删除策略。
