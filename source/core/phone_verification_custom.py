# -*- coding: utf-8 -*-
"""创建账号后的自定义手机号验证实现。"""
from __future__ import annotations

import json
import logging
import re
import time
from pathlib import Path

import requests
from datetime import datetime

from config import (
    SMSPOOL_API_KEY,
    SMSPOOL_SERVICE_ID,
    SMSPOOL_SERVICE_NAME,
    SMSPOOL_COUNTRY,
    SMSPOOL_POOL,
    SMSPOOL_MAX_PRICE,
    SMSPOOL_PRICING_OPTION,
    SMSPOOL_AREACODE,
    SMSPOOL_EXCLUDE,
    SMSPOOL_MAX_SUCCESS_PER_NUMBER,
    SMSPOOL_OTP_TIMEOUT,
    SMSPOOL_MAX_ATTEMPTS,
)
from core.account_export import fetch_session
from core.runtime_settings import get_runtime_sms_provider, get_runtime_smspool_config
from core.session import BrowserSession

logger = logging.getLogger(__name__)

_PHONE_ENROLL_URL = "https://chatgpt.com/backend-api/accounts/mfa/enroll"
_PHONE_INFO_URL = "https://chatgpt.com/backend-api/accounts/mfa_info"
_PHONE_VALIDATE_URL = "https://chatgpt.com/backend-api/accounts/mfa/user/activate_enrollment"
_PHONE_REFERER = "https://chatgpt.com/"
_PHONE_POOL_STATE = Path(__file__).resolve().parent.parent / "手机号复用池.json"
_SMSPOOL_BASE_URL = "https://api.smspool.net"
_SMS168_POOL_FILE = Path(__file__).resolve().parent.parent / "168smsapi号码池.txt"

_COUNTRY_DIAL_CODES = {
    "1": "+1",
    "44": "+44",
    "61": "+61",
    "81": "+81",
}


class PhoneVerificationNotConfigured(RuntimeError):
    """自定义手机号验证分支尚未配置。"""


class SmsPoolTemporaryUnavailable(RuntimeError):
    """SMSPool 当前池子暂时无可用号码。"""


def _read_phone_pool_state() -> dict:
    if not _PHONE_POOL_STATE.exists():
        return {"phones": []}
    try:
        return json.loads(_PHONE_POOL_STATE.read_text(encoding="utf-8"))
    except Exception:
        return {"phones": []}


def _write_phone_pool_state(data: dict) -> None:
    tmp = _PHONE_POOL_STATE.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(_PHONE_POOL_STATE)


def _get_reusable_phone_entry() -> dict | None:
    state = _read_phone_pool_state()
    phones = state.setdefault("phones", [])
    for entry in phones:
        if int(entry.get("bind_success_count") or 0) < int(SMSPOOL_MAX_SUCCESS_PER_NUMBER) and entry.get("status") == "active":
            return entry
    return None


def _upsert_phone_entry(*, phone_number: str, order_id: str, account_identifier: str | None = None, success: bool = False, exhausted: bool = False) -> dict:
    state = _read_phone_pool_state()
    phones = state.setdefault("phones", [])
    entry = next(
        (
            item for item in phones
            if str(item.get("order_id") or "") == str(order_id or "")
            and str(item.get("phone_number") or "") == str(phone_number or "")
        ),
        None,
    )
    if entry is None:
        entry = {
            "phone_number": phone_number,
            "order_id": order_id,
            "bind_success_count": 0,
            "accounts": [],
            "status": "active",
            "created_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
        }
        phones.append(entry)

    entry["phone_number"] = phone_number
    entry["order_id"] = order_id
    entry["updated_at"] = time.strftime("%Y-%m-%dT%H:%M:%S")

    if success and account_identifier:
        accounts = entry.setdefault("accounts", [])
        if account_identifier not in accounts:
            accounts.append(account_identifier)
        entry["bind_success_count"] = len(accounts)

    if exhausted or int(entry.get("bind_success_count") or 0) >= int(SMSPOOL_MAX_SUCCESS_PER_NUMBER):
        entry["status"] = "exhausted"
    else:
        entry["status"] = entry.get("status") or "active"

    _write_phone_pool_state(state)
    return entry


