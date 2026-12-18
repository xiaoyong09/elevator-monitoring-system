"""
电梯监控系统 FastAPI 入口。
"""

from contextlib import asynccontextmanager
import asyncio
from datetime import datetime
import os
import json
import time
from pathlib import Path
import sys

from fastapi import FastAPI, HTTPException
from fastapi import Depends, Request
from backend.services.auth_service import require_write_access
from backend.api.voice_lab import router as voice_lab_router
from backend.api.smoking import router as smoking_router
from backend.api.project_access import router as project_access_router
from backend.api.hot_update import router as hot_update_router
from backend.api.commercial_ops import router as commercial_ops_router
from backend.api.ai_mcp import router as ai_mcp_router
from backend.core.ai_vision_detector import (
    AIVisionConfig,
    AIVisionDetector,
    configure_monitor_threads,
    resolve_ai_runtime_and_pool,
)
from backend.core.ebike_detector import EBikeService
from backend.services.ai_llm_service import AiLlmService
from backend.services.admin_rbac_service import AdminRbacService
from backend.services.escalation_channel_service import (
    EscalationChannelService,
    process_overdue_alarm_escalations,
)
from backend.services.fleet_ops_service import FleetOpsService
from backend.services.host_watchdog_service import HostWatchdogService
from backend.services.hot_update_service import HotUpdateService
from backend.services.license_service import LicenseService
from backend.services.mcp_server_service import McpServerService
from backend.services.model_hot_update_service import ModelHotUpdateService
from backend.services.project_access_guard import ProjectAccessGuard
from backend.services.runtime_health import RuntimeHealth
from backend.services.storage_maintenance_service import StorageMaintenanceService
from backend.utils.secret_vault import SecretVault
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, Response
from fastapi.concurrency import run_in_threadpool
import uvicorn

from scripts.field_security_config import (
    apply_write_protection_defaults_to_config,
    development_open_write_allowed,
)


BACKEND_DIR = Path(__file__).resolve().parent
SOURCE_ROOT = BACKEND_DIR.parent
RESOURCE_ROOT = Path(os.environ.get("ELEVATOR_MONITOR_RESOURCE_ROOT", str(SOURCE_ROOT))).resolve()
RUNTIME_ROOT = Path(os.environ.get("ELEVATOR_MONITOR_RUNTIME_ROOT", str(SOURCE_ROOT))).resolve()
CONFIG_PATH = Path(os.environ.get("ELEVATOR_MONITOR_CONFIG_PATH", str(RUNTIME_ROOT / "config" / "system.json"))).resolve()
FRONTEND_DIST = Path(os.environ.get("ELEVATOR_MONITOR_FRONTEND_DIST", str(RESOURCE_ROOT / "frontend" / "dist"))).resolve()
DEFAULT_CORS_ORIGINS = (
    "http://localhost:3000",
    "http://127.0.0.1:3000",
    "http://localhost:5173",
    "http://127.0.0.1:5173",
)

if __package__ in (None, ""):
    if str(SOURCE_ROOT) not in sys.path:
        sys.path.insert(0, str(SOURCE_ROOT))
    from backend.api.alarms import router as alarms_router
    from backend.api.auth import router as auth_router
    from backend.api.audit import router as audit_router
    from backend.api.assignees import router as assignees_router
    from backend.api.config import router as config_router
    from backend.api.elevator_lifecycle import router as elevator_lifecycle_router
    from backend.api.elevators import router as elevators_router
    from backend.api.monitoring import (
        get_connection_info,
        push_alarm,
        push_stats,
        router as monitoring_router,
    )
    from backend.api.validation import router as validation_router
    from backend.api.wechat import router as wechat_router
    from backend.api.work_orders import router as work_orders_router
    from backend.models.config import SystemConfig
    from backend.runtime_context import RuntimeContext, bind_fallback_runtime, bind_runtime, get_runtime_optional, schedule_async_callback
    from backend.services.alarm_service import AlarmService
    from backend.services.database import DatabaseService
    from backend.services.deployment_readiness import build_deployment_readiness
    from backend.services.elevator_lifecycle_service import ElevatorLifecycleService
    from backend.services.elevator_service import ElevatorService
    from backend.services.voice_service import VoiceService
