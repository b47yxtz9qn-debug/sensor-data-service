import json
import os
from typing import Callable, Dict, List

from logger.recorder import GLOBAL_LOG
import paho.mqtt.client as mqtt


class MQTTConnector:
    """MQTT 客户端，管理 broker 连接、订阅传感器数据和回调分发。"""

    def __init__(self):
        self.host = os.getenv("MQTT_HOST", "localhost")
        self.port = int(os.getenv("MQTT_PORT", "1883"))
        self.username = os.getenv("MQTT_USERNAME", "")
        self.password = os.getenv("MQTT_PASSWORD", "")
        self.keepalive = int(os.getenv("MQTT_KEEPALIVE", "60"))
        self.sensor_topic = os.getenv("MQTT_SENSOR_TOPIC", "+/cmd/json")

        self.client = mqtt.Client(
            client_id=os.getenv("CLIENT_ID", "zapper_cloud"),
            clean_session=False,
        )
        if self.username:
            self.client.username_pw_set(self.username, self.password)

        self.sensor_callbacks: List[Callable] = []
        self._setup_callbacks()

    def _setup_callbacks(self):
        self.client.on_connect = self._on_connect
        self.client.on_message = self._on_message

    # ── 网络层 ──────────────────────────────

    def connect(self):
        try:
            self.client.connect(self.host, self.port, self.keepalive)
        except Exception as e:
            GLOBAL_LOG.error(f"MQTT 连接请求失败 (网络错误): {e}")

    def start_loop(self):
        self.client.loop_start()

    def stop_loop(self):
        self.client.loop_stop()

    def disconnect(self):
        self.client.disconnect()

    # ── 业务层 ──────────────────────────────

    def _on_connect(self, client, userdata, flags, rc):
        if rc == 0:
            client.subscribe(self.sensor_topic, qos=1)
            GLOBAL_LOG.info(f"MQTT 连接成功: {self.host}:{self.port}, 订阅: {self.sensor_topic}")
        else:
            GLOBAL_LOG.error(f"MQTT 连接失败, rc={rc}")

    def _on_message(self, client, userdata, msg):
        topic = msg.topic
        try:
            payload = json.loads(msg.payload.decode())
        except json.JSONDecodeError:
            GLOBAL_LOG.warning(f"MQTT 消息 JSON 解析失败, topic={topic}")
            return

        GLOBAL_LOG.info(f"MQTT 收到消息: topic={topic}")

        for cb in self.sensor_callbacks:
            try:
                cb(topic, payload)
            except Exception as e:
                GLOBAL_LOG.error(f"MQTT 回调执行失败: {e}")

    def publish(self, device_id: str, payload: Dict):
        topic = f"{device_id}/cmd/json"
        self.client.publish(topic, json.dumps(payload))

    # ── 回调注册 ────────────────────────────

    def register_sensor_callback(self, callback: Callable):
        self.sensor_callbacks.append(callback)


mqtt_connector = MQTTConnector()
