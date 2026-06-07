# -*- coding: utf-8 -*-
"""Codex OAuth 浏览器自动化主链路骨架。"""
from __future__ import annotations

import logging
import time
from dataclasses import dataclass
from typing import Literal

from core.codex_oauth import finish_codex_oauth_flow, prepare_codex_oauth_flow
from core.oauth_browser import OAuthBrowser

logger = logging.getLogger(__name__)

BrowserStage = Literal[
    "unknown",
    "login",
    "email_verification",
    "add_phone",
    "phone_verification",
    "codex_consent",
    "callback",
]

LOGIN_EMAIL_SELECTORS = [
    'input[type="email"]',
    'input[name="username"]',
    'input[name="email"]',
    'input[autocomplete="email"]',
]

LOGIN_CONTINUE_SELECTORS = [
    'button[type="submit"]',
    'button[data-dd-action-name="Continue"]',
    'input[type="submit"]',
]

EMAIL_OTP_INPUT_SELECTORS = [
    'input[name="code"]',
    'input[inputmode="numeric"]',
    'input[autocomplete="one-time-code"]',
]

EMAIL_OTP_CONTINUE_SELECTORS = [
    'button[type="submit"]',
    'button[data-dd-action-name="Continue"]',
    'input[type="submit"]',
]

EMAIL_RESEND_SELECTORS = [
    'button:has-text("重新发送电子邮件")',
    'button:has-text("Resend email")',
    'button:has-text("Resend")',
]

PHONE_INPUT_SELECTORS = [
    'input[type="tel"]',
    'input[name="phone_number"]',
    'input[autocomplete="tel"]',
]

PHONE_CONTINUE_SELECTORS = [
    'button[type="submit"]',
    'button[data-dd-action-name="Continue"]',
    'input[type="submit"]',
]

PHONE_OTP_INPUT_SELECTORS = [
    'input[name="code"]',
    'input[inputmode="numeric"]',
    'input[autocomplete="one-time-code"]',
]

PHONE_OTP_CONTINUE_SELECTORS = [
    'button[type="submit"]',
    'button[data-dd-action-name="Continue"]',
    'input[type="submit"]',
]

CODEX_CONSENT_CONTINUE_SELECTORS = [
    'button[data-dd-action-name="Continue"]',
    'button[type="submit"]',
    'form button[type="submit"]',
    'button:has-text("继续")',
    'button:has-text("Continue")',
    'input[type="submit"]',
]

EMAIL_STAGE_KEYWORDS = [
    "检查你的收件箱",
    "输入我们刚刚向",
    "重新发送电子邮件",
    "resend email",
]

PHONE_STAGE_KEYWORDS = [
    "查看你的手机",
    "向你的电话号码发送的验证码",
    "重新发送短信",
    "resend sms",
    "短信",
    "电话号码",
]

ADD_PHONE_STAGE_KEYWORDS = [
    "电话号码是必填项",
    "phone number",
    "add phone",
]

CODEX_CONSENT_KEYWORDS = [
    "使用 chatgpt 登录到 codex",
    "codex 不会收到你的聊天记录",
    "与 codex 共享你的姓名",
]


@dataclass
class CodexBrowserFlowPrepared:
    auth_url: str
    state: str
    redirect_uri: str
    pkce_codes: object
    prepared: dict


@dataclass
class CodexBrowserAutomationContext:
    email: str
    phone_number: str = ""
    email_otp: str = ""
    phone_otp: str = ""
    email_requested_at: float = 0.0
    phone_requested_at: float = 0.0


@dataclass
class CodexBrowserFlowResult:
    callback_url: str
    token_result: dict
    login_result: dict
    email_result: dict
    phone_result: dict


def prepare_codex_browser_flow() -> CodexBrowserFlowPrepared:
    prepared = prepare_codex_oauth_flow()
    return CodexBrowserFlowPrepared(
        auth_url=prepared["auth_url"],
        state=prepared["state"],
        redirect_uri=prepared["redirect_uri"],
        pkce_codes=prepared["pkce"],
        prepared=prepared,
    )