else:
    from .api.alarms import router as alarms_router
    from .api.auth import router as auth_router
    from .api.audit import router as audit_router
    from .api.assignees import router as assignees_router
    from .api.config import router as config_router
    from .api.elevator_lifecycle import router as elevator_lifecycle_router
    from .api.elevators import router as elevators_router
    from .api.monitoring import (
        get_connection_info,
        push_alarm,
        push_stats,
        router as monitoring_router,
    )
    from .api.validation import router as validation_router
    from .api.wechat import router as wechat_router
    from .api.work_orders import router as work_orders_router
    from .models.config import SystemConfig
    from .runtime_context import RuntimeContext, bind_fallback_runtime, bind_runtime, get_runtime_optional, schedule_async_callback
    from .services.alarm_service import AlarmService
    from .services.database import DatabaseService
    from .services.deployment_readiness import build_deployment_readiness
    from .services.elevator_lifecycle_service import ElevatorLifecycleService
    from .services.elevator_service import ElevatorService
    from .services.voice_service import VoiceService


db_service: DatabaseService | None = None
alarm_service: AlarmService | None = None
voice_service: VoiceService | None = None
elevator_service: ElevatorService | None = None
elevator_lifecycle_service: ElevatorLifecycleService | None = None
system_config: SystemConfig | None = None


def _split_config_list(value: str) -> list[str]:
    return [item.strip() for item in str(value or "").split(",") if item.strip()]


def build_cors_origins(config: SystemConfig | None = None) -> list[str]:
    configured = []
    if config is not None:
        configured = _split_config_list(getattr(config, "cors_origins", ""))
    env_configured = _split_config_list(os.environ.get("ELEVATOR_MONITOR_CORS_ORIGINS", ""))

    origins = [*DEFAULT_CORS_ORIGINS, *configured, *env_configured]
    unique_origins: list[str] = []
    seen: set[str] = set()
    for origin in origins:
        origin_key = origin.casefold()
        if origin_key == "*" or origin_key in seen:
            continue
        seen.add(origin_key)
        unique_origins.append(origin)
    return unique_origins


def load_startup_config_snapshot() -> SystemConfig:
    try:
        config = SystemConfig.load(str(CONFIG_PATH))
    except Exception:
        config = SystemConfig()
    apply_write_protection_defaults_to_config(config)
    return config


