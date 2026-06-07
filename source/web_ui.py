# -*- coding: utf-8 -*-
from __future__ import annotations

import json
import logging
import webbrowser
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from core import db
from core.registration_service import read_job_log, submit_registration
from core.runtime_settings import get_runtime_email_pool_provider, get_runtime_sms_provider
from core.ui_settings import load_ui_settings, save_ui_settings, get_ui_settings_meta

logger = logging.getLogger(__name__)

_HOST = "127.0.0.1"
_PORT = 0
_UI_HTML = Path(__file__).resolve().parent / "web_ui.html"


def _json_bytes(data: dict | list) -> bytes:
    return json.dumps(data, ensure_ascii=False).encode("utf-8")


def _parse_extra(row: dict) -> dict:
    extra = row.get("extra")
    if isinstance(extra, dict):
        return extra
    raw = row.get("extra_json")
    if isinstance(raw, str) and raw.strip():
        try:
            return json.loads(raw)
        except Exception:
            return {}
    return {}


def _iso_to_z(value: str | None) -> str:
    if not value:
        return ""
    try:
        dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except Exception:
        return value
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def _safe_int(value, default: int = 0) -> int:
    try:
        return int(value)
    except Exception:
        return default


def _list_accounts() -> list[dict]:
    rows = db.list_accounts(limit=5000, offset=0) if hasattr(db, "list_accounts") else []
    result = []
    for row in rows:
        item = dict(row)
        extra = _parse_extra(item)
        codex = extra.get("codex_oauth") or {}
        token_response = codex.get("token_response") or {}
        token_payload = token_response.get("token_response") or token_response
        item["extra"] = extra
        item["codex_oauth"] = codex
        item["oauth_access_token"] = codex.get("access_token") or token_payload.get("access_token") or item.get("access_token") or ""
        item["oauth_refresh_token"] = codex.get("refresh_token") or token_payload.get("refresh_token") or ""
        item["oauth_id_token"] = codex.get("id_token") or token_payload.get("id_token") or ""
        item["oauth_expires_in"] = _safe_int(codex.get("expires_in") or token_payload.get("expires_in") or 0)
        item["oauth_token_type"] = codex.get("token_type") or token_payload.get("token_type") or ""
        item["chatgpt_account_id"] = (
            ((extra.get("account") or {}).get("id"))
            or ((token_payload.get("https://api.openai.com/auth") or {}).get("chatgpt_account_id"))
            or ""
        )
        item["chatgpt_user_id"] = (
            item.get("user_id")
            or ((extra.get("user") or {}).get("id"))
            or ((token_payload.get("https://api.openai.com/auth") or {}).get("chatgpt_user_id"))
            or ((token_payload.get("https://api.openai.com/auth") or {}).get("user_id"))
            or ""
        )
        item["organization_id"] = (((token_payload.get("https://api.openai.com/auth") or {}).get("organizations") or [{}])[0].get("id") or "")
        item["plan_type_full"] = (
            item.get("plan_type")
            or ((extra.get("account") or {}).get("planType"))
            or ((token_payload.get("https://api.openai.com/auth") or {}).get("chatgpt_plan_type"))
            or ""
        )
        item["expires_at_z"] = _iso_to_z(item.get("expires_at") or codex.get("expires") or extra.get("expires"))
        if not item["expires_at_z"] and item["oauth_expires_in"] > 0:
            item["expires_at_z"] = (datetime.now(timezone.utc) + timedelta(seconds=item["oauth_expires_in"]))\
                .isoformat(timespec="milliseconds").replace("+00:00", "Z")
        item["last_refresh"] = _iso_to_z(item.get("updated_at") or item.get("created_at"))
        item["has_rt"] = bool(item["oauth_refresh_token"])
        item["has_at"] = bool(item["oauth_access_token"])
        item["account_bucket"] = "rt_at" if item["has_rt"] and item["has_at"] else "no_rt"
        result.append(item)
    return result