def wait_for_codex_browser_callback(prepared: CodexBrowserFlowPrepared, *, timeout: int = 300) -> str:
    logger.info(f"[CodexBrowserFlow] 开始等待 localhost callback，timeout={timeout}s")
    result = prepared.prepared["server"].wait_for_callback(timeout=timeout)
    if result.error:
        raise RuntimeError(f"Codex OAuth 回调错误: {result.error}")
    callback = f"{prepared.redirect_uri}?code={result.code}&state={result.state}"
    logger.info(f"[CodexBrowserFlow] 已收到 localhost callback: {callback}")
    return callback


def finish_codex_browser_flow(session, prepared: CodexBrowserFlowPrepared, *, callback_url: str, login_result: dict, email_result: dict, phone_result: dict) -> CodexBrowserFlowResult:
    logger.info("[CodexBrowserFlow] 开始执行 token exchange")
    result = finish_codex_oauth_flow(session, prepared.prepared, timeout=300)
    logger.info("[CodexBrowserFlow] token exchange 完成")
    return CodexBrowserFlowResult(
        callback_url=callback_url,
        token_result=result,
        login_result=login_result,
        email_result=email_result,
        phone_result=phone_result,
    )


def fetch_email_otp_for_browser_flow(email: str, *, requested_at: float) -> str:
    from core.email_provider import wait_for_otp

    return wait_for_otp(email, after_ts=requested_at)


def _try_cached_email_otp_for_browser_flow(email: str) -> str:
    from core.runtime_settings import get_runtime_email_pool_provider

    if get_runtime_email_pool_provider() != "email_api_pool":
        return ""
    from core import email_api_pool
    return email_api_pool.get_last_successful_otp(email)


def acquire_phone_for_browser_flow(retries: int = 5, retry_delay: float = 3.0) -> tuple[object, str, bool]:
    from core.runtime_settings import get_runtime_sms_provider, get_runtime_smspool_config, get_runtime_168smsapi_config
    from core.phone_verification_custom import (
        Sms168ApiController,
        SmsPoolController,
        SmsPoolTemporaryUnavailable,
        _get_reusable_phone_entry,
        _upsert_phone_entry,
    )

    provider = get_runtime_sms_provider()
    if provider == "smspool":
        smspool = get_runtime_smspool_config()
        api_key = "<REDACTED_API_KEY>""api_key") or ""
        service_id = smspool.get("service_id") or "671"
        country = smspool.get("country") or "1"

        reusable_entry = _get_reusable_phone_entry()
        if reusable_entry:
            controller = SmsPoolController(
                api_key="<REDACTED_API_KEY>",
                service=service_id,
                country=country,
            )
            controller.order_id = str(reusable_entry.get("order_id") or "")
            controller.phone_number = str(reusable_entry.get("phone_number") or "")
            controller.success_count = int(reusable_entry.get("bind_success_count") or 0)
            logger.info(
                f"[CodexBrowserFlow] 复用历史手机号: {controller.phone_number} "
                f"(orderid={controller.order_id}, 已成功绑定 {controller.success_count})"
            )
            return controller, controller.phone_number, True

        last_exc = None
        for attempt in range(1, retries + 1):
            controller = SmsPoolController(
                api_key="<REDACTED_API_KEY>",
                service=service_id,
                country=country,
            )
            try:
                phone_number = controller.acquire_phone()
                _upsert_phone_entry(phone_number=controller.phone_number, order_id=controller.order_id)
                return controller, phone_number, False
            except SmsPoolTemporaryUnavailable as exc:
                last_exc = exc
                logger.warning(f"[CodexBrowserFlow] 手机号获取暂时无号，第 {attempt}/{retries} 次重试: {exc}")
                if attempt < retries:
                    time.sleep(retry_delay)
                    continue
                raise
            except Exception as exc:
                last_exc = exc
                logger.warning(f"[CodexBrowserFlow] 手机号获取失败，第 {attempt}/{retries} 次重试: {type(exc).__name__}: {exc}")
                if attempt < retries:
                    time.sleep(retry_delay)
                    continue
                raise
        raise last_exc if last_exc else RuntimeError("手机号获取失败且无错误信息")

    if provider == "168smsapi":
        sms168 = get_runtime_168smsapi_config()
        country = sms168.get("country") or "1"
        controller = Sms168ApiController(country=country)
        phone_number = controller.acquire_phone()
        _upsert_phone_entry(phone_number=controller.phone_number, order_id=controller.order_id)
        return controller, phone_number, bool(_get_reusable_phone_entry())

    raise RuntimeError(f"当前不支持的短信接码商: {provider}")


