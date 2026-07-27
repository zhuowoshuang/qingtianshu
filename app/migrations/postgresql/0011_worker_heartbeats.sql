CREATE TABLE IF NOT EXISTS worker_heartbeats (
    worker_id TEXT PRIMARY KEY,
    state TEXT NOT NULL
        CHECK(state IN ('starting', 'idle', 'working', 'stopping', 'stopped')),
    task_id TEXT,
    last_loop_at TIMESTAMPTZ NOT NULL,
    last_success_at TIMESTAMPTZ,
    updated_at TIMESTAMPTZ NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_worker_heartbeats_updated
    ON worker_heartbeats(updated_at DESC);
