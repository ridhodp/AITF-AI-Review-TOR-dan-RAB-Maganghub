"""Tiruan bersama untuk test API pengajuan yang memakai FakeDB."""


class FakeScheduler:
    """Pemicu tiruan: mencatat panggilan tanpa membuat run (perilaku tanpa checklist aktif)."""

    def __init__(self):
        self.created, self.enqueued = [], []

    def create_run(self, db, request, started_by=None):
        self.created.append((request, getattr(db, "commits", None)))
        return None

    def enqueue(self, db, run):
        self.enqueued.append(run)
        return True
