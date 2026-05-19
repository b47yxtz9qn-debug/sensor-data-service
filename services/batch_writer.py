import asyncio
import csv
import os
import time
from datetime import datetime
from typing import List, Tuple

from infrastructure.redis import queue_manager
from infrastructure.mysql import mysql_connector
from services.sensor_service import SENSOR_QUEUE_KEY
from logger.recorder import GLOBAL_LOG

# 写入数据库的条件参数
BATCH_SIZE = 500
FLUSH_INTERVAL = 10  # 秒

# 数据写入数据库重试机制参数
MAX_RETRIES = 3
RETRY_DELAY = 1  # 秒 -- 数数据库短暂故障（连接池满了、事务锁冲突、网络抖动）1-2 秒就自行恢复了

CSV_DIR = os.getenv("CSV_OUTPUT_DIR", "/app/csv_output")

CSV_HEADER = [
    "device_id", "timestamp", "temperature", "humidity",
    "illumination", "longitude", "latitude", "exception", "created_at"
]


class BatchWriter:
    """
    后台消费者：Redis → MySQL + CSV。

    MySQL 是数据源，CSV 是衍生品（可从 MySQL 重建）。
    写入顺序：先 MySQL，成功后清批次；再 CSV，失败不丢数据。
    """

    def __init__(self):
        self._running = False
        self._task: asyncio.Task = None

    async def start(self):
        self._running = True
        self._task = asyncio.create_task(self._run())
        GLOBAL_LOG.info("BatchWriter 已启动")

    async def stop(self):
        self._running = False
        if self._task:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
        GLOBAL_LOG.info("BatchWriter 已停止")

    # ── 主循环 ────────────────────────────────

    async def _run(self):
        batch_data: List[dict] = []
        last_flush = time.time()

        while self._running:
            try:
                item = await asyncio.to_thread(
                    queue_manager.pop_task, SENSOR_QUEUE_KEY, timeout=1
                )
                if item:
                    batch_data.append(item)

                if self._should_flush(batch_data, last_flush):
                    await self._flush(batch_data)
                    batch_data.clear()
                    last_flush = time.time()

            except asyncio.CancelledError:
                break
            except Exception as e:
                GLOBAL_LOG.error(f"BatchWriter 循环异常: {e}")
                await asyncio.sleep(1)

        # 优雅停止：刷掉剩余数据
        if batch_data:
            await self._flush(batch_data)
            batch_data.clear()
            GLOBAL_LOG.info("BatchWriter 已写入剩余数据")

    @staticmethod
    def _should_flush(batch_data: list, last_flush: float) -> bool:
        if not batch_data:
            return False
        return len(batch_data) >= BATCH_SIZE or (time.time() - last_flush >= FLUSH_INTERVAL)

    @staticmethod
    async def _flush(batch_data: List[dict]):
        mysql_rows = [BatchWriter._to_mysql_row(d) for d in batch_data]
        csv_rows = [BatchWriter._to_csv_row(d) for d in batch_data]

        # 1. 先写 MySQL（数据源），失败重试 3 次，全失败则丢弃并记日志
        for attempt in range(1, MAX_RETRIES + 1):
            n = await asyncio.to_thread(mysql_connector.batch_insert, mysql_rows)
            if n > 0:
                break
            GLOBAL_LOG.warning(f"MySQL 写入失败，第 {attempt}/{MAX_RETRIES} 次重试")
            if attempt < MAX_RETRIES:
                await asyncio.sleep(RETRY_DELAY)
        else:
            # 3 次重试全部失败，丢弃数据
            device_ids = {str(d.get("device_id", "")) for d in batch_data}
            GLOBAL_LOG.error(
                f"MySQL 重试 {MAX_RETRIES} 次均失败，丢弃 {len(batch_data)} 条数据，"
                f"涉及设备: {', '.join(sorted(device_ids)[:20])}"
                f"{'...' if len(device_ids) > 20 else ''}"
            )
            return

        # 2. 再写 CSV（衍生品），失败只记日志，数据在 MySQL 中安全
        try:
            await asyncio.to_thread(BatchWriter._write_csv, csv_rows)
        except Exception as e:
            GLOBAL_LOG.error(f"CSV 写入失败（数据在 MySQL 中安全，可重建）: {e}")

    # ── 数据转换 ──────────────────────────────

    @staticmethod
    def _to_mysql_row(data: dict) -> Tuple:
        return (
            str(data.get("device_id", "")),
            float(data.get("timestamp") or 0),
            float(data.get("temperature") or 0),
            float(data.get("humidity") or 0),
            float(data.get("illumination") or 0),
            float(data.get("longitude") or 0),
            float(data.get("latitude") or 0),
            str(data.get("exception", "OK")),
        )

    @staticmethod
    def _to_csv_row(data: dict) -> Tuple:
        return (
            str(data.get("device_id", "")),
            float(data.get("timestamp") or 0),
            float(data.get("temperature") or 0),
            float(data.get("humidity") or 0),
            float(data.get("illumination") or 0),
            float(data.get("longitude") or 0),
            float(data.get("latitude") or 0),
            str(data.get("exception", "OK")),
            datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        )

    # ── CSV 写入 ──────────────────────────────

    @staticmethod
    def _write_csv(rows: List[Tuple]):
        today = datetime.now().strftime("%Y-%m-%d")
        filepath = os.path.join(CSV_DIR, f"sensor_data_{today}.csv")
        os.makedirs(CSV_DIR, exist_ok=True)

        write_header = not os.path.exists(filepath)
        with open(filepath, "a", newline="", encoding="utf-8") as f:
            writer = csv.writer(f)
            if write_header:
                writer.writerow(CSV_HEADER)
            writer.writerows(rows)


batch_writer = BatchWriter()
