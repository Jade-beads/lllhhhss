# -*- coding: utf-8 -*-
from __future__ import annotations

import json
from pathlib import Path

_DEFAULT_EMAIL_SOURCE = "outlook"
_DEFAULT_SMSPOOL_API_KEY = ""
_DEFAULT_SMSPOOL_SERVICE_ID = "671"
_DEFAULT_SMSPOOL_SERVICE_NAME = "OpenAI / ChatGPT"
_DEFAULT_SMSPOOL_COUNTRY = "1"

_PROJECT_ROOT = Path(__file__).resolve().parent.parent
_SETTINGS_PATH = _PROJECT_ROOT / "runtime_config.json"
_LEGACY_SETTINGS_PATH = _PROJECT_ROOT / "ui_settings.json"

_DEFAULTS = {
    "sms_provider": "smspool",
    "email_pool_provider": _DEFAULT_EMAIL_SOURCE,
    "sms_providers": {
        "smspool": {
            "api_key": _DEFAULT_SMSPOOL_API_KEY,
            "service_id": _DEFAULT_SMSPOOL_SERVICE_ID,
            "service_name": _DEFAULT_SMSPOOL_SERVICE_NAME,
            "country": _DEFAULT_SMSPOOL_COUNTRY,
        },
        "168smsapi": {
            "country": _DEFAULT_SMSPOOL_COUNTRY,
        },
    },
    "proxies": {
        "registration_http": "",
        "email_login": "",
        "oauth_browser": "",
        "email_api_use_proxy": False,
        "static_pool": [],
        "dynamic": {
            "enabled": False,
            "api_url": "",
            "protocol": "socks5h",
            "retry_max": 5,
        },
    },
}


def _load_json_file(path: Path) -> dict | None:
    if not path.exists():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return None
    return data if isinstance(data, dict) else None


def _merge_settings(data: dict | None) -> dict:
    merged = json.loads(json.dumps(_DEFAULTS, ensure_ascii=False))
    if not isinstance(data, dict):
        return merged
    merged.update({k: v for k, v in data.items() if k in merged and not isinstance(merged[k], dict)})
    for key in ("sms_providers", "proxies"):
        if isinstance(data.get(key), dict):
            merged[key].update(data[key])
    if isinstance(data.get("sms_providers", {}).get("smspool"), dict):
        merged["sms_providers"]["smspool"].update(data["sms_providers"]["smspool"])
    if isinstance(data.get("sms_providers", {}).get("168smsapi"), dict):
        merged["sms_providers"]["168smsapi"].update(data["sms_providers"]["168smsapi"])
    return merged


def load_ui_settings() -> dict:
    current = _load_json_file(_SETTINGS_PATH)
    if current is not None:
        return _merge_settings(current)
    legacy = _load_json_file(_LEGACY_SETTINGS_PATH)
    return _merge_settings(legacy)


def get_ui_settings_meta() -> dict:
    exists = _SETTINGS_PATH.exists()
    mtime = ""
    if exists:
        try:
            mtime = _SETTINGS_PATH.stat().st_mtime_ns
        except Exception:
            mtime = ""
    return {
        "path": str(_SETTINGS_PATH),
        "exists": exists,
        "mtime_ns": mtime,
        "legacy_fallback": _LEGACY_SETTINGS_PATH.exists(),
    }


def save_ui_settings(data: dict) -> dict:
    merged = load_ui_settings()
    if isinstance(data.get("sms_provider"), str):
        merged["sms_provider"] = data["sms_provider"].strip() or "smspool"
    if isinstance(data.get("email_pool_provider"), str):
        merged["email_pool_provider"] = data["email_pool_provider"].strip() or "outlook"
    if isinstance(data.get("proxies"), dict):
        for key in ("registration_http", "email_login", "oauth_browser"):
            if key in data["proxies"]:
                merged["proxies"][key] = str(data["proxies"][key] or "").strip()
        if "email_api_use_proxy" in data["proxies"]:
            merged["proxies"]["email_api_use_proxy"] = bool(data["proxies"]["email_api_use_proxy"])
        if isinstance(data["proxies"].get("static_pool"), list):
            merged["proxies"]["static_pool"] = data["proxies"]["static_pool"]
        else:
            legacy_pool = []
            if isinstance(data["proxies"].get("pool"), list):
                legacy_pool.extend(data["proxies"]["pool"])
            if isinstance(data["proxies"].get("kookeey_pool"), list):
                legacy_pool.extend(data["proxies"]["kookeey_pool"])
            if legacy_pool:
                merged["proxies"]["static_pool"] = legacy_pool
        dynamic = data["proxies"].get("dynamic")
        if isinstance(dynamic, dict):
            merged["proxies"]["dynamic"].update(dynamic)
    if isinstance(data.get("sms_providers"), dict):
        smspool = data["sms_providers"].get("smspool")
        if isinstance(smspool, dict):
            for key in merged["sms_providers"]["smspool"].keys():
                if key in smspool:
                    merged["sms_providers"]["smspool"][key] = str(smspool[key] or "").strip()
        sms168 = data["sms_providers"].get("168smsapi")
        if isinstance(sms168, dict):
            for key in merged["sms_providers"]["168smsapi"].keys():
                if key in sms168:
                    merged["sms_providers"]["168smsapi"][key] = str(sms168[key] or "").strip()
    _SETTINGS_PATH.write_text(json.dumps(merged, ensure_ascii=False, indent=2), encoding="utf-8")
    return merged


