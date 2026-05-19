# 传感器数据接收服务 — 项目总结

## 场景

5000 台 IoT 设备，每 5 分钟通过 EMQX (MQTT) 上报一次传感器数据，服务端接收并持久化存储。

## 数据流

```
设备(5000台)                    QoS=1, 每5分钟一次
    │
    ▼
EMQX Broker (112.74.43.154:1883)
    │  订阅: +/sensor/json
    ▼
MQTTConnector._on_message()
    │  解析 JSON, 分发到回调
    ▼
SensorService.on_sensor_data()
    │  提取字段, 补全 device_id
    ▼
Redis List (sensor_data_queue)
    │  LPUSH 入队, 10万条上限, 1小时TTL
    ▼
BatchWriter._run() (asyncio后台Task)
    │  BRPOP 逐条取出, 攒入内存 List[dict]
    │  触发条件: 满500条 或 距上次写入超过10秒
    ▼
    ├─ 1. MySQL 写入 (数据源, 8字段, 3次重试)
    │     成功 → 继续 │ 失败 → 丢弃+记日志
    │
    └─ 2. CSV 追加 (衍生品, 9字段含created_at)
          按天分文件: sensor_data_YYYY-MM-DD.csv
          失败 → 只记日志, 可从MySQL重建
```

## 数据示例

```json
{
  "device_id": "69ef5342",
  "timestamp": 1778678070.8582585,
  "temperature": 27.6,
  "humidity": 77.3,
  "illumination": 0.03,
  "longitude": 0,
  "latitude": 0,
  "exception": "OK"
}
```

## MySQL 表结构

```sql
CREATE TABLE sensor_data (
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
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
```

## CSV 格式

```
device_id,timestamp,temperature,humidity,illumination,longitude,latitude,exception,created_at
69d39da6,1779102453.16952,28.3,70.4,0.476,113.3299,23.1526,OK,2026-05-18 19:13:04
```

按天分文件，存储在机械硬盘，VSCode / Excel 可直接打开。

## 关键设计决策

| 环节 | 选择 | 理由 |
|------|------|------|
| Redis 放在 MQTT 和业务之间 | 削峰缓冲 | MQTT 回调在 paho 网络线程，不能阻塞；Redis 作为中间缓冲，BRPOP 在 asyncio 线程池里等待 |
| 内存攒批再写 | 500条 / 10秒 | 单条 INSERT 磁盘 I/O 太高，批量 `executemany` 一次提交 |
| 先 MySQL 后 CSV | MySQL 是数据源 | MySQL 失败则丢弃并记日志，CSV 失败不丢数据（可从 MySQL 重建） |
| CSV 按天分文件 | 不无限变大 | 每天一个文件，机械盘 24TB 够存 300 年 |
| CSV 放机械盘，MySQL 放 SSD | 按需分配 | MySQL 需要 ext4 权限操作，SSD 730G 可存 17 年；CSV 纯文本不需要特殊权限 |

## 容错机制

```
数据到达 Redis               ← 永久可靠（直到被消费）
    │
批量写入 MySQL
    │
    ├─ 成功 → 清空内存批次
    │
    └─ 失败 → 等2秒重试 (最多3次)
        ├─ 重试成功 → 清空内存批次
        └─ 3次全失败 → 丢弃 + 日志记录设备ID列表 → 清空批次
```

不会死循环，不会内存膨胀，不会阻塞新数据。

## 存储评估 (5000台满负载)

| 项目 | 每日 | 每月 | 每年 | 所处磁盘 |
|------|------|------|------|---------|
| MySQL | ~115 MB | ~3.5 GB | ~42 GB | SSD (730G, 可用约17年) |
| CSV | ~216 MB | ~6.5 GB | ~79 GB | 机械盘 (24TB, 可用约300年) |

数据永久保存，无自动清理。

## 技术栈

| 组件 | 技术 |
|------|------|
| 应用框架 | FastAPI + Uvicorn |
| 消息协议 | MQTT (paho-mqtt) |
| 消息队列 | Redis 7 (List, LPUSH/BRPOP) |
| 数据库 | MySQL 8.0 |
| CSV 导出 | Python csv 模块, 机械硬盘 |
| 部署 | Docker Compose (3 容器) |
| 架构模式 | 分层架构 (app → services → infrastructure) |

## Docker 容器

| 容器 | 镜像 | 端口 | 持久化路径 |
|------|------|------|-----------|
| receive_sensor | 自构建 | 8000 | /app/csv_output → /mnt/hdd/.../csv |
| sensor_redis | redis:7-alpine | 6379 | /data/receive_sensor/redis |
| sensor_mysql | mysql:8.0 | 3306 | /data/receive_sensor/mysql |

## 数据下载

```bash
# MySQL 导出 CSV
docker exec sensor_mysql mysql -u root -psensor123 sensor_db \
  -e "SELECT * FROM sensor_data" | sed 's/\t/,/g' > sensor_data_all.csv

# 直接读取每日 CSV
cat /mnt/hdd/receive_sensor/csv/sensor_data_2026-05-18.csv
```
