# -*- coding: utf-8 -*-
"""Codex OAuth 授权阶段 HTTP 主链路。"""
from __future__ import annotations

import json
from dataclasses import dataclass

from core.codex_oauth import prepare_codex_oauth_flow, finish_codex_oauth_flow
from core.session import BrowserSession

_AUTHORIZE_CONTINUE_URL = "https://auth.openai.com/api/accounts/authorize/continue"
_CLIENT_AUTH_SESSION_DUMP_URL = "https://auth.openai.com/api/accounts/client_auth_session_dump"
_EMAIL_OTP_SEND_URL = "https://auth.openai.com/api/accounts/email-otp/send"
_EMAIL_OTP_RESEND_URL = "https://auth.openai.com/api/accounts/email-otp/resend"
_EMAIL_OTP_VALIDATE_URL = "https://auth.openai.com/api/accounts/email-otp/validate"
_ADD_PHONE_SEND_URL = "https://auth.openai.com/api/accounts/add-phone/send"
_PHONE_OTP_VALIDATE_URL = "https://auth.openai.com/api/accounts/phone-otp/validate"


@dataclass
class CodexHTTPFlowArtifacts:
    prepared: dict
    authorize_follow_result: dict | None = None
    login_session_dump: dict | None = None
    authorize_continue_result: dict | None = None
    continue_follow_result: dict | None = None
    email_send_result: dict | None = None
    email_resend_result: dict | None = None
    email_session_dump: dict | None = None
    email_otp_result: dict | None = None
    phone_send_result: dict | None = None
    phone_verify_result: dict | None = None
    token_result: dict | None = None


@dataclass
class CodexHTTPFlowResult:
    auth_url: str
    state: str
    redirect_uri: str
    authorize_continue_result: dict
    continue_follow_result: dict
    email_send_result: dict
    email_session_dump: dict
    email_otp_result: dict
    phone_send_result: dict
    phone_verify_result: dict
    token_result: dict


def _build_auth_json_headers(session: BrowserSession, *, referer: str) -> dict:
    headers = session.get_auth_headers(referer=referer)
    headers["accept"] = "application/json"
    headers["origin"] = "https://auth.openai.com"
    return headers


def codex_client_auth_session_dump(session: BrowserSession, *, referer: str) -> dict:
    headers = _build_auth_json_headers(session, referer=referer)
    resp = session.get(_CLIENT_AUTH_SESSION_DUMP_URL, headers=headers)
    resp.raise_for_status()
    return resp.json()


def codex_authorize_continue(
    session: BrowserSession,
    *,
    email: str,
    sentinel_header: str | None = None,
) -> dict:
    headers = _build_auth_json_headers(session, referer="https://auth.openai.com/log-in")
    if sentinel_header:
        headers["openai-sentinel-token"] = sentinel_header
    body = json.dumps({"username": {"kind": "email", "value": email}})
    resp = session.post(_AUTHORIZE_CONTINUE_URL, headers=headers, data=body)
    resp.raise_for_status()
    return resp.json()


def codex_send_email_otp(session: BrowserSession) -> dict:
    headers = _build_auth_json_headers(session, referer="https://auth.openai.com/email-verification")
    resp = session.get(_EMAIL_OTP_SEND_URL, headers=headers)
    resp.raise_for_status()
    return {"status_code": int(resp.status_code), "body": resp.text}


def codex_resend_email_otp(session: BrowserSession) -> dict:
    headers = _build_auth_json_headers(session, referer="https://auth.openai.com/email-verification")
    resp = session.post(_EMAIL_OTP_RESEND_URL, headers=headers, data="")
    resp.raise_for_status()
    return resp.json()


def codex_validate_email_otp(
    session: BrowserSession,
    *,
    code: str,
    sentinel_header: str | None = None,
) -> dict:
    headers = _build_auth_json_headers(session, referer="https://auth.openai.com/email-verification")
    if sentinel_header:
        headers["openai-sentinel-token"] = sentinel_header
    body = json.dumps({"code": code})
    resp = session.post(_EMAIL_OTP_VALIDATE_URL, headers=headers, data=body)
    resp.raise_for_status()
    return resp.json()


def codex_send_phone_number(session: BrowserSession, *, phone_number: str) -> dict:
    headers = _build_auth_json_headers(session, referer="https://auth.openai.com/add-phone")
    body = json.dumps({"phone_number": phone_number})
    resp = session.post(_ADD_PHONE_SEND_URL, headers=headers, data=body)
    resp.raise_for_status()
    return resp.json()


def codex_validate_phone_otp(session: BrowserSession, *, code: str) -> dict:
    headers = _build_auth_json_headers(session, referer="https://auth.openai.com/phone-verification")
    body = json.dumps({"code": code})
    resp = session.post(_PHONE_OTP_VALIDATE_URL, headers=headers, data=body)
    resp.raise_for_status()
    return resp.json()


def start_codex_http_oauth_flow() -> CodexHTTPFlowArtifacts:
    prepared = prepare_codex_oauth_flow()
    return CodexHTTPFlowArtifacts(prepared=prepared)


