# -*- coding: utf-8 -*-
"""
自定义 OTP provider 骨架。

这里只提供主程序接入所需的接口形状，不实现任何外部平台调用。
后续如果要接入受控的本地 provider，请在这里自行补充。
"""

from dataclasses import dataclass


@dataclass
class CustomOtpLease:
    identifier: str
    display_name: str | None = None
    metadata: dict | None = None


class CustomOtpProviderNotConfigured(RuntimeError):
    """自定义 OTP provider 尚未配置。"""


def acquire_identifier() -> CustomOtpLease:
    """领取一个注册标识，例如手机号。"""
    raise CustomOtpProviderNotConfigured(
        "自定义 OTP provider 骨架已接入，但 acquire_identifier() 尚未实现"
    )


def wait_for_otp(identifier: str, after_ts: float) -> str:
    """等待并返回指定标识对应的 OTP。"""
    raise CustomOtpProviderNotConfigured(
        "自定义 OTP provider 骨架已接入，但 wait_for_otp() 尚未实现"
    )


def release_identifier(identifier: str, *, success: bool, note: str | None = None) -> None:
    """根据结果回写 provider 状态；默认空实现。"""
    return None


