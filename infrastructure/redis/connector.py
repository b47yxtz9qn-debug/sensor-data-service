import redis
import os

from logger.recorder import GLOBAL_LOG


class RedisConnector:
    """Redis 连接管理。只负责连接/断开，具体数据操作交给各 Manager。"""

    def __init__(self, host: str = None, port: int = None, db: int = None):
        self.host = host or os.getenv("REDIS_HOST", "localhost")
        self.port = port or int(os.getenv("REDIS_PORT", "6379"))
        self.db = db or int(os.getenv("REDIS_DB", "0"))
        self.client = redis.Redis(
            host=self.host, port=self.port, db=self.db, decode_responses=True
        )
        self._connected = False

    def connect(self) -> bool:
        try:
            if self.client.ping():
                self._connected = True
                GLOBAL_LOG.info(f"Redis 连接成功: {self.host}:{self.port}/{self.db}")
                return True
            return False
        except redis.ConnectionError as e:
            self._connected = False
            GLOBAL_LOG.error(f"Redis 连接失败: {self.host}:{self.port}/{self.db} - {e}")
            return False
        except Exception as e:
            self._connected = False
            GLOBAL_LOG.error(f"Redis 连接异常: {e}")
            return False

    def disconnect(self):
        try:
            self.client.close()
            self._connected = False
            GLOBAL_LOG.info("Redis 已断开")
        except Exception as e:
            GLOBAL_LOG.error(f"Redis 断开失败: {e}")

    @property
    def is_connected(self) -> bool:
        return self._connected


redis_conn = RedisConnector()
