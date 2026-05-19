import os
import time
from typing import List, Tuple

import mysql.connector
from mysql.connector import pooling
from logger.recorder import GLOBAL_LOG


class MySQLConnector:
    """MySQL 连接器，管理连接和批量写入传感器数据。"""

    CREATE_TABLE_SQL = """
        CREATE TABLE IF NOT EXISTS sensor_data (
            id BIGINT AUTO_INCREMENT PRIMARY KEY,
            device_id VARCHAR(64) NOT NULL,
            timestamp DOUBLE NOT NULL,
            temperature FLOAT,
            humidity FLOAT,
            illumination FLOAT,
            longitude FLOAT,
            latitude FLOAT,
            exception VARCHAR(32) DEFAULT 'OK',
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            INDEX idx_device_id (device_id),
            INDEX idx_timestamp (timestamp)
    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
    """

    INSERT_SQL = """
        INSERT INTO sensor_data
            (device_id, timestamp, temperature, humidity, illumination, longitude, latitude, exception)
        VALUES
            (%s, %s, %s, %s, %s, %s, %s, %s)
    """

    def __init__(self):
        self.host = os.getenv("MYSQL_HOST", "localhost")
        self.port = int(os.getenv("MYSQL_PORT", "3306"))
        self.user = os.getenv("MYSQL_USER", "root")
        self.password = os.getenv("MYSQL_PASSWORD", "")
        self.db = os.getenv("MYSQL_DB", "sensor_db")
        self._pool = None

    def connect(self, retries: int = 10, interval: int = 3) -> bool:
        for i in range(retries):
            try:
                self._pool = pooling.MySQLConnectionPool(
                    pool_name="sensor_pool",
                    pool_size=5,
                    host=self.host,
                    port=self.port,
                    user=self.user,
                    password=self.password,
                    database=self.db,
                    charset="utf8mb4",
                )
                self._create_table()
                GLOBAL_LOG.info(f"MySQL 连接成功: {self.host}:{self.port}/{self.db}")
                return True
            except Exception as e:
                GLOBAL_LOG.warning(f"MySQL 连接等待 ({i+1}/{retries}): {e}")
                time.sleep(interval)
        GLOBAL_LOG.error("MySQL 连接最终失败")
        return False

    def _create_table(self):
        conn = self._pool.get_connection()
        try:
            with conn.cursor() as cur:
                cur.execute(self.CREATE_TABLE_SQL)
            conn.commit()
        finally:
            conn.close()

    def disconnect(self):
        # mysql-connector-python pool 没有显式 close 方法，连接会自动回收
        self._pool = None
        GLOBAL_LOG.info("MySQL 已断开")

    def batch_insert(self, rows: List[Tuple]) -> int:
        """批量写入，返回写入行数。"""
        if not rows:
            return 0
        conn = self._pool.get_connection()
        try:
            with conn.cursor() as cur:
                cur.executemany(self.INSERT_SQL, rows)
            conn.commit()
            GLOBAL_LOG.info(f"MySQL 批量写入 {len(rows)} 条数据")
            return len(rows)
        except Exception as e:
            GLOBAL_LOG.error(f"MySQL 写入失败: {e}")
            return 0
        finally:
            conn.close()


mysql_connector = MySQLConnector()