def codex_http_dump_login_session(session: BrowserSession, artifacts: CodexHTTPFlowArtifacts) -> dict:
    result = codex_client_auth_session_dump(session, referer="https://auth.openai.com/log-in-or-create-account")
    artifacts.login_session_dump = result
    return result


def codex_http_authorize_continue(
    session: BrowserSession,
    artifacts: CodexHTTPFlowArtifacts,
    *,
    email: str,
    sentinel_header: str | None = None,
) -> dict:
    result = codex_authorize_continue(session, email=email, sentinel_header=sentinel_header)
    artifacts.authorize_continue_result = result
    return result


def codex_http_follow_continue_url(session: BrowserSession, artifacts: CodexHTTPFlowArtifacts) -> dict:
    continue_url = str((artifacts.authorize_continue_result or {}).get("continue_url") or "").strip()
    if not continue_url:
        raise RuntimeError("authorize_continue_result 缺少 continue_url")
    headers = session.get_auth_navigate_headers(referer="https://auth.openai.com/log-in")
    headers["sec-fetch-site"] = "same-origin"
    resp = session.get(continue_url, headers=headers, allow_redirects=True)
    result = {
        "continue_url": continue_url,
        "final_url": str(resp.url),
        "status_code": int(resp.status_code),
        "history": [str(item.url) for item in getattr(resp, "history", [])],
    }
    artifacts.continue_follow_result = result
    return result


def codex_http_send_email_otp(session: BrowserSession, artifacts: CodexHTTPFlowArtifacts) -> dict:
    result = codex_send_email_otp(session)
    artifacts.email_send_result = result
    return result


def codex_http_resend_email_otp(session: BrowserSession, artifacts: CodexHTTPFlowArtifacts) -> dict:
    result = codex_resend_email_otp(session)
    artifacts.email_resend_result = result
    return result


def codex_http_dump_email_session(session: BrowserSession, artifacts: CodexHTTPFlowArtifacts) -> dict:
    result = codex_client_auth_session_dump(session, referer="https://auth.openai.com/email-verification")
    artifacts.email_session_dump = result
    return result


def codex_http_submit_email_otp(
    session: BrowserSession,
    artifacts: CodexHTTPFlowArtifacts,
    *,
    code: str,
    sentinel_header: str | None = None,
) -> dict:
    result = codex_validate_email_otp(session, code=code, sentinel_header=sentinel_header)
    artifacts.email_otp_result = result
    return result


def codex_http_submit_phone_number(
    session: BrowserSession,
    artifacts: CodexHTTPFlowArtifacts,
    *,
    phone_number: str,
) -> dict:
    result = codex_send_phone_number(session, phone_number=phone_number)
    artifacts.phone_send_result = result
    return result


def codex_http_submit_phone_otp(
    session: BrowserSession,
    artifacts: CodexHTTPFlowArtifacts,
    *,
    code: str,
) -> dict:
    result = codex_validate_phone_otp(session, code=code)
    artifacts.phone_verify_result = result
    return result


def codex_http_finish_oauth_flow(
    session: BrowserSession,
    artifacts: CodexHTTPFlowArtifacts,
    *,
    timeout: int = 300,
) -> dict:
    result = finish_codex_oauth_flow(session, artifacts.prepared, timeout=timeout)
    artifacts.token_result = result
    return result


def run_codex_http_oauth_flow(
    session: BrowserSession,
    *,
    email: str,
    email_otp_code: str,
    phone_number: str,
    phone_otp_code: str,
    authorize_continue_sentinel_header: str | None = None,
    email_otp_sentinel_header: str | None = None,
    timeout: int = 300,
) -> CodexHTTPFlowResult:
    artifacts = start_codex_http_oauth_flow()
    authorize_continue_result = codex_http_authorize_continue(
        session,
        artifacts,
        email=email,
        sentinel_header=authorize_continue_sentinel_header,
    )
    continue_follow_result = codex_http_follow_continue_url(session, artifacts)
    email_send_result = codex_http_send_email_otp(session, artifacts)
    email_session_dump = codex_http_dump_email_session(session, artifacts)
    email_otp_result = codex_http_submit_email_otp(
        session,
        artifacts,
        code=email_otp_code,
        sentinel_header=email_otp_sentinel_header,
    )
    phone_send_result = codex_http_submit_phone_number(
        session,
        artifacts,
        phone_number=phone_number,
    )
    phone_verify_result = codex_http_submit_phone_otp(
        session,
        artifacts,
        code=phone_otp_code,
    )
    token_result = codex_http_finish_oauth_flow(session, artifacts, timeout=timeout)
    prepared = artifacts.prepared
    return CodexHTTPFlowResult(
        auth_url=prepared["auth_url"],
        state=prepared["state"],
        redirect_uri=prepared["redirect_uri"],
        authorize_continue_result=authorize_continue_result,
        continue_follow_result=continue_follow_result,
        email_send_result=email_send_result,
        email_session_dump=email_session_dump,
        email_otp_result=email_otp_result,
        phone_send_result=phone_send_result,
        phone_verify_result=phone_verify_result,
        token_result=token_result,
    )


