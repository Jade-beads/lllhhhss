# -*- coding: utf-8 -*-
"""
待注册邮箱池（邮箱 + 拉码 API）提供商。

文本格式（每行一个）：
    email----latest_otp_api_url
"""
import json
import logging
import time
from dataclasses import dataclass
from pathlib import Path

from curl_cffi.requests import Session as CurlSession

from config import EMAIL_API_POOL_FILE, OTP_MAX_WAIT, OTP_POLL_INTERVAL, USER_AGENT
from core.otp_utils import extract_otp, looks_like_openai_email
from core.runtime_settings import get_runtime_email_pool_provider, get_runtime_proxy
from core.ui_settings import load_ui_settings

logger = logging.getLogger(__name__)

_PROJECT_ROOT = Path(__file__).resolve().parent.parent
_POOL_FILE = _PROJECT_ROOT / EMAIL_API_POOL_FILE
_STATE_FILE = _PROJECT_ROOT / "待注册邮箱池状态.json"


@dataclass
class EmailApiAccount:
    email: str
    latest_otp_api: str


class EmailApiPoolError(RuntimeError):
    pass


def _http_session() -> CurlSession:
    s = CurlSession(impersonate="chrome142")
    settings = load_ui_settings()
    proxies = settings.get("proxies") or {}
    use_proxy = bool(proxies.get("email_api_use_proxy"))
    proxy = get_runtime_proxy("email_login") if use_proxy else None
    if proxy:
        s.proxies = {"http": proxy, "https": proxy}
        logger.debug(f"[EmailApiPool] 当前拉码使用代理: {proxy}")
    else:
        logger.debug("[EmailApiPool] 当前拉码不使用代理")
    s.headers.update({
        "User-Agent": USER_AGENT,
        "Accept": "application/json, text/plain, */*",
    })
    s.timeout = 30
    return s


def _read_state() -> dict:
    if not _STATE_FILE.exists():
        return {"emails": {}}
    try:
        data = json.loads(_STATE_FILE.read_text(encoding="utf-8"))
    except Exception:
        return {"emails": {}}
    if not isinstance(data, dict):
        return {"emails": {}}
    emails = data.get("emails")
    if not isinstance(emails, dict):
        data["emails"] = {}
    return data


def _write_state(data: dict) -> None:
    _STATE_FILE.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def _parse_pool_file(path: Path) -> list[EmailApiAccount]:
    if not path.exists():
        return []
    accounts: list[EmailApiAccount] = []
    for lineno, raw in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        parts = line.split("----", 1)
        if len(parts) != 2:
            logger.warning(f"[EmailApiPool] {path.name} 第 {lineno} 行格式错误，已跳过")
            continue
        email, latest_otp_api = (p.strip() for p in parts)
        if not email or not latest_otp_api:
            continue
        accounts.append(EmailApiAccount(email=email, latest_otp_api=latest_otp_api))
    return accounts


def _load_pool(path: str | Path | None = None) -> list[EmailApiAccount]:
    p = Path(path or _POOL_FILE)
    if not p.is_absolute():
        p = _PROJECT_ROOT / p
    return _parse_pool_file(p)


def pick_account() -> EmailApiAccount:
    accounts = _load_pool()
    if not accounts:
        raise EmailApiPoolError(f"邮箱池为空，请填写 {_POOL_FILE.name}")
    state = _read_state().get("emails") or {}
    for account in accounts:
        status = str((state.get(account.email.lower()) or {}).get("status") or "available")
        if status != "used":
            logger.info(f"[EmailApiPool] 选中邮箱: {account.email}")
            return account
    raise EmailApiPoolError(f"邮箱池已全部用完，请补充 {_POOL_FILE.name}")


def get_account_context(email: str) -> EmailApiAccount | None:
    for account in _load_pool():
        if account.email.lower() == (email or "").lower():
            return account
    return None


def acquire_email() -> str:
    return pick_account().email


def _otp_from_payload(payload: dict) -> str | None:
    code = str(payload.get("code") or "").strip()
    if code.isdigit() and len(code) == 6:
        return code
    body = payload.get("body")
    if isinstance(body, str) and body.strip():
        item = {
            "from": payload.get("from") or "",
            "subject": payload.get("subject") or "",
            "body": body,
            "text": body,
        }
        if looks_like_openai_email(item):
            return extract_otp(item)
    return None


