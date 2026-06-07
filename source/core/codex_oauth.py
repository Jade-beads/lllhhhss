# -*- coding: utf-8 -*-
"""Codex OAuth 授权码 + PKCE 最小流程实现。"""
from __future__ import annotations

import base64
import hashlib
import json
import secrets
import threading
import time
import urllib.parse
from dataclasses import dataclass
from http.server import BaseHTTPRequestHandler, HTTPServer

from core.session import BrowserSession

CODEX_AUTH_URL = "https://auth.openai.com/oauth/authorize"
CODEX_TOKEN_URL = "https://auth.openai.com/oauth/token"
CODEX_CLIENT_ID = "app_EMoamEEZ73f0CkXaXp7hrann"
CODEX_CALLBACK_PORT = 1455
CODEX_REDIRECT_PATH = "/auth/callback"
CODEX_REDIRECT_URI = f"http://localhost:{CODEX_CALLBACK_PORT}{CODEX_REDIRECT_PATH}"
CODEX_SCOPE = "openid email profile offline_access"


@dataclass
class CodexPKCECodes:
    code_verifier: str
    code_challenge: str


@dataclass
class CodexCallbackResult:
    code: str
    state: str
    error: str = ""


@dataclass
class CodexTokenBundle:
    access_token: "<REDACTED_TOKEN>"
    refresh_token: "<REDACTED_TOKEN>"
    id_token: "<REDACTED_TOKEN>"
    token_type: str
    expires_in: int
    raw: dict


class _CodexCallbackHandler(BaseHTTPRequestHandler):
    def do_GET(self):
        parsed = urllib.parse.urlparse(self.path)
        if parsed.path != CODEX_REDIRECT_PATH:
            self.send_error(404)
            return

        query = urllib.parse.parse_qs(parsed.query)
        result = CodexCallbackResult(
            code=(query.get("code") or [""])[0],
            state=(query.get("state") or [""])[0],
            error=(query.get("error") or [""])[0],
        )
        self.server.callback_result = result
        self.server.callback_event.set()

        self.send_response(302)
        self.send_header("Location", "/success")
        self.end_headers()

    def log_message(self, format, *args):
        return


class _CodexSuccessHandler(_CodexCallbackHandler):
    pass


class _CodexOAuthHTTPServer(HTTPServer):
    def __init__(self, server_address):
        super().__init__(server_address, _CodexCallbackHandler)
        self.callback_event = threading.Event()
        self.callback_result: CodexCallbackResult | None = None


class CodexOAuthServer:
    def __init__(self, port: int = CODEX_CALLBACK_PORT):
        self.port = port
        self.httpd: _CodexOAuthHTTPServer | None = None
        self.thread: threading.Thread | None = None

    def start(self) -> None:
        self.httpd = _CodexOAuthHTTPServer(("127.0.0.1", self.port))

        def _serve():
            while self.httpd:
                self.httpd.handle_request()

        self.thread = threading.Thread(target=_serve, daemon=True)
        self.thread.start()

    def wait_for_callback(self, timeout: int = 300) -> CodexCallbackResult:
        if not self.httpd:
            raise RuntimeError("Codex OAuth 本地回调服务未启动")
        if not self.httpd.callback_event.wait(timeout):
            raise TimeoutError("等待 Codex OAuth 回调超时")
        result = self.httpd.callback_result
        if not result:
            raise RuntimeError("Codex OAuth 回调结果为空")
        return result

    def stop(self) -> None:
        if self.httpd:
            try:
                self.httpd.server_close()
            finally:
                self.httpd = None


def generate_codex_pkce_codes() -> CodexPKCECodes:
    code_verifier = base64.urlsafe_b64encode(secrets.token_bytes(96)).decode("ascii").rstrip("=")
    challenge = hashlib.sha256(code_verifier.encode("utf-8")).digest()
    code_challenge = base64.urlsafe_b64encode(challenge).decode("ascii").rstrip("=")
    return CodexPKCECodes(code_verifier=code_verifier, code_challenge=code_challenge)


