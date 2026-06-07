"""当前项目内的 OAuthBrowser 适配层（移植自 zhuceji）。"""
from __future__ import annotations

import os
import time
from pathlib import Path
from typing import Callable, Iterable, Optional
from urllib.parse import urlparse

from playwright.sync_api import sync_playwright


_CLOAKBROWSER_EXE = Path(__file__).resolve().parent.parent / "cloakbrowser" / "chrome.exe"


def _detect_browser_executable() -> str:
    return str(_CLOAKBROWSER_EXE) if _CLOAKBROWSER_EXE.exists() else ""


def _build_proxy_config(proxy: Optional[str]) -> Optional[dict]:
    if not proxy:
        return None
    parsed = urlparse(proxy)
    if not parsed.scheme or not parsed.hostname or not parsed.port:
        return {"server": proxy}
    scheme = parsed.scheme.lower()
    if scheme == "socks5h":
        scheme = "socks5"
    if scheme.startswith("socks5") and (parsed.username or parsed.password):
        return None
    config = {"server": f"{scheme}://{parsed.hostname}:{parsed.port}"}
    if parsed.username:
        config["username"] = parsed.username
    if parsed.password:
        "<REDACTED_PASSWORD>""password"] = parsed.password
    return config


class OAuthBrowser:
    def __init__(
        self,
        *,
        proxy: Optional[str] = None,
        headless: bool = False,
        chrome_user_data_dir: str = "",
        chrome_cdp_url: str = "",
        browser_executable_path: str = "",
        log_fn: Callable[[str], None] = print,
    ):
        self.proxy = proxy
        self.headless = headless
        self.chrome_user_data_dir = chrome_user_data_dir
        self.chrome_cdp_url = chrome_cdp_url
        self.browser_executable_path = browser_executable_path or _detect_browser_executable()
        self.log = log_fn
        self._pw = None
        self.browser = None
        self.context = None
        self.page = None
        self._persistent = False

    def __enter__(self):
        self._pw = sync_playwright().start()
        proxy_cfg = _build_proxy_config(self.proxy)
        if self.proxy and proxy_cfg is None:
            self.log(f"[OAuthBrowser] 当前浏览器不支持带认证的 socks5 代理，已降级为直连: {self.proxy}")

        if self.chrome_cdp_url:
            self.browser = self._pw.chromium.connect_over_cdp(self.chrome_cdp_url)
            self.context = self.browser.contexts[0] if self.browser.contexts else self.browser.new_context()
            pages = self.context.pages
            self.page = pages[0] if pages else self.context.new_page()
        elif self.chrome_user_data_dir:
            launch_kwargs = {
                "channel": "chrome",
                "headless": False,
            }
            if proxy_cfg:
                launch_kwargs["proxy"] = proxy_cfg
            self.context = self._pw.chromium.launch_persistent_context(
                self.chrome_user_data_dir,
                **launch_kwargs,
            )
            self._persistent = True
            pages = self.context.pages
            self.page = pages[0] if pages else self.context.new_page()
        else:
            launch_kwargs = {"headless": self.headless}
            if self.browser_executable_path:
                launch_kwargs["executable_path"] = self.browser_executable_path
                self.log(f"[OAuthBrowser] 使用自定义浏览器内核: {self.browser_executable_path}")
            if proxy_cfg:
                launch_kwargs["proxy"] = proxy_cfg
            self.browser = self._pw.chromium.launch(**launch_kwargs)
            self.context = self.browser.new_context()
            self.page = self.context.new_page()

        return self

    def __exit__(self, exc_type, exc, tb):
        try:
            if self._persistent:
                if self.context:
                    self.context.close()
            else:
                try:
                    if self.context:
                        self.context.close()
                finally:
                    if self.browser:
                        self.browser.close()
        finally:
            if self._pw:
                self._pw.stop()

    def pages(self) -> list:
        if not self.context:
            return []
        pages = [page for page in self.context.pages if not page.is_closed()]
        return pages or ([self.page] if self.page else [])

    def active_page(self):
        pages = self.pages()
        return pages[-1] if pages else self.page

    def goto(self, url: str, *, wait_until: str = "networkidle", timeout: int = 30000) -> None:
        self.active_page().goto(url, wait_until=wait_until, timeout=timeout)

    def cookies(self) -> list[dict]:
        return list(self.context.cookies()) if self.context else []

    def cookie_value(self, *names: str, domain_substrings: Iterable[str] = ()) -> str:
        wanted = {name for name in names if name}
        domain_filters = tuple(filter(None, domain_substrings))
        for cookie in self.cookies():
            if wanted and cookie.get("name") not in wanted:
                continue
            domain = cookie.get("domain", "")
            if domain_filters and not any(part in domain for part in domain_filters):
                continue
            return cookie.get("value", "")
        return ""


