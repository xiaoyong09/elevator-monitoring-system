from ..models.work_order import WorkOrderMessageStatus


class WeChatPushService:
    REQUIRED_CONFIG_FIELDS = (
        "wechat_app_id",
        "wechat_app_secret",
        "wechat_template_id_trap",
        "wechat_template_id_door_block",
    )

    def __init__(self, config):
        self.config = config

    def get_missing_config_fields(self):
        missing_fields = []
        if not getattr(self.config, "wechat_enabled", False):
            missing_fields.append("wechat_enabled")
        for field_name in self.REQUIRED_CONFIG_FIELDS:
            if not str(getattr(self.config, field_name, "") or "").strip():
                missing_fields.append(field_name)
        return missing_fields

    def get_work_order_notification_blocker(self, work_order):
        if not getattr(self.config, "wechat_enabled", False):
            return "wechat_disabled"
        if not str(getattr(work_order, "wechat_openid", "") or "").strip():
            return "missing_openid"
        if self.get_missing_config_fields():
            return "wechat_not_configured"
        return ""

    def build_failed_result(self, message_error: str):
        return {
            "success": False,
            "message_status": WorkOrderMessageStatus.FAILED,
            "message_error": message_error,
            "message_id": "",
        }

    def send_work_order_notification(self, work_order):
        blocker = self.get_work_order_notification_blocker(work_order)
        if blocker:
            return self.build_failed_result(blocker)

        return {
            "success": False,
            "message_status": WorkOrderMessageStatus.FAILED,
            "message_error": "wechat_not_configured",
            "message_id": "",
        }

    def send_test_message(self, assignee):
        if not getattr(self.config, "wechat_enabled", False):
            return {
                "success": False,
                "message_error": "wechat_disabled",
                "message_id": "",
            }

        if not assignee.wechat_openid:
            return {
                "success": False,
                "message_error": "missing_openid",
                "message_id": "",
            }

        return {
            "success": False,
            "message_error": "wechat_not_configured",
            "message_id": "",
        }
