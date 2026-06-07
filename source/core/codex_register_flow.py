# -*- coding: utf-8 -*-
"""基于 codex_register 的 Codex RT 主链路骨架。"""
from __future__ import annotations

import json
from dataclasses import dataclass

from core.codex_oauth import (
    CODEX_REDIRECT_URI,
    finish_codex_oauth_flow,
    follow_codex_authorize,
    prepare_codex_oauth_flow,
)
from core.session import BrowserSession

_AUTHORIZE_CONTINUE_URL = "https://auth.openai.com/api/accounts/authorize/continue"
_USER_REGISTER_URL = "https://auth.openai.com/api/accounts/user/register"
_EMAIL_OTP_SEND_URL = "https://auth.openai.com/api/accounts/email-otp/send"
_EMAIL_OTP_VALIDATE_URL = "https://auth.openai.com/api/accounts/email-otp/validate"
_CREATE_ACCOUNT_URL = "https://auth.openai.com/api/accounts/create_account"
_WORKSPACE_SELECT_URL = "https://auth.openai.com/api/accounts/workspace/select"


@dataclass
class CodexRegisterFlowArtifacts:
    prepared: dict
    authorize_follow_result: dict | None = None
    authorize_result: dict | None = None
    register_result: dict | None = None
    email_send_result: dict | None = None
    email_validate_result: dict | None = None
    create_account_result: dict | None = None
    workspace_select_result: dict | None = None
    token_result: dict | None = None


@dataclass
class CodexRegisterFlowResult:
    auth_url: str
    state: str
    redirect_uri: str
    authorize_result: dict
    register_result: dict
    email_send_result: dict
    email_validate_result: dict
    create_account_result: dict
    workspace_select_result: dict
    token_result: dict


def _auth_json_headers(session: BrowserSession, *, referer: str) -> dict:
    headers = session.get_auth_headers(referer=referer)
    headers["accept"] = "application/json"
    headers["origin"] = "https://auth.openai.com"
    return headers


def start_codex_register_flow(session: BrowserSession) -> CodexRegisterFlowArtifacts:
    prepared = prepare_codex_oauth_flow()
    authorize_follow_result = follow_codex_authorize(session, prepared)
    return CodexRegisterFlowArtifacts(prepared=prepared, authorize_follow_result=authorize_follow_result)


def codex_register_authorize_continue(
    session: BrowserSession,
    *,
    email: str,
    sentinel_header: str | None = None,
) -> dict:
    headers = _auth_json_headers(session, referer="https://auth.openai.com/create-account")
    if sentinel_header:
        headers["openai-sentinel-token"] = sentinel_header
    body = json.dumps(
        {
            "username": {"value": email, "kind": "email"},
            "screen_hint": "signup",
        }
    )
    resp = session.post(_AUTHORIZE_CONTINUE_URL, headers=headers, data=body)
    resp.raise_for_status()
    return resp.json()


def codex_register_set_password(
    session: BrowserSession,
    *,
    email: str,
    password: "<REDACTED_PASSWORD>",
    sentinel_header: str | None = None,
) -> dict:
    headers = _auth_json_headers(session, referer="https://auth.openai.com/create-account/password")
    if sentinel_header:
        headers["openai-sentinel-token"] = sentinel_header
    body = json.dumps({"password": password, "username": email})
    resp = session.post(_USER_REGISTER_URL, headers=headers, data=body)
    resp.raise_for_status()
    return resp.json()


def codex_register_send_email_otp(session: BrowserSession) -> dict:
    headers = _auth_json_headers(session, referer="https://auth.openai.com/create-account/password")
    resp = session.get(_EMAIL_OTP_SEND_URL, headers=headers)
    resp.raise_for_status()
    return {"status_code": int(resp.status_code), "body": resp.text}


def codex_register_validate_email_otp(
    session: BrowserSession,
    *,
    code: str,
    sentinel_header: str | None = None,
) -> dict:
    headers = _auth_json_headers(session, referer="https://auth.openai.com/email-verification")
    if sentinel_header:
        headers["openai-sentinel-token"] = sentinel_header
    body = json.dumps({"code": code})
    resp = session.post(_EMAIL_OTP_VALIDATE_URL, headers=headers, data=body)
    resp.raise_for_status()
    return resp.json()


def codex_register_create_account(
    session: BrowserSession,
    *,
    name: str,
    birthdate: str,
    so_header: str | None = None,
) -> dict:
    headers = _auth_json_headers(session, referer="https://auth.openai.com/about-you")
    if so_header:
        headers["openai-sentinel-so-token"] = so_header
    body = json.dumps({"name": name, "birthdate": birthdate})
    resp = session.post(_CREATE_ACCOUNT_URL, headers=headers, data=body)
    resp.raise_for_status()
    return resp.json()


def codex_register_select_workspace(
    session: BrowserSession,
    *,
    workspace_id: str,
) -> dict:
    headers = _auth_json_headers(session, referer="https://auth.openai.com/sign-in-with-chatgpt/codex/consent")
    body = json.dumps({"workspace_id": workspace_id})
    resp = session.post(_WORKSPACE_SELECT_URL, headers=headers, data=body)
    resp.raise_for_status()
    return resp.json()


def finish_codex_register_flow(
    session: BrowserSession,
    artifacts: CodexRegisterFlowArtifacts,
    *,
    timeout: int = 300,
) -> dict:
    result = finish_codex_oauth_flow(session, artifacts.prepared, timeout=timeout)
    artifacts.token_result = result
    return result


