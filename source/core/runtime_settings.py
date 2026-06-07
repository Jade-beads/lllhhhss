# -*- coding: utf-8 -*-
from __future__ import annotations

from config import EMAIL_SOURCE
from config.proxy import fetch_api_proxy
from core.ui_settings import load_ui_settings


def get_runtime_proxy(scope: str) -> str | None:
    settings = load_ui_settings()
    proxies = settings.get("proxies") or {}
    dynamic = proxies.get("dynamic") or {}
    if bool(dynamic.get("enabled")) and str(dynamic.get("api_url") or "").strip():
        try:
            fetched = fetch_api_proxy()
            if fetched:
                return fetched
        except Exception:
            pass
    value = str(proxies.get(scope) or "").strip()
    return value or None


def get_runtime_sms_provider() -> str:
    settings = load_ui_settings()
    provider = str(settings.get("sms_provider") or "smspool").strip().lower()
    if provider in {"smspool", "168smsapi"}:
        return provider
    return "smspool"


def get_runtime_smspool_config() -> dict:
    settings = load_ui_settings()
    smspool = ((settings.get("sms_providers") or {}).get("smspool") or {})
    return {
        "api_key": str(smspool.get("api_key") or "").strip(),
        "service_id": str(smspool.get("service_id") or "671").strip(),
        "service_name": str(smspool.get("service_name") or "OpenAI / ChatGPT").strip(),
        "country": str(smspool.get("country") or "1").strip(),
    }


def get_runtime_168smsapi_config() -> dict:
    settings = load_ui_settings()
    provider = ((settings.get("sms_providers") or {}).get("168smsapi") or {})
    return {
        "country": str(provider.get("country") or "1").strip(),
    }


def get_runtime_email_pool_provider() -> str:
    settings = load_ui_settings()
    provider = str(settings.get("email_pool_provider") or EMAIL_SOURCE or "outlook").strip().lower()
    if provider in {"outlook", "email_api_pool"}:
        return provider
    return "outlook"


