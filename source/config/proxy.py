# -*- coding: utf-8 -*-
"""
代理池配置逻辑。

真实配置统一从 runtime_config.json 读取；本文件仅保留代理获取与校验函数。
"""
import random

from core.ui_settings import load_ui_settings


def _proxy_settings() -> dict:
    return (load_ui_settings().get("proxies") or {})


def _proxy_pool() -> list[str]:
    return [str(x).strip() for x in (_proxy_settings().get("static_pool") or []) if str(x).strip()]


def _dynamic_proxy_config() -> dict:
    return (_proxy_settings().get("dynamic") or {})


def fetch_api_proxy() -> str:
    """从动态代理 API 获取一个可用的代理。"""
    import requests

    cfg = _dynamic_proxy_config()
    api_url = str(cfg.get("api_url") or "").strip()
    protocol = str(cfg.get("protocol") or "socks5h").strip() or "socks5h"
    if not api_url:
        return ""
    try:
        r = requests.get(api_url, timeout=15)
        if r.status_code == 200 and r.text.strip():
            proxy = r.text.strip()
            parts = proxy.split(":")
            if len(parts) >= 4:
                host, port, user, password = "<REDACTED_PASSWORD>", parts[1], parts[2], parts[3]
                return f"{protocol}://{user}:{password}@{host}:{port}"
            if proxy.startswith(("http://", "https://", "socks5://", "socks5h://")):
                return proxy
            return f"{protocol}://{proxy}"
    except Exception:
        pass
    return ""


def _validate_proxy(proxy: str) -> bool:
    from curl_cffi.requests import Session
    try:
        s = Session(impersonate='chrome142', proxies={'all': proxy}, verify=False)
        r = s.get('https://httpbin.org/ip', timeout=10)
        return r.status_code == 200
    except Exception:
        return False


def pick_proxy() -> str:
    """优先从动态 API 获取，失败后回退静态池。"""
    dynamic = _dynamic_proxy_config()
    retry_max = int(dynamic.get("retry_max") or 5)
    if bool(dynamic.get("enabled")):
        for _ in range(retry_max):
            api_proxy = fetch_api_proxy()
            if api_proxy and _validate_proxy(api_proxy):
                return api_proxy

    all_proxies = _proxy_pool()
    if all_proxies:
        return random.choice(all_proxies)
    return ""


PROXY_POOL = _proxy_pool()
PROXY = pick_proxy()