def _list_outlook() -> list[dict]:
    if hasattr(db, "list_outlook_pool"):
        return db.list_outlook_pool(limit=1000)
    return []


def _list_email_pool() -> list[dict]:
    provider = get_runtime_email_pool_provider()
    if provider == "email_api_pool":
        from core import email_api_pool
        return email_api_pool.list_pool(limit=1000)
    return _list_outlook()


def _email_pool_summary() -> dict:
    provider = get_runtime_email_pool_provider()
    if provider == "email_api_pool":
        from core import email_api_pool
        return email_api_pool.pool_summary()
    return db.outlook_pool_summary() if hasattr(db, "outlook_pool_summary") else {"total": 0, "available": 0, "used": 0, "failed": 0}


def _sms_pool_items() -> list[dict]:
    provider = get_runtime_sms_provider()
    if provider == "168smsapi":
        from core.phone_verification_custom import list_168smsapi_pool
        return list_168smsapi_pool(limit=1000)
    return []


def _sms_pool_summary() -> dict:
    provider = get_runtime_sms_provider()
    if provider == "168smsapi":
        from core.phone_verification_custom import summary_168smsapi_pool
        return summary_168smsapi_pool()
    return {"total": 0, "available": 0, "used": 0, "failed": 0}


def _summary() -> dict:
    outlook_rows = _list_outlook()
    email_pool_rows = _list_email_pool()
    email_pool_stats = _email_pool_summary()
    sms_pool_stats = _sms_pool_summary()
    account_rows = _list_accounts()
    jobs = db.list_jobs(limit=200)
    return {
        "jobs": jobs,
        "accounts": account_rows,
        "outlook": outlook_rows,
        "email_pool": email_pool_rows,
        "settings": load_ui_settings(),
        "settings_meta": get_ui_settings_meta(),
        "stats": {
            "jobs_total": len(jobs),
            "jobs_running": sum(1 for x in jobs if x.get("status") == "running"),
            "jobs_pending": sum(1 for x in jobs if x.get("status") == "pending"),
            "jobs_success": sum(1 for x in jobs if x.get("status") == "success"),
            "jobs_failed": sum(1 for x in jobs if x.get("status") == "failed"),
            "accounts_total": len(account_rows),
            "accounts_rt_at": sum(1 for x in account_rows if x.get("account_bucket") == "rt_at"),
            "accounts_no_rt": sum(1 for x in account_rows if x.get("account_bucket") == "no_rt"),
            "outlook_total": len(outlook_rows),
            "outlook_available": sum(1 for x in outlook_rows if x.get("status") == "available"),
            "email_pool_total": int(email_pool_stats.get("total") or 0),
            "email_pool_available": int(email_pool_stats.get("available") or 0),
            "sms_pool_total": int(sms_pool_stats.get("total") or 0),
            "sms_pool_available": int(sms_pool_stats.get("available") or 0),
        },
    }


def _build_cpa_item(item: dict) -> dict:
    return {
        "access_token": item.get("oauth_access_token") or "",
        "account_id": item.get("chatgpt_account_id") or "",
        "disabled": False,
        "email": item.get("email") or "",
        "expired": item.get("expires_at") or item.get("expires_at_z") or "",
        "id_token": item.get("oauth_id_token") or "",
        "last_refresh": item.get("last_refresh") or "",
        "refresh_token": item.get("oauth_refresh_token") or "",
        "type": "codex",
    }


