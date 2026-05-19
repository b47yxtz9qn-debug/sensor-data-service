from fastapi import FastAPI
from fastapi.responses import JSONResponse
from fastapi.middleware.cors import CORSMiddleware
from contextlib import asynccontextmanager

from core.backend import Backend
from core.config import config_manager
from infrastructure.mqtt import mqtt_connector
from infrastructure.redis import redis_conn
from infrastructure.mysql import mysql_connector
from services.sensor_service import sensor_service
from services.batch_writer import batch_writer
from logger.recorder import GLOBAL_LOG


### 管理lifespan
@asynccontextmanager
async def lifespan(app: FastAPI):
    await app.state.zapper_app.on_startup()
    yield
    await app.state.zapper_app.on_shutdown()


class ReceiveSensorDataApp(Backend):
    """应用主类：MQTT 订阅传感器数据 → Redis 队列 → 批量写入 MySQL。"""


    def __init__(self, name: str, domain: str = "0.0.0.0", port: int = 8000):
        super().__init__(name, domain, port)

        self.app = self.create_app(lifespan=lifespan)

        ### 注册CORS中间件
        self.app.add_middleware(
            CORSMiddleware,
            allow_credentials=False,
            allow_methods=["GET", "POST"],
            allow_headers=["*"],
            allow_origins=["*"],
        )

        ### 注册回调函数
        self._register_mqtt_callbacks()
        self.config = config_manager.load_config()
        self.app.state.zapper_app = self
        GLOBAL_LOG.info(f"{name} 初始化完成")

    def _register_mqtt_callbacks(self):
        mqtt_connector.register_sensor_callback(sensor_service.on_sensor_data)

    async def on_startup(self):
        try:
            mqtt_connector.connect()
            mqtt_connector.start_loop()
            GLOBAL_LOG.info("MQTT 已启动")
        except Exception as e:
            GLOBAL_LOG.error(f"MQTT 启动失败: {e}")

        try:
            redis_conn.connect()
            GLOBAL_LOG.info("Redis 已连接")
        except Exception as e:
            GLOBAL_LOG.error(f"Redis 启动失败: {e}")

        try:
            mysql_connector.connect()
            GLOBAL_LOG.info("MySQL 已连接")
        except Exception as e:
            GLOBAL_LOG.error(f"MySQL 启动失败: {e}")

        try:
            await batch_writer.start()
        except Exception as e:
            GLOBAL_LOG.error(f"BatchWriter 启动失败: {e}")

    async def on_shutdown(self):
        try:
            await batch_writer.stop()
        except Exception as e:
            GLOBAL_LOG.error(f"BatchWriter 停止失败: {e}")

        try:
            mqtt_connector.stop_loop()
            mqtt_connector.disconnect()
            GLOBAL_LOG.info("MQTT 已断开")
        except Exception as e:
            GLOBAL_LOG.error(f"MQTT 断开失败: {e}")

        try:
            redis_conn.disconnect()
            GLOBAL_LOG.info("Redis 已断开")
        except Exception as e:
            GLOBAL_LOG.error(f"Redis 断开失败: {e}")

        try:
            mysql_connector.disconnect()
            GLOBAL_LOG.info("MySQL 已断开")
        except Exception as e:
            GLOBAL_LOG.error(f"MySQL 断开失败: {e}")
