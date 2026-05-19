import json
import os
from threading import RLock

DEFAULT_CONFIG_PATH = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "config.json"
)


class ConfigManager:
    """应用业务配置读写，config.json"""

    def __init__(self, config_path: str = None):
        self._config_path = config_path or DEFAULT_CONFIG_PATH
        self._data: dict = {}
        self._lock = RLock()

    def load_config(self) -> dict:
        with self._lock:
            try:
                with open(self._config_path, "r", encoding="utf-8") as f:
                    self._data = json.load(f)
            except FileNotFoundError:
                self._data = {}
            return self._data

    def get(self, key: str, default=None):
        with self._lock:
            return self._data.get(key, default)

    def set(self, key: str, value):
        with self._lock:
            self._data[key] = value

    def save(self):
        with self._lock:
            with open(self._config_path, "w", encoding="utf-8") as f:
                json.dump(self._data, f, ensure_ascii=False, indent=2)


config_manager = ConfigManager()
