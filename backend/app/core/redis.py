"""Redis and in-memory fallback helpers for cache and rate limit."""

from __future__ import annotations

import json
import logging
import time
from typing import Optional

from app.core.config import settings

logger = logging.getLogger(__name__)

_redis_client = None
_redis_available = False

_memory_rate_limit_store: dict[str, list[float]] = {}
_memory_cache_store: dict[str, tuple[float, dict]] = {}
_memory_namespace_versions: dict[str, int] = {}
_last_cleanup = time.time()
_CLEANUP_INTERVAL = 300
BACKTEST_QUEUE_KEY = "queue:backtest:v1"
BACKTEST_PROCESSING_KEY = "queue:backtest:v1:processing"
BACKTEST_WORKER_HEARTBEAT_KEY = "worker:backtest:heartbeat"
DATA_PIPELINE_SCHEDULER_HEARTBEAT_KEY = "worker:data-pipeline-scheduler:heartbeat"
RESOURCE_EVENT_STREAM_KEY = "stream:resource-events:v1"


def _get_client():
    global _redis_client, _redis_available
    if _redis_client is not None:
        return _redis_client if _redis_available else None
    if not settings.REDIS_URL:
        return None
    try:
        import redis

        _redis_client = redis.from_url(settings.REDIS_URL, decode_responses=True, socket_timeout=2)
        _redis_client.ping()
        _redis_available = True
        logger.info("Redis connected: %s", settings.REDIS_URL)
        return _redis_client
    except Exception as exc:
        logger.warning("Redis unavailable, fallback to memory mode: %s", exc)
        _redis_available = False
        return None


def _cleanup_memory(now: float):
    global _last_cleanup
    if now - _last_cleanup < _CLEANUP_INTERVAL:
        return
    _last_cleanup = now

    expired_cache_keys = [key for key, (expires_at, _) in _memory_cache_store.items() if expires_at <= now]
    for key in expired_cache_keys:
        _memory_cache_store.pop(key, None)

    expired_rate_keys = []
    for key, attempts in _memory_rate_limit_store.items():
        active_attempts = [attempt for attempt in attempts if now - attempt < 3600]
        if active_attempts:
            _memory_rate_limit_store[key] = active_attempts
        else:
            expired_rate_keys.append(key)
    for key in expired_rate_keys:
        _memory_rate_limit_store.pop(key, None)


def check_rate_limit(key: str, limit: int, window: int) -> bool:
    client = _get_client()
    now = time.time()

    if client:
        try:
            redis_key = f"ratelimit:{key}"
            allowed = client.eval(
                """
                redis.call('ZREMRANGEBYSCORE', KEYS[1], 0, ARGV[1] - ARGV[3])
                local current = redis.call('ZCARD', KEYS[1])
                if current >= tonumber(ARGV[2]) then return 0 end
                redis.call('ZADD', KEYS[1], ARGV[1], ARGV[4])
                redis.call('EXPIRE', KEYS[1], ARGV[3])
                return 1
                """,
                1,
                redis_key,
                now,
                limit,
                window,
                f"{now}:{time.time_ns()}",
            )
            return bool(allowed)
        except Exception as exc:
            logger.warning("Redis rate limit failed: %s", exc)
            if settings.APP_ENV == "production":
                return False

    if settings.APP_ENV == "production":
        return False

    _cleanup_memory(now)
    attempts = [attempt for attempt in _memory_rate_limit_store.get(key, []) if now - attempt < window]
    if len(attempts) >= limit:
        _memory_rate_limit_store[key] = attempts
        return False
    attempts.append(now)
    _memory_rate_limit_store[key] = attempts
    return True


def cache_get(key: str) -> Optional[dict]:
    client = _get_client()
    if client:
        try:
            data = client.get(f"cache:{key}")
            return json.loads(data) if data else None
        except Exception:
            pass

    now = time.time()
    _cleanup_memory(now)
    cache_item = _memory_cache_store.get(key)
    if not cache_item:
        return None
    expires_at, payload = cache_item
    if expires_at <= now:
        _memory_cache_store.pop(key, None)
        return None
    return payload


def cache_set(key: str, data: dict, ttl: int = 300):
    client = _get_client()
    if client:
        try:
            client.setex(f"cache:{key}", ttl, json.dumps(data, ensure_ascii=False, default=str))
            return
        except Exception:
            pass

    expires_at = time.time() + ttl
    _memory_cache_store[key] = (expires_at, data)


def cache_delete(key: str):
    client = _get_client()
    if client:
        try:
            client.delete(f"cache:{key}")
        except Exception:
            pass
    _memory_cache_store.pop(key, None)


def cache_namespace_version(namespace: str) -> int:
    client = _get_client()
    if client:
        value = client.get(f"cache-version:{namespace}")
        return int(value or 1)
    return _memory_namespace_versions.get(namespace, 1)


