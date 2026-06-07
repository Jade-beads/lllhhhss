# -*- coding: utf-8 -*-
"""
邮箱账号池与手机号验证分支配置。

默认仍走 Outlook 邮箱池；如需在创建账号后插入手机号验证分支，
可通过 PHONE_VERIFICATION_MODE 切换到自定义实现。
"""

# True: REGISTER_EMAIL 留空时自动从 Outlook 领取邮箱并自动取 OTP
# False: 走人工输入邮箱 + 人工填 OTP 的流程
USE_EMAIL_SERVICE = True

# 账号来源标识。默认保持历史行为。
EMAIL_SOURCE = "outlook"

# 创建账号后的手机号验证模式：
#   - disabled 不启用手机号验证分支
#   - custom   使用 core.phone_verification_custom 的实现
PHONE_VERIFICATION_MODE = "disabled"
PHONE_VERIFICATION_ENABLED = False


# ============================================================
# Outlook 模式（外购账号池 + 取信服务）
# ============================================================

# Outlook 原始素材文件（仅 Outlook provider 使用）
OUTLOOK_ACCOUNTS_FILE = "outlook邮箱池.txt"

# 邮箱池 API 素材文件（仅 email_api_pool provider 使用）
EMAIL_API_POOL_FILE = "待注册邮箱池.txt"

# 取邮件 API 的根 URL（双协议 graph + imap，自动回退）
OUTLOOK_API_BASE = "https://mail.chatai.codes"


# ============================================================
# OTP 轮询参数
# ============================================================

OTP_POLL_INTERVAL = 6
OTP_MAX_WAIT = 90

# Outlook 双协议取件：抓到一封 OTP 后再多等多少秒看是否有更晚到达的邮件。
OTP_SETTLE_SECONDS = 5


