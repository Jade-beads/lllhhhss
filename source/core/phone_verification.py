# -*- coding: utf-8 -*-
"""
创建账号后的手机号验证分支调度层。

主程序只调用这里的单一入口；具体的绑定手机号、触发 OTP、取 OTP、提交 OTP
等步骤留给独立实现文件处理。
"""
import logging

from config import PHONE_VERIFICATION_ENABLED, PHONE_VERIFICATION_MODE
from core.session import BrowserSession

logger = logging.getLogger(__name__)


def run_phone_verification_branch(
    session: BrowserSession,
    *,
    account_identifier: str,
    create_result: dict,
) -> dict:
    """在 create_account 成功后执行可选的手机号验证分支。"""
    if PHONE_VERIFICATION_MODE == "disabled":
        return {"status": "skipped", "ok": False, "message": "PHONE_VERIFICATION_MODE=disabled"}

    if PHONE_VERIFICATION_MODE == "custom":
        if not PHONE_VERIFICATION_ENABLED:
            raise RuntimeError(
                "PHONE_VERIFICATION_MODE=custom 时，必须先在 config.email 中启用 PHONE_VERIFICATION_ENABLED"
            )

        from core.phone_verification_custom import verify_phone_after_account_creation

        result = verify_phone_after_account_creation(
            session,
            account_identifier=account_identifier,
            create_result=create_result,
        )
        return result or {"status": "success", "ok": True}

    raise RuntimeError(f"不支持的 PHONE_VERIFICATION_MODE: {PHONE_VERIFICATION_MODE}")