def _phone_entry_bind_count(phone_number: str, order_id: str) -> int:
    state = _read_phone_pool_state()
    phones = state.setdefault("phones", [])
    for item in phones:
        if str(item.get("order_id") or "") == str(order_id or "") and str(item.get("phone_number") or "") == str(phone_number or ""):
            return int(item.get("bind_success_count") or 0)
    return 0


def _extract_sms_otp(result: dict) -> str:
    candidates = [
        result.get("code"),
        result.get("sms"),
        result.get("full_code"),
        result.get("message"),
        result.get("msg"),
    ]
    for candidate in candidates:
        text = str(candidate or "").strip()
        if not text:
            continue
        if re.fullmatch(r"\d{6}", text):
            return text
        match = re.search(r"(?<!\d)(\d{6})(?!\d)", text)
        if match:
            return match.group(1)
    return ""


class SmsPoolController:
    def __init__(self, *, api_key: "<REDACTED_API_KEY>", service: str, country: str):
        self.api_key = "<REDACTED_API_KEY>"
        self.service = service
        self.country = country
        self.order_id = ""
        self.phone_number = ""
        self.completed = False
        self.success_count = 0
        self.attempts_on_current_number = 0
        self.resend_count = 0
        self.otp_requested_at = 0.0

    def _post(self, path: str, data: dict[str, str]) -> dict:
        payload = {"key": self.api_key}
        payload.update({k: str(v) for k, v in data.items() if v not in (None, "")})
        resp = requests.post(f"{_SMSPOOL_BASE_URL}{path}", data=payload, timeout=30)
        try:
            data = resp.json()
        except ValueError:
            data = None
        if resp.status_code >= 400:
            details = data if isinstance(data, dict) else resp.text[:500]
            raise RuntimeError(f"SMSPool 请求失败({resp.status_code}) {path}: {details}")
        if isinstance(data, dict):
            return data
        raise RuntimeError(f"SMSPool 返回非 JSON 响应: {resp.text[:300]}")

    def acquire_phone(self) -> str:
        data = {
            "country": self.country,
            "service": self.service,
            "pool": SMSPOOL_POOL,
            "max_price": SMSPOOL_MAX_PRICE,
            "pricing_option": SMSPOOL_PRICING_OPTION,
            "areacode": SMSPOOL_AREACODE,
            "exclude": SMSPOOL_EXCLUDE,
        }
        result = self._post("/purchase/sms", data)
        if not result.get("success"):
            raise RuntimeError(f"SMSPool 下单失败: {result}")
        self.order_id = str(result.get("orderid") or result.get("order_id") or "")
        self.phone_number = str(result.get("phonenumber") or result.get("phone_number") or result.get("number") or "")
        if not self.order_id or not self.phone_number:
            raise RuntimeError(f"SMSPool 下单响应缺少 orderid 或 phonenumber: {result}")
        logger.info(f"[手机验证] 已成功租到号码: {self.phone_number} (orderid={self.order_id})")
        return self.phone_number

    def mark_send_succeeded(self) -> None:
        self.otp_requested_at = time.time()
        if not self.order_id:
            return
        try:
            result = self._post("/sms/activate", {"orderid": self.order_id})
            logger.info(f"[手机验证] 已激活短信订单: {result}")
        except Exception as exc:
            logger.warning(f"[手机验证] 激活短信订单失败: {exc}")

    def mark_send_failed(self, reason: str = "") -> None:
        logger.warning(f"[手机验证] 手机号提交失败，准备重试: {reason}")

    def mark_code_failed(self, reason: str = "") -> None:
        logger.warning(f"[手机验证] 短信验证码提交失败，准备重试: {reason}")

    def wait_for_code(self, timeout: int) -> str:
        if not self.order_id:
            raise RuntimeError("SMSPool 订单不存在，无法查询验证码")
        deadline = time.time() + timeout
        poll_round = 0
        while time.time() < deadline:
            poll_round += 1
            result = self._post("/sms/check", {"orderid": self.order_id})
            code = _extract_sms_otp(result)
            logger.debug(f"[手机验证] SMSPool 第 {poll_round} 轮轮询: result={result}")
            if code:
                logger.info(f"[手机验证] 收到验证码: {code}")
                return code
            logger.info("[手机验证] 当前轮询未拿到有效验证码，继续等待")
            time.sleep(3)
        return ""

    def report_success(self) -> None:
        self.success_count += 1
        self.completed = True

    def note_attempt_on_current_number(self) -> None:
        self.attempts_on_current_number += 1

    def should_rotate_current_number(self) -> bool:
        return self.attempts_on_current_number >= int(SMSPOOL_MAX_SUCCESS_PER_NUMBER)

    def reset_for_next_cycle(self) -> None:
        self.order_id = ""
        self.phone_number = ""
        self.completed = False
        self.success_count = 0
        self.attempts_on_current_number = 0
        self.resend_count = 0
        self.otp_requested_at = 0.0

    def cleanup(self) -> None:
        if not self.order_id or self.completed:
            return
        try:
            result = self._post("/sms/cancel", {"orderid": self.order_id})
            logger.info(f"[手机验证] 已取消未完成短信订单: {result}")
        except Exception as exc:
            logger.warning(f"[手机验证] 取消短信订单失败: {exc}")


