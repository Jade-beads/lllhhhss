# -*- coding: utf-8 -*-
"""
浏览器指纹与 HTTP 客户端配置

要点：
    - USER_AGENT 与 IMPERSONATE 必须严格对齐 Chrome 主版本号
      （curl_cffi 用 IMPERSONATE 决定 TLS/JA3/HTTP2 指纹，UA 决定声明版本）
    - 版本不一致 → sentinel 极易识破
"""
import random


FINGERPRINT_TEMPLATES = [
    {
        "name": "chrome142-win-ja-1080p-16c",
        "user_agent": (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) "
            "Chrome/142.0.0.0 Safari/537.36"
        ),
        "sec_ch_ua": '"Chromium";v="142", "Google Chrome";v="142", "Not_A Brand";v="99"',
        "sec_ch_ua_platform": '"Windows"',
        "sec_ch_ua_mobile": "?0",
        "impersonate": "chrome142",
        "accept_language": "ja-JP,ja;q=0.9,en-US;q=0.8,en;q=0.7",
        "oai_language": "ja-JP",
        "sentinel_language": "ja-JP",
        "sentinel_languages": "ja-JP,ja,en-US,en",
        "timezone_offset": "+0900",
        "timezone_label": "日本標準時",
        "screen_width": 1920,
        "screen_height": 1080,
        "hardware_concurrency": 16,
    },
    {
        "name": "chrome142-win-ja-1440p-12c",
        "user_agent": (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) "
            "Chrome/142.0.0.0 Safari/537.36"
        ),
        "sec_ch_ua": '"Chromium";v="142", "Google Chrome";v="142", "Not_A Brand";v="99"',
        "sec_ch_ua_platform": '"Windows"',
        "sec_ch_ua_mobile": "?0",
        "impersonate": "chrome142",
        "accept_language": "ja-JP,ja;q=0.9,en-US;q=0.8,en;q=0.7",
        "oai_language": "ja-JP",
        "sentinel_language": "ja-JP",
        "sentinel_languages": "ja-JP,ja,en-US,en",
        "timezone_offset": "+0900",
        "timezone_label": "日本標準時",
        "screen_width": 2560,
        "screen_height": 1440,
        "hardware_concurrency": 12,
    },
    {
        "name": "chrome142-win-en-1080p-8c",
        "user_agent": (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) "
            "Chrome/142.0.0.0 Safari/537.36"
        ),
        "sec_ch_ua": '"Chromium";v="142", "Google Chrome";v="142", "Not_A Brand";v="99"',
        "sec_ch_ua_platform": '"Windows"',
        "sec_ch_ua_mobile": "?0",
        "impersonate": "chrome142",
        "accept_language": "en-US,en;q=0.9",
        "oai_language": "en-US",
        "sentinel_language": "en-US",
        "sentinel_languages": "en-US,en,ja-JP,ja",
        "timezone_offset": "+0900",
        "timezone_label": "Japan Standard Time",
        "screen_width": 1920,
        "screen_height": 1080,
        "hardware_concurrency": 8,
    },
]


def choose_fingerprint_template() -> dict:
    return dict(random.choice(FINGERPRINT_TEMPLATES))


DEFAULT_FINGERPRINT = FINGERPRINT_TEMPLATES[0]

# ---------- UA / Client Hints ----------
USER_AGENT = DEFAULT_FINGERPRINT["user_agent"]
SEC_CH_UA = DEFAULT_FINGERPRINT["sec_ch_ua"]
SEC_CH_UA_PLATFORM = DEFAULT_FINGERPRINT["sec_ch_ua_platform"]
SEC_CH_UA_MOBILE = DEFAULT_FINGERPRINT["sec_ch_ua_mobile"]

# ---------- curl_cffi 模拟浏览器 ----------
# 与 USER_AGENT 中声明的 Chrome 版本必须对齐
IMPERSONATE = DEFAULT_FINGERPRINT["impersonate"]

# ---------- HTTP 超时 ----------
REQUEST_TIMEOUT = 60  # 秒