@asynccontextmanager
async def lifespan(app: FastAPI):
    """应用生命周期管理"""

    global db_service, alarm_service, voice_service, elevator_service, elevator_lifecycle_service, system_config

    print("=" * 50)
    print("电梯智能监测与语音交互系统启动中...")
    print("=" * 50)

    config_path = CONFIG_PATH
    config_path.parent.mkdir(parents=True, exist_ok=True)
    system_config = SystemConfig.load(str(config_path))
    prewarm_ai_cfg = AIVisionConfig(
        enabled=bool(getattr(system_config, "ai_vision_enabled", False)),
        backend=getattr(system_config, "ai_vision_backend", "opencv_dnn_onnx"),
        model_path=getattr(system_config, "ai_vision_model_path", ""),
        input_size=int(getattr(system_config, "ai_vision_input_size", 640) or 640),
        dnn_engine=getattr(system_config, "ai_vision_dnn_engine", "auto"),
        runtime=str(getattr(system_config, "ai_vision_runtime", "auto") or "auto"),
        pool_size=int(getattr(system_config, "ai_vision_pool_size", 0) or 0),
    )
    resolved_runtime, resolved_pool_size = resolve_ai_runtime_and_pool(prewarm_ai_cfg)
    pool_size = configure_monitor_threads(pool_size_override=resolved_pool_size)
    if pool_size:
        print(f"[OK] 共享人员模型 ({resolved_runtime}) 每组最多 {pool_size} 个实例，OpenCV 每个任务使用单线程")
    # Keep the prewarmed pool alive until shutdown, even before the first monitor starts.
    if pool_size and prewarm_ai_cfg.enabled and resolved_runtime != "opencv":
        pool_owner = AIVisionDetector(prewarm_ai_cfg)
        try:
            await run_in_threadpool(pool_owner.warmup_pool)
            info = pool_owner.get_status()
            print(f"人员模型预热 {info['runtime_active']} {info['runtime_fallback']}")
        except Exception as exc:
            print(f"人员模型预热失败 {type(exc).__name__}")
    config_changed = apply_write_protection_defaults_to_config(system_config)
    if config_changed and not development_open_write_allowed() and hasattr(system_config, "save"):
        system_config.save(str(config_path))
    env_host = os.environ.get("HOST")
    env_port = os.environ.get("PORT")
    if env_host:
        system_config.host = env_host
    if env_port:
        try:
            system_config.port = int(env_port)
        except ValueError:
            pass
    db_path = Path(system_config.db_path)
    if not db_path.is_absolute():
        db_path = RUNTIME_ROOT / db_path
    db_path.parent.mkdir(parents=True, exist_ok=True)
    db_service = DatabaseService(str(db_path))
    print(f"[OK] 数据库初始化完成: {db_path}")

    alarm_service = AlarmService(db_service)
    alarm_service.start()
    print("[OK] 报警服务启动")

    tts_enabled = bool(getattr(system_config, "tts_enabled", False))
    voice_service = VoiceService(
        enabled=system_config.enable_voice,
        engine=system_config.tts_engine if tts_enabled else "pyttsx3",
        tts_provider=getattr(system_config, "tts_provider", "local") if tts_enabled else "local",
        custom_tts_provider=getattr(system_config, "custom_tts_provider", "custom_http"),
        custom_tts_endpoint=getattr(system_config, "custom_tts_endpoint", ""),
        custom_tts_api_key=getattr(system_config, "custom_tts_api_key", ""),
        custom_tts_voice_id=getattr(system_config, "custom_tts_voice_id", ""),
        custom_tts_format=getattr(system_config, "custom_tts_format", "wav"),
        custom_tts_speed=float(getattr(system_config, "custom_tts_speed", 1.0) or 1.0),
        preset_messages=getattr(system_config, "voice_preset_messages", {}),
    )
    voice_service.set_volume(system_config.voice_volume)
    voice_service.start()
    prepare_audio = getattr(voice_service, 'prepare_alarm_audio', None)
    if callable(prepare_audio):
        prepare_audio()
    print("[OK] 语音服务启动")

    elevator_service = ElevatorService(db_service, alarm_service, system_config=system_config)
    elevator_lifecycle_service = ElevatorLifecycleService(
        db_service,
        elevator_service=elevator_service,
        alarm_service=alarm_service,
        work_order_service=elevator_service.work_order_service,
    )
    start_alarm_post_processor = getattr(elevator_service, "start_alarm_post_processor", None)
    if callable(start_alarm_post_processor):
        start_alarm_post_processor()
    app_loop = asyncio.get_running_loop()
    last_ebike_ai_stamp: dict[str, Any] = {}

    async def on_alarm_created(event):
        runtime = get_runtime_optional(app)
        active_alarm_service = runtime.alarm_service if runtime else alarm_service
        active_elevator_service = runtime.elevator_service if runtime else elevator_service
        active_voice_service = runtime.voice_service if runtime else voice_service
        target_elevator = active_elevator_service.get_elevator(event.alarm.elevator_id) if active_elevator_service else None
        voice_result = None
        async def record_voice_result(result):
            event.alarm.extra_data['voice_delivery'] = {**result, 'recorded_at': datetime.now().isoformat()}
            if active_alarm_service and getattr(active_alarm_service, 'alarm_repository', None):
                await run_in_threadpool(active_alarm_service.alarm_repository.save, event.alarm)
            await push_alarm(event.alarm.to_dict())

        if active_voice_service and event.alarm.alarm_type.value in {'trap', 'door_block'}:
            try:
                voice_result = active_voice_service.get_dispatcher().submit(
                    'trap_alarm' if event.alarm.alarm_type.value == 'trap' else 'door_block',
                    elevator=target_elevator, scope=f'formal:{event.alarm.elevator_id}',
                    on_complete=lambda result: schedule_async_callback(app_loop, record_voice_result, result))
            except (ValueError, RuntimeError):
                voice_result = dict(accepted=False, status='failed', error_code='voice_dispatch_unavailable')

        if voice_result is not None:
            event.alarm.extra_data["voice_delivery"] = {
                **voice_result,
                "recorded_at": datetime.now().isoformat(),
            }
            try:
                if active_alarm_service and getattr(active_alarm_service, "alarm_repository", None):
                    await run_in_threadpool(active_alarm_service.alarm_repository.save, event.alarm)
            except Exception as exc:
                print(f"Alarm voice result save error: {exc}")
        await push_alarm(event.alarm.to_dict())

    async def on_stats_published(elevator_id, stats):
        active = get_runtime_optional(app)
        voice = active.voice_service if active else voice_service
        active_alarm = active.alarm_service if active else alarm_service
        active_elevator_svc = active.elevator_service if active else elevator_service
        state = stats.get('state') or {}
        if (voice and getattr(voice, '_dispatcher', None)
                and state.get('door_evidence_state') == 'open' and state.get('is_door_locked')):
            voice._dispatcher.cancel(f'formal:{elevator_id}')

        occupancy_ai = (stats.get('occupancy') or {}).get('ai') or {}
        if occupancy_ai and occupancy_ai.get('status') == 'inferred' and occupancy_ai.get('detections'):
            stamp = (occupancy_ai.get('updated_at'), occupancy_ai.get('submitted_at'))
            if stamp != last_ebike_ai_stamp.get(elevator_id):
                last_ebike_ai_stamp[elevator_id] = stamp
                ai_detections = occupancy_ai.get('detections') or []
            else:
                ai_detections = []
        else:
            ai_detections = (stats.get('ai_vision') or {}).get('detections') or []
        ebike_svc = getattr(app.state, 'ebike_service', None)
        if ai_detections and ebike_svc is not None:
            from backend.models.alarm import AlarmType

            target_el = active_elevator_svc.get_elevator(elevator_id) if active_elevator_svc else None
            ebike_res = await run_in_threadpool(
                lambda: ebike_svc.process_detections(
                    elevator_id,
                    ai_detections,
                    elevator_name=getattr(target_el, 'name', elevator_id) if target_el else elevator_id,
                )
            )
            if ebike_res.get('triggered'):
                if ebike_res.get('voice_deterrence') and voice:
                    msg = ebike_res.get('voice_message') or '检测到电动车进入电梯，请立即推出'
                    try:
                        await run_in_threadpool(lambda: voice.speak(msg, elevator=target_el))
                    except Exception:
                        pass
                if active_alarm and target_el:
                    has_open = await run_in_threadpool(
                        lambda: active_alarm.check_alarm_exists(elevator_id, AlarmType.EBIKE)
                    )
                    if not has_open:
                        await run_in_threadpool(
                            lambda: active_alarm.create_ebike_alarm(
                                target_el,
                                description=ebike_res.get('voice_message') or '检测到电动车进入轿厢',
                                detections=ebike_res.get('detections') or [],
                            )
                        )

        await push_stats(elevator_id, stats)

    async def on_notification_published(elevator_id, notification_type):
        if notification_type != "tip":
            return

        runtime = get_runtime_optional(app)
        active_elevator_service = runtime.elevator_service if runtime else elevator_service
        active_voice_service = runtime.voice_service if runtime else voice_service
        target_elevator = active_elevator_service.get_elevator(elevator_id) if active_elevator_service else None
        if active_voice_service:
            try:
                active_voice_service.get_dispatcher().submit('comfort', elevator=target_elevator,
                                                           scope=f'formal:{elevator_id}')
            except (ValueError, RuntimeError):
                pass

    def on_alarm_callback(event):
        schedule_async_callback(app_loop, on_alarm_created, event)

    def on_stats_callback(elevator_id, stats):
        schedule_async_callback(app_loop, on_stats_published, elevator_id, stats)

    def on_notification_callback(elevator_id, notification_type):
        schedule_async_callback(app_loop, on_notification_published, elevator_id, notification_type)

    alarm_service.subscribe("created", on_alarm_callback)
    elevator_service.register_callback("on_stats", on_stats_callback)
    elevator_service.register_callback("on_notification", on_notification_callback)
    runtime = RuntimeContext(
        system_config=system_config,
        db_service=db_service,
        alarm_service=alarm_service,
        voice_service=voice_service,
        elevator_service=elevator_service,
        runtime_root=RUNTIME_ROOT,
        resource_root=RESOURCE_ROOT,
        config_path=config_path,
        frontend_dist=FRONTEND_DIST,
        work_order_service=elevator_service.work_order_service,
        elevator_lifecycle_service=elevator_lifecycle_service,
    )
    bind_runtime(app, runtime)
    bind_fallback_runtime(runtime)
    app.state.hot_update_service = HotUpdateService(
        runtime_root=RUNTIME_ROOT,
        bundled_frontend_dist=FRONTEND_DIST,
        config_path=config_path,
    )
    app.state.secret_vault = SecretVault(RUNTIME_ROOT)
    app.state.storage_maintenance_service = StorageMaintenanceService(
        RUNTIME_ROOT,
        db_path=getattr(db_service, "db_path", RUNTIME_ROOT / "data" / "elevator.db"),
        config_path=config_path,
    )
    app.state.admin_rbac_service = AdminRbacService(getattr(db_service, "db_path", RUNTIME_ROOT / "data" / "elevator.db"))
    app.state.ebike_service = EBikeService(RUNTIME_ROOT)
    app.state.escalation_channel_service = EscalationChannelService(RUNTIME_ROOT, vault=app.state.secret_vault)
    app.state.license_service = LicenseService(RUNTIME_ROOT)
    app.state.host_watchdog_service = HostWatchdogService(RUNTIME_ROOT, vault=app.state.secret_vault)
    app.state.fleet_ops_service = FleetOpsService(RUNTIME_ROOT)
    app.state.model_hot_update_service = ModelHotUpdateService(RUNTIME_ROOT, resource_root=RESOURCE_ROOT)
    from backend.services.project_notifications import ProjectNotificationWorker
    if getattr(db_service, 'project_access', None) is not None:
        runtime.project_notifications = ProjectNotificationWorker(db_service.project_access)
        runtime.project_notifications.start()
    if getattr(elevator_service, 'smoking', None):
        elevator_service.smoking.voice_getter = lambda: get_runtime_optional(app).voice_service
    print("[OK] 电梯服务初始化完成")
    app.state.runtime_health = RuntimeHealth()
    app.state.resume_complete = False
    heartbeat_stop = asyncio.Event()

    async def heartbeat():
        while not heartbeat_stop.is_set():
            expected = time.monotonic() + .5
            await asyncio.sleep(.5)
            app.state.runtime_health.beat(expected)

    async def resume_owned_monitors():
        try:
            identifiers = json.loads(os.environ.get('VIDEO_PILOT_RESUME_IDS', '[]'))
            for identifier in identifiers if isinstance(identifiers, list) else []:
                if isinstance(identifier, str) and elevator_service.get_elevator(identifier):
                    await run_in_threadpool(elevator_service.start_monitor, identifier)
        finally:
            app.state.resume_complete = True

    heartbeat_task = asyncio.create_task(heartbeat())
    resume_task = asyncio.create_task(resume_owned_monitors())

    auto_reminder_stop = asyncio.Event()

    async def run_work_order_auto_reminders():
        while not auto_reminder_stop.is_set():
            try:
                active_runtime = get_runtime_optional(app)
                active_system_config = active_runtime.system_config if active_runtime and active_runtime.system_config is not None else system_config
                active_work_order_service = active_runtime.work_order_service if active_runtime and active_runtime.work_order_service is not None else (
                    elevator_service.work_order_service if elevator_service else None
                )
                if active_work_order_service:
                    result = await run_in_threadpool(active_work_order_service.run_overdue_reminders)
                    if result.get("processed_count"):
                        print(f"[INFO] 工单自动催办已处理 {result['processed_count']} 条")
                    if result.get("failed_count"):
                        print(f"[WARN] 工单自动催办失败 {result['failed_count']} 条")
                interval_seconds = max(
                    1,
                    int(getattr(active_system_config, "work_order_auto_reminder_interval_seconds", 60) or 60),
                )
            except Exception as exc:
                interval_seconds = 60
                print(f"[WARN] 工单自动催办执行失败: {exc}")

            try:
                await asyncio.wait_for(auto_reminder_stop.wait(), timeout=interval_seconds)
            except asyncio.TimeoutError:
                continue

    auto_reminder_task = asyncio.create_task(run_work_order_auto_reminders())

    commercial_maintenance_stop = asyncio.Event()

    async def run_commercial_maintenance_loop():
        while not commercial_maintenance_stop.is_set():
            try:
                await run_in_threadpool(app.state.storage_maintenance_service.maybe_run_scheduled)
                active_cnt = sum(
                    1
                    for e in elevator_service.get_all_elevators()
                    if elevator_service.is_monitor_running(e.id)
                )
                await run_in_threadpool(lambda: app.state.host_watchdog_service.maybe_send_heartbeat(active_monitors=active_cnt))
                await run_in_threadpool(
                    lambda: process_overdue_alarm_escalations(alarm_service, app.state.escalation_channel_service)
                )
            except Exception as exc:
                print(f"[WARN] 商用运维后台任务异常: {exc}")
            try:
                await asyncio.wait_for(commercial_maintenance_stop.wait(), timeout=60.0)
            except asyncio.TimeoutError:
                continue

    commercial_maintenance_task = asyncio.create_task(run_commercial_maintenance_loop())

    elevators = elevator_service.get_all_elevators()
    if elevators:
        print(f"[INFO] 找到 {len(elevators)} 部电梯")
    else:
        print("[INFO] 未找到电梯，请先添加电梯设备")

    print("=" * 50)
    print("系统启动完成")
    print("=" * 50)

    yield

    print("正在关闭系统...")
    heartbeat_stop.set()
    heartbeat_task.cancel()
    resume_task.cancel()
    await asyncio.gather(heartbeat_task, resume_task, return_exceptions=True)
    runtime = get_runtime_optional(app)
    active_elevator_service = runtime.elevator_service if runtime else elevator_service
    active_alarm_service = runtime.alarm_service if runtime else alarm_service
    active_voice_service = runtime.voice_service if runtime else voice_service
    if runtime and runtime.voice_lab:
        runtime.voice_lab.close()
    if runtime and runtime.project_notifications:
        await run_in_threadpool(runtime.project_notifications.stop)
    auto_reminder_stop.set()
    commercial_maintenance_stop.set()
    try:
        await auto_reminder_task
    except asyncio.CancelledError:
        pass
    try:
        await asyncio.wait_for(commercial_maintenance_task, timeout=3.0)
    except (asyncio.CancelledError, asyncio.TimeoutError):
        commercial_maintenance_task.cancel()
        try:
            await commercial_maintenance_task
        except asyncio.CancelledError:
            pass
    if active_elevator_service:
        active_elevator_service.shutdown()
    if active_alarm_service:
        active_alarm_service.stop()
    if active_voice_service:
        active_voice_service.stop()
    print("系统已关闭")


