# 轿厢疑似吸烟识别第一阶段研发与测试说明

更新日期为2026年12月14日。本阶段只做静默评估，不打开现场自动语音，不生成正式报警、工单或手机推送。

## 本阶段完成内容

- 增加RTSP视频流质量检查。报告分辨率、首帧耗时、读取间隔、冻结迹象、亮度和相对清晰度。报告不保存RTSP地址及账号口令。
- 完善单段录像回放。报告视频编码信息、输入门槛、人员轨迹覆盖、跳过原因、人员模型耗时、吸烟模型耗时、候选和事件。
- 支持对同一段录像传入多个吸烟模型。人员检测只运行一次，便于在相同输入下比较不同模型。
- 支持人工审核区间。只有标记为`confirmed`的吸烟正例和非吸烟负例进入统计。
- 增加数据集批量评估。汇总事件级召回率、准确性、负例小时误提示次数和样本量警告。
- 所有输出均禁止覆盖既有报告，便于保留复测证据。

## 现场主码流检查

在PowerShell中把RTSP地址只放入临时环境变量。执行完成后可删除该变量。

```powershell
$env:ELEVATOR_RTSP_URL = "rtsp://账号:口令@摄像机地址/主码流路径"
.\.venv\Scripts\python.exe scripts\check_smoking_stream.py `
  --profile main `
  --samples 120 `
  --output "logs\smoking-phase1\151-main-stream.json"
Remove-Item Env:ELEVATOR_RTSP_URL
```

结果中的`input_gate`应为`resolution_supported_for_experiment`。该结果只证明输入满足当前640×360至1080P的软件门槛。主码流身份需要结合摄像机配置页确认，识别效果需要录像标注评估。

如果151号梯仍返回352×288，报告会显示`source_resolution_insufficient`。插值放大不能补回香烟和手指细节，不应作为通过方法。

工具无法仅凭解码帧测出源画面年龄。现场还需统一摄像机和服务器NTP，并使用摄像机OSD或RTP时间戳测量画面实际延迟。

## 人工标注格式

每段录像使用独立JSON。`source_sha256`推荐填写，工具会拒绝录像和标注哈希不一致的情况。

```json
{
  "clip_id": "151-positive-001",
  "source_sha256": "填写录像SHA256",
  "segments": [
    {
      "start_seconds": 4.2,
      "end_seconds": 9.8,
      "label": "smoking",
      "category": "lit_cigarette_left_hand",
      "review_status": "confirmed"
    },
    {
      "start_seconds": 15.0,
      "end_seconds": 32.0,
      "label": "non_smoking",
      "category": "drinking",
      "review_status": "confirmed"
    }
  ]
}
```

标签只允许`smoking`和`non_smoking`。存疑片段使用`pending`，排除片段使用`excluded`。两者不会进入准确率统计。

建议分别覆盖普通香烟、电子烟、点烟、不同站位、左右手、正面、侧面、背面、多人遮挡、喝水、吃东西、打电话、摸脸、调整口罩、咬笔、牙签、海报和镜面人物。

## 单段录像静默回放

```powershell
.\.venv\Scripts\python.exe scripts\replay_smoking.py `
  --video "D:\吸烟测试\151-positive-001.mp4" `
  --annotations "D:\吸烟测试\151-positive-001.annotations.json" `
  --output "logs\smoking-phase1\151-positive-001.jsonl" `
  --max-seconds 600
```

输出包括逐采样帧JSONL、事件原图和`.summary.json`摘要。整个过程不会播音，也不会修改业务报警和工单。

## 多模型公平对比

可以重复传入`--smoking-model`。同一录像的人员检测结果会被所有模型共享。

```powershell
.\.venv\Scripts\python.exe scripts\replay_smoking.py `
  --video "D:\吸烟测试\151-positive-001.mp4" `
  --annotations "D:\吸烟测试\151-positive-001.annotations.json" `
  --smoking-model "assets\models\smoking\smoking.onnx" `
  --smoking-model "D:\候选模型\smoking-cabin-v2.onnx" `
  --output "logs\smoking-phase1\model-comparison-001.jsonl"
```

候选模型必须符合项目现有单类别YOLO ONNX输出格式。来源、许可、训练数据适用权和文件哈希需要独立记录。

## 数据集批量评估

数据集清单格式如下。

```json
{
  "dataset_name": "151-cabin-smoking-phase1",
  "confidence": 0.65,
  "interval_seconds": 1.0,
  "min_samples": 3,
  "confirm_seconds": 2.0,
  "clips": [
    {
      "clip_id": "151-positive-001",
      "video": "clips/151-positive-001.mp4",
      "annotations": "annotations/151-positive-001.json"
    },
    {
      "clip_id": "151-drinking-001",
      "video": "clips/151-drinking-001.mp4",
      "annotations": "annotations/151-drinking-001.json"
    }
  ]
}
```

执行命令如下。

```powershell
.\.venv\Scripts\python.exe scripts\evaluate_smoking_dataset.py `
  --manifest "D:\吸烟测试\dataset.json" `
  --output-dir "logs\smoking-phase1\dataset-run-01"
```

`dataset-summary.json`会汇总每个模型的事件级指标。工具至少要求20个已确认吸烟事件和2小时已审核负例，才会取消基础样本量警告。达到这个数量仍只代表当前数据集，不能直接宣传为所有电梯现场准确率。

## 第一阶段验收门槛

| 项目 | 进入第二阶段前的要求 |
| --- | --- |
| 视频输入 | 至少一台目标机位获得清晰720P或1080P视频，分辨率和流稳定性报告留档 |
| 正例 | 至少20个已确认吸烟事件，覆盖不同站位和手势 |
| 负例 | 至少2小时已审核录像，覆盖喝水、打电话、吃东西、摸脸和遮挡 |
| 基线报告 | 当前模型召回率、准确性、负例每小时误提示和P50/P95耗时均可复现 |
| 自动语音 | 本阶段保持关闭。只有静默误报达到项目要求并完成真实播音复核后再评估开启 |

## 当前限制

工作区当前没有151号梯的720P或1080P主码流录像，也没有人工标注的轿厢连续吸烟正负样本。因此本轮完成的是研发工具、评估规范和自动化验证，尚不能得出新的现场识别率。