def _build_sub2_export(items: list[dict]) -> dict:
    accounts = []
    for item in items:
        accounts.append({
            "name": item.get("email") or "",
            "platform": "openai",
            "type": "oauth",
            "concurrency": 10,
            "priority": 1,
            "credentials": {
                "access_token": item.get("oauth_access_token") or "",
                "chatgpt_account_id": item.get("chatgpt_account_id") or "",
                "chatgpt_user_id": item.get("chatgpt_user_id") or "",
                "email": item.get("email") or "",
                "expires_at": item.get("expires_at_z") or "",
                "expires_in": item.get("oauth_expires_in") or 0,
                "id_token": item.get("oauth_id_token") or "",
                "organization_id": item.get("organization_id") or "",
                "plan_type": item.get("plan_type_full") or "",
                "refresh_token": item.get("oauth_refresh_token") or "",
            },
            "extra": {
                "email": item.get("email") or "",
                "email_key": (item.get("email") or "").replace("@", "_").replace(".", "_"),
                "last_refresh": item.get("last_refresh") or "",
            },
        })
    return {
        "exported_at": datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z"),
        "proxies": [],
        "accounts": accounts,
    }


def _render_custom_format(template: str, item: dict) -> str:
    mapping = {
        "email": item.get("email") or "",
        "access_token": item.get("oauth_access_token") or "",
        "refresh_token": item.get("oauth_refresh_token") or "",
        "id_token": item.get("oauth_id_token") or "",
        "account_id": item.get("chatgpt_account_id") or "",
        "user_id": item.get("chatgpt_user_id") or "",
        "plan_type": item.get("plan_type_full") or "",
        "expires_at": item.get("expires_at") or item.get("expires_at_z") or "",
        "proxy_used": item.get("proxy_used") or "",
        "original_email_line": item.get("original_email_line") or "",
    }
    text = template
    for key, value in mapping.items():
        text = text.replace("{{" + key + "}}", str(value))
    return text


def _startup_self_check() -> None:
    checks: list[tuple[str, callable]] = [
        ("summary", _summary),
        ("email_pool_items", _list_email_pool),
        ("email_pool_summary", _email_pool_summary),
        ("sms_pool_items", _sms_pool_items),
        ("sms_pool_summary", _sms_pool_summary),
        ("settings_load", load_ui_settings),
        ("settings_meta", get_ui_settings_meta),
    ]
    failed: list[str] = []
    for name, fn in checks:
        try:
            result = fn()
            logger.info(f"[WebUI self-check] {name}: ok ({type(result).__name__})")
        except Exception as exc:
            failed.append(name)
            logger.exception(f"[WebUI self-check] {name}: failed: {type(exc).__name__}: {exc}")
    if failed:
        raise RuntimeError(f"WebUI 启动自检失败: {', '.join(failed)}")


def _job_launch_context(count: int, workers: int, debug: bool) -> dict:
    settings = load_ui_settings()
    email_provider = get_runtime_email_pool_provider()
    sms_provider = get_runtime_sms_provider()
    email_summary = _email_pool_summary()
    sms_summary = _sms_pool_summary()

    if email_provider == "outlook":
        email_available = int(email_summary.get("available") or 0)
    else:
        email_available = int(email_summary.get("total") or 0)

    if sms_provider == "168smsapi":
        sms_available = int(sms_summary.get("available") or 0)
        sms_shortage = max(0, count - sms_available)
    else:
        sms_available = None
        sms_shortage = 0

    email_shortage = max(0, count - email_available)

    return {
        "count": count,
        "workers": workers,
        "debug": debug,
        "email_provider": email_provider,
        "sms_provider": sms_provider,
        "proxies": (settings.get("proxies") or {}),
        "email_available": email_available,
        "sms_available": sms_available,
        "email_shortage": email_shortage,
        "sms_shortage": sms_shortage,
        "can_start": email_shortage == 0 and sms_shortage == 0,
    }