def _parse_received_at(payload: dict) -> float | None:
    from datetime import datetime, timezone

    raw = str(payload.get("received_at") or "").strip()
    if not raw:
        return None
    try:
        dt = datetime.fromisoformat(raw.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.timestamp()
    except Exception:
        return None


def get_last_successful_otp(email: str) -> str:
    state = _read_state()
    entry = (state.get("emails") or {}).get(str(email or "").strip().lower()) or {}
    return str(entry.get("last_successful_otp") or "").strip()


def wait_for_otp(email: str, after_ts: float) -> str:
    account = get_account_context(email)
    if account is None:
        raise EmailApiPoolError(f"未找到 {email} 对应的邮箱池配置")

    deadline = time.time() + OTP_MAX_WAIT
    interval = OTP_POLL_INTERVAL
    session = _http_session()
    best_code: str | None = None
    best_ts = 0.0

    logger.info(f"[EmailApiPool] 开始轮询 {email} 的最新验证码 API，最长 {OTP_MAX_WAIT}s")
    logger.debug(f"[EmailApiPool] after_ts={after_ts}")

    while time.time() < deadline:
        try:
            resp = session.get(account.latest_otp_api)
            payload = resp.json()
        except Exception as exc:
            logger.warning(f"[EmailApiPool] 拉码失败: {type(exc).__name__}: {exc}")
            time.sleep(interval)
            continue

        if resp.status_code != 200:
            logger.warning(f"[EmailApiPool] HTTP {resp.status_code}: {resp.text[:200]}")
            time.sleep(interval)
            continue

        status = str(payload.get("status") or "").lower()
        received_at = _parse_received_at(payload) or 0.0
        code = _otp_from_payload(payload)
        logger.debug(f"[EmailApiPool] poll: status={status}, received_at={payload.get('received_at') or ''}, code={code or ''}")

        if status != "success":
            logger.info(f"[EmailApiPool] 暂无可用验证码，{interval}s 后重试")
            time.sleep(interval)
            continue

        if after_ts and received_at and received_at + 1e-6 < after_ts:
            logger.info("[EmailApiPool] 命中过旧验证码，继续等待新邮件")
            logger.debug(f"[EmailApiPool] 旧码过滤: received_at_ts={received_at}, after_ts={after_ts}")
            time.sleep(interval)
            continue

        if not code:
            logger.info("[EmailApiPool] 返回成功但未解析出验证码，继续等待")
            time.sleep(interval)
            continue

        if received_at >= best_ts:
            best_ts = received_at
            best_code = code
            logger.info(f"[EmailApiPool] 锁定最新验证码 {code}，received_at={payload.get('received_at') or '未知'}")
            state = _read_state()
            emails = state.setdefault("emails", {})
            entry = emails.setdefault(str(email).strip().lower(), {})
            entry["last_successful_otp"] = code
            entry["last_successful_otp_received_at"] = payload.get("received_at") or ""
            entry["updated_at"] = time.strftime("%Y-%m-%dT%H:%M:%S")
            _write_state(state)
            return best_code

        logger.info("[EmailApiPool] 当前验证码不是最新一封，继续等待")
        time.sleep(interval)

    if best_code:
        return best_code
    raise EmailApiPoolError(f"等待 {email} 的最新验证码超时（>{OTP_MAX_WAIT}s）")


def import_pool_from_text(text: str) -> tuple[int, int]:
    existing = {(x.email or '').lower() for x in _load_pool()}
    parsed: list[EmailApiAccount] = []
    inserted = 0
    skipped = 0
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith('#'):
            continue
        parts = line.split('----', 1)
        if len(parts) != 2:
            skipped += 1
            continue
        email, latest_otp_api = (p.strip() for p in parts)
        if not email or not latest_otp_api:
            skipped += 1
            continue
        key = email.lower()
        if key in existing:
            skipped += 1
            continue
        parsed.append(EmailApiAccount(email=email, latest_otp_api=latest_otp_api))
        existing.add(key)
        inserted += 1

    all_accounts = _load_pool() + parsed
    lines = [f"{x.email}----{x.latest_otp_api}" for x in all_accounts]
    _POOL_FILE.write_text(("\n".join(lines) + ("\n" if lines else "")), encoding="utf-8")
    return inserted, skipped


def release_account(email: str, status: str = "available", note: str | None = None) -> None:
    state = _read_state()
    emails = state.setdefault("emails", {})
    key = str(email or "").strip().lower()
    if not key:
        return
    entry = emails.setdefault(key, {})
    entry["status"] = status
    entry["note"] = note or ""
    entry["updated_at"] = time.strftime("%Y-%m-%dT%H:%M:%S")
    _write_state(state)
    logger.info(f"[EmailApiPool] 更新邮箱状态: {email} -> {status}")


def delete_email(email: str) -> bool:
    target = str(email or "").strip().lower()
    if not target:
        return False
    rows = _load_pool()
    kept = [item for item in rows if item.email.lower() != target]
    if len(kept) == len(rows):
        return False
    lines = [f"{x.email}----{x.latest_otp_api}" for x in kept]
    _POOL_FILE.write_text(("\n".join(lines) + ("\n" if lines else "")), encoding="utf-8")

    state = _read_state()
    emails = state.get("emails") or {}
    if target in emails:
        emails.pop(target, None)
        state["emails"] = emails
        _write_state(state)
    return True


def list_pool(limit: int = 1000) -> list[dict]:
    rows = []
    state = _read_state().get("emails") or {}
    for item in _load_pool()[:limit]:
        item_state = state.get(item.email.lower()) or {}
        rows.append({
            'email': item.email,
            'latest_otp_api': item.latest_otp_api,
            'provider': 'email_api_pool',
            'status': item_state.get('status') or 'available',
            'note': item_state.get('note') or '',
        })
    return rows


def pool_summary() -> dict:
    rows = list_pool(limit=100000)
    return {
        'total': len(rows),
        'available': sum(1 for x in rows if str(x.get('status') or 'available') == 'available'),
        'used': sum(1 for x in rows if str(x.get('status') or '') == 'used'),
        'failed': sum(1 for x in rows if str(x.get('status') or '') == 'failed'),
    }


