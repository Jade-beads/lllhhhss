# -*- coding: utf-8 -*-
"""
注册任务服务层：
    - 线程池并发执行 run_registration
    - 每个任务在 data/registration_jobs.json 里有一条记录
    - 每个任务的日志写到 data/logs/<job_uuid>.log，便于 Web UI 实时尾巴

使用：
    submit_registration(email_source="outlook", count=5)
    → 创建 5 个任务，丢入线程池，立即返回 [job_dict, ...]
"""
import logging
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path
from typing import Any

from core import db

logger = logging.getLogger(__name__)

# 全局线程池，最大并发数（可在 web 启动时调整）
_DEFAULT_MAX_WORKERS = 4
_executor: ThreadPoolExecutor | None = None
_executor_lock = threading.Lock()
_job_debug_flags: dict[int, bool] = {}
_job_batch_meta: dict[str, dict] = {}


def _random_display_name() -> str:
    """生成符合 OpenAI 限制的英文字母显示名。"""
    import random
    import string

    first = random.choice(string.ascii_uppercase) + "".join(
        random.choices(string.ascii_lowercase, k=random.randint(3, 6))
    )
    last = random.choice(string.ascii_uppercase) + "".join(
        random.choices(string.ascii_lowercase, k=random.randint(3, 6))
    )
    return f"{first} {last}"


def _count_account_totals() -> dict[str, int]:
    rows = db.list_accounts(limit=5000, offset=0) if hasattr(db, "list_accounts") else []
    at = 0
    at_rt = 0
    for row in rows:
        access_token = (row.get("access_token") or row.get("oauth_access_token") or "").strip()
        refresh_token = (row.get("refresh_token") or row.get("oauth_refresh_token") or "").strip()
        if access_token:
            at += 1
        if access_token and refresh_token:
            at_rt += 1
    return {"at": at, "at_rt": at_rt}


def _emit_batch_summary(batch_id: str) -> None:
    meta = _job_batch_meta.get(batch_id)
    if not meta:
        return
    job_ids = meta["job_ids"]
    start_ts = float(meta["start_ts"])
    start_dt = datetime.fromtimestamp(start_ts)
    start_accounts = meta.get("start_accounts") or {"at": 0, "at_rt": 0}

    while True:
        jobs = [db.get_job(job_id) for job_id in job_ids]
        jobs = [job for job in jobs if job]
        if len(jobs) == len(job_ids) and all((job.get("status") or "") in {"success", "failed"} for job in jobs):
            break
        time.sleep(1)

    end_dt = datetime.now()
    duration_seconds = max(0, int((end_dt - start_dt).total_seconds()))
    success_count = sum(1 for job in jobs if job.get("status") == "success")
    failed_count = sum(1 for job in jobs if job.get("status") == "failed")
    end_accounts = _count_account_totals()
    added_at = max(0, int(end_accounts["at"] - start_accounts.get("at", 0)))
    added_at_rt = max(0, int(end_accounts["at_rt"] - start_accounts.get("at_rt", 0)))

    for job in jobs:
        log_file = str(job.get("log_file") or "")
        if not log_file:
            continue
        with _JobLogContext(log_file, debug=False):
            batch_logger = logging.getLogger(__name__)
            batch_logger.info("[批次总结] %s--%s", start_dt.strftime("%Y-%m-%d %H:%M:%S"), end_dt.strftime("%Y-%m-%d %H:%M:%S"))
            batch_logger.info("[批次总结] 任务花费时间: %ss", duration_seconds)
            batch_logger.info("[批次总结] 注册成功账号数: %s", success_count)
            batch_logger.info("[批次总结] AT账号数: %s", added_at)
            batch_logger.info("[批次总结] AT+RT账号数: %s", added_at_rt)
            batch_logger.info("[批次总结] 失败账号数: %s", failed_count)

    _job_batch_meta.pop(batch_id, None)


