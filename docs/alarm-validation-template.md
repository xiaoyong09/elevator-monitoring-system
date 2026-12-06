# 报警效果验证模板

本模板用于记录“挡门”和“困人”两类场景的最小验证集结果。

## 1. 使用原则

- 只记录真实样本或可回放的现场视频
- `expected` 表示人工标注的真实结果
- `predicted` 表示系统输出的报警结果
- 不允许为追求好看数据而修改样本标签

## 2. 建议目录

- 样本清单：`data/validation/manifest.example.json`
- 原始视频：`data/validation/videos/`
- 统计输出：`logs/validation-summary.json`

## 3. 建议步骤

1. 复制 `data/validation/manifest.example.json` 为站点专用清单
2. 补齐每个样本的 `alarm_type`、`expected`、`predicted`
3. 运行：

```bash
python scripts/validation_summary.py data/validation/manifest.example.json --output logs/validation-summary.json
```

4. 将统计结果写入交付或试点验证报告

## 4. 输出解释

- `false_positives`：误报数
- `false_negatives`：漏报数
- `recall`：召回观察值，只能在真实样本足够时参考
- `false_positive_rate`：误报率观察值，只能在负样本足够时参考

## 5. 重要提醒

在真实现场样本不足之前，不要对外承诺固定识别率。
当前统计模板只用于帮助团队逐步建立事实依据。
