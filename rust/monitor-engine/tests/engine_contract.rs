use monitor_engine::{ChannelConfig, MonitorEngine};
use pretty_assertions::assert_eq;
use std::process::Command;

#[test]
fn registers_channels_and_reports_redacted_diagnostics() {
    let mut engine = MonitorEngine::new("测试引擎");

    let diagnostics = engine
        .register_channel(ChannelConfig {
            elevator_id: "pilot-smoke-2a1d3551".to_string(),
            elevator_name: "2栋1单元".to_string(),
            rtsp_url: "rtsp://admin:secret@192.168.1.64:554/Streaming/Channels/101".to_string(),
            process_interval_ms: 150,
            frame_skip: 2,
        })
        .expect("channel should register");

    assert_eq!(diagnostics.elevator_id, "pilot-smoke-2a1d3551");
    assert_eq!(diagnostics.elevator_name, "2栋1单元");
    assert_eq!(diagnostics.state, "registered");
    assert_eq!(diagnostics.connected, false);
    assert_eq!(diagnostics.latest_frame_available, false);
    assert_eq!(
        diagnostics.source_mask,
        "rtsp://***:***@192.168.1.64:554/Streaming/Channels/101"
    );

    let snapshot = engine.snapshot();
    assert_eq!(snapshot.engine_name, "测试引擎");
    assert_eq!(snapshot.channel_count, 1);
    assert_eq!(snapshot.running_count, 0);
    assert_eq!(snapshot.channels[0].source_mask, diagnostics.source_mask);
}

#[test]
fn rejects_empty_rtsp_url_before_touching_runtime_state() {
    let mut engine = MonitorEngine::default();

    let error = engine
        .register_channel(ChannelConfig {
            elevator_id: "missing-stream".to_string(),
            elevator_name: "未配置视频流".to_string(),
            rtsp_url: "   ".to_string(),
            process_interval_ms: 150,
            frame_skip: 2,
        })
        .expect_err("empty streams must not register");

    assert_eq!(error.to_string(), "视频流地址不能为空");
    assert_eq!(engine.snapshot().channel_count, 0);
}

#[test]
fn serializes_snapshot_for_python_bridge() {
    let mut engine = MonitorEngine::new("Rust 引擎");
    engine
        .register_channel(ChannelConfig {
            elevator_id: "car-001".to_string(),
            elevator_name: "一栋1单元".to_string(),
            rtsp_url: "rtsp://192.168.1.88/live".to_string(),
            process_interval_ms: 200,
            frame_skip: 1,
        })
        .expect("channel should register");

    let json = serde_json::to_value(engine.snapshot()).expect("snapshot should serialize");

    assert_eq!(json["engine_name"], "Rust 引擎");
    assert_eq!(json["status"], "ready");
    assert_eq!(json["channels"][0]["elevator_id"], "car-001");
    assert_eq!(json["channels"][0]["source_mask"], "rtsp://192.168.1.88/live");
}

#[test]
fn cli_self_check_outputs_chinese_json_snapshot() {
    let binary = std::env::var("CARGO_BIN_EXE_monitor-engine")
        .expect("Cargo should expose monitor-engine binary path");

    let output = Command::new(binary)
        .arg("self-check")
        .output()
        .expect("self-check command should run");

    assert!(output.status.success());

    let json: serde_json::Value =
        serde_json::from_slice(&output.stdout).expect("self-check should print json");

    assert_eq!(json["engine_name"], "Rust 监控引擎");
    assert_eq!(json["status"], "ready");
    assert_eq!(json["channel_count"], 0);
    assert_eq!(json["running_count"], 0);
}

#[test]
fn cli_self_check_accepts_registered_channel_contracts() {
    let binary = std::env::var("CARGO_BIN_EXE_monitor-engine")
        .expect("Cargo should expose monitor-engine binary path");

    let channels = serde_json::json!([
        {
            "elevator_id": "pilot-a",
            "elevator_name": "2栋1单元",
            "rtsp_url": "rtsp://admin:secret@192.168.1.64:554/Streaming/Channels/101",
            "process_interval_ms": 150,
            "frame_skip": 2
        },
        {
            "elevator_id": "pilot-b",
            "elevator_name": "一栋1单元",
            "rtsp_url": "rtsp://192.168.1.65/live",
            "process_interval_ms": 150,
            "frame_skip": 2
        }
    ]);

    let output = Command::new(binary)
        .arg("self-check")
        .arg("--channels-json")
        .arg(channels.to_string())
        .output()
        .expect("self-check command should run");

    assert!(output.status.success());

    let json: serde_json::Value =
        serde_json::from_slice(&output.stdout).expect("self-check should print json");

    assert_eq!(json["channel_count"], 2);
    assert_eq!(json["running_count"], 0);
    assert_eq!(json["channels"][0]["elevator_id"], "pilot-a");
    assert_eq!(
        json["channels"][0]["source_mask"],
        "rtsp://***:***@192.168.1.64:554/Streaming/Channels/101"
    );
    assert_eq!(json["channels"][1]["source_mask"], "rtsp://192.168.1.65/live");
}