def _prepare_registration_args() -> tuple[str, str, str]:
    """复用 CLI 的默认规则，为旧 Web 任务入口补齐注册参数。"""
    from config import REGISTER_EMAIL, REGISTER_NAME, REGISTER_BIRTHDAY, USE_EMAIL_SERVICE
    from core.email_provider import acquire_email

    email = REGISTER_EMAIL
    name = REGISTER_NAME

    if not email:
        if USE_EMAIL_SERVICE:
            email = acquire_email()
        else:
            raise RuntimeError("Web 任务入口无法交互输入邮箱，请在 config.REGISTER_EMAIL 配置邮箱")

    if not name:
        if USE_EMAIL_SERVICE:
            name = _random_display_name()
        else:
            raise RuntimeError("Web 任务入口无法交互输入名称，请在 config.REGISTER_NAME 配置显示名")

    return email, name, REGISTER_BIRTHDAY


def get_executor(max_workers: int | None = None) -> ThreadPoolExecutor:
    global _executor, _executor_workers
    requested_workers = int(max_workers or _DEFAULT_MAX_WORKERS)
    with _executor_lock:
        if _executor is None or _executor_workers != requested_workers:
            if _executor is not None:
                _executor.shutdown(wait=False, cancel_futures=False)
            _executor = ThreadPoolExecutor(
                max_workers=requested_workers,
                thread_name_prefix="reg-worker",
            )
            _executor_workers = requested_workers
    return _executor


def shutdown_executor(wait: bool = True) -> None:
    global _executor
    with _executor_lock:
        if _executor is not None:
            _executor.shutdown(wait=wait, cancel_futures=False)
            _executor = None


# ============================================================
# 单任务执行：日志重定向到任务专属文件
# ============================================================

class _JobLogContext:
    """让本线程的根 logger 多一个 FileHandler，结束后移除。"""

    def __init__(self, log_path: str, *, debug: bool = False):
        self.log_path = log_path
        self.debug = debug
        self.handler: logging.FileHandler | None = None
        self.root_logger: logging.Logger | None = None
        self.old_level: int | None = None

    def __enter__(self):
        Path(self.log_path).parent.mkdir(parents=True, exist_ok=True)
        self.handler = logging.FileHandler(self.log_path, encoding="utf-8")
        self.handler.setLevel(logging.DEBUG if self.debug else logging.INFO)
        self.handler.setFormatter(logging.Formatter(
            "%(asctime)s [%(levelname)s] [%(threadName)s] %(message)s",
            datefmt="%H:%M:%S",
        ))
        # 仅给本线程过滤 —— 用 thread name 做区分，避免污染其他任务的日志
        thread_name = threading.current_thread().name
        self.handler.addFilter(lambda r: r.threadName == thread_name)
        self.root_logger = logging.getLogger()
        self.old_level = self.root_logger.level
        if self.debug and self.root_logger.level > logging.DEBUG:
            self.root_logger.setLevel(logging.DEBUG)
        self.root_logger.addHandler(self.handler)
        return self

    def __exit__(self, exc_type, exc, tb):
        if self.handler is not None and self.root_logger is not None:
            self.handler.close()
            self.root_logger.removeHandler(self.handler)
        if self.debug and self.root_logger is not None and self.old_level is not None:
            self.root_logger.setLevel(self.old_level)


