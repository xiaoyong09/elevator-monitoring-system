"""Stabilize displayed visible-person estimates; never drives safety occupancy."""
from __future__ import annotations
import math


class PersonCountReview:
    def __init__(self):
        self.reset()

    def reset(self):
        self.last_source = None
        self.stable = None
        self.candidate = None
        self.since = None
        self.samples = 0

    def update(self, count, source_time):
        try:
            timestamp = float(source_time)
            if not math.isfinite(timestamp) or timestamp <= 0:
                raise ValueError
        except (TypeError, ValueError):
            self.reset()
            return self.result()
        if self.last_source is not None and (timestamp < self.last_source or timestamp-self.last_source > 3):
            self.reset()
        if timestamp != self.last_source:
            if count != self.candidate:
                self.candidate, self.since, self.samples = count, timestamp, 1
            else:
                self.samples += 1
            self.last_source = timestamp
            if self.samples >= 3 and timestamp-self.since >= 2:
                self.stable = self.candidate
        return self.result()

    def result(self):
        return dict(reviewed_person_count=self.stable, count_candidate=self.candidate,
                    count_review_samples=self.samples,
                    count_review_pending=self.stable is None or self.candidate != self.stable,
                    count_review_scope='visible_person_estimate_not_verified_total_occupancy')
