# FastAPI 标准化项目模板

## 目录结构

```
项目根目录/
├── main.py                     # 唯一入口：加载环境变量 → 创建 App → 传给 uvicorn/gunicorn
├── .env                        # 基础设施配置（Redis/MQTT/端口），账号密码等，绝不提交仓库  --  存放常变的参数
├── docker-compose.yml          # 外部依赖容器（Redis等）
├── requirements.txt
├── gunicorn_conf.py            # 生产环境多进程配置
│
├── app/                        # 应用层：组装、启动、生命周期
│   └── application.py          # App 类，继承 core.Backend，职责只有 3 个：
│                               #   1. 挂载 Router  2. 注册中间件/回调  3. 管理 startup/shutdown
│
├── routers/                    # 路由层：一个文件对应一个 URL 前缀
│   ├── task.py                 # /api/task, /api/task/{id}, /api/task/{id}/reset
│   ├── control.py              # /api/control
│   └── config.py               # /api/config
│
├── services/                   # 业务逻辑层
│   ├── sensor_service.py       # 示例：MQTT 回调 → 数据处理 → 入 Redis 队列（生产者）
│   └── batch_writer.py         # 示例：后台消费者，Redis 取数据 → 攒批 → 写 DB（asyncio Task）
│
├── infrastructure/             # 外部连接层：每种外部系统一个子目录
│   ├── mqtt/
│   │   └── connector.py        # MQTTConnector 单例
│   ├── redis/
│   │   ├── connector.py        # 连接管理，只做 connect/disconnect
│   │   └── queue.py            # List 队列，LPUSH/BRPOP
│   ├── mysql/                  # 关系型数据库连接器
│   │   ├── connector.py        # MySQLConnector: 连接池、建表、批量写入
│   │   └── __init__.py
│   └── websocket/
│       └── manager.py          # WebSocketManager 单例
│
├── core/                       # 框架层：不依赖项目业务的纯框架代码
│   ├── backend.py              # Backend 基类（FastAPI 工厂 + 通用路由注册）
│   ├── constants.py            # 状态码、请求方法等常量  --  存放不变的参数
│   └── config.py               # ConfigManager（config.json 读写）
│
├── schemas/                    # Pydantic 数据模型（给 API、Service、Infrastructure 共享）
│   ├── task.py                 # TaskCreate / TaskStatus / TaskResponse
│   └── common.py               # 通用模型（分页、通用响应体）
│
├── logger/                     # 日志系统
│   └── recorder.py             # LogRecorder + GLOBAL_LOG 单例
│
├── utils/                      # 纯函数工具（无副作用，不持有连接）
│   └── helpers.py              # base64、文件路径等
│
└── logs/                       # 运行时日志文件目录
```

---

## 依赖方向（铁律）

```
routers ──→ services ──→ infrastructure
   │                         │
   └─────→ schemas ←─────────┘
   │
   └─────→ core
```

- **上层能调下层，下层绝不反向调上层**
- **同层之间通过单例调用**（比如两个 router 都调 `queue_manager`）
- **schemas 和 core 是公共层，任何人都能引用**

---

## 各层职责边界

