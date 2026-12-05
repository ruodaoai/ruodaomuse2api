# Muse2API · 若道维护版

把 [muse.ai](https://muse.ai/) 网页端的对话、生图、生视频额度，封装成 **OpenAI 兼容的本地 API**：一个入口、一把密钥、一本用量账。账号池自动轮转，凭证、任务、媒体与调用记录全部留在本机。

- 仓库：<https://github.com/ruodaoai/ruodaomuse2api>
- 若道社区：<https://ruodao.com/open-source/muse2api-1ee1536e>
- 上游项目：<https://github.com/czg86389-hub/muse2api>（MIT）

> 仅供个人学习与自用。请自行评估 Muse 服务条款与账号风险。

## 功能

| 能力 | 说明 |
| --- | --- |
| 对话 | `muse-spark`，OpenAI Chat Completions / Responses，支持 SSE 流式 |
| 生图 | `muse-image`，文生图、参考图编辑，支持 `b64_json` 或 URL 返回 |
| 生视频 | `muse-video`，文生视频、首帧图生视频，异步任务 + 轮询 |
| 账号池 | 多账号轮询、会话续期、账号级代理、失败换号、禁用账号保活 |
| 账号迁移 | JSON 导入 / 导出，保留 Cookie、有效期、启用状态与代理；兼容旧版纯文本 |
| 桌面版 | Windows 双击启动、一键登录 Muse、独立 Chrome 抓 Cookie |
| 管理台 | 总览、账号、任务记录、媒体库、用量、社区、接口测试、接入文档 |
| 若道社区 | 内置若道开源社区评论，与网页端同一份评论流 |

## 快速开始

### 方式一：Windows 桌面版

从 [Releases](https://github.com/ruodaoai/ruodaomuse2api/releases) 下载 `Muse2API-win64.zip`，解压后双击 `Muse2API.exe`（保持 `Muse2API.exe` 与 `_internal` 同目录）。

1. 首次启动会在同目录生成 `.env` 和 `data/`，并自动生成 `m2a_` 开头的 API Key，显示在「总览」页。
2. 点「＋ 一键登录 Muse」，在弹出的独立 Chrome 里登录 muse.ai；检测到登录态后窗口自动关闭，账号入池。
3. 把「总览」页的 Base URL 与 API Key 填入任意 OpenAI 兼容客户端。

关闭窗口即停止服务；再次双击会唤回已打开的窗口（单实例）。首次运行需要 Microsoft Edge WebView2 Runtime（Win10/11 一般自带）。

### 方式二：源码运行（Windows）

```powershell
git clone https://github.com/ruodaoai/ruodaomuse2api.git
cd ruodaomuse2api
python -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt
copy .env.example .env
.venv\Scripts\python.exe run.py
```

也可以直接运行 `start.bat`：它会创建虚拟环境、安装依赖、复制 `.env` 并启动服务。

### 方式三：Linux / 服务器

```bash
git clone https://github.com/ruodaoai/ruodaomuse2api.git
cd ruodaomuse2api
python3 -m venv .venv && . .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
python run.py
```

服务器部署时把 `MUSE2API_HOST` 改为 `0.0.0.0`，并用防火墙或反向代理限制来源；**不要直接暴露到公网**。

## 客户端接入

```text
Base URL: http://127.0.0.1:18610/v1   （以管理台「总览」显示为准）
API Key : m2a_你生成的密钥
模型    : muse-spark / muse-image / muse-video
```

```bash
curl http://127.0.0.1:18610/v1/models \
  -H "Authorization: Bearer m2a_xxx"

curl http://127.0.0.1:18610/v1/chat/completions \
  -H "Authorization: Bearer m2a_xxx" \
  -H "Content-Type: application/json" \
  -d '{"model":"muse-spark","messages":[{"role":"user","content":"你好"}],"stream":true}'
```

```bash
curl http://127.0.0.1:18610/v1/images/generations \
  -H "Authorization: Bearer m2a_xxx" \
  -H "Content-Type: application/json" \
  -d '{"model":"muse-image","prompt":"雨夜霓虹灯下的老街，电影感"}'
```

## API 一览

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| GET | `/healthz` | 存活检查 |
| GET | `/readyz` | 就绪检查 |
| GET | `/v1/models` | 模型列表 |
| POST | `/v1/chat/completions` | 对话，支持 SSE 流式 |
| POST | `/v1/responses` | OpenAI Responses 风格接口 |
| POST | `/v1/images/generations` | 文生图 |
| POST | `/v1/images/edits` | 参考图编辑 |
| POST | `/v1/images/tasks` | 异步生图任务（返回 202 + task_id） |
| GET | `/v1/images/tasks/{id}` | 查询生图任务 |
| POST | `/v1/videos`、`/v1/videos/generations` | 文生视频 / 首帧图生视频 |
| GET | `/v1/videos/{id}` | 查询视频任务 |
| GET | `/v1/media/{name}` | 读取生成的媒体文件 |
| GET | `/admin/*` | 管理台接口（需 API Key） |

生图与视频支持异步：提交后拿 `task_id` 轮询，避免反向代理超时。

## 配置

复制 `.env.example` 为 `.env` 后按需修改：

| 变量 | 默认 | 说明 |
| --- | --- | --- |
| `MUSE2API_KEY` | 自动生成 | API Key，建议 `m2a_` 开头 |
| `MUSE2API_HOST` | `127.0.0.1` | 监听地址，服务器可设 `0.0.0.0` |
| `MUSE2API_PORT` | `18610` | 监听端口；被占用时桌面版会自动顺延 |
| `MUSE2API_PUBLIC_BASE` | 空 | 对外访问地址，供媒体 URL 拼接 |
| `MUSE2API_CHROMIUM` | 自动 | Chrome / Chromium / Edge 路径 |
| `MUSE2API_CDP_PORT` | `19210` | 生成用浏览器调试端口 |
| `MUSE2API_IMAGE_TIMEOUT` | `240` | 生图超时（秒） |
| `MUSE2API_VIDEO_TIMEOUT` | `600` | 生视频超时（秒） |
| `MUSE2API_CHAT_TIMEOUT` | `300` | 对话超时（秒） |
| `MUSE2API_CONCURRENCY` | `8` | 最大并发任务数 |
| `MUSE2API_REPOSITORY` | `ruodaoai/ruodaomuse2api` | 管理台更新检测所用仓库 |

完整配置见 `.env.example`。

## 账号导入 / 导出

管理台「账号」页可一键导出全部账号为 JSON，换机、备份或批量迁移后直接导入；导入会保留标签、Cookie 有效期、启用状态与代理设置。

```json
{
  "format": "muse2api-accounts",
  "version": 1,
  "exported_at": "2026-12-05T10:30:00Z",
  "accounts": [
    {
      "label": "acc-01",
      "cookies": {"hatch_sess": "...", "hatch_vml": "..."},
      "cookies_exp": {"hatch_sess": 1765000000, "hatch_vml": 1765100000},
      "enabled": true,
      "proxy": {"server": "http://127.0.0.1:7890", "username": "", "password": ""}
    }
  ]
}
```

- `cookies` 必填，也兼容 `cookie_header: "a=1; b=2"`；`label` 省略时用账号 id
- `cookies_exp`、`enabled`、`proxy` 均可省略；`proxy.password` 会明文导出
- 导出文件等同于账号凭证，请妥善保管，不要提交到 Git
- 旧版 `标签 | cookie串` 纯文本仍可导入；`GET /admin/accounts/export?format=txt` 可导出旧格式
- 接口：`POST /admin/accounts/import`（JSON），`GET /admin/accounts/export?format=json`

## 目录结构

```text
app.py            OpenAI 兼容 API + 管理接口
engine.py         muse.ai 浏览器自动化引擎
login_manager.py  一键登录（独立 Chrome + Cookie 入池）
community.py      若道社区评论桥接
desktop.py        Windows 桌面入口（WebView2）
admin.html        管理台单页
store.py          账号 / 任务 / 用量存储
proxy.py          代理与网络
extension/        浏览器一键导号扩展
tests/            离线回归测试
data/             运行时数据（账号、任务、媒体、日志，勿公开）
```

## 若道社区接入

产品在 GitHub 维护，社区讨论在若道：

- 社区页：<https://ruodao.com/open-source/muse2api-1ee1536e>
- 评论 API：`GET/POST https://ruodao.com/api/public/apps/ruodaomuse2api/comments`
- 接入标准：<https://ruodao.com/open-source/docs>
- 客户端实现：`community.py`；管理台「社区」页登录若道账号后即可发帖、回复、删除

社区只保存评论与用户身份；本项目的账号、任务、媒体与 API Key 不会上传。

## 与上游的差异

- 新增 Windows 桌面壳（WebView2）、一键登录与自动 Cookie 入池
- 管理台重做：总览 / 账号 / 任务 / 媒体 / 用量 / 社区 / 接口测试 / 接入文档
- 接入若道开源社区评论（L2 评论互通）
- 更新检测与仓库绑定改为 `ruodaoai/ruodaomuse2api`
- 原项目的 API 与数据格式保持兼容

## 测试

```powershell
.venv\Scripts\python.exe -m unittest discover -s tests -v
```

部分测试需要本机 Chrome / Chromium，缺少环境时会跳过。

## 许可

MIT。原项目版权归 MUSE2API Authors；本仓库的修改由若道（[ruodao.com](https://ruodao.com)）维护。详见 [LICENSE](LICENSE)。

---

更细的 Windows 使用说明见 [README-WINDOWS.md](README-WINDOWS.md)。
