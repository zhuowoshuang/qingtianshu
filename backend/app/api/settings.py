"""系统设置 API"""
from fastapi import APIRouter, Depends, Query, HTTPException
from sqlalchemy.orm import Session
from pydantic import BaseModel
from typing import Optional

from app.db.session import get_db
from app.models.setting import Setting
from app.api.auth import get_current_admin, get_current_user
from app.services.system_status import build_system_status
from app.services.runtime_settings import list_runtime_settings, set_runtime_values

router = APIRouter(prefix="/api/settings", tags=["设置"])


class SettingUpdate(BaseModel):
    key: str
    value: str


class NotificationConfig(BaseModel):
    email_smtp_host: Optional[str] = None
    email_smtp_port: Optional[str] = None
    email_sender: Optional[str] = None
    email_password: Optional[str] = None
    email_recipient: Optional[str] = None
    feishu_webhook: Optional[str] = None
    feishu_enabled: Optional[str] = None


class RuntimeSettingsUpdate(BaseModel):
    values: dict[str, str]


@router.get("/runtime")
def get_runtime_settings(db: Session = Depends(get_db), user=Depends(get_current_admin)):
    return list_runtime_settings(db)


@router.put("/runtime")
def update_runtime_settings(config: RuntimeSettingsUpdate, db: Session = Depends(get_db), user=Depends(get_current_admin)):
    try:
        async_value = config.values.get("runtime.async_backtest_enabled")
        if str(async_value).strip().lower() in {"1", "true", "yes", "on"}:
            from app.core.redis import get_backtest_worker_heartbeat, is_redis_available

            if not is_redis_available():
                raise HTTPException(status_code=409, detail="Redis 不可用，不能启用异步回测")
            if not get_backtest_worker_heartbeat():
                raise HTTPException(status_code=409, detail="未检测到回测 Worker 心跳，不能启用异步回测")
        return {"status": "ok", "values": set_runtime_values(db, config.values)}
    except KeyError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("")
def get_settings(db: Session = Depends(get_db), user=Depends(get_current_admin)):
    """获取所有设置，仅管理员可访问，并对敏感值脱敏。"""
    settings = db.query(Setting).all()
    sensitive_keys = {"email_password", "feishu_webhook", "api_key", "api_secret", "token", "secret"}
    result = {}
    for item in settings:
        value = "***" if item.key in sensitive_keys and item.value else item.value
        result[item.key] = {"value": value, "description": item.description}
    return result


@router.get("/runtime-info")
def get_runtime_info(db: Session = Depends(get_db), user=Depends(get_current_user)):
    """获取当前系统健康、数据更新时间和数据模式信息。"""
    return build_system_status(db)


@router.get("/notification")
def get_notification_config(db: Session = Depends(get_db), user=Depends(get_current_user)):
    """获取通知配置"""
    keys = [
        "email_smtp_host", "email_smtp_port", "email_sender", "email_password",
        "email_recipient", "feishu_webhook", "feishu_enabled",
    ]
    settings = db.query(Setting).filter(Setting.key.in_(keys)).all()
    result = {s.key: s.value for s in settings}
    # 隐藏密码
    if result.get("email_password"):
        result["email_password"] = "***"
    return result


@router.post("/notification")
def update_notification_config(config: NotificationConfig, db: Session = Depends(get_db), user=Depends(get_current_admin)):
    """更新通知配置"""
    defaults = {
        "email_smtp_host": ("SMTP 服务器", "smtp.qq.com"),
        "email_smtp_port": ("SMTP 端口", "465"),
        "email_sender": ("发件邮箱", ""),
        "email_password": ("邮箱授权码", ""),
        "email_recipient": ("收件邮箱", ""),
        "feishu_webhook": ("飞书 Webhook URL", ""),
        "feishu_enabled": ("启用飞书推送", "false"),
    }

    for key, value in config.model_dump(exclude_none=True).items():
        if key == "email_password" and value == "***":
            continue
        existing = db.query(Setting).filter(Setting.key == key).first()
        desc = defaults.get(key, ("", ""))[0]
        if existing:
            existing.value = value
        else:
            db.add(Setting(key=key, value=value, description=desc))

    db.commit()
    return {"status": "ok", "message": "通知配置已保存"}


@router.post("/test-notification")
def test_notification(
    type: str = Query("email", description="测试类型: email / feishu"),
    db: Session = Depends(get_db),
    user=Depends(get_current_admin),
):
    """测试通知推送"""
    from app.services.notification import get_notification_service

    service = get_notification_service(db)

    test_signals = [
        {"symbol": "600519", "name": "贵州茅台", "type": "BUY", "score": 88, "position": 8},
        {"symbol": "300750", "name": "宁德时代", "type": "WATCH", "score": 68, "position": 0},
    ]
    test_indices = [
        {"name": "上证指数", "current": 3200.50, "change_pct": 0.85},
        {"name": "深证成指", "current": 10500.30, "change_pct": 1.20},
    ]

    if type == "email":
        recipient = service.config.get("email_recipient", "")
        if not recipient:
            raise HTTPException(status_code=400, detail="未配置收件邮箱")
        result = service.send_email(
            recipient,
            "清数智算 测试邮件",
            service.build_daily_email("中性偏多", test_signals, test_indices),
        )
        if result:
            return {"status": "ok", "message": f"测试邮件已发送至 {recipient}"}
        else:
            raise HTTPException(status_code=500, detail="邮件发送失败，请检查配置")

    elif type == "feishu":
        result = service.send_feishu(
            "清数智算 测试消息",
            service.build_daily_feishu("中性偏多", test_signals, test_indices),
        )
        if result:
            return {"status": "ok", "message": "飞书测试消息已发送"}
        else:
            raise HTTPException(status_code=500, detail="飞书发送失败，请检查 Webhook URL")

    raise HTTPException(status_code=400, detail="不支持的通知类型")


@router.post("/save")
def save_setting(setting: SettingUpdate, db: Session = Depends(get_db), user=Depends(get_current_admin)):
    """保存单个设置"""
    existing = db.query(Setting).filter(Setting.key == setting.key).first()
    if existing:
        existing.value = setting.value
    else:
        db.add(Setting(key=setting.key, value=setting.value))
    db.commit()
    return {"status": "ok"}
