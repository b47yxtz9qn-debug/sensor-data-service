import json
from typing import Optional

from infrastructure.redis.connector import redis_conn
from logger.recorder import GLOBAL_LOG


class QueueManager:
    """Redis List 任务队列，LPUSH 入队 / BRPOP 出队。"""

    def __init__(self):
        self._redis = redis_conn

    @property
    def client(self):
        return self._redis.client

    # ── 入队 ────────────────────────────────

    def push_task(self, queue_key: str, task_data: dict, max_limit: int = 100000) -> bool:
        try:
            payload = json.dumps(task_data, ensure_ascii=False)
            pipe = self.client.pipeline()
            pipe.lpush(queue_key, payload)
            pipe.ltrim(queue_key, 0, max_limit - 1)
            pipe.expire(queue_key, 3600)
            pipe.execute()
            return True
        except Exception as e:
            GLOBAL_LOG.error(f"Redis 入队失败 [{queue_key}]: {e}")
            return False

    # ── 出队 ────────────────────────────────

    def pop_task(self, queue_key: str, timeout: int = 5) -> Optional[dict]:
        try:
            result = self.client.brpop(queue_key, timeout=timeout)
            if result:
                return json.loads(result[1])
            return None
        except Exception as e:
            GLOBAL_LOG.error(f"Redis 出队失败 [{queue_key}]: {e}")
            return None

    # ── 查询 ────────────────────────────────

    def queue_length(self, queue_key: str) -> int:
        try:
            return self.client.llen(queue_key)
        except Exception as e:
            GLOBAL_LOG.error(f"Redis 查询队列长度失败 [{queue_key}]: {e}")
            return 0


queue_manager = QueueManager()