def _run_one_job(job_id: int, log_file: str, debug: bool = False) -> None:
    """单任务入口（线程池里跑这个）。"""
    _job_debug_flags[job_id] = bool(debug)
    db.update_job(job_id, status="running", started_at=datetime.now().isoformat(timespec="seconds"))
    log_logger = logging.getLogger(__name__)

    try:
        with _JobLogContext(log_file, debug=debug):
            from main import run_registration
            if debug:
                log_logger.debug(f"[Job {job_id}] Debug模式已开启")
                log_logger.debug(f"[Job {job_id}] log_file={log_file}")
            log_logger.info(f"[Job {job_id}] 开始注册任务")
            email, name, birthday = _prepare_registration_args()
            if debug:
                log_logger.debug(f"[Job {job_id}] 参数: email={email}, name={name}, birthday={birthday}")
            db.update_job(job_id, email=email)
            result = run_registration(email=email, name=name, birthday=birthday)
            if debug:
                log_logger.debug(f"[Job {job_id}] run_registration结果: {result}")
            if isinstance(result, dict) and result.get("success"):
                db.update_job(
                    job_id,
                    status="success",
                    email=result.get("email"),
                    account_id=result.get("account_id"),
                    completed_at=datetime.now().isoformat(timespec="seconds"),
                )
                log_logger.info(f"[Job {job_id}] 成功: {result.get('email')}")
            else:
                err = (result or {}).get("error") if isinstance(result, dict) else "unknown"
                db.update_job(
                    job_id,
                    status="failed",
                    email=(result or {}).get("email") if isinstance(result, dict) else None,
                    error=str(err)[:500],
                    completed_at=datetime.now().isoformat(timespec="seconds"),
                )
                if debug and isinstance(result, dict):
                    log_logger.debug(f"[Job {job_id}] 失败结果详情: {result}")
                log_logger.error(f"[Job {job_id}] 失败: {err}")
    except Exception as exc:
        log_logger.exception(f"[Job {job_id}] 异常")
        if debug:
            log_logger.debug(f"[Job {job_id}] 异常类型: {type(exc).__name__}, 明细: {exc}", exc_info=True)
        db.update_job(
            job_id,
            status="failed",
            error=f"{type(exc).__name__}: {exc}"[:500],
            completed_at=datetime.now().isoformat(timespec="seconds"),
        )


# ============================================================
# 公共接口
# ============================================================

def submit_registration(count: int = 3, email_source: str | None = None, workers: int | None = None, debug: bool = False) -> list[dict]:
    """
    创建 N 个注册任务并提交到线程池。
    email_source 仅记录到 DB；实际邮箱来源固定为 Outlook 账号池。

    Returns:
        N 个新创建的 job dict
    """
    if email_source is None:
        from config import EMAIL_SOURCE
        email_source = EMAIL_SOURCE

    executor = get_executor(max_workers=workers)
    jobs = []
    batch_id = f"batch-{int(time.time() * 1000)}"
    batch_start_ts = time.time()
    batch_log_file = ""
    for _ in range(count):
        job = db.create_job(email_source=email_source)
        if not batch_log_file:
            batch_log_file = job["log_file"]
        job["debug"] = bool(debug)
        jobs.append(job)
        executor.submit(_run_one_job, job["id"], job["log_file"], bool(debug))
        time.sleep(0.1)
    logger.info(f"[Service] 已提交 {count} 个注册任务，源={email_source}，workers={workers or _DEFAULT_MAX_WORKERS}，debug={debug}")
    _job_batch_meta[batch_id] = {
        "job_ids": [job["id"] for job in jobs],
        "start_ts": batch_start_ts,
        "log_file": batch_log_file,
        "start_accounts": _count_account_totals(),
    }
    threading.Thread(target=_emit_batch_summary, args=(batch_id,), daemon=True, name=f"summary-{batch_id}").start()
    return jobs


def read_job_log(job_id: int, max_bytes: int = 50_000) -> str:
    """读取任务日志文件最后 max_bytes 字节，给 Web UI 显示。"""
    job = db.get_job(job_id)
    if not job or not job.get("log_file"):
        return ""
    if _job_debug_flags.get(int(job_id)):
        max_bytes = max(max_bytes, 200_000)
    p = Path(job["log_file"])
    if not p.exists():
        return ""
    size = p.stat().st_size
    with p.open("rb") as f:
        if size > max_bytes:
            f.seek(size - max_bytes)
        data = f.read()
    return data.decode("utf-8", errors="replace")


