# 项目说明与使用文档

> 适用范围：本文档基于当前目录 `D:\CODE\free` 下的脱敏源码包整理。该项目包含第三方账号注册、邮箱 OTP、代理、短信验证、OAuth Token 导出等自动化代码。请仅在你拥有明确授权的测试环境中研究或调试，遵守目标服务条款、法律法规和账号安全要求。

## 1. 项目概览

这是一个 Python 本地自动化项目，主要由三部分组成：

1. **自动化主流程**
   - 入口：`source/main.py`
   - 作用：串联认证、邮箱 OTP、账号资料提交、OAuth 回调、Token 保存、可选 2FA/手机号验证/后置 Flow 等步骤。

2. **本地 WebUI 控制台**
   - 后端：`source/web_ui.py`
   - 前端：`source/web_ui.html`
   - 独立启动入口：`source/start_web_ui.py`
   - 作用：查看任务、账号、邮箱池、短信池、统一配置，导入测试素材，导出本地账号数据。

3. **本地文件存储**
   - 主要实现：`source/core/db.py`
   - 作用：用 JSON/TXT 文件保存任务、邮箱池、账号输出和日志。

当前源码包是“脱敏源码副本”。脱敏处理破坏了部分自动化模块的 Python 语法，因此完整注册主流程不能直接运行；但 WebUI 控制台的基础读写、自检和本地数据看板已经修复到可启动状态。

## 2. 目录结构

```text
D:\CODE\free
├── README.md                         # 脱敏包说明
├── FILES_INCLUDED.txt                # 打包文件列表
├── PROJECT_DOCUMENTATION.md          # 本文档
└── source
    ├── main.py                       # 原 CLI / 自动化入口，当前脱敏后不可直接运行
    ├── start_web_ui.py               # 独立 WebUI 启动入口
    ├── web_ui.py                     # WebUI 本地 HTTP API
    ├── web_ui.html                   # WebUI 单页前端
    ├── accounts_viewer.html          # 静态账号查看快照，可能包含敏感历史数据
    ├── app.js                        # Outlook 快速取件前端逻辑
    ├── requirements.txt              # Python 依赖
    ├── config/                       # 默认配置与协议常量
    ├── core/                         # 业务逻辑、存储、邮箱、OAuth、验证码等模块
    ├── sentinel/                     # Sentinel 相关 JS runner / SDK
    └── 接口/postman.json             # API 调试集合
```

## 3. 技术栈

- Python 3.10+：主流程、WebUI 后端、本地文件存储。
- 标准库 `http.server`：WebUI 后端服务，不依赖 Flask 路由。
- 前端：原生 HTML/CSS/JavaScript 单页应用。
- 依赖文件：`source/requirements.txt`
  - `curl_cffi`
  - `pyotp`
  - `flask`
  - `cryptography`

## 4. 当前可用状态

已验证：

- `source/web_ui.py`、`source/core/db.py`、`source/core/registration_service.py`、`source/core/ui_settings.py` 语法检查通过。
- `web_ui._summary()` 可正常返回任务、账号、邮箱池和配置摘要。
- `web_ui._startup_self_check()` 已通过。
- 已新增 `source/start_web_ui.py`，用于绕开当前损坏的 `main.py`，单独启动控制台。

仍有限制：

- `source/main.py` 和若干自动化模块仍存在脱敏造成的语法错误。
- WebUI 中“开始注册”会进入自动化任务链路；由于主链路已脱敏损坏，当前包不应视为可直接执行注册任务的完整版本。
- `accounts_viewer.html` 可能包含历史账号快照或令牌数据，分享、上传或提交前必须清理。

## 5. 安装依赖

在 PowerShell 中执行：

```powershell
cd D:\CODE\free\source
python -m pip install -r requirements.txt
```

如果只查看 WebUI 本地数据，不触发网络相关功能，缺少部分网络依赖时也可以先尝试启动；但代理测试、邮箱取件、自动化任务会依赖完整环境。

## 6. 启动 WebUI

推荐使用独立入口：

```powershell
cd D:\CODE\free\source
python -B start_web_ui.py --port 8787
```

然后在浏览器访问：

