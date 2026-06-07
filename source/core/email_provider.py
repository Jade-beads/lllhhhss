# -*- coding: utf-8 -*-
"""
账号来源调度层。

负责在多个邮箱 provider 之间分发邮箱领取与 OTP 获取。
"""
import logging

from core.runtime_settings import get_runtime_email_pool_provider

logger = logging.getLogger(__name__)


def _provider_module():
    provider = get_runtime_email_pool_provider()
    if provider == "email_api_pool":
        from core import email_api_pool as mod
        return mod
    from core import outlook_client as mod
    return mod


def acquire_email() -> str:
    """从当前邮箱 provider 领取一个用于注册的邮箱地址。"""
    mod = _provider_module()
    if hasattr(mod, "acquire_email"):
        return mod.acquire_email()
    if hasattr(mod, "pick_account"):
        account = mod.pick_account()
        return getattr(account, "email", "") or ""
    raise AttributeError(f"provider module {mod.__name__} 缺少 acquire_email/pick_account 接口")


def wait_for_otp(email: str, after_ts: float) -> str:
    """
    等待并返回该邮箱最新的 ChatGPT OTP（6 位数字字符串）。

    Args:
        email: 目标邮箱
        after_ts: UTC 时间戳，只看比这更新的邮件，避免取到旧 OTP
    """
    mod = _provider_module()
    if hasattr(mod, "wait_for_otp"):
        return mod.wait_for_otp(email, after_ts=after_ts)
    if hasattr(mod, "fetch_latest_otp"):
        return mod.fetch_latest_otp(email, after_ts=after_ts)
    raise AttributeError(f"provider module {mod.__name__} 缺少 wait_for_otp/fetch_latest_otp 接口")


def release_email_source_account(email: str, status: str = "available", note: str | None = None) -> None:
    mod = _provider_module()
    if hasattr(mod, "release_account"):
        mod.release_account(email, status=status, note=note)