class Sms168ApiController:
    def __init__(self, *, country: str):
        self.country = country
        self.order_id = ""
        self.phone_number = ""
        self.completed = False
        self.success_count = 0
        self.attempts_on_current_number = 0
        self.resend_count = 0
        self.otp_requested_at = 0.0
        self.expire_at = ""
        self.sms_api_url = ""

    def _load_pool(self) -> list[dict]:
        if not _SMS168_POOL_FILE.exists():
            return []
        rows = []
        for lineno, raw in enumerate(_SMS168_POOL_FILE.read_text(encoding="utf-8").splitlines(), 1):
            line = raw.strip()
            if not line or line.startswith("#"):
                continue
            parts = [part.strip() for part in line.split("|", 2)]
            if len(parts) != 3:
                logger.warning(f"[168smsapi] { _SMS168_POOL_FILE.name } 第 {lineno} 行格式错误，已跳过")
                continue
            expire_at, phone_number, sms_api_url = parts
            rows.append({
                "expire_at": expire_at,
                "phone_number": phone_number,
                "sms_api_url": sms_api_url,
            })
        return rows

    def acquire_phone(self) -> str:
        reusable_entry = _get_reusable_phone_entry()
        pool_by_key = {
            f"{str(item.get('phone_number') or '')}|{str(item.get('sms_api_url') or '')}": item
            for item in self._load_pool()
        }
        if reusable_entry:
            phone = str(reusable_entry.get("phone_number") or "")
            order_id = str(reusable_entry.get("order_id") or "")
            record = pool_by_key.get(order_id)
            if record:
                self.order_id = order_id
                self.phone_number = phone
                self.expire_at = str(record.get("expire_at") or "")
                self.sms_api_url = str(record.get("sms_api_url") or "")
                logger.info(f"[168smsapi] 复用历史号码: {self.phone_number}")
                return self.phone_number

        for item in self._load_pool():
            expire_at = str(item.get("expire_at") or "").strip()
            phone_number = str(item.get("phone_number") or "").strip()
            sms_api_url = str(item.get("sms_api_url") or "").strip()
            if not phone_number or not sms_api_url:
                continue
            if expire_at:
                try:
                    if datetime.strptime(expire_at, "%Y-%m-%d").date() < datetime.now().date():
                        continue
                except Exception:
                    pass
            order_id = f"{phone_number}|{sms_api_url}"
            entry = next((x for x in (_read_phone_pool_state().get("phones") or []) if str(x.get("order_id") or "") == order_id and str(x.get("phone_number") or "") == phone_number), None)
            if entry and int(entry.get("bind_success_count") or 0) >= int(SMSPOOL_MAX_SUCCESS_PER_NUMBER):
                continue
            self.order_id = order_id
            self.phone_number = phone_number
            self.expire_at = expire_at
            self.sms_api_url = sms_api_url
            logger.info(f"[168smsapi] 已选中号码: {self.phone_number}")
            return self.phone_number
        raise RuntimeError(f"168smsapi 号码池为空或无可用号码，请填写 {_SMS168_POOL_FILE.name}")

    def mark_send_succeeded(self) -> None:
        self.otp_requested_at = time.time()

    def mark_send_failed(self, reason: str = "") -> None:
        logger.warning(f"[168smsapi] 手机号提交失败，准备重试: {reason}")

    def mark_code_failed(self, reason: str = "") -> None:
        logger.warning(f"[168smsapi] 短信验证码提交失败，准备重试: {reason}")

    def wait_for_code(self, timeout: int) -> str:
        if not self.sms_api_url:
            raise RuntimeError("168smsapi API URL 不存在，无法查询验证码")
        deadline = time.time() + timeout
        best_code = ""
        best_ts = 0.0
        poll_round = 0
        while time.time() < deadline:
            poll_round += 1
            try:
                resp = requests.get(self.sms_api_url, timeout=30)
                payload = resp.json()
            except Exception as exc:
                logger.warning(f"[168smsapi] 拉码失败: {type(exc).__name__}: {exc}")
                time.sleep(3)
                continue
            status = str(payload.get("status") or "").strip()
            messages = payload.get("messages") or []
            logger.debug(f"[168smsapi] 第 {poll_round} 轮轮询: status={status}, messages={len(messages)}, after_ts={self.otp_requested_at}")
            if status == "000" or not messages:
                logger.info("[168smsapi] 暂无可用验证码，继续等待")
                time.sleep(3)
                continue
            matched_message = None
            for item in messages:
                text = str(item.get("msg") or "").strip()
                code = _extract_sms_otp({"msg": text})
                if not code:
                    continue
                rec_time_raw = str(item.get("rec_time") or "").strip()
                try:
                    rec_ts = datetime.strptime(rec_time_raw, "%Y-%m-%d %H:%M:%S").timestamp()
                except Exception:
                    rec_ts = 0.0
                if self.otp_requested_at and rec_ts and rec_ts + 1e-6 < self.otp_requested_at:
                    continue
                if rec_ts >= best_ts:
                    best_ts = rec_ts
                    best_code = code
                    matched_message = {
                        "rec_time": rec_time_raw,
                        "msg": text,
                    }
            if best_code:
                logger.info(
                    f"[168smsapi] 锁定最新验证码 {best_code}, rec_time={matched_message.get('rec_time') if matched_message else '未知'}, msg={matched_message.get('msg') if matched_message else ''}"
                )
                return best_code
            time.sleep(3)
        return ""

    def report_success(self) -> None:
        self.success_count += 1
        self.completed = True

    def note_attempt_on_current_number(self) -> None:
        self.attempts_on_current_number += 1

    def should_rotate_current_number(self) -> bool:
        return self.attempts_on_current_number >= int(SMSPOOL_MAX_SUCCESS_PER_NUMBER)

    def reset_for_next_cycle(self) -> None:
        self.order_id = ""
        self.phone_number = ""
        self.completed = False
        self.success_count = 0
        self.attempts_on_current_number = 0
        self.resend_count = 0
        self.otp_requested_at = 0.0
        self.expire_at = ""
        self.sms_api_url = ""

    def cleanup(self) -> None:
        return

