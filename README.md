# MeowAgent

使用 LangChain 和 LangGraph 的多供应商智能体项目，需要 Python 3.13 或更高版本。

现包含独立的 Vue 3 Web 工作台与 FastAPI 后端：账户登录、会话历史、流式回答、工具执行记录和账户设置。

Linux 用户可直接查看 [Linux 启动](#linux-启动)。本机试用选普通模式，需要独立身份服务和 root 审批时选 systemd 守护模式。

## Web 工作台

在项目根目录执行：

```powershell
uv sync --locked
uv run meowagent-user create --username admin
```

命令会以隐藏输入的方式询问密码，至少 12 位；没有默认账户或默认密码。
模型可在登录后按账户添加，也可以通过 [服务器配置](#服务器配置) 为所有账户预设。

构建前端（需要受当前 Vite 支持的 Node.js，推荐 Node 24 LTS）：

```powershell
cd frontend
npm ci
npm run build
cd ..
uv run meowagent-web
```

打开 <http://127.0.0.1:8000>。后端仅监听 `127.0.0.1`，构建后也能直接提供前端文件。
如忘记密码，在本机执行 `uv run meowagent-user reset-password --username admin`。

前端开发时，在项目根目录启动后端，再在 `frontend/` 中运行 `npm run dev`。
访问 Vite 输出的本机地址，`/api` 自动代理到 8000 端口。

生产使用 [Nginx 配置示例](deploy/nginx.conf.example)，前后端同源提供 HTTPS。
在本机 `.env` 配置 `AGENT_ALLOWED_HOSTS=["实际域名"]`、`AGENT_PUBLIC_ORIGIN=https://实际域名`
和 `AGENT_COOKIE_SECURE=true`。Nginx 负责终止 HTTPS、提供静态文件并转发 `/api`。
聊天 SSE 需要关闭缓冲，`/api/events` 需要按配置示例转发 WebSocket Upgrade 头。
数据默认保存在被 Git 忽略的 `.agent-data/` 中，API Key 只在后端环境中加载。

详细模块说明、事件协议和运行边界见 [Web 架构文档](docs/web-architecture.md)。
Web 账户可执行本机工具。普通启动时工具继承后端系统权限。可选的提权启动器提供独立的网页审批。

### 服务器配置

首次部署可将 [.env.example](.env.example) 复制为项目根目录的 `.env`。已有配置时只合并需要的字段。
自动化部署也可以直接向服务进程注入同名环境变量。进程环境变量优先于文件中的值。

1. 在示例中选择一组协议，取消该组的注释，填写 `MEOW_PROTOCOL`、`MEOW_BASE_URL`、`MEOW_MODEL` 和 `MEOW_API_KEY`。
2. 使用供应商接受的模型 ID 或官方滚动别名。以 `@` 开头的本地别名仅用于网页添加的供应商。
3. 启动或重启后端，在「设置与工具 → API 供应商」确认「服务器配置」及模型名称。此项供 CLI 和所有 Web 账户共享，调用费用由该密钥承担。

**网页不能编辑或删除服务器配置。** 部署管理员可修改环境变量后重启服务。网页添加的个人供应商独立保存，
编辑或删除它们不会改写 `.env`。升级或重新部署时请保留环境变量，并持久化 `AGENT_DATA_DIR` 目录。
不要将真实密钥写入示例文件或提交到 Git。

### 供应商与模型

登录后打开「设置与工具 → API 供应商 → 添加供应商」，可使用 OpenAI、Anthropic、DeepSeek 预设或自定义基础地址。
支持 Responses、Chat Completions 和 Anthropic Messages。填入 API Key 后点击「获取模型并保存」。
请使用供应商的 API 密钥。OpenAI 兼容地址通常以 `/v1` 结尾，Anthropic 地址不需要附加 `/v1/messages`。
远程服务使用 HTTPS，本地开发可使用 localhost 或 127.0.0.1 的 HTTP 地址。

模型列表不可用时可手动填写 ID，每行一个。仅手动保存不会验证模型能否对话或调用工具。
密钥被拒绝时请先核对凭据。在设置中可编辑供应商、刷新模型列表或删除连接。环境变量提供的服务器配置只读。发送键旁的选择器用于切换模型。
密钥按账户加密存储，解密文件为数据目录中的 `providers.key`。请保护整个数据目录并妥善备份。
本机工具仍以服务进程权限运行，账户应仅提供给可信用户。

- `chat-latest`、`deepseek-flash` 由供应商维护。以 `@` 开头的选项由本地按同系列版本号解析，发起任务时若目录已超过 24 小时会尝试刷新，获取失败时继续用缓存。请在供应商定价页确认价格。
- 选择具体模型 ID 可避免本地自动升级。切换模型从下一次发送生效，当前会话历史及工具结果会交给所选供应商，切换前请确认数据范围。
- 思考面板默认关闭多智能体。开启后所有子智能体沿用本轮模型及同一个子档位，主档调低时子档自动下调。模型无已知档位时使用自动模式。
- 「本轮共享预算」默认最多 100 次模型调用、8 个子智能体。Token 阈值可选，按已返回的用量检查，超出时停止后续模型调用。并发请求和未上报的消耗可能导致实际用量超出阈值，这不是费用硬上限。
- 浏览器关闭后，已接收的任务继续在后端执行。停止后端进程会中断运行。后台定时任务沿用该会话最近一次提交的配置。

### 原生工具按需加载

在「设置与工具 → API 供应商」添加或编辑连接时，Responses 和 Anthropic Messages 可单独开启「原生工具按需加载」。默认关闭。确认弹窗中的要求后保存，设置对该连接下的所有模型生效。更换协议或基础地址后需要重新确认。服务器部署可设置 `MEOW_NATIVE_TOOL_SEARCH=true`。

开启前请确认供应商和所用模型支持 `defer_loading`，以及 Responses 托管的 `tool_search` 或 Anthropic 服务端 BM25 工具搜索。目录查询、文件查找、文本搜索、文件读写与编辑、Shell 常驻，其他可用工具交给服务端按需加载。请求仍会携带这些工具的定义。若供应商拒绝或忽略参数，请关闭开关。MeowAgent 不执行客户端工具搜索，也不会自动切换协议。

Chat Completions 始终全量加载。需要原生按需加载时，推荐选择支持上述能力的 Responses 或 Anthropic Messages 服务。

### 可选的 DeepSeek 功能

未设置 `MEOW_MODEL` 并保留旧版 `.env` 的 `DEEPSEEK_API_KEY` 和 `DEEPSEEK_MODEL=deepseek-flash` 时，可通过「服务器配置」添加附件或粘贴截图。
每条消息最多 4 个文件，每个最多 12 MiB。附件会上传给 DeepSeek，引用接近过期时用本地副本续期。
其他供应商的基础对话和本地工具不需要 DeepSeek 密钥。
回答默认使用自然语言或 Markdown，支持用户在消息里明确要求 JSON。回答下方显示上游提供的 Token 用量和缓存命中。
「设置与工具 → 外观」支持浅色 / 深色主题、自定义强调色和背景图。外观设置按账户保存在后端，刷新页面或在其他设备登录时会自动恢复。升级后请重新选择原先只保存在浏览器里的主题和强调色。

Web 和 CLI 都支持长会话。接近输入预算时，Agent 先缩短较早的工具输出，仍超预算时把旧历史整理成摘要检查点。
模型可以用 `context_search` 在当前会话按关键词找检查点、消息或日志，再用 `context_read` 按记录 ID 分页回读。
模型窗口和输出上限优先取自供应商目录，并用 LangChain 的模型信息补充。压缩阈值按窗口减去本次思考档位预留的输出和 10% 余量计算。
元数据不可用时使用 120,000 Token 的估算输入预算。`AGENT_CONTEXT_TOKEN_BUDGET` 可设置更早压缩的输入上限，
`AGENT_CONTEXT_KEEP_TOKENS` 可调整近期原文保留目标（默认 16,000 Token）。

## Linux 启动

两种模式任选一种。默认都使用 `127.0.0.1:8000`，不要同时启动。

| 场景 | 启动方式 | 账户管理 |
| --- | --- | --- |
| 本机试用、开发、无需提权 | 普通用户运行 `uv run meowagent-web` | `meowagent-user` |
| 服务器常驻、开机自启、按账户授权提权 | root 启动 `meowagent.service`，服务自动以普通用户运行 Web 和 Agent | root 运行 `meowagent.elevation.daemon` |

### 普通模式

在项目根目录用普通用户执行。需要 Python 3.13 或更高版本、uv、Node.js 和 npm，推荐 Node.js 24。

```bash
uv sync --locked
(cd frontend && npm ci && npm run build)
test -e .env || cp .env.example .env
uv run meowagent-user create --username tiger
uv run meowagent-web
```

首次创建账户时按提示输入至少 12 位的密码。打开 <http://127.0.0.1:8000>，登录后在「设置与工具」添加模型供应商。再次启动只需在同一目录运行 `uv run meowagent-web`，按 Ctrl+C 停止。

远程试用时，可在自己的电脑上运行 `ssh -N -L 18000:127.0.0.1:8000 user@server`，将 `user@server` 换成实际 SSH 账户和服务器地址。保持连接并访问 <http://127.0.0.1:18000>。

### systemd 守护模式

**切换前先备份并停掉普通模式。** 守护进程使用全新的账户库，旧凭据不会导入。重新创建同名账户也不会自动接管历史会话和供应商配置。请使用新的工作台数据目录，避免旧定时任务继续运行。

#### 1. 准备运行环境

以下示例适用于使用 systemd 的 Debian / Ubuntu 服务器。准备好 uv、系统 Python 3.13 或更高版本、util-linux 提供的 `/usr/bin/setpriv`、Nginx、ACL 工具，以及两个不同主机名的 HTTPS 证书。下文以 `agent.example.com` 和 `approve.example.com` 为例，请替换为实际域名。

先用普通用户在源码根目录构建前端。

```bash
(cd frontend && npm ci && npm run build)
```

后续命令在 **root 终端** 执行。使用经过审核、由 root 控制的源码副本，包含上一步的 `frontend/dist`，并从该副本根目录开始。示例使用 `/usr/bin/python3.13`，请按实际安装路径调整。解释器、虚拟环境和安装包所在路径须由 root 控制，普通账户不能写入。

```bash
# 首次部署时创建专用账户，不授予 sudo 权限
useradd --system --user-group --create-home --home-dir /srv/agent-workspace --shell /usr/sbin/nologin agent-worker
install -d -o agent-worker -g agent-worker -m 0700 /srv/agent-workspace
install -d -m 0755 /opt/meowagent /srv/meowagent/frontend/dist
UV_PROJECT_ENVIRONMENT=/opt/meowagent/venv uv sync --locked --no-dev --no-editable --python /usr/bin/python3.13
cp -R frontend/dist/. /srv/meowagent/frontend/dist/
install -o root -g root -m 0644 deploy/meowagent.service /etc/systemd/system/meowagent.service
```

若已有专用账户，请核对主组、家目录和目录权限，跳过 `useradd`。确保 `agent-worker` 能执行虚拟环境中的 Python，Nginx 能读取静态文件。

#### 2. 初始化配置并创建账户

```bash
PY=/opt/meowagent/venv/bin/python
"$PY" -I -m meowagent.elevation.daemon init
# 首次部署时复制模板，已有配置则保留
test -e /srv/agent-workspace/.env || install -o agent-worker -g agent-worker -m 0600 .env.example /srv/agent-workspace/.env
```

编辑 `/etc/meowagent/daemon.json`。必须替换初始化生成的占位审批地址，地址不能带路径或末尾斜杠。

```json
{
  "worker_user": "agent-worker",
  "workspace": "/srv/agent-workspace",
  "approval_url": "https://approve.example.com",
  "session_hours": 24
}
```

编辑 `/srv/agent-workspace/.env`，替换同名配置，避免重复定义。该文件由普通工作进程读取，不要将它设为 root 服务的 `EnvironmentFile`。

```dotenv
AGENT_PORT=8000
AGENT_DATA_DIR=/srv/agent-workspace/.agent-data
AGENT_FRONTEND_DIST=/srv/meowagent/frontend/dist
AGENT_ALLOWED_HOSTS=["agent.example.com","127.0.0.1","localhost"]
AGENT_PUBLIC_ORIGIN=https://agent.example.com
AGENT_COOKIE_SECURE=true
```

创建工作台账户。新账户默认没有提权资格。仅对允许申请 root 操作的账户执行最后一条命令。

```bash
"$PY" -I -m meowagent.elevation.daemon create --username tiger
# 可选
"$PY" -I -m meowagent.elevation.daemon grant --username tiger
```

#### 3. 启动服务并接入 HTTPS

```bash
systemctl daemon-reload
systemctl enable --now meowagent.service
systemctl status meowagent.service --no-pager
curl -fsS http://127.0.0.1:8000/ -o /dev/null && echo 'Web OK'
```

守护进程自动拉起 Web 进程，无需另开 `meowagent-web`。本机 curl 只检查网页是否可用，启用安全 Cookie 后请从 HTTPS 工作台登录。

将 [Nginx 示例](deploy/nginx.conf.example) 复制到 Nginx 已加载的站点配置目录。替换域名、证书路径和静态目录，取消示例中审批 upstream 和审批 server 两段配置的注释。

- 工作台域名提供静态文件，并将 `/api/` 转发到 `127.0.0.1:8000`。保留 SSE 和 WebSocket 设置。
- 审批域名仅代理 `/approve/` 到 `/run/meowagent/identity.sock`，其他路径返回 404。**不要对外开放 /internal/。**
- socket 权限为 0660，属主为 root，属组为普通执行账户的主组。下例单独授权 Nginx 工作进程访问。若发行版使用 `nginx` 用户，请替换 `www-data`。每次服务重启或主机重启后 socket 都会重建，需重新应用 ACL。

```bash
setfacl -m u:www-data:rw /run/meowagent/identity.sock
nginx -t && systemctl reload nginx
```

访问工作台域名并登录。可在「设置与工具 → 账户安全」绑定身份验证器。收到提权申请时，在独立审批域名核对操作并重新输入发起申请的 MeowAgent 用户名和密码。

#### 4. 日常维护与排错

```bash
# 查看最近的日志
journalctl -u meowagent.service -n 80 --no-pager
# 更新配置后重启，并恢复审批代理权限
systemctl restart meowagent.service
setfacl -m u:www-data:rw /run/meowagent/identity.sock
# 停止服务
systemctl stop meowagent.service
```

| 现象 | 优先检查 |
| --- | --- |
| 启动后立即退出 | 查看日志，检查 approval_url、工作目录、端口占用，以及安装路径是否由 root 控制 |
| 工作台返回 404 | 检查静态目录和 AGENT_FRONTEND_DIST 下是否有 index.html |
| 普通模式密码无法登录 | 使用守护进程的 create 命令重新创建账户 |
| 审批页返回 502 | 检查 socket 路径、Nginx 工作进程用户和 ACL |
| 账户不能申请提权 | 核对是否已对该账户执行 grant |

root 可运行 `/opt/meowagent/venv/bin/python -I -m meowagent.elevation.daemon 操作 --username tiger`，将「操作」替换为 `grant`、`revoke`、`reset-password` 或 `reset-totp`。撤销授权会阻止尚未批准的请求，已经开始的操作不会被终止。

备份时分别保存 `/etc/meowagent`、`/var/lib/meowagent` 和工作台的 `AGENT_DATA_DIR`。前两者仅供 root 访问。守护进程负责身份校验，普通 Web 进程仍会转发登录凭据，请在可信主机上部署。

## 安装和运行

```powershell
uv sync --locked
```

CLI 使用项目根目录 `.env` 的 `MEOW_PROTOCOL`、`MEOW_BASE_URL`、`MEOW_MODEL`、`MEOW_API_KEY`，未设置 `MEOW_MODEL` 时兼容原 DeepSeek 配置。运行以下命令。

```powershell
uv run meowagent
```

也可以使用 `uv run python -m meowagent`，或保留原来的 `uv run python src/main.py`。
输入 `exit` 退出。当前命令入口运行带工具和会话记忆的 Agent；Agent 工厂位于
`meowagent.Agents.core.init_agent`。

## 内置工具

Web 的「设置与工具」会显示当前账号可调用的工具。CLI 默认启用本地工具。

- **文件与执行**支持 Git unified diff、原子写入、文件版本校验、本地图片、Bash 和 PowerShell、后台任务及持久终端。并行修改时，把读取返回的 `version` 作为 `expected_version` 使用。
- **协作与历史**支持子智能体、后续消息、团队任务板、Git worktree、技能和会话追溯。从新生成的检查点可回溯到原始归档记录。子智能体控制句柄会随进程退出，已归档的对话会保留。
- **Web 会话**支持向用户提问、计划审批、附件式交付、会话内定时任务及同一账户下的跨会话发送。定时任务由正在运行的 Web 后端执行。
- **浏览器与编排**支持通过 Playwright 驱动会话内浏览器、编排内置工具和检查可用工具目录。

可选集成安装方式如下。

    uv sync --locked --extra browser --extra terminal
    uv run --extra browser playwright install chromium

已安装 Chrome 或 Edge 时，可用 `AGENT_BROWSER_CHANNEL=chrome` 或 `msedge`。本地网页调试需要
`AGENT_BROWSER_ALLOW_LOCAL=true`。Windows 的持久终端使用 `terminal` 依赖，POSIX 使用系统 PTY。

`run_code` 通过 Python 子进程编排工具，`workflow` 接受声明式步骤。普通命令、终端和 Python 进程沿用当前应用的系统权限。
程序化编排和浏览器按本项目的工具参数调用，工具清单可用 `cordis_inspect` 查询。

### 账户与身份验证器

在「设置与工具 → 账户安全 → 身份验证器」输入当前密码，用 Google 身份验证器扫码或手动输入密钥，再输入六位动态验证码。二维码由后端本地生成，十分钟内有效。启用或关闭会注销其他设备。登录先验证用户名和密码，已绑定的账户还要输入动态验证码。同一组验证码只能成功使用一次，刚绑定后请等下一组再登录。请保持服务器和手机时钟同步。

普通模式请一起备份数据目录中的数据库和 `totp.key`。手机丢失时，可在可信主机终端运行 `meowagent-user reset-totp --username tiger`，验证当前密码后解除绑定并注销所有会话。Linux 守护模式使用下方的 root 管理命令。

### 管理员权限

Agent 用 `elevated_tool_request` 申请单次操作。独立审批页展示请求参数，必须重新输入发起申请的 MeowAgent 用户名和密码。无需另设审批密钥。TOTP 用于工作台登录。审批有效两分钟，执行一次后失效。后台操作可用 `elevated_job_output` 查询。请逐项检查命令、路径和依赖，批准的 Shell 或 Python 可执行管理员操作。

**Windows** 从普通桌面启动 `python -I -m meowagent.elevation.launcher`。使用工作台账户复核，执行时仍显示 UAC。审批地址默认为 `http://localhost:8765`，工作台为 `http://127.0.0.1:8000`。使用管理员维护的安装目录和非 editable 安装。

Linux 的安装、授权与运维步骤见 [Linux 启动](#linux-启动)。

### Web 会话权限

在输入框下方的工作区旁选择权限。新会话和升级前的会话默认使用「工作区内修改」。选择按会话保存，子智能体和定时任务沿用该会话的权限。任务运行期间不能切换。

- **仅查看**。修改文件、执行 Shell 或 Python、启动后台命令等操作需要逐次批准。
- **工作区内修改**。工作区内的文件修改可直接执行，工作区外写入及命令执行需要批准。
- **完全访问**。跳过上述审批，已关闭的工具仍然不可用。MCP 连接和系统提权仍需独立审批。

三档都允许读取和搜索工作区外的文件，专用工具原有的敏感路径过滤仍然有效。审批只控制工具调用，获批的程序仍拥有后端进程的系统权限。网络请求和已授权的 MCP 服务仍按原有工具开关管理。

普通操作等待确认最多 30 分钟，MCP 连接默认等待 2 分钟。关闭浏览器后，后端仍会等待，重新登录同一账户可继续处理。后端重启后待审批请求失效。

### MCP 连接与工具开关

- 在「设置与工具 → MCP 连接」输入 Streamable HTTP 的端点并点击「连接」。本地 stdio 服务由部署者在 `AGENT_MCP_SERVERS` 配置启动参数，网页按名称连接。
- 也可以在聊天中告诉 Agent 端点或预配置名称。每次模型调用专用工具 `mcp_connect` 申请连接时，网页都会弹出确认框。握手成功后，授权按账号保存，同一端点下次可以直接使用。可以在设置中移除连接以撤回授权。
- LSP 是内置工具。配置 `AGENT_LSP_SERVERS` 后，Agent 可查询定义、引用、实现和悬停信息。
- 工具和已授权的 MCP 服务默认开启，可按账户单独关闭和恢复。关闭后会阻止后续调用，已开始的操作会继续运行。关闭 MCP 服务会保留连接配置。Agent 可以使用 `AGENT_PLUGIN_MODULES` 中预装的本地插件。插件模块通过 `AGENT_TOOLS` 字典声明可调用函数。可单独关闭插件管理和插件调用工具。

MCP 的 HTTP 端点使用无需额外授权头的连接。URL 不含凭据、查询参数或片段。上述授权覆盖 MCP 和各工具的应用入口。Agent 的 Shell、终端和 Python 工具使用后端的系统权限。

### 提醒与定时执行

- “现在提醒我”以及任务完成后的“弄好后提醒我”使用 `reminder_notify`，立即发送，无需填写延迟。
- “一分钟后提醒我取外卖”使用 `reminder_create`。后端保存提醒文案，到点通过 WebSocket 发送。右上角弹窗约 5.5 秒后收起，可在通知中心单条或批量清除。浏览器允许声音后会播放提示音，也可以在通知中心关闭声音。
- “一分钟后在本会话执行检查”使用 `schedule_create`。到点在原会话创建标为「定时执行」的任务，打开该会话的网页会即时显示进度和回复。如果会话正在运行其他任务，到空闲后再执行。
- 网页关闭或掉线时，后端仍会保存已送达的提醒。重新打开网页可在通知中心查看。Web 后端重启后会继续处理尚未送达的提醒。

模型在工具调用之间发出的文字分别显示在「工作过程」里。任务结束后自动收起，
最终答复留在正文中，展开可查看分段过程、思考和执行记录。

## 项目结构

应用源码位于 `src/meowagent/`，避免与第三方 `langchain` 包重名。
`Agents/` 存放 Agent，`LLM_init/` 初始化模型，`Tools/` 定义工具，
`Prompts/system.md` 存放系统提示词。

## 本地工具

| 工具 | 用途 |
| --- | --- |
| `execute_shell` | 执行非交互命令，返回 stdout、stderr、退出码和超时状态 |
| `http_request` | 从本机读取公开 HTTP API 的原始正文、响应头及状态码，支持响应快照分页 |
| `job_start` / `job_output` / `job_cancel` | 启动、查询和取消后台任务。任务超时可自定，设为 null 时持续运行。输出支持按游标续读 |
| `context_search` / `context_read` | 当前会话的关键词检索和原文回读，覆盖检查点、消息和已归档的工具输出 |
| `sleep` | 定时暂停当前 Agent，唤醒时返回实际等待时长和传入的上下文 |
| `math_compute` | 算术、实数函数、数论、组合、统计、位运算、进制和线性代数。用 `operation="list"` 查看目录 |
| `execute_python` | 用项目 Python 解释器执行临时脚本，支持参数、后台执行与输出续读 |
| `list_directory` | 查看目录直接子项 |
| `find_files` | 按 glob 检索文件名 |
| `search_text` | 按字面文本或 Python 正则搜索文件内容，返回行号 |
| `read_file` | 分段读取 UTF-8 文本，输出带行号 |
| `write_file` | 创建文件，默认拒绝覆盖 |
| `edit_file` | 精确替换，默认要求唯一匹配，保留 BOM 和换行风格 |
| `get_current_time` / `get_system_info` / `multiply` | 时间、环境和乘法 |

例如可以问：“找出模型初始化代码，说明调用流程”“运行 uv pip check”
或“新建一个计算函数并运行验证”。相对路径基于启动命令所在目录。

Windows Shell 优先使用 `pwsh`，然后使用 Windows PowerShell。Linux 和其他 POSIX 系统默认使用 Bash，并开启 `errexit` 和 `pipefail`。前台用 `execute_shell`，后台用 `job_start`，两者都接受 `shell` 参数。Bash 在 `if`、`&&`、`||` 等条件上下文中仍遵循其退出规则。关键构建用 `workdir` 设置目录，并检查本次生成的产物。

Shell、Python 和后台任务统一用 `stdout.text`、`stderr.text` 读取输出。后台分页用各自的 `next_offset`。未提交的进度行通过 `partial` 展示，完成后只保留最后一次刷新。后台工具提供 PID，Linux 还提供 PGID 和可见的 TCP 监听端口快照。

`http_request` 从运行 Agent 的主机发出 GET 或 HEAD 请求，保留响应正文和分页、限额等响应头。用 `response_id` 续读同一响应。在后端用 `AGENT_HTTP_BEARER_TOKENS` 按 HTTPS 来源配置 Bearer 令牌，例如为 `https://api.github.com` 配置单独的令牌。

构建前用 `load_workspace_dependencies` 检查项目清单和命令。已安装并核验版本的工具链可用 `register_toolchain` 登记到运行账号的 `~/.agent/toolchains.sqlite3`，以便后续会话复用绝对路径。
前台 `execute_shell` 每次调用独立，默认超时 30 秒，最多 120 秒。超时会尝试终止进程树。
输出分别限制 stdout/stderr 长度，进程不接受交互输入。
后台任务限当前会话访问，状态和输出保存在当前后端进程中。每路输出保留最近的 256,000 字符，可分页读取。
Web 停止生成会取消当前的 `sleep` 等待，后台任务可用 `job_cancel` 单独停止。后端重启后，等待不会恢复。

文件检索跳过凭据、常见缓存、虚拟环境和符号链接，不依赖额外安装 ripgrep。
文本读取限 UTF-8、单文件最多 1 MiB；大文件或二进制文件需要专门处理。
专用文件工具拒绝访问 `.env`、私钥、`secrets/` 和 Git 内部数据，`.env.example` 可读写。
Shell 以当前用户权限运行；这些文件过滤和提示词约定不构成 Shell 沙箱或程序级审批机制。

提示词参考 [OpenCode 公开提示词](https://github.com/anomalyco/opencode/blob/dev/packages/core/src/plugin/system-prompt/meta.txt)
和 [工具文档](https://opencode.ai/docs/tools/)，按本项目实际工具重写，涵盖先调查后修改、专用工具优先、结果验证和凭据保护。
Agent 初始化时还会加入实际工作目录、操作系统和 Python 解释器信息。

## 检查和构建

```powershell
uv lock --check
uv pip check
uv build
uv run python -m unittest discover -s tests -v
```

前端检查：在 `frontend/` 中运行 `npm test` 和 `npm run build`。

## 开源许可

本项目采用 MIT 许可证，完整条款见 [LICENSE](LICENSE)。
