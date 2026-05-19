from infrastructure.redis import queue_manager
from logger.recorder import GLOBAL_LOG

SENSOR_QUEUE_KEY = "sensor_data_queue"


class SensorService:
    """传感器数据业务：MQTT 回调 → Redis 队列。"""

    def on_sensor_data(self, topic: str, payload: dict):
        """MQTT 回调入口，topic 格式: {device_id}/cmd/json"""
        device_id = topic.split("/")[0]

        data = {
            "device_id": payload.get("device_id", device_id),
            "timestamp": payload.get("timestamp"),
            "temperature": payload.get("temperature"),
            "humidity": payload.get("humidity"),
            "illumination": payload.get("illumination"),
            "longitude": payload.get("longitude"),
            "latitude": payload.get("latitude"),
            # "exception": payload.get("exception", "OK"),
        }

        success = queue_manager.push_task(SENSOR_QUEUE_KEY, data)
        if success:
            GLOBAL_LOG.info(f"数据已入队: device={device_id}")
        else:
            GLOBAL_LOG.error(f"数据入队失败: device={device_id}")


sensor_service = SensorService()