def _runtime_smspool_values() -> dict:
    if get_runtime_sms_provider() != "smspool":
        raise PhoneVerificationNotConfigured("当前 SMS provider 不是 SMSPool")
    smspool = get_runtime_smspool_config()
    return {
        "api_key": smspool.get("api_key") or SMSPOOL_API_KEY,
        "service_id": smspool.get("service_id") or SMSPOOL_SERVICE_ID,
        "service_name": smspool.get("service_name") or SMSPOOL_SERVICE_NAME,
        "country": smspool.get("country") or SMSPOOL_COUNTRY,
    }


def _runtime_168smsapi_values() -> dict:
    from core.runtime_settings import get_runtime_168smsapi_config

    if get_runtime_sms_provider() != "168smsapi":
        raise PhoneVerificationNotConfigured("当前 SMS provider 不是 168smsapi")
    provider = get_runtime_168smsapi_config()
    return {
        "country": provider.get("country") or "1",
        "service_id": "168smsapi-pool",
        "service_name": "168smsapi",
    }


def list_168smsapi_pool(limit: int = 1000) -> list[dict]:
    rows = []
    controller = Sms168ApiController(country="1")
    state = _read_phone_pool_state().get("phones") or []
    state_map = {
        f"{str(item.get('phone_number') or '')}|{str(item.get('order_id') or '')}": item
        for item in state
    }
    for item in controller._load_pool()[:limit]:
        phone_number = str(item.get("phone_number") or "")
        sms_api_url = str(item.get("sms_api_url") or "")
        order_id = f"{phone_number}|{sms_api_url}"
        usage = state_map.get(f"{phone_number}|{order_id}") or {}
        rows.append({
            "expire_at": str(item.get("expire_at") or ""),
            "phone_number": phone_number,
            "sms_api_url": sms_api_url,
            "provider": "168smsapi",
            "bind_success_count": int(usage.get("bind_success_count") or 0),
            "status": str(usage.get("status") or "active"),
        })
    return rows


