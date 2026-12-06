"""Work-order persistence boundary."""

from __future__ import annotations


class WorkOrderRepository:
    def __init__(self, db):
        self.db = db

    def save(self, work_order) -> bool:
        return self.db.save_work_order(work_order)

    def get(self, work_order_id: str):
        return self.db.get_work_order(work_order_id)

    def list(self, **filters):
        return self.db.get_work_orders(**filters)