def fetch_phone_otp_for_browser_flow(controller, *, timeout: int) -> str:
    return controller.wait_for_code(timeout)


def mark_email_otp_requested(ctx: CodexBrowserAutomationContext) -> None:
    ctx.email_requested_at = time.time()


def mark_phone_otp_requested(ctx: CodexBrowserAutomationContext) -> None:
    ctx.phone_requested_at = time.time()


def detect_browser_stage(url: str) -> BrowserStage:
    value = (url or "").lower()
    if "localhost:1455/auth/callback" in value or "localhost:1455/success" in value:
        return "callback"
    if "/sign-in-with-chatgpt/codex/consent" in value:
        return "codex_consent"
    if "/add-phone" in value:
        return "add_phone"
    if "/phone-verification" in value:
        return "phone_verification"
    if "/email-verification" in value:
        return "email_verification"
    if "/log-in" in value or "/log-in-or-create-account" in value:
        return "login"
    return "unknown"


def _selector_exists(page, selectors: list[str]) -> bool:
    for selector in selectors:
        try:
            if page.query_selector(selector):
                return True
        except Exception:
            continue
    return False


def _page_text(page) -> str:
    try:
        return (page.inner_text("body") or "").strip().lower()
    except Exception:
        return ""


def _detect_stage_from_dom(page, url_stage: BrowserStage) -> BrowserStage:
    if url_stage in {"callback", "codex_consent", "email_verification", "phone_verification", "add_phone"}:
        return url_stage
    text = _page_text(page)
    if url_stage == "codex_consent":
        if any(keyword in text for keyword in CODEX_CONSENT_KEYWORDS) or _selector_exists(page, CODEX_CONSENT_CONTINUE_SELECTORS):
            return "codex_consent"
        return "unknown"
    if url_stage == "email_verification":
        if any(keyword in text for keyword in CODEX_CONSENT_KEYWORDS):
            return "codex_consent"
        if any(keyword in text for keyword in EMAIL_STAGE_KEYWORDS):
            return "email_verification"
        if _selector_exists(page, EMAIL_OTP_INPUT_SELECTORS) and _selector_exists(page, EMAIL_RESEND_SELECTORS):
            return "email_verification"
        return "unknown"
    if url_stage == "phone_verification":
        if any(keyword in text for keyword in PHONE_STAGE_KEYWORDS):
            return "phone_verification"
        if any(keyword in text for keyword in CODEX_CONSENT_KEYWORDS):
            return "codex_consent"
        if _selector_exists(page, PHONE_OTP_INPUT_SELECTORS) and _selector_exists(page, PHONE_OTP_CONTINUE_SELECTORS):
            return "phone_verification"
        return "unknown"
    if url_stage == "add_phone":
        if any(keyword in text for keyword in ADD_PHONE_STAGE_KEYWORDS):
            return "add_phone"
        if _selector_exists(page, PHONE_INPUT_SELECTORS):
            return "add_phone"
        return "unknown"
    if url_stage == "login":
        if _selector_exists(page, LOGIN_EMAIL_SELECTORS):
            return "login"
        return "unknown"
    return "unknown"


def _stage_dom_ready(page, stage: BrowserStage) -> bool:
    if stage == "login":
        return _selector_exists(page, LOGIN_EMAIL_SELECTORS) and _selector_exists(page, LOGIN_CONTINUE_SELECTORS)
    if stage == "email_verification":
        return _selector_exists(page, EMAIL_OTP_INPUT_SELECTORS) and _selector_exists(page, EMAIL_OTP_CONTINUE_SELECTORS)
    if stage == "add_phone":
        return _selector_exists(page, PHONE_INPUT_SELECTORS) and _selector_exists(page, PHONE_CONTINUE_SELECTORS)
    if stage == "phone_verification":
        return _selector_exists(page, PHONE_OTP_INPUT_SELECTORS) and _selector_exists(page, PHONE_OTP_CONTINUE_SELECTORS)
    if stage == "codex_consent":
        return _selector_exists(page, CODEX_CONSENT_CONTINUE_SELECTORS)
    if stage == "callback":
        return True
    return False