def import_168smsapi_pool_from_text(text: str) -> tuple[int, int]:
    existing = set()
    if _SMS168_POOL_FILE.exists():
        for raw in _SMS168_POOL_FILE.read_text(encoding="utf-8").splitlines():
            line = raw.strip()
            if line and not line.startswith("#"):
                existing.add(line)

    inserted = 0
    skipped = 0
    parsed_lines = []
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        parts = [part.strip() for part in line.split("|", 2)]
        if len(parts) != 3 or not parts[1] or not parts[2]:
            skipped += 1
            continue
        if line in existing:
            skipped += 1
            continue
        parsed_lines.append("|".join(parts))
        existing.add(line)
        inserted += 1

    all_lines = []
    if _SMS168_POOL_FILE.exists():
        all_lines.extend([x.rstrip() for x in _SMS168_POOL_FILE.read_text(encoding="utf-8").splitlines() if x.strip()])
    all_lines.extend(parsed_lines)
    _SMS168_POOL_FILE.write_text(("\n".join(all_lines) + ("\n" if all_lines else "")), encoding="utf-8")
    return inserted, skipped


def update_168smsapi_bind_success_count(*, phone_number: str, sms_api_url: str, bind_success_count: int) -> dict:
    bind_success_count = max(0, int(bind_success_count))
    order_id = f"{phone_number}|{sms_api_url}"
    state = _read_phone_pool_state()
    phones = state.setdefault("phones", [])
    entry = next(
        (
            item for item in phones
            if str(item.get("order_id") or "") == order_id
            and str(item.get("phone_number") or "") == phone_number
        ),
        None,
    )
    if entry is None:
        entry = {
            "phone_number": phone_number,
            "order_id": order_id,
            "bind_success_count": 0,
            "accounts": [],
            "status": "active",
            "created_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
        }
        phones.append(entry)
    entry["bind_success_count"] = bind_success_count
    entry["updated_at"] = time.strftime("%Y-%m-%dT%H:%M:%S")
    entry["status"] = "exhausted" if bind_success_count >= int(SMSPOOL_MAX_SUCCESS_PER_NUMBER) else "active"
    _write_phone_pool_state(state)
    return entry


def summary_168smsapi_pool() -> dict:
    rows = list_168smsapi_pool(limit=100000)
    return {
        "total": len(rows),
        "available": sum(1 for x in rows if str(x.get("status") or "active") == "active"),
        "used": sum(1 for x in rows if int(x.get("bind_success_count") or 0) > 0),
        "failed": sum(1 for x in rows if str(x.get("status") or "") == "exhausted"),
    }

    digits = "".join(ch for ch in str(phone_number) if ch.isdigit())
    if not digits:
        raise RuntimeError(f"手机号为空: {phone_number!r}")

    provider = get_runtime_sms_provider()
    if provider == "smspool":
        runtime_sms = _runtime_smspool_values()
        country_value = str(runtime_sms["country"])
    elif provider == "168smsapi":
        runtime_sms = _runtime_168smsapi_values()
        country_value = str(runtime_sms["country"])
    else:
        raise RuntimeError(f"未支持的短信接码商: {provider}")

    country_prefix = _COUNTRY_DIAL_CODES.get(country_value)
    if not country_prefix:
        raise RuntimeError(f"未配置国家代码 {country_value} 的拨号前缀")

    if digits.startswith(country_prefix.lstrip("+")):
        return f"+{digits}"
    return f"{country_prefix}{digits}"


def _build_phone_headers(session: BrowserSession, access_token: "<REDACTED_TOKEN>" -> dict:
    headers = session.get_chatgpt_headers(referer=_PHONE_REFERER)
    headers["authorization"] = f"Bearer {access_token}"
    headers["origin"] = "https://chatgpt.com"
    headers["oai-device-id"] = session.device_id
    headers["oai-language"] = session.fingerprint.get("oai_language", "zh-CN")
    return headers


def _fetch_access_token(session: BrowserSession) -> str:
    session_info = fetch_session(session)
    access_token = "<REDACTED_TOKEN>""accessToken")
    if not access_token:
        "<REDACTED_TOKEN>" RuntimeError("session 响应缺少 accessToken")
    return access_token


