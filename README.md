# 脱敏源码包

本目录是从原项目生成的脱敏源码副本，未修改原项目文件。

## 内容

- `source/`：脱敏后的源码与少量说明/配置文本。
- `FILES_INCLUDED.txt`：本次打包包含的文件清单。

## 已排除内容

- `accounts/` 账号输出、token、邮箱池等运行数据。
- `cloakbrowser/` 浏览器二进制与运行时文件。
- `*.har` 抓包文件。
- `__pycache__/`、日志、缓存、生成文件。
- `runtime_config.json`、注册任务和手机号/邮箱池等包含真实配置或数据的文件。

## 脱敏处理

已对源码副本中的常见敏感内容做替换：

- API Key / Secret / Token / Refresh Token / Access Token
- 密码字段
- 带认证信息的代理 URL
- 邮箱地址
- 电话号码

脱敏占位符格式为 `<REDACTED_...>`。

## 使用

解压 zip 后查看 `source/`。如需运行项目，需要自行补充依赖、运行时配置和合法的测试凭据。

# lllhhhss
