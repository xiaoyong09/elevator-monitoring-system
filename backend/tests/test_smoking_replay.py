from scripts.replay_smoking import _percentiles, _quality, evaluate_annotations


def test_resolution_gate_reports_supported_experimental_input_only():
    assert _quality(352, 288)['reason'] == 'source_resolution_insufficient'
    assert _quality(640, 360)['status'] == 'supported_for_experiment'
    assert _quality(2560, 1440)['reason'] == 'source_resolution_exceeds_budget'


def test_event_metrics_match_confirmed_positive_and_count_negative_false_alerts():
    annotation = {
        'clip_id': 'fixture-01',
        'segments': [
            {'start_seconds': 0, 'end_seconds': 10, 'label': 'non_smoking', 'review_status': 'confirmed'},
            {'start_seconds': 12, 'end_seconds': 20, 'label': 'smoking', 'review_status': 'confirmed'},
            {'start_seconds': 21, 'end_seconds': 30, 'label': 'non_smoking', 'review_status': 'confirmed'},
            {'start_seconds': 31, 'end_seconds': 35, 'label': 'smoking', 'review_status': 'pending'},
        ],
    }
    metrics = evaluate_annotations([
        {'seconds': 4.0},
        {'seconds': 18.0},
        {'seconds': 28.0},
        {'seconds': 40.0},
    ], annotation, duration=45)
    assert metrics['true_positives'] == 1
    assert metrics['false_negatives'] == 0
    assert metrics['false_positives'] == 2
    assert metrics['reviewed_positive_events'] == 1
    assert metrics['reviewed_negative_hours'] > 0
    assert metrics['event_recall'] == 1.0
    assert metrics['event_precision'] == .3333
    assert metrics['unlabeled_prediction_events'] == 1


def test_annotation_requires_valid_bounds_and_labels():
    try:
        evaluate_annotations([{'seconds': 2}], {'segments': [
            {'start_seconds': 5, 'end_seconds': 3, 'label': 'smoking'}]}, duration=10)
    except ValueError as error:
        assert 'invalid time bounds' in str(error)
    else:
        raise AssertionError('invalid annotation bounds must fail closed')


def test_confirmed_annotation_segments_cannot_overlap():
    annotation = {'segments': [
        {'start_seconds': 1, 'end_seconds': 4, 'label': 'smoking', 'review_status': 'confirmed'},
        {'start_seconds': 3, 'end_seconds': 5, 'label': 'non_smoking', 'review_status': 'confirmed'},
    ]}
    try:
        evaluate_annotations([], annotation, duration=10)
    except ValueError as error:
        assert 'must not overlap' in str(error)
    else:
        raise AssertionError('overlapping annotations must fail closed')


def test_percentile_summary_handles_empty_and_single_sample():
    assert _percentiles([])['p95_ms'] is None
    assert _percentiles([12.5]) == {'count': 1, 'p50_ms': 12.5, 'p95_ms': 12.5, 'max_ms': 12.5}


def test_only_explicit_reviews_count_and_duplicate_is_not_a_negative_alert():
    annotation = {'segments': [
        {'start_seconds': 1, 'end_seconds': 4, 'label': 'smoking', 'review_status': 'confirmed'},
        {'start_seconds': 4, 'end_seconds': 5, 'label': 'non_smoking'},
        {'start_seconds': 5, 'end_seconds': 6, 'label': 'non_smoking', 'review_status': 'pending'},
        {'start_seconds': 6, 'end_seconds': 9, 'label': 'non_smoking', 'review_status': 'confirmed'},
    ]}
    metrics = evaluate_annotations([{'seconds': i} for i in (2, 3, 4, 5)], annotation, duration=10)
    assert metrics['unlabeled_prediction_events'] == 2
    assert metrics['false_positives'] == 1
    assert metrics['false_alerts_per_negative_hour'] == 0