def _submit_phone(session: BrowserSession, access_token: "<REDACTED_TOKEN>", phone_number: str) -> dict:
    headers = _build_phone_headers(session, access_token)
    normalized_phone = _normalize_phone_number(phone_number)
    body = json.dumps({
        "factor_type": "sms",
        "phone_number": normalized_phone,
        "phone_verification_channel": "sms",
    })
    logger.info(f"[手机验证] 提交手机号到: {_PHONE_ENROLL_URL} ({normalized_phone})")
    resp = session.post(_PHONE_ENROLL_URL, headers=headers, data=body)
    if resp.status_code != 200:
        logger.error(f"[手机验证] 提交手机号失败, 状态码: {resp.status_code}, 响应: {resp.text}")
        resp.raise_for_status()
    data = resp.json()
    logger.info(f"[手机验证] 提交手机号成功: {data}")
    return data


def _fetch_phone_session_info(session: BrowserSession, access_token: "<REDACTED_TOKEN>" -> dict:
    headers = _build_phone_headers(session, access_token)
    logger.info(f"[手机验证] 查询 MFA 会话: {_PHONE_INFO_URL}")
    resp = session.get(_PHONE_INFO_URL, headers=headers)
    if resp.status_code != 200:
        logger.error(f"[手机验证] 查询 MFA 会话失败, 状态码: {resp.status_code}, 响应: {resp.text}")
        resp.raise_for_status()
    data = resp.json()
    logger.info(f"[手机验证] MFA 会话信息: {data}")
    return data


def _submit_phone_code(session: BrowserSession, access_token: "<REDACTED_TOKEN>", code: str, session_id: str) -> dict:
    headers = _build_phone_headers(session, access_token)
    body = json.dumps({
        "code": code,
        "factor_type": "sms",
        "session_id": session_id,
    })
    logger.info(f"[手机验证] 提交短信验证码到: {_PHONE_VALIDATE_URL}")
    resp = session.post(_PHONE_VALIDATE_URL, headers=headers, data=body)
    if resp.status_code != 200:
        logger.error(f"[手机验证] 提交短信验证码失败, 状态码: {resp.status_code}, 响应: {resp.text}")
        resp.raise_for_status()
    data = resp.json()
    logger.info(f"[手机验证] 提交短信验证码成功: {data}")
    return data


def verify_phone_after_account_creation(
    session: BrowserSession,
    *,
    account_identifier: str,
    create_result: dict,
) -> dict:
    provider = get_runtime_sms_provider()
    if provider == "smspool":
        runtime_sms = _runtime_smspool_values()
        if not str(runtime_sms["api_key"]).strip():
            raise PhoneVerificationNotConfigured("未配置 SMSPool API Key，无法执行手机号绑定")
        controller = SmsPoolController(
            api_key="<REDACTED_API_KEY>""api_key"],
            service=runtime_sms["service_id"],
            country=runtime_sms["country"],
        )
    elif provider == "168smsapi":
        runtime_sms = _runtime_168smsapi_values()
        controller = Sms168ApiController(country=runtime_sms["country"])
    else:
        raise PhoneVerificationNotConfigured(f"不支持的短信接码商: {provider}")

    try:
        last_error = None
        for attempt in range(1, int(SMSPOOL_MAX_ATTEMPTS) + 1):
            logger.info(
                f"[手机验证] 开始第 {attempt}/{SMSPOOL_MAX_ATTEMPTS} 次绑定: {account_identifier} "
                f"service={runtime_sms['service_name']}({runtime_sms['service_id']})"
            )
            if not controller.phone_number:
                try:
                    reusable_entry = _get_reusable_phone_entry()
                    if reusable_entry:
                        controller.order_id = str(reusable_entry.get("order_id") or "")
                        controller.phone_number = str(reusable_entry.get("phone_number") or "")
                        controller.success_count = int(reusable_entry.get("bind_success_count") or 0)
                        logger.info(
                            f"[手机验证] 复用历史手机号: {controller.phone_number} "
                            f"(orderid={controller.order_id}, 已成功绑定 {controller.success_count}/{SMSPOOL_MAX_SUCCESS_PER_NUMBER})"
                        )
                        phone_number = controller.phone_number
                    else:
                        phone_number = controller.acquire_phone()
                        _upsert_phone_entry(phone_number=controller.phone_number, order_id=controller.order_id)
                except SmsPoolTemporaryUnavailable as exc:
                    last_error = exc
                    logger.warning(f"[手机验证] {exc}")
                    time.sleep(300)
                    continue
            else:
                phone_number = controller.phone_number

            controller.note_attempt_on_current_number()
            access_token = "<REDACTED_TOKEN>"
            try:
                send_result = _submit_phone(session, access_token, phone_number)
                controller.mark_send_succeeded()
                phone_session_id = str(send_result.get("session_id") or "").strip()
                if not phone_session_id:
                    raise RuntimeError(f"enroll 响应缺少 session_id: {send_result}")
                phone_session_info = _fetch_phone_session_info(session, access_token)
            except Exception as exc:
                controller.mark_send_failed(str(exc))
                last_error = exc
                if controller.should_rotate_current_number():
                    controller.cleanup()
                    if provider == "smspool":
                        controller = SmsPoolController(
                            api_key="<REDACTED_API_KEY>""api_key"],
                            service=runtime_sms["service_id"],
                            country=runtime_sms["country"],
                        )
                    else:
                        controller = Sms168ApiController(country=runtime_sms["country"])
                continue

            code = controller.wait_for_code(int(SMSPOOL_OTP_TIMEOUT))
            if not code:
                last_error = RuntimeError("短信验证码为空")
                if controller.should_rotate_current_number():
                    controller.cleanup()
                    if provider == "smspool":
                        controller = SmsPoolController(
                            api_key="<REDACTED_API_KEY>""api_key"],
                            service=runtime_sms["service_id"],
                            country=runtime_sms["country"],
                        )
                    else:
                        controller = Sms168ApiController(country=runtime_sms["country"])
                continue

            try:
                verify_result = _submit_phone_code(session, access_token, code, phone_session_id)
                if not verify_result.get("success"):
                    raise RuntimeError(f"短信验证码激活返回 success=false: {verify_result}")
                controller.report_success()
                _upsert_phone_entry(
                    phone_number=controller.phone_number,
                    order_id=controller.order_id,
                    account_identifier=account_identifier,
                    success=True,
                )
                current_bind_count = _phone_entry_bind_count(controller.phone_number, controller.order_id)
                current_bind_count = _phone_entry_bind_count(controller.phone_number, controller.order_id)
                result = {
                    "status": "success",
                    "ok": True,
                    "phone": _normalize_phone_number(phone_number),
                    "send_result": send_result,
                    "mfa_info": phone_session_info,
                    "verify_result": verify_result,
                    "order_id": controller.order_id,
                    "phone_success_count": current_bind_count,
                    "phone_reuse_limit": int(SMSPOOL_MAX_SUCCESS_PER_NUMBER),
                }
                if current_bind_count >= int(SMSPOOL_MAX_SUCCESS_PER_NUMBER):
                    _upsert_phone_entry(
                        phone_number=controller.phone_number,
                        order_id=controller.order_id,
                        exhausted=True,
                    )
                    controller.cleanup()
                    controller.reset_for_next_cycle()
                return result
            except Exception as exc:
                controller.mark_code_failed(str(exc))
                last_error = exc
                if controller.should_rotate_current_number():
                    controller.cleanup()
                    if provider == "smspool":
                        controller = SmsPoolController(
                            api_key="<REDACTED_API_KEY>""api_key"],
                            service=runtime_sms["service_id"],
                            country=runtime_sms["country"],
                        )
                    else:
                        controller = Sms168ApiController(country=runtime_sms["country"])
                time.sleep(1)

        raise RuntimeError(f"手机号绑定重试耗尽: {last_error}")
    finally:
        if controller.phone_number and controller.order_id and controller.success_count >= int(SMSPOOL_MAX_SUCCESS_PER_NUMBER):
            _upsert_phone_entry(
                phone_number=controller.phone_number,
                order_id=controller.order_id,
                exhausted=True,
            )
        controller.cleanup()


