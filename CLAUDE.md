# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project Overview

FastAPI-based IoT sensor data receiving service. 5000+ devices report sensor data via EMQX (MQTT) every 5 minutes. The service subscribes to `+/cmd/json`, buffers data through Redis, and batch-writes to InfluxDB 1.8. Deployed via Docker Compose.

## Data Flow

```
Device → EMQX (QoS=1) → MQTTConnector → Redis LPUSH → BatchWriter (asyncio Task)
                                                   500条 或 10秒 刷一次
                                                              ↓
                                                         InfluxDB 1.8
```

## Commands

```bash
# Development
uvicorn main:app --host 0.0.0.0 --port 8000 --reload

# Docker Compose (all services: app + Redis + InfluxDB)
docker-compose up -d

# View Redis queue depth
docker exec -it sensor_redis redis-cli LLEN sensor_data_queue

# Query InfluxDB
docker exec -it sensor_influxdb influx -database sensor_db -execute 'SELECT * FROM sensor_data LIMIT 10'

# Simulate device data
mosquitto_pub -h <EMQX_HOST> -p 1883 -t "697ae252/cmd/json" -m '{"device_id":"697ae252","timestamp":1778678070.8582585,"temperature":27.6,"humidity":77.3,"illumination":0.03,"longitude":0,"latitude":0,"exception":"OK"}'
```

## Architecture

Follows `TEMPLATE.md` layered architecture:

```
app/ → services/ → infrastructure/
  │                    │
  └────── core/ ←──────┘
```

**Dependency rule:** upper layers call lower layers; lower layers NEVER import upper layers. `core/` is shared.

### Layer Map

| Layer | File | Purpose |
|---|---|---|
| `app/` | `application.py` | FastAPI assembly, MQTT callback registration, lifecycle (startup: connect MQTT/Redis/InfluxDB + start BatchWriter; shutdown: stop all) |
| `services/` | `sensor_service.py` | MQTT callback → parse device_id from topic → push to Redis queue |
| `services/` | `batch_writer.py` | asyncio background task: BRPOP from Redis, batch 500 or 10s → write InfluxDB |
| `infrastructure/mqtt/` | `connector.py` | MQTT client singleton, subscribe `+/cmd/json` (QoS=1), dispatch to registered callbacks |
| `infrastructure/redis/` | `connector.py` | Raw Redis connection singleton |
| `infrastructure/redis/` | `queue.py` | LPUSH/BRPOP queue operations with Pipeline, LTRIM capping, TTL |
| `infrastructure/influxdb/` | `connector.py` | InfluxDB 1.x client singleton, `write_points()` batch insert, retention policy |
| `core/` | `backend.py` | FastAPI `Backend` base class, `/api/health` endpoint |
| `core/` | `config.py` | `ConfigManager` for `config.json` read/write |
| `core/` | `constants.py` | Status codes, HTTP method constants |

### Configuration

| Source | Scope | Access |
|---|---|---|
| `.env` | Infrastructure: hosts, ports, credentials | `os.getenv("KEY")` |
| `config.json` | Runtime business parameters | `config_manager.get("key")` |

`.env` is loaded in `main.py` before any project imports — singletons read env vars at module load time.

### InfluxDB Schema

- Measurement: `sensor_data`
- Tags: `device_id`, `exception`
- Fields: `temperature`, `humidity`, `illumination`, `longitude`, `latitude`
- Retention: 90 days (`sensor_rp`)

### Data Gap Detection

Use InfluxDB Continuous Query to count records per device per hour:

```sql
CREATE CONTINUOUS QUERY cq_hourly_count ON sensor_db
BEGIN
  SELECT COUNT(temperature) INTO sensor_db.autogen.hourly_stats
  FROM sensor_db.autogen.sensor_data
  GROUP BY time(1h), device_id
END
```

Each device should report 12 records/hour (5-min interval). COUNT < 12 indicates missing data.

## Docker Stack

Three services on `iot_network` bridge:
- **`receive_sensor_service`** — This FastAPI app
- **`redis:7-alpine`** — Message queue buffer (port 6379, volume `redis_data`)
- **`influxdb:1.8`** — Time-series DB (port 8086, volume `influxdb_data`)

## Naming Conventions

- Files: `snake_case`, no directory prefix
- Classes: `PascalCase`
- Singletons: lowercase `snake_case` (`mqtt_connector`, `queue_manager`, `influxdb_connector`)
- URL prefixes: `/api/{resource}`