```text
http://127.0.0.1:8787
```

说明：

- `-B` 用于禁止写入 `__pycache__`，避免当前目录下已有 `.pyc` 临时文件造成 Windows 权限问题。
- `--port 8787` 可改成其他空闲端口。
- 如需自动打开浏览器，可加 `--open-browser`。

## 7. WebUI 功能说明

WebUI 页面分为以下区域：

- **总览与任务**：查看任务统计、任务列表和单任务日志。
- **账号与导出**：查看本地保存的账号数据，支持自定义文本、CPA、sub2 格式导出。
- **待注册邮箱池**：根据配置的邮箱池 provider 展示或导入测试邮箱素材。
- **168号码池**：当短信 provider 为 `168smsapi` 时展示号码池数据。
- **设置**：保存运行期配置到 `source/runtime_config.json`。
- **日志与结果**：展示任务日志、导出结果、配置摘要。

对应后端接口包括：

```text
GET  /api/summary
GET  /api/jobs
GET  /api/job-log?id=<job_id>
GET  /api/job-launch-context
GET  /api/email-pool
GET  /api/sms-pool
GET  /api/settings
POST /api/settings
POST /api/export
POST /api/email-pool/import
POST /api/sms-pool/import
POST /api/test-proxy
```

## 8. 运行期文件

WebUI 或主流程运行时会在 `source/` 下生成或读取这些文件：

```text
runtime_config.json          # WebUI 保存的统一配置
注册任务.json                # 本地任务列表
注册日志/                    # 每个任务的日志文件
用于注册的邮箱.txt           # Outlook provider 的邮箱素材
用于注册的邮箱.json          # Outlook provider 的邮箱状态
待注册邮箱池.txt             # email_api_pool provider 的邮箱/API 素材
待注册邮箱池状态.json        # email_api_pool 状态
注册成功的邮箱.json          # 本地账号完整状态
注册成功的邮箱.txt           # 注册成功邮箱素材
注册成功的token.txt          # Token 输出
accounts_viewer.html         # 静态账号查看器快照
```

这些文件可能包含凭据、令牌、邮箱、代理等敏感信息，默认不要提交到版本库或发给第三方。

## 9. 配置入口

WebUI 设置会写入：

```text
source/runtime_config.json
```

主要配置项：

- `email_pool_provider`：`outlook` 或 `email_api_pool`
- `sms_provider`：`smspool` 或 `168smsapi`
- `sms_providers.smspool`：SMSPool 相关配置
- `sms_providers.168smsapi`：168smsapi 相关配置
- `proxies.registration_http`：注册链路代理
- `proxies.email_login`：邮箱/拉码代理
- `proxies.oauth_browser`：OAuth 浏览器自动化代理
- `proxies.static_pool`：静态代理池
- `proxies.dynamic`：动态代理 API 配置

配置文件只应该保存你有权使用的测试凭据。

## 10. 完整主流程的注意事项

原项目的 CLI 说明中存在批量注册、代理切换、短信验证等能力，但当前脱敏包的主流程文件已被占位符破坏，不能直接作为生产可用脚本。

如果你需要继续做合法的内部测试，建议先做这些工程化恢复工作：

1. 从可信来源恢复未损坏的原始源码。
2. 清理所有历史令牌、账号快照和代理凭据。
3. 加入 `.gitignore`，排除运行数据、日志、Token、账号池和 `runtime_config.json`。
4. 为第三方 API 调用增加合规开关、速率限制、审计日志和明确的测试环境隔离。
5. 只在被授权的账号、域名和服务范围内运行。

## 11. 本次补充/修复

本次为了让项目文档和 WebUI 控制台可用，做了以下小范围改动：

- 修复 `source/web_ui.html` 中保存 SMSPool API Key 的前端语法错误。
- 修复 `source/core/db.py` 中脱敏导致的本地数据拼接/迁移语法错误。
- 修复 `source/core/registration_service.py` 中账号统计的语法错误。
- 修复 `source/core/ui_settings.py` 中保存邮箱 provider 时的未定义变量风险。
- 新增 `source/start_web_ui.py`，用于独立启动本地 WebUI。