def browser_wait_for_stage(browser: OAuthBrowser, expected: BrowserStage, *, timeout: int = 120, interval: float = 1.0, prepared: CodexBrowserFlowPrepared | None = None) -> str:
    logger.info(f"[CodexBrowserFlow] 开始等待阶段 {expected}，timeout={timeout}s")
    deadline = time.time() + timeout
    last_reported = 0.0
    while time.time() < deadline:
        if expected == "callback" and prepared:
            callback_result = _server_callback_result(prepared)
            if callback_result and getattr(callback_result, "code", "") and getattr(callback_result, "state", ""):
                callback = f"{prepared.redirect_uri}?code={callback_result.code}&state={callback_result.state}"
                logger.info(f"[CodexBrowserFlow] callback 阶段通过本地 server 判定成功: {callback}")
                return callback
        page = browser.active_page()
        current_url = page.url or ""
        current_url_stage = detect_browser_stage(current_url)
        dom_stage = _detect_stage_from_dom(page, current_url_stage)
        stage = dom_stage if dom_stage != "unknown" else current_url_stage
        ready = _stage_dom_ready(page, expected) if stage == expected else False
        now = time.time()
        if now - last_reported >= 2.0:
            logger.info(f"[CodexBrowserFlow] 等待中 url_stage={current_url_stage}, dom_stage={dom_stage}, chosen_stage={stage}, ready={ready}, url={current_url}")
            if stage == "codex_consent":
                try:
                    snapshot = browser_page_snapshot(page)
                    logger.info(f"[CodexBrowserFlow] codex_consent 按钮快照: {snapshot['buttons']}")
                except Exception:
                    pass
            last_reported = now
        if stage == expected and ready:
            logger.info(f"[CodexBrowserFlow] 已进入阶段 {expected}，url={current_url}")
            return current_url
        time.sleep(interval)
    snapshot = browser_page_snapshot(browser.active_page())
    raise TimeoutError(f"等待浏览器进入阶段 {expected} 超时\nSNAPSHOT={snapshot}")


def browser_page_snapshot(page) -> dict:
    inputs = page.evaluate(
        """
        () => Array.from(document.querySelectorAll('input')).map(el => ({
            type: el.type || '',
            name: el.name || '',
            id: el.id || '',
            autocomplete: el.autocomplete || '',
            placeholder: el.placeholder || ''
        }))
        """
    )
    buttons = page.evaluate(
        """
        () => Array.from(document.querySelectorAll('button,input[type="submit"],input[type="button"]')).map(el => ({
            tag: el.tagName,
            type: el.type || '',
            text: (el.innerText || el.value || '').slice(0, 120),
            id: el.id || '',
            name: el.name || ''
        }))
        """
    )
    html = page.content()
    return {
        "url": page.url,
        "title": page.title(),
        "body_text": _page_text(page)[:1000],
        "inputs": inputs,
        "buttons": buttons,
        "html_preview": html[:4000],
    }


def _server_callback_result(prepared: CodexBrowserFlowPrepared):
    server = prepared.prepared.get("server")
    if not server or not getattr(server, "httpd", None):
        return None
    return getattr(server.httpd, "callback_result", None)


def browser_type_first(page, selectors: list[str], value: str, *, delay_ms: int = 80) -> str:
    for selector in selectors:
        try:
            el = page.query_selector(selector)
            if el:
                page.click(selector)
                page.press(selector, "Control+A")
                page.press(selector, "Backspace")
                for ch in value:
                    page.type(selector, ch, delay=delay_ms)
                return selector
        except Exception:
            continue
    snapshot = browser_page_snapshot(page)
    raise RuntimeError(f"未找到可输入元素: {selectors}\nSNAPSHOT={snapshot}")


def browser_click_first(page, selectors: list[str]) -> str:
    for selector in selectors:
        try:
            el = page.query_selector(selector)
            if el:
                page.click(selector)
                return selector
        except Exception:
            continue
    snapshot = browser_page_snapshot(page)
    raise RuntimeError(f"未找到可点击元素: {selectors}\nSNAPSHOT={snapshot}")


