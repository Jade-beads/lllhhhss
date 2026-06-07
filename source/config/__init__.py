# -*- coding: utf-8 -*-
"""
config 包的统一入口。

为保留 `from config import USER_AGENT` 这种历史用法，本文件把所有子模块的常量
重新导出到包顶层。新代码推荐按子模块直接导入：
    from config.email import EMAIL_SOURCE
    from config.proxy import pick_proxy

子模块清单：
    config.browser           浏览器指纹 / curl_cffi impersonate / HTTP 超时
    config.openai_protocol   OpenAI OAuth 固定参数 / Sentinel 版本
    config.proxy             代理池 + 随机抽取
    config.register          注册默认信息（邮箱、密码、名称、生日）
    config.email             Outlook 邮箱账号池 + OTP 轮询
    config.twofa             2FA 开关
"""

# ---------- 浏览器 / HTTP ----------
from config.browser import (
    USER_AGENT,
    SEC_CH_UA,
    SEC_CH_UA_PLATFORM,
    SEC_CH_UA_MOBILE,
    IMPERSONATE,
    REQUEST_TIMEOUT,
    choose_fingerprint_template,
)

# ---------- OpenAI 协议 ----------
from config.openai_protocol import (
    OPENAI_CLIENT_ID,
    OPENAI_SCOPE,
    OPENAI_AUDIENCE,
    OPENAI_REDIRECT_URI,
    SENTINEL_SV,
)

# ---------- 代理池 ----------
from config.proxy import (
    PROXY_POOL,
    pick_proxy,
    PROXY,
)

# ---------- 注册默认信息 ----------
from config.register import (
    REGISTER_EMAIL,
    REGISTER_PASSWORD,
    REGISTER_NAME,
    REGISTER_BIRTHDAY,
)

# ---------- 邮箱服务 / 手机号验证分支 ----------
from config.email import (
    USE_EMAIL_SERVICE,
    EMAIL_SOURCE,
    PHONE_VERIFICATION_MODE,
    PHONE_VERIFICATION_ENABLED,
    OUTLOOK_ACCOUNTS_FILE,
    EMAIL_API_POOL_FILE,
    OUTLOOK_API_BASE,
    OTP_POLL_INTERVAL,
    OTP_MAX_WAIT,
    OTP_SETTLE_SECONDS,
)

# ---------- SMSPool ----------
from config.smspool import (
    SMSPOOL_API_KEY,
    SMSPOOL_SERVICE_ID,
    SMSPOOL_SERVICE_NAME,
    SMSPOOL_COUNTRY,
    SMSPOOL_COUNTRY_NAME,
    SMSPOOL_POOL,
    SMSPOOL_MAX_PRICE,
    SMSPOOL_PRICING_OPTION,
    SMSPOOL_AREACODE,
    SMSPOOL_EXCLUDE,
    SMSPOOL_MAX_SUCCESS_PER_NUMBER,
    SMSPOOL_OTP_TIMEOUT,
    SMSPOOL_MAX_ATTEMPTS,
)

# ---------- Codex RT ----------
from config.codex_rt import ENABLE_CODEX_RT

# ---------- 2FA ----------
from config.twofa import ENABLE_2FA


__all__ = [
    # browser
    "USER_AGENT", "SEC_CH_UA", "SEC_CH_UA_PLATFORM", "SEC_CH_UA_MOBILE",
    "IMPERSONATE", "REQUEST_TIMEOUT", "choose_fingerprint_template",
    # openai_protocol
    "OPENAI_CLIENT_ID", "OPENAI_SCOPE", "OPENAI_AUDIENCE", "OPENAI_REDIRECT_URI",
    "SENTINEL_SV",
    # proxy
    "PROXY_POOL", "pick_proxy", "PROXY",
    # register
    "REGISTER_EMAIL", "REGISTER_PASSWORD", "REGISTER_NAME", "REGISTER_BIRTHDAY",
    # email
    "USE_EMAIL_SERVICE", "EMAIL_SOURCE", "PHONE_VERIFICATION_MODE", "PHONE_VERIFICATION_ENABLED",
    "OUTLOOK_ACCOUNTS_FILE", "EMAIL_API_POOL_FILE", "OUTLOOK_API_BASE",
    "OTP_POLL_INTERVAL", "OTP_MAX_WAIT", "OTP_SETTLE_SECONDS",
    # smspool
    "SMSPOOL_API_KEY", "SMSPOOL_SERVICE_ID", "SMSPOOL_SERVICE_NAME", "SMSPOOL_COUNTRY",
    "SMSPOOL_COUNTRY_NAME", "SMSPOOL_POOL", "SMSPOOL_MAX_PRICE", "SMSPOOL_PRICING_OPTION", "SMSPOOL_AREACODE",
    "SMSPOOL_EXCLUDE", "SMSPOOL_MAX_SUCCESS_PER_NUMBER", "SMSPOOL_OTP_TIMEOUT", "SMSPOOL_MAX_ATTEMPTS",
    # codex_rt
    "ENABLE_CODEX_RT",
    # twofa
    "ENABLE_2FA",
]