class _Handler(BaseHTTPRequestHandler):
    def _send(self, status: int, body: bytes, content_type: str = "application/json; charset=utf-8") -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _send_json(self, status: int, data: dict | list) -> None:
        self._send(status, _json_bytes(data))

    def do_GET(self) -> None:
        parsed = urlparse(self.path)
        if parsed.path == "/":
            self._send(200, _UI_HTML.read_bytes(), "text/html; charset=utf-8")
            return
        if parsed.path == "/api/summary":
            self._send_json(200, _summary())
            return
        if parsed.path == "/api/jobs":
            self._send_json(200, {"jobs": db.list_jobs(limit=200)})
            return
        if parsed.path == "/api/job-log":
            qs = parse_qs(parsed.query)
            job_id = int((qs.get("id") or ["0"])[0] or 0)
            self._send_json(200, {"job_id": job_id, "log": read_job_log(job_id)})
            return
        if parsed.path == "/api/job-launch-context":
            qs = parse_qs(parsed.query)
            count = max(1, min(int((qs.get("count") or ["1"])[0] or 1), 100))
            workers = max(1, min(int((qs.get("workers") or ["1"])[0] or 1), 32))
            debug = str((qs.get("debug") or ["0"])[0] or "0").strip() in {"1", "true", "True"}
            self._send_json(200, _job_launch_context(count=count, workers=workers, debug=debug))
            return
        if parsed.path == "/api/email-pool":
            self._send_json(200, {"items": _list_email_pool(), "provider": get_runtime_email_pool_provider(), "summary": _email_pool_summary()})
            return
        if parsed.path == "/api/sms-pool":
            self._send_json(200, {"items": _sms_pool_items(), "provider": get_runtime_sms_provider(), "summary": _sms_pool_summary()})
            return
        if parsed.path == "/api/settings":
            self._send_json(200, {"settings": load_ui_settings(), "meta": get_ui_settings_meta()})
            return
        self._send_json(404, {"error": "not_found"})

    def do_POST(self) -> None:
        parsed = urlparse(self.path)
        length = int(self.headers.get("Content-Length") or 0)
        raw = self.rfile.read(length) if length > 0 else b"{}"
        try:
            payload = json.loads(raw.decode("utf-8") or "{}")
        except Exception:
            payload = {}

        if parsed.path == "/api/jobs":
            count = max(1, min(int(payload.get("count") or 1), 100))
            workers = max(1, min(int(payload.get("workers") or 1), 32))
            debug = bool(payload.get("debug"))
            jobs = submit_registration(count=count, workers=workers, debug=debug)
            self._send_json(200, {"ok": True, "jobs": jobs})
            return

        if parsed.path == "/api/export":
            accounts = _list_accounts()
            bucket = str(payload.get("bucket") or "all")
            if bucket == "rt_at":
                accounts = [x for x in accounts if x.get("account_bucket") == "rt_at"]
            elif bucket == "no_rt":
                accounts = [x for x in accounts if x.get("account_bucket") == "no_rt"]

            export_type = str(payload.get("export_type") or "custom")
            if export_type == "cpa":
                data = [_build_cpa_item(x) for x in accounts]
            elif export_type == "sub2":
                data = _build_sub2_export(accounts)
            else:
                template = str(payload.get("template") or "{{email}}----{{access_token}}----{{refresh_token}}")
                data = "\n".join(_render_custom_format(template, x) for x in accounts)
            self._send_json(200, {"ok": True, "data": data})
            return

        if parsed.path == "/api/email-pool/import":
            provider = get_runtime_email_pool_provider()
            text = str(payload.get("text") or "")
            if provider == "email_api_pool":
                from core import email_api_pool
                inserted, skipped = email_api_pool.import_pool_from_text(text)
            else:
                from core.outlook_client import import_outlook_from_text
                inserted, skipped = import_outlook_from_text(text)
            self._send_json(200, {
                "ok": True,
                "inserted": inserted,
                "skipped": skipped,
                "provider": provider,
                "items": _list_email_pool(),
                "summary": _email_pool_summary(),
            })
            return

        if parsed.path == "/api/email-pool/delete":
            provider = get_runtime_email_pool_provider()
            email = str(payload.get("email") or "").strip()
            if provider == "email_api_pool":
                from core import email_api_pool
                ok = email_api_pool.delete_email(email)
            else:
                self._send_json(400, {"error": f"当前邮箱提供商 {provider} 不支持删除"})
                return
            self._send_json(200, {
                "ok": ok,
                "provider": provider,
                "items": _list_email_pool(),
                "summary": _email_pool_summary(),
            })
            return

        if parsed.path == "/api/sms-pool/import":
            provider = str(payload.get("sms_provider") or get_runtime_sms_provider()).strip().lower()
            text = str(payload.get("text") or "")
            if provider == "168smsapi":
                from core.phone_verification_custom import import_168smsapi_pool_from_text
                inserted, skipped = import_168smsapi_pool_from_text(text)
            else:
                self._send_json(400, {"error": f"当前接码商{provider}不支持号码池导入"})
                return
            self._send_json(200, {
                "ok": True,
                "inserted": inserted,
                "skipped": skipped,
                "provider": provider,
                "items": _sms_pool_items(),
                "summary": _sms_pool_summary(),
            })
            return

        if parsed.path == "/api/sms-pool/update":
            provider = get_runtime_sms_provider()
            if provider != "168smsapi":
                self._send_json(400, {"error": f"当前接码商 {provider} 不支持手动修改成功次数"})
                return
            from core.phone_verification_custom import update_168smsapi_bind_success_count
            phone_number = str(payload.get("phone_number") or "").strip()
            sms_api_url = str(payload.get("sms_api_url") or "").strip()
            bind_success_count = int(payload.get("bind_success_count") or 0)
            update_168smsapi_bind_success_count(
                phone_number=phone_number,
                sms_api_url=sms_api_url,
                bind_success_count=bind_success_count,
            )
            self._send_json(200, {
                "ok": True,
                "provider": provider,
                "items": _sms_pool_items(),
                "summary": _sms_pool_summary(),
            })
            return

        if parsed.path == "/api/settings":
            settings = save_ui_settings(payload if isinstance(payload, dict) else {})
            self._send_json(200, {"ok": True, "settings": settings, "meta": get_ui_settings_meta()})
            return

        if parsed.path == "/api/test-proxy":
            from config.proxy import _validate_proxy, fetch_api_proxy
            settings = load_ui_settings()
            proxies = (settings.get("proxies") or {})
            mode = str(payload.get("mode") or "static").strip().lower()
            if mode == "dynamic":
                proxy = fetch_api_proxy()
                ok = bool(proxy) and _validate_proxy(proxy)
                self._send_json(200, {
                    "ok": ok,
                    "mode": "dynamic",
                    "proxy": proxy,
                    "message": "动态代理可用" if ok else "动态代理不可用",
                })
                return
            static_pool = [str(x).strip() for x in (proxies.get("static_pool") or []) if str(x).strip()]
            results = []
            working_proxy = ""
            for proxy in static_pool:
                ok = _validate_proxy(proxy)
                results.append({"proxy": proxy, "ok": ok})
                if ok and not working_proxy:
                    working_proxy = proxy
            any_ok = any(item["ok"] for item in results)
            self._send_json(200, {
                "ok": any_ok,
                "mode": "static",
                "working_proxy": working_proxy,
                "results": results,
                "message": "静态代理池存在可用代理" if any_ok else "静态代理池没有可用代理",
            })
            return


        self._send_json(404, {"error": "not_found"})

    def log_message(self, format: str, *args) -> None:
        logger.info("[WebUI] " + format, *args)


def run_web_ui(host: str = _HOST, port: int = _PORT, *, open_browser: bool = True) -> None:
    _startup_self_check()
    server = ThreadingHTTPServer((host, port), _Handler)
    bound_host, bound_port = server.server_address[:2]
    url = f"http://{bound_host}:{bound_port}"
    logger.info(f"[WebUI] 已启动: {url}")
    if open_browser:
        try:
            webbrowser.open(url)
        except Exception as exc:
            logger.warning(f"[WebUI] 自动打开浏览器失败: {exc}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        logger.info("[WebUI] 已停止")
    finally:
        server.server_close()