def generate_codex_state() -> str:
    return secrets.token_hex(16)


def build_codex_auth_url(*, state: str, pkce: CodexPKCECodes, redirect_uri: str = CODEX_REDIRECT_URI) -> str:
    params = {
        "client_id": CODEX_CLIENT_ID,
        "response_type": "code",
        "redirect_uri": redirect_uri,
        "scope": CODEX_SCOPE,
        "state": state,
        "code_challenge": pkce.code_challenge,
        "code_challenge_method": "S256",
        "prompt": "login",
        "id_token_add_organizations": "true",
        "codex_cli_simplified_flow": "true",
    }
    return f"{CODEX_AUTH_URL}?{urllib.parse.urlencode(params)}"


def exchange_codex_code_for_tokens(
    session: BrowserSession,
    *,
    code: str,
    pkce: CodexPKCECodes,
    redirect_uri: str = CODEX_REDIRECT_URI,
) -> CodexTokenBundle:
    body = urllib.parse.urlencode(
        {
            "grant_type": "authorization_code",
            "client_id": CODEX_CLIENT_ID,
            "code": code,
            "redirect_uri": redirect_uri,
            "code_verifier": pkce.code_verifier,
        }
    )
    headers = {
        "accept": "application/json",
        "content-type": "application/x-www-form-urlencoded",
        "user-agent": session.fingerprint["user_agent"],
    }
    resp = session.post(CODEX_TOKEN_URL, headers=headers, data=body)
    resp.raise_for_status()
    data = resp.json()
    return CodexTokenBundle(
        access_token="<REDACTED_TOKEN>""access_token") or ""),
        refresh_token="<REDACTED_TOKEN>""refresh_token") or ""),
        id_token="<REDACTED_TOKEN>""id_token") or ""),
        token_type=str(data.get("token_type") or ""),
        expires_in=int(data.get("expires_in") or 0),
        raw=data,
    )


def follow_codex_authorize(session: BrowserSession, prepared: dict) -> dict:
    auth_url = prepared["auth_url"]
    headers = session.get_auth_navigate_headers(referer="https://auth.openai.com/")
    resp = session.get(auth_url, headers=headers, allow_redirects=True)
    return {
        "final_url": str(resp.url),
        "status_code": int(resp.status_code),
        "history": [str(item.url) for item in getattr(resp, "history", [])],
    }


def prepare_codex_oauth_flow() -> dict:
    pkce = generate_codex_pkce_codes()
    state = generate_codex_state()
    server = CodexOAuthServer()
    server.start()
    return {
        "pkce": pkce,
        "state": state,
        "server": server,
        "auth_url": build_codex_auth_url(state=state, pkce=pkce),
        "redirect_uri": CODEX_REDIRECT_URI,
    }


def run_codex_oauth_flow(session: BrowserSession, *, timeout: int = 300) -> dict:
    prepared = prepare_codex_oauth_flow()
    return finish_codex_oauth_flow(session, prepared, timeout=timeout)


def finish_codex_oauth_flow(session: BrowserSession, prepared: dict, *, timeout: int = 300) -> dict:
    pkce = prepared["pkce"]
    state = prepared["state"]
    server = prepared["server"]
    auth_url = prepared["auth_url"]
    try:
        callback = server.wait_for_callback(timeout=timeout)
        if callback.error:
            raise RuntimeError(f"Codex OAuth 回调错误: {callback.error}")
        if callback.state != state:
            raise RuntimeError("Codex OAuth state 不匹配")
        tokens = exchange_codex_code_for_tokens(session, code=callback.code, pkce=pkce)
        return {
            "auth_url": auth_url,
            "state": state,
            "redirect_uri": CODEX_REDIRECT_URI,
            "access_token": tokens.access_token,
            "refresh_token": tokens.refresh_token,
            "id_token": tokens.id_token,
            "token_type": tokens.token_type,
            "expires_in": tokens.expires_in,
            "token_response": tokens.raw,
        }
    finally:
        time.sleep(0.1)
        server.stop()