def bump_cache_namespace(namespace: str) -> int:
    client = _get_client()
    if client:
        return int(client.incr(f"cache-version:{namespace}"))
    value = _memory_namespace_versions.get(namespace, 1) + 1
    _memory_namespace_versions[namespace] = value
    return value


def publish_resource_changed(resource: str, payload: dict) -> None:
    """Publish a best-effort invalidation event after the DB transaction."""
    client = _get_client()
    if client:
        client.publish(f"resource-changed:{resource}", json.dumps(payload, ensure_ascii=False, default=str))


def append_resource_event(fields: dict[str, str], *, maxlen: int = 10_000) -> str:
    """Append a durable resource event; production must never silently lose it."""
    client = _get_client()
    if client is None:
        raise RuntimeError("Redis is required for durable resource events")
    event_id = client.xadd(
        RESOURCE_EVENT_STREAM_KEY,
        fields,
        maxlen=max(100, int(maxlen)),
        approximate=True,
    )
    return str(event_id)


def read_resource_event_rows(
    cursor: str,
    *,
    block_ms: int = 15_000,
    count: int = 100,
) -> list[tuple[str, dict[str, str]]]:
    """Read stream rows after cursor without an unsafe process-memory fallback."""
    client = _get_client()
    if client is None:
        raise RuntimeError("Redis is required for durable resource events")
    response = client.xread(
        {RESOURCE_EVENT_STREAM_KEY: cursor or "$"},
        count=max(1, min(int(count), 500)),
        block=max(0, int(block_ms)),
    )
    if not response:
        return []
    rows: list[tuple[str, dict[str, str]]] = []
    for _stream_name, messages in response:
        rows.extend((str(event_id), {str(key): str(value) for key, value in fields.items()}) for event_id, fields in messages)
    return rows


def is_redis_available() -> bool:
    return _get_client() is not None


def cache_backend_mode() -> str:
    return "redis" if is_redis_available() else "memory"


def enqueue_backtest_task(task_id: str, *, max_pending: int = 100) -> int:
    """Enqueue a task in Redis without an unsafe in-memory fallback."""
    client = _get_client()
    if client is None:
        raise RuntimeError("Redis is required for durable backtest tasks")
    size = int(
        client.eval(
            """
            local current = redis.call('LLEN', KEYS[1]) + redis.call('LLEN', KEYS[2])
            if current >= tonumber(ARGV[2]) then return -1 end
            redis.call('LPUSH', KEYS[1], ARGV[1])
            return current + 1
            """,
            2,
            BACKTEST_QUEUE_KEY,
            BACKTEST_PROCESSING_KEY,
            task_id,
            max_pending,
        )
    )
    if size < 0:
        raise OverflowError("backtest queue capacity reached")
    return size


def dequeue_backtest_task(*, timeout: int = 5) -> str | None:
    client = _get_client()
    if client is None:
        raise RuntimeError("Redis is required for durable backtest tasks")
    item = client.brpoplpush(BACKTEST_QUEUE_KEY, BACKTEST_PROCESSING_KEY, timeout=max(1, timeout))
    return str(item) if item else None


def ack_backtest_task(task_id: str) -> None:
    client = _get_client()
    if client is None:
        raise RuntimeError("Redis is required for durable backtest tasks")
    client.lrem(BACKTEST_PROCESSING_KEY, 0, task_id)


def list_processing_backtest_tasks() -> list[str]:
    client = _get_client()
    if client is None:
        raise RuntimeError("Redis is required for durable backtest tasks")
    return [str(item) for item in client.lrange(BACKTEST_PROCESSING_KEY, 0, -1)]


def publish_backtest_worker_heartbeat(worker_id: str, *, ttl: int = 30) -> None:
    client = _get_client()
    if client is None:
        raise RuntimeError("Redis is required for durable backtest tasks")
    client.setex(BACKTEST_WORKER_HEARTBEAT_KEY, ttl, worker_id)


def get_backtest_worker_heartbeat() -> str | None:
    client = _get_client()
    if client is None:
        return None
    value = client.get(BACKTEST_WORKER_HEARTBEAT_KEY)
    return str(value) if value else None


def publish_data_pipeline_scheduler_heartbeat(process_id: str, *, ttl: int = 45) -> None:
    client = _get_client()
    if client is None:
        raise RuntimeError("Redis is required for the production data pipeline scheduler")
    client.setex(DATA_PIPELINE_SCHEDULER_HEARTBEAT_KEY, ttl, process_id)


def get_data_pipeline_scheduler_heartbeat() -> str | None:
    client = _get_client()
    if client is None:
        return None
    value = client.get(DATA_PIPELINE_SCHEDULER_HEARTBEAT_KEY)
    return str(value) if value else None