def browser_submit_login_email(browser: OAuthBrowser, *, email: str) -> dict:
    page = browser.active_page()
    filled = browser_type_first(page, LOGIN_EMAIL_SELECTORS, email)
    clicked = browser_click_first(page, LOGIN_CONTINUE_SELECTORS)
    logger.info(f"[CodexBrowserFlow] login 页已逐字符输入邮箱，selector={filled}; 已点击继续，selector={clicked}")
    return {"filled_selector": filled, "clicked_selector": clicked, "url": page.url}


def browser_submit_email_otp(browser: OAuthBrowser, *, code: str) -> dict:
    page = browser.active_page()
    filled = browser_type_first(page, EMAIL_OTP_INPUT_SELECTORS, code)
    clicked = browser_click_first(page, EMAIL_OTP_CONTINUE_SELECTORS)
    logger.info(f"[CodexBrowserFlow] email-verification 页已逐字符输入 OTP={code}，selector={filled}; 已点击继续，selector={clicked}")
    return {"filled_selector": filled, "clicked_selector": clicked, "url": page.url}


def browser_clear_email_otp(browser: OAuthBrowser) -> None:
    page = browser.active_page()
    for selector in EMAIL_OTP_INPUT_SELECTORS:
        try:
            el = page.query_selector(selector)
            if el:
                page.fill(selector, "")
                logger.info(f"[CodexBrowserFlow] email-verification 页已清空 OTP 输入框，selector={selector}")
                return
        except Exception:
            continue


def browser_click_email_resend(browser: OAuthBrowser) -> str:
    page = browser.active_page()
    clicked = browser_click_first(page, EMAIL_RESEND_SELECTORS)
    logger.info(f"[CodexBrowserFlow] email-verification 页已点击 resend，selector={clicked}")
    return clicked


def browser_submit_phone_number(browser: OAuthBrowser, *, phone_number: str) -> dict:
    page = browser.active_page()
    filled = browser_type_first(page, PHONE_INPUT_SELECTORS, phone_number)
    clicked = browser_click_first(page, PHONE_CONTINUE_SELECTORS)
    logger.info(f"[CodexBrowserFlow] add-phone 页已逐字符输入手机号 {phone_number}，selector={filled}; 已点击继续，selector={clicked}")
    return {"filled_selector": filled, "clicked_selector": clicked, "url": page.url}


def browser_submit_phone_otp(browser: OAuthBrowser, *, code: str) -> dict:
    page = browser.active_page()
    filled = browser_type_first(page, PHONE_OTP_INPUT_SELECTORS, code)
    clicked = browser_click_first(page, PHONE_OTP_CONTINUE_SELECTORS)
    logger.info(f"[CodexBrowserFlow] phone-verification 页已逐字符输入短信验证码 {code}，selector={filled}; 已点击继续，selector={clicked}")
    return {"filled_selector": filled, "clicked_selector": clicked, "url": page.url}


def browser_submit_codex_consent(browser: OAuthBrowser) -> dict:
    page = browser.active_page()
    clicked = browser_click_first(page, CODEX_CONSENT_CONTINUE_SELECTORS)
    logger.info(f"[CodexBrowserFlow] codex consent 页已点击继续，selector={clicked}")
    return {"clicked_selector": clicked, "url": page.url}


def run_codex_browser_login_sequence(
    browser: OAuthBrowser,
    prepared: CodexBrowserFlowPrepared,
    *,
    email: str,
) -> dict:
    logger.info("[CodexBrowserFlow] 开始执行 login 阶段")
    browser.goto(prepared.auth_url, wait_until="domcontentloaded", timeout=60000)
    browser_wait_for_stage(browser, "login", timeout=120)
    submit_result = browser_submit_login_email(browser, email=email)
    return {
        "stage": "login",
        "submit_result": submit_result,
        "current_url": browser.active_page().url,
    }