| 层 | 能做什么 | 不能做什么 |
|----|---------|-----------|
| **app/** | 创建 FastAPI、挂载 Router、注册中间件、管理生命周期 | 不写业务逻辑、不操作外部系统 |
| **routers/** | 解析请求参数、调用 service、返回 JSONResponse | 不写业务逻辑，不直接调 Redis/MQTT（简单任务除外） |
| **services/** | 编排业务逻辑、协调多个 infrastructure | 不碰 Request/Response，不操作 HTTP 细节 |
| **infrastructure/** | 封装外部系统协议（MQTT/Redis/MySQL/WebSocket） | 不包含业务规则，不做决策 |
| **core/** | 提供框架基类和常量 | 不依赖本项目特有业务 |
| **schemas/** | 定义数据结构和校验规则 | 不包含任何运行时行为 |
| **utils/** | 纯函数，输入→输出 | 不持有连接、不依赖任何项目模块 |

---

## services/ 两种常用模式

### 模式 A：同步处理（生产者）

MQTT 回调、HTTP 请求等入口，快速处理后交给 infrastructure 入队，不能阻塞调用线程。

```python
# services/sensor_service.py
from infrastructure.redis import queue_manager

class SensorService:
    def on_sensor_data(self, topic: str, payload: dict):
        device_id = topic.split("/")[0]
        queue_manager.push_task("sensor_data_queue", payload)
```

### 模式 B：后台批量消费（asyncio Task）

从队列取数据，攒够一批后批量写数据库，降低磁盘 I/O。

```python
# services/batch_writer.py
import asyncio

class BatchWriter:
    async def _run(self):
        batch = []
        while self._running:
            item = await to_thread(queue_manager.pop_task, "queue", timeout=1)
            if item:
                batch.append(item)
            if len(batch) >= 500 or (batch and time.time() - last_flush >= 10):
                await to_thread(mysql_connector.batch_insert, batch)
                batch.clear()
```

在 `app/application.py` 生命周期中管理启动/停止：

```python
async def on_startup(self):
    await batch_writer.start()

async def on_shutdown(self):
    await batch_writer.stop()
```

---

## 新增功能标准步骤

以新增「模型推理」模块为例：

**1. schemas/ → 定义数据模型**
```python
# schemas/inference.py
from pydantic import BaseModel, Field

class InferenceRequest(BaseModel):
    model_name: str
    image_b64: str

class InferenceResponse(BaseModel):
    task_id: str
    status: str
```

**2. services/ → 编写业务逻辑（如果需要编排）**
```python
# services/inference.py
from infrastructure.redis import queue_manager
from infrastructure.mqtt import mqtt_connector

def dispatch_inference(device_id: str, model: str, image: str) -> str:
    task_data = {"device_id": device_id, "command": "infer", "model": model, "image": image}
    task_id = queue_manager.push_task(task_data)
    mqtt_connector.publish(device_id, task_data)
    return task_id
```

**3. routers/ → 定义 API 端点**
```python
# routers/inference.py
from fastapi import APIRouter
from schemas.inference import InferenceRequest
from services.inference import dispatch_inference

router = APIRouter()

@router.post("/api/inference")
def create_inference(req: InferenceRequest):
    task_id = dispatch_inference(req.device_id, req.model_name, req.image_b64)
    return {"status": 0, "task_id": task_id}
```

**4. app/application.py → 挂载新 Router（加一行）**
```python
def _register_routers(self):
    # ... 已有 ...
    from routers.inference import router as inference_router
    self.app.include_router(inference_router)
```

---

## Docker Volume 存储策略

### 文件系统选择

| 数据类型 | 文件系统 | 存放位置 | 原因 |
|---------|---------|---------|------|
| 数据库 (MySQL/PostgreSQL) | ext4 / xfs | SSD | 需要 chmod/fchown 设置文件权限，NTFS 不支持，容器会启动失败 |
| 缓存 (Redis RDB/AOF) | ext4 | SSD | 性能敏感，快照/追加需要写权限 |
| CSV/日志/备份 | ext4 / NTFS 均可 | HDD/机械盘 | 纯读写文件，不需要系统级权限操作 |

### 常见错误

MySQL 数据挂载到 NTFS 机械盘，容器反复崩溃：

```
mysqld: Cannot change permissions of the file 'private_key.pem.temp'
       (OS errno 1 - Operation not permitted)
[ERROR] Could not set file permission for private_key.pem
```

NTFS 不支持 Linux 的 `chmod`，MySQL 初始化阶段必调 `chmod`，两者不可共存。解决方案：数据库数据放 ext4 分区，日志/CSV/备份放 NTFS 机械盘。

### Bind Mount 示例

```yaml
services:
  mysql:
    volumes:
      - /data/project/mysql:/var/lib/mysql        # SSD ext4，数据库数据

  app:
    volumes:
      - /mnt/hdd/project/csv:/app/csv_output      # 机械盘 NTFS，CSV 导出
```

---

## 命名规范

| 元素 | 规范 | 示例 |
|------|------|------|
| 文件名 | `snake_case`，不加目录前缀 | `routers/task.py`（不是 `task_router.py`） |
| 类名 | `PascalCase` | `ZapperCloudApp`, `QueueManager` |
| 单例变量 | `snake_case` 小写 | `mqtt_connector`, `queue_manager` |
| Router 变量 | 统一用 `router` | `router = APIRouter()` |
| URL 前缀 | `/api/{resource}` | `/api/task`, `/api/control` |

---

## 单例使用规范

infrastructure 下的每个组件通过 `__init__.py` 暴露单例：

```python
# infrastructure/mqtt/__init__.py
from infrastructure.mqtt.connector import mqtt_connector
```

外部引用：
```python
from infrastructure.mqtt import mqtt_connector    # 推荐
from infrastructure.redis import redis_conn, queue_manager
from infrastructure.mysql import mysql_connector
from infrastructure.websocket import ws_manager
```

单例在模块导入时自动实例化。`main.py` 必须在所有项目导入之前调用 `load_dotenv()`，确保环境变量已就绪。

---

## 配置双轨制

| 配置类型 | 文件 | 用途 | 读取方式 |
|----------|------|------|----------|
| 基础设施配置 | `.env` | Redis/MQTT/端口/日志路径 | `os.getenv("KEY")` |
| 应用业务配置 | `config.json` | 运行时可变参数 | `config_manager.get("key")` |

---

## 启动命令

```bash
# 开发
uvicorn main:app --host 0.0.0.0 --port 8000 --reload

# 生产
gunicorn -c gunicorn_conf.py main:app
```