app = FastAPI(
    title="电梯智能监测与语音交互系统",
    description="基于视频分析的电梯困人检测与语音交互系统 API",
    version="1.0.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=build_cors_origins(load_startup_config_snapshot()),
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
app.add_middleware(ProjectAccessGuard)

app.include_router(elevators_router)
app.include_router(voice_lab_router)
app.include_router(smoking_router)
app.include_router(alarms_router)
app.include_router(auth_router)
app.include_router(audit_router)
app.include_router(assignees_router)
app.include_router(monitoring_router)
app.include_router(config_router)
app.include_router(work_orders_router)
app.include_router(elevator_lifecycle_router)
app.include_router(wechat_router)
app.include_router(validation_router)
app.include_router(project_access_router)
app.include_router(hot_update_router)
app.include_router(commercial_ops_router)
app.include_router(ai_mcp_router)

dist_dir = FRONTEND_DIST
app.state.hot_update_service = HotUpdateService(
    runtime_root=RUNTIME_ROOT,
    bundled_frontend_dist=FRONTEND_DIST,
    config_path=CONFIG_PATH,
)
app.state.secret_vault = SecretVault(RUNTIME_ROOT)
app.state.storage_maintenance_service = StorageMaintenanceService(RUNTIME_ROOT, config_path=CONFIG_PATH)
app.state.ebike_service = EBikeService(RUNTIME_ROOT)
app.state.escalation_channel_service = EscalationChannelService(RUNTIME_ROOT, vault=app.state.secret_vault)
app.state.license_service = LicenseService(RUNTIME_ROOT)
app.state.host_watchdog_service = HostWatchdogService(RUNTIME_ROOT, vault=app.state.secret_vault)
app.state.fleet_ops_service = FleetOpsService(RUNTIME_ROOT)
app.state.model_hot_update_service = ModelHotUpdateService(RUNTIME_ROOT, resource_root=RESOURCE_ROOT)
app.state.ai_llm_service = AiLlmService(RUNTIME_ROOT, vault=app.state.secret_vault)
app.state.mcp_server_service = McpServerService(RUNTIME_ROOT, vault=app.state.secret_vault)

FIELD_DOCS = {
    "rtsp-runbook": RESOURCE_ROOT / "docs" / "rtsp-field-runbook.md",
    "acceptance-checklist": RESOURCE_ROOT / "docs" / "pilot-acceptance-checklist.md",
    "test-record": RESOURCE_ROOT / "测试记录表.md",
}


def get_active_frontend_dist() -> Path:
    service = getattr(app.state, "hot_update_service", None)
    if service is not None:
        return service.get_active_frontend_dist()
    return dist_dir


def _resolve_dist_subfile(base_dir: Path, relative_path: str) -> Path | None:
    normalized = str(relative_path or "").strip().lstrip("/\\")
    if not normalized:
        return None
    resolved_base = base_dir.resolve()
    target = (resolved_base / normalized).resolve()
    if not target.is_relative_to(resolved_base) or not target.is_file():
        return None
    return target


@app.get("/assets/{asset_path:path}", include_in_schema=False)
async def serve_frontend_asset(asset_path: str):
    active_dist = get_active_frontend_dist()
    target = _resolve_dist_subfile(active_dist / "assets", asset_path)
    if target is None:
        raise HTTPException(status_code=404, detail="Not Found")
    return FileResponse(str(target))


@app.get("/static/{static_path:path}", include_in_schema=False)
async def serve_frontend_static(static_path: str):
    active_dist = get_active_frontend_dist()
    target = _resolve_dist_subfile(active_dist, static_path)
    if target is None:
        raise HTTPException(status_code=404, detail="Not Found")
    return FileResponse(str(target))


def serve_frontend_index():
    active_dist = get_active_frontend_dist()
    index_file = active_dist / "index.html"
    if index_file.exists():
        return FileResponse(str(index_file), headers={"Cache-Control": "no-cache"})
    raise HTTPException(status_code=404, detail="frontend build not found")


@app.get("/")
async def root():
    """返回前端页面或 API 信息"""

    active_dist = get_active_frontend_dist()
    if (active_dist / "index.html").exists():
        return serve_frontend_index()
    return {
        "name": "电梯智能监测与语音交互系统",
        "version": "1.0.0",
        "api_docs": "/docs",
        "status": "running",
    }


def build_system_health_payload() -> dict:
    runtime = get_runtime_optional(app)
    active_db_service = runtime.db_service if runtime and runtime.db_service is not None else db_service
    active_alarm_service = runtime.alarm_service if runtime and runtime.alarm_service is not None else alarm_service
    active_voice_service = runtime.voice_service if runtime and runtime.voice_service is not None else voice_service
    active_elevator_service = runtime.elevator_service if runtime and runtime.elevator_service is not None else elevator_service
    hot_update_service = getattr(app.state, "hot_update_service", None)
    hot_status = hot_update_service.get_status() if hot_update_service is not None else {}

    return {
        "status": "healthy",
        **(app.state.runtime_health.snapshot() if hasattr(app.state, 'runtime_health') else {}),
        'database_diagnostics': active_db_service.diagnostics() if callable(getattr(active_db_service, 'diagnostics', None)) else {},
        "release": os.environ.get("ELEVATOR_MONITOR_RELEASE", "source"),
        "frontend_hot_update_active": bool(hot_status.get("frontend_hot_update_active")),
        "frontend_version": (hot_status.get("active_frontend") or {}).get("version") or "bundled",
        "services": {
            "database": active_db_service is not None,
            "alarm": active_alarm_service is not None,
            "voice": active_voice_service is not None,
            "elevator": active_elevator_service is not None,
        },
    }


@app.get("/health")
async def health_check():
    """健康检查"""

    return build_system_health_payload()


@app.get("/api/system/health")
async def get_api_system_health():
    """Lightweight API health probe that does not inspect live monitor streams."""

    return build_system_health_payload()


@app.get('/api/system/recovery-state', dependencies=[Depends(require_write_access)])
async def recovery_state(request: Request):
    active = get_runtime_optional(request)
    service = active.elevator_service if active else None
    return {'resume_complete': bool(getattr(app.state, 'resume_complete', False)),
            'running_monitor_ids': [identifier for identifier, monitor in getattr(service, '_monitors', {}).copy().items()
                                    if monitor.is_running()]}


@app.get("/api/system/status")
async def get_system_status():
    """获取系统状态"""

    runtime = get_runtime_optional(app)
    active_elevator_service = runtime.elevator_service if runtime and runtime.elevator_service is not None else elevator_service

    elevators = active_elevator_service.get_all_elevators() if active_elevator_service else []
    running_count = (
        sum(
            1
            for elevator in elevators
            if active_elevator_service and active_elevator_service.is_monitor_running(elevator.id)
        )
        if active_elevator_service
        else 0
    )
    return {
        "elevators": len(elevators),
        "running": running_count,
        "connections": get_connection_info(),
        "uptime": "正常运行",
    }


@app.get("/api/system/deployment-readiness")
async def get_deployment_readiness():
    """Return non-destructive deployment readiness checks for field testing."""

    runtime = get_runtime_optional(app)
    active_system_config = runtime.system_config if runtime and runtime.system_config is not None else system_config
    active_voice_service = runtime.voice_service if runtime and runtime.voice_service is not None else voice_service
    active_elevator_service = runtime.elevator_service if runtime and runtime.elevator_service is not None else elevator_service
    active_frontend_dist = runtime.frontend_dist if runtime and runtime.frontend_dist is not None else FRONTEND_DIST

    return build_deployment_readiness(
        system_config=active_system_config,
        voice_service=active_voice_service,
        elevator_service=active_elevator_service,
        frontend_dist=active_frontend_dist,
        field_docs=FIELD_DOCS,
    )


@app.get("/api/field-docs/{doc_key}")
async def get_field_doc(doc_key: str):
    """下载现场联调留档文档"""

    doc_path = FIELD_DOCS.get(doc_key)
    if not doc_path:
        raise HTTPException(status_code=404, detail="Not Found")
    if not doc_path.exists():
        raise HTTPException(status_code=404, detail="Not Found")
    return FileResponse(str(doc_path), filename=doc_path.name)


@app.get("/favicon.ico", include_in_schema=False)
async def favicon():
    favicon_path = get_active_frontend_dist() / "favicon.ico"
    if favicon_path.exists():
        return FileResponse(str(favicon_path))
    return Response(status_code=204)


@app.get("/{full_path:path}", include_in_schema=False)
async def spa_fallback(full_path: str):
    active_dist = get_active_frontend_dist()
    if not active_dist.exists():
        raise HTTPException(status_code=404, detail="Not Found")

    if full_path.startswith(("api/", "docs", "redoc", "openapi.json", "assets/", "static/")):
        raise HTTPException(status_code=404, detail="Not Found")

    return serve_frontend_index()


if __name__ == "__main__":
    import multiprocessing
    multiprocessing.freeze_support()
    port = system_config.port if system_config else 8000
    uvicorn.run(app, host="0.0.0.0", port=port, reload=False)