def run_codex_browser_email_verification_sequence(
    browser: OAuthBrowser,
    ctx: CodexBrowserAutomationContext,
    *,
    otp_timeout: int = 120,
) -> dict:
    logger.info("[CodexBrowserFlow] 开始执行 email-verification 阶段")
    browser_wait_for_stage(browser, "email_verification", timeout=120)
    mark_email_otp_requested(ctx)
    logger.info(f"[CodexBrowserFlow] 进入 email-verification，开始等待邮箱 OTP，邮箱={ctx.email}, after_ts={ctx.email_requested_at}")

    code = ""
    reused_cached_otp = False
    cached_code = _try_cached_email_otp_for_browser_flow(ctx.email)
    if cached_code:
        logger.info(f"[CodexBrowserFlow] 先尝试复用注册阶段成功验证码: {cached_code}")
        cached_submit_result = browser_submit_email_otp(browser, code=cached_code)
        current_url = browser.active_page().url or ""
        current_stage = detect_browser_stage(current_url)
        if current_stage != "email_verification":
            logger.info("[CodexBrowserFlow] 旧验证码提交后已离开 email-verification，继续后续流程")
            code = cached_code
            reused_cached_otp = True
            submit_result = cached_submit_result
        else:
            logger.info("[CodexBrowserFlow] 旧验证码未通过，先清空输入框，再改为轮询新验证码")
            browser_clear_email_otp(browser)
    if not code:
        try:
            code = fetch_email_otp_for_browser_flow(ctx.email, requested_at=ctx.email_requested_at)
        except Exception:
            logger.info("[CodexBrowserFlow] 首次等待邮箱 OTP 失败，尝试点击 resend 后重试")
            browser_click_email_resend(browser)
            mark_email_otp_requested(ctx)
            code = fetch_email_otp_for_browser_flow(ctx.email, requested_at=ctx.email_requested_at)
        ctx.email_otp = code
        logger.info(f"[CodexBrowserFlow] 已收到邮箱 OTP: {code}")
        submit_result = browser_submit_email_otp(browser, code=code)
    else:
        ctx.email_otp = code

    try:
        consent_url = browser_wait_for_stage(browser, "codex_consent", timeout=20)
        logger.info(f"[CodexBrowserFlow] email-verification 提交后进入 codex_consent，url={consent_url}")
        return {
            "stage": "email_verification",
            "otp": code,
            "submit_result": submit_result,
            "next_url": consent_url,
            "next_stage": "codex_consent",
            "current_url": browser.active_page().url,
            "reused_cached_otp": reused_cached_otp,
        }
    except Exception:
        pass

    next_url = browser_wait_for_stage(browser, "add_phone", timeout=120)
    logger.info(f"[CodexBrowserFlow] email-verification 提交后已进入 add_phone，url={next_url}")
    return {
        "stage": "email_verification",
        "otp": code,
        "submit_result": submit_result,
        "next_url": next_url,
        "next_stage": "add_phone",
        "current_url": browser.active_page().url,
        "reused_cached_otp": reused_cached_otp,
    }


