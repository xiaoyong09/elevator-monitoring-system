use std::collections::BTreeMap;

use serde::{Deserialize, Serialize};
use thiserror::Error;

#[derive(Debug, Error, PartialEq, Eq)]
pub enum MonitorError {
    #[error("电梯编号不能为空")]
    MissingElevatorId,
    #[error("视频流地址不能为空")]
    MissingRtspUrl,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
pub struct ChannelConfig {
    pub elevator_id: String,
    pub elevator_name: String,
    pub rtsp_url: String,
    pub process_interval_ms: u64,
    pub frame_skip: u32,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
pub struct ChannelDiagnostics {
    pub elevator_id: String,
    pub elevator_name: String,
    pub state: String,
    pub connected: bool,
    pub latest_frame_available: bool,
    pub frames_processed: u64,
    pub read_failures: u32,
    pub process_interval_ms: u64,
    pub frame_skip: u32,
    pub source_mask: String,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
pub struct EngineSnapshot {
    pub engine_name: String,
    pub status: String,
    pub channel_count: usize,
    pub running_count: usize,
    pub channels: Vec<ChannelDiagnostics>,
}

#[derive(Debug, Clone)]
pub struct MonitorEngine {
    engine_name: String,
    channels: BTreeMap<String, ChannelDiagnostics>,
}

impl Default for MonitorEngine {
    fn default() -> Self {
        Self::new("Rust 监控引擎")
    }
}

impl MonitorEngine {
    pub fn new(engine_name: impl Into<String>) -> Self {
        Self {
            engine_name: engine_name.into(),
            channels: BTreeMap::new(),
        }
    }

    pub fn register_channel(
        &mut self,
        config: ChannelConfig,
    ) -> Result<ChannelDiagnostics, MonitorError> {
        let elevator_id = config.elevator_id.trim();
        let rtsp_url = config.rtsp_url.trim();

        if elevator_id.is_empty() {
            return Err(MonitorError::MissingElevatorId);
        }

        if rtsp_url.is_empty() {
            return Err(MonitorError::MissingRtspUrl);
        }

        let diagnostics = ChannelDiagnostics {
            elevator_id: elevator_id.to_string(),
            elevator_name: config.elevator_name.trim().to_string(),
            state: "registered".to_string(),
            connected: false,
            latest_frame_available: false,
            frames_processed: 0,
            read_failures: 0,
            process_interval_ms: config.process_interval_ms,
            frame_skip: config.frame_skip,
            source_mask: mask_stream_url(rtsp_url),
        };

        self.channels
            .insert(diagnostics.elevator_id.clone(), diagnostics.clone());

        Ok(diagnostics)
    }

    pub fn snapshot(&self) -> EngineSnapshot {
        let channels = self.channels.values().cloned().collect::<Vec<_>>();
        let running_count = channels
            .iter()
            .filter(|channel| channel.connected || channel.state == "running")
            .count();

        EngineSnapshot {
            engine_name: self.engine_name.clone(),
            status: "ready".to_string(),
            channel_count: channels.len(),
            running_count,
            channels,
        }
    }
}

pub fn mask_stream_url(raw_url: &str) -> String {
    let trimmed = raw_url.trim();
    let Some((scheme, remainder)) = trimmed.split_once("://") else {
        return trimmed.to_string();
    };
    let Some((credentials, address)) = remainder.split_once('@') else {
        return trimmed.to_string();
    };

    let masked_credentials = if credentials.contains(':') {
        "***:***"
    } else {
        "***"
    };

    format!("{scheme}://{masked_credentials}@{address}")
}
