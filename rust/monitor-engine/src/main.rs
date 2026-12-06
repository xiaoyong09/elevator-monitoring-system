use monitor_engine::{ChannelConfig, MonitorEngine};

fn main() {
    let mut args = std::env::args().skip(1);
    let command = args.next();

    match command.as_deref() {
        Some("self-check") | Some("--self-check") | Some("自检") => {
            let channels = match parse_channel_contracts(args.collect()) {
                Ok(channels) => channels,
                Err(message) => {
                    eprintln!("{message}");
                    std::process::exit(2);
                }
            };
            let mut engine = MonitorEngine::default();
            for channel in channels {
                if let Err(error) = engine.register_channel(channel) {
                    eprintln!("{error}");
                    std::process::exit(2);
                }
            }

            let snapshot = engine.snapshot();
            let output =
                serde_json::to_string_pretty(&snapshot).expect("engine snapshot should serialize");
            println!("{output}");
        }
        _ => {
            eprintln!("用法: monitor-engine self-check [--channels-json JSON]");
            std::process::exit(2);
        }
    }
}

fn parse_channel_contracts(args: Vec<String>) -> Result<Vec<ChannelConfig>, String> {
    if args.is_empty() {
        return Ok(Vec::new());
    }

    if args.len() == 2 && args[0] == "--channels-json" {
        return serde_json::from_str::<Vec<ChannelConfig>>(&args[1])
            .map_err(|error| format!("通道契约 JSON 无法解析: {error}"));
    }

    Err("参数不正确，请使用 --channels-json 传入通道契约".to_string())
}
