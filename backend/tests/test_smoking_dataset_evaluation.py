from scripts.evaluate_smoking_dataset import aggregate_reports


def test_dataset_aggregation_uses_event_counts_and_reviewed_negative_hours():
    reports = [
        {'models': {'model-a': {'event_count': 2, 'annotated_metrics': {
            'true_positives': 1, 'false_negatives': 1, 'false_positives': 1,
            'reviewed_positive_events': 2, 'reviewed_negative_hours': .5}}}},
        {'models': {'model-a': {'event_count': 1, 'annotated_metrics': {
            'true_positives': 1, 'false_negatives': 0, 'false_positives': 0,
            'reviewed_positive_events': 1, 'reviewed_negative_hours': .5}}}},
    ]
    result = aggregate_reports(reports)['model-a']
    assert result['event_recall'] == .6667
    assert result['event_precision'] == .6667
    assert result['false_alerts_per_negative_hour'] == 1.0
    assert result['minimum_baseline_sample_gate'] is False
