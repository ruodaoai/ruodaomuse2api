# Muse2API · Windows 桌面版（若道维护）

把 muse.ai 网页端封装成 OpenAI 兼容 API 的本地反代。本仓库为
[ruodaoai/ruodaomuse2api](https://github.com/ruodaoai/ruodaomuse2api)，
基于 [czg86389-hub/muse2api](https://github.com/czg86389-hub/muse2api)（MIT）开发，
新增桌面窗口、一键登录 Muse 和浅色管理界面。社区讨论在
[若道开源社区](https://ruodao.com/open-source/muse2api-1ee1536e)。

## 功能

- 双击 `Muse2API.exe` 打开桌面窗口，无需命令行、无需浏览器
- 一键登录 Muse：弹出独立 Chrome，登录后自动抓 Cookie 入池
- OpenAI 兼容：`/v1/models`、`/v1/chat/completions`（SSE 流式）、`/v1/responses`
- 文生图 / 图生图编辑、文生视频 / 首帧图生视频、异步任务
- 多账号池轮转、会话自动续期、账号级代理
- 账号导入 / 导出：JSON 保留 Cookie、有效期、启用状态与代理，兼容旧版纯文本
- 管理台：总览、账号、任务记录、媒体库、用量、社区、接口测试、接入文档
- 用量统计：按天统计本机 /v1 请求（Token 为估算值），可看最近 100 条调用
- 若道社区：内置若道开源社区评论同步，登录若道账号后可直接发帖 / 回复 / 删除

## 直接使用（推荐）

1. 解压收到的 `Muse2API-win64.zip`，**保持整个 `Muse2API` 文件夹完整**
   （`Muse2API.exe` 必须和 `_internal` 在同一目录）。
2. 双击 `Muse2API.exe`。
3. 首次启动会在同目录生成 `.env` 和 `data/`，并自动生成一个 `m2a_` 开头的
   API Key；管理台会自动登录，Key 显示在「总览」页。
4. 在「总览」点 **＋ 一键登录 Muse**：
   - 可填账号标签 / 邮箱 / 密码（邮箱密码选填，验证码和第三方登录需在弹窗里完成）；
   - 点「开始登录」会弹出一个独立 Chrome 窗口；
   - 在窗口里正常登录 muse.ai，检测到登录态后窗口会自动关闭，账号进入账号池。
5. 把「总览」页的 **Base URL** 和 **API Key** 填进任意 OpenAI 兼容客户端即可。

关闭窗口即停止服务；再次双击会直接唤回已打开的窗口（单实例）。

> 首次运行需要系统有 **Microsoft Edge WebView2 Runtime**（Win10/11 一般已自带）。
> 若缺失，程序会自动改用系统浏览器打开管理台，并提示安装 WebView2。

## 客户端接入

```
Base URL: http://127.0.0.1:18613/v1   （以总览页显示为准）
API Key : m2a_你生成的密钥
模型名  : 管理台「接口测试」里的 muse-* 名称
```

curl 自测：

```bash
curl http://127.0.0.1:18613/v1/models -H "Authorization: Bearer m2a_xxx"
```

端口默认 18610；若被占用会自动顺延到 18611~18629，实际地址以管理台显示为准。
需要固定端口时编辑 `.env` 的 `MUSE2API_PORT`。

## 用量与社区

- **用量**：只统计本机 `/v1/*` 请求，数据保存在 `data/usage.json`。
  Token 按「CJK 字符 1 个、其余 4 字符 1 个」估算，用于观察趋势，不代表上游计费。
- **社区**：评论存在若道社区（`https://ruodao.com/open-source/muse2api`），本机只做转发。
  首次使用需在「社区」页用若道账号邮箱 + 密码登录（密码只用于换取令牌，不保存）；
  若该条目尚未收录，页面会给出「提交收录」入口。

## 从源码运行

1. 双击 `start.bat`（首次会自动创建 `.venv` 并安装依赖）。
2. 浏览器会自动打开 `http://127.0.0.1:<端口>/admin`，粘贴控制台打印的 Key。
3. 如果只想开服务、不开浏览器：`set MUSE2API_NO_BROWSER=1` 后运行 `run.py`。

想直接用桌面窗口跑源码：`.venv\Scripts\python.exe desktop.py`。

## 打包 exe

```powershell
.venv\Scripts\python.exe build.py
```

产物在 `dist\Muse2API\`。分发时把整个目录压缩即可；
不要只发 `Muse2API.exe`，它依赖同目录的 `_internal`。

## 目录说明

```
Muse2API.exe      桌面入口（打包后）
desktop.py        桌面入口源码：单实例 + 后台服务 + WebView2 窗口
build.py          PyInstaller 打包脚本（含图标生成）
run.py            纯服务入口（源码模式）
start.bat         源码一键启动
app.py            OpenAI 兼容 API 与管理接口
engine.py         muse.ai 浏览器自动化引擎
login_manager.py  一键登录：独立 Chrome + Cookie 自动入池
admin.html        管理面板
data/             账号、任务、媒体、日志（运行时生成，勿公开）
extension/        Chrome 一键导号扩展
tools/            Cookie 助手等脚本
tests/            离线回归测试
```

## 可选配置（`.env`）

| 变量 | 默认 | 说明 |
| --- | --- | --- |
| `MUSE2API_PORT` | `18610` | 服务端口 |
| `MUSE2API_PUBLIC_BASE` | 空 | 对外访地址；桌面版会自动用本机地址 |
| `MUSE2API_CONCURRENCY` | `2` | 最大并发生成数 |
| `MUSE2API_CHROMIUM` | 自动 | 浏览器路径（Chrome / Chromium / Edge 自动探测） |
| `MUSE2API_CDP_PORT` | `19210` | 生成用浏览器调试端口 |
| `MUSE2API_IMAGE_TIMEOUT` | `240` | 图片任务超时（秒） |
| `MUSE2API_VIDEO_TIMEOUT` | `600` | 视频任务超时（秒） |

## 常见问题

- **窗口白屏 / 打不开**：确认已安装 WebView2 Runtime；也可删除 `data/webview`
  后重启。日志在 `data/app.log`。
- **端口被占用**：程序会自动顺延端口；也可在 `.env` 里固定一个空闲端口。
- **一键登录一直等待**：在弹窗里完成验证码 / 扫码 / 第三方登录即可；
  5 分钟未检测到登录会自动结束，可重新发起。
- **登录失效**：muse.ai 会话会过期，重新点「一键登录」即可；后台也会自动续期。
- **视频缩略图不显示**：安装 ffmpeg 并加入 PATH，不影响生成与下载。
- **开机自启**：把 `Muse2API.exe` 的快捷方式放进
  `shell:startup`（Win+R 输入）即可。

## 与 Linux 版的差异

- 桌面窗口（WebView2）替代浏览器访问管理台
- 一键登录用可见 Chrome + 独立 profile，不干扰生成用的 headless 实例
- 自动查找 Chrome / Chromium / Edge，进程用 `taskkill /T /F` 整树清理
- 默认只监听 `127.0.0.1`，需要外部访问时显式改 `MUSE2API_HOST`

## 更新与备份

- 升级：替换 `Muse2API.exe` 与 `_internal`，保留同目录的 `.env` 和 `data/`。
- 备份：复制 `.env` + `data/` 即可完整恢复账号、任务与设置。
- 账号备份：管理台「账号」页「导出账号（JSON）」，换机后在同一页导入即可；文件含 Cookie 与代理密码，请勿外传。
- 便携版不检查在线更新，避免覆盖正在运行的程序。