def run_codex_browser_phone_sequence(
    browser: OAuthBrowser,
    ctx: CodexBrowserAutomationContext,
    *,
    sms_timeout: int = 180,
    prepared: CodexBrowserFlowPrepared | None = None,
) -> dict:
    from config import SMSPOOL_MAX_SUCCESS_PER_NUMBER
    from core.phone_verification_custom import _phone_entry_bind_count, _upsert_phone_entry

    logger.info("[CodexBrowserFlow] 开始执行 phone 阶段")
    browser_wait_for_stage(browser, "add_phone", timeout=120)
    controller, phone_number, reused = acquire_phone_for_browser_flow()
    ctx.phone_number = phone_number
    submit_phone = browser_submit_phone_number(browser, phone_number=phone_number)
    controller.mark_send_succeeded()
    browser_wait_for_stage(browser, "phone_verification", timeout=120)
    mark_phone_otp_requested(ctx)
    logger.info(f"[CodexBrowserFlow] 进入 phone-verification，开始等待短信验证码，手机号={phone_number}, after_ts={ctx.phone_requested_at}")
    code = fetch_phone_otp_for_browser_flow(controller, timeout=sms_timeout)
    ctx.phone_otp = code
    logger.info(f"[CodexBrowserFlow] 已收到短信验证码: {code}")
    submit_otp = browser_submit_phone_otp(browser, code=code)

    try:
        consent_url = browser_wait_for_stage(browser, "codex_consent", timeout=20, prepared=prepared)
        logger.info(f"[CodexBrowserFlow] phone-verification 提交后进入 codex_consent，url={consent_url}")
        consent_result = run_codex_browser_consent_sequence(browser, prepared=prepared)
        _upsert_phone_entry(
            phone_number=controller.phone_number,
            order_id=controller.order_id,
            account_identifier=ctx.email,
            success=True,
        )
        current_bind_count = _phone_entry_bind_count(controller.phone_number, controller.order_id)
        if current_bind_count >= int(SMSPOOL_MAX_SUCCESS_PER_NUMBER):
            _upsert_phone_entry(phone_number=controller.phone_number, order_id=controller.order_id, exhausted=True)
        controller.report_success()
        return {
            "stage": "phone_verification",
            "phone_number": phone_number,
            "otp": code,
            "submit_phone": submit_phone,
            "submit_otp": submit_otp,
            "callback_url": consent_result["callback_url"],
            "consent_result": consent_result,
            "current_url": browser.active_page().url,
            "phone_reused": reused,
            "phone_success_count": current_bind_count,
            "phone_reuse_limit": int(SMSPOOL_MAX_SUCCESS_PER_NUMBER),
        }
    except Exception:
        pass

    callback_url = browser_wait_for_stage(browser, "callback", timeout=180, prepared=prepared)
    logger.info(f"[CodexBrowserFlow] phone-verification 提交后已进入 callback，url={callback_url}")
    _upsert_phone_entry(
        phone_number=controller.phone_number,
        order_id=controller.order_id,
        account_identifier=ctx.email,
        success=True,
    )
    current_bind_count = _phone_entry_bind_count(controller.phone_number, controller.order_id)
    if current_bind_count >= int(SMSPOOL_MAX_SUCCESS_PER_NUMBER):
        _upsert_phone_entry(phone_number=controller.phone_number, order_id=controller.order_id, exhausted=True)
    controller.report_success()
    return {
        "stage": "phone_verification",
        "phone_number": phone_number,
        "otp": code,
        "submit_phone": submit_phone,
        "submit_otp": submit_otp,
        "callback_url": callback_url,
        "current_url": browser.active_page().url,
        "phone_reused": reused,
        "phone_success_count": current_bind_count,
        "phone_reuse_limit": int(SMSPOOL_MAX_SUCCESS_PER_NUMBER),
    }


def run_codex_browser_consent_sequence(browser: OAuthBrowser, *, prepared: CodexBrowserFlowPrepared) -> dict:
    logger.info("[CodexBrowserFlow] 开始执行 codex consent 阶段")
    browser_wait_for_stage(browser, "codex_consent", timeout=120)
    submit = browser_submit_codex_consent(browser)
    callback_url = browser_wait_for_stage(browser, "callback", timeout=180, prepared=prepared)
    logger.info(f"[CodexBrowserFlow] codex consent 提交后已进入 callback，url={callback_url}")
    return {
        "stage": "codex_consent",
        "submit": submit,
        "callback_url": callback_url,
        "current_url": browser.active_page().url,
    }


def run_codex_browser_automation(
    browser: OAuthBrowser,
    session,
    *,
    email: str,
    callback_timeout: int = 300,
    email_otp_timeout: int = 120,
    sms_timeout: int = 180,
) -> CodexBrowserFlowResult:
    logger.info("[CodexBrowserFlow] 开始执行完整浏览器自动化链路")
    prepared = prepare_codex_browser_flow()
    ctx = CodexBrowserAutomationContext(email=email)
    login_result = run_codex_browser_login_sequence(browser, prepared, email=email)
    email_result = run_codex_browser_email_verification_sequence(browser, ctx, otp_timeout=email_otp_timeout)

    if email_result.get("next_stage") == "codex_consent":
        phone_result = run_codex_browser_consent_sequence(browser, prepared=prepared)
    else:
        phone_result = run_codex_browser_phone_sequence(browser, ctx, sms_timeout=sms_timeout, prepared=prepared)

    callback_url = phone_result.get("callback_url") or wait_for_codex_browser_callback(prepared, timeout=callback_timeout)
    logger.info("[CodexBrowserFlow] 浏览器链路完成，开始最终 token 交换")
    return finish_codex_browser_flow(
        session,
        prepared,
        callback_url=callback_url,
        login_result=login_result,
        email_result=email_result,
        phone_result=phone_result,
    )


