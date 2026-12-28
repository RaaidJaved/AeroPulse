#!/usr/bin/env python3
"""
Viva Test 1: Scaling Proof
Usage: python scripts/burst_batches.py --count 50
Rapidly stages and enqueues N batches into RabbitMQ to demonstrate:
1. Queue depth buildup in Grafana.
2. Moderate throughput with 1 worker vs 4x throughput jump with 4 workers.
"""
import os
import sys
import json
import uuid
import time
import argparse
from datetime import datetime
import pika

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
from config.settings import settings

def burst_batches(count: int = 50):
    print(f"🚀 [Viva Test 1] Generating and enqueuing {count} burst batches...")

    # Load airports
    config_path = os.path.join(os.path.dirname(os.path.dirname(__file__)), "config", "airports.json")
    with open(config_path, "r", encoding="utf-8") as f:
        airports = json.load(f)["monitored_airports"]

    credentials = pika.PlainCredentials(settings.RABBITMQ_USER, settings.RABBITMQ_PASSWORD)
    connection = pika.BlockingConnection(pika.ConnectionParameters(
        host=settings.RABBITMQ_HOST,
        port=settings.RABBITMQ_PORT,
        credentials=credentials
    ))
    channel = connection.channel()

    channel.exchange_declare(exchange=settings.RABBITMQ_EXCHANGE, exchange_type="topic", durable=True)
    channel.queue_declare(
        queue=settings.RABBITMQ_QUEUE_RAW,
        durable=True,
        arguments={"x-dead-letter-exchange": settings.RABBITMQ_EXCHANGE, "x-dead-letter-routing-key": "batch.dlq"}
    )
    channel.queue_bind(exchange=settings.RABBITMQ_EXCHANGE, queue=settings.RABBITMQ_QUEUE_RAW, routing_key="batch.raw")

    today_str = datetime.utcnow().strftime("%Y-%m-%d")
    raw_dir = os.path.join(settings.STAGING_DIR, "raw", today_str)
    os.makedirs(raw_dir, exist_ok=True)

    for i in range(count):
        batch_id = f"burst_{int(time.time())}_{i}_{uuid.uuid4().hex[:4]}"
        file_path = os.path.join(raw_dir, f"{batch_id}.json")

        payload = {
            "batch_id": batch_id,
            "source": "burst_test",
            "timestamp": datetime.utcnow().isoformat() + "Z",
            "airports": {apt["icao"]: apt for apt in airports},
            "flights": [
                {
                    "icao24": f"burst_{i}_{j:02d}",
                    "callsign": f"TST{i}{j}",
                    "origin_country": "TestAir",
                    "latitude": 40.64 + (j * 0.05),
                    "longitude": -73.77 - (j * 0.05),
                    "baro_altitude": 2000 + (j * 200),
                    "velocity": 120.0,
                    "vertical_rate": -3.0,
                    "squawk": "1200",
                    "recorded_at": datetime.utcnow().isoformat() + "Z"
                }
                for j in range(5)
            ],
            "metar": [
                {
                    "station": "KJFK",
                    "wind_speed_kts": 18.0,
                    "wind_dir_degrees": 320.0,
                    "visibility_statute_miles": 10.0
                }
            ]
        }

        with open(file_path, "w", encoding="utf-8") as f:
            json.dump(payload, f)

        msg = {
            "batch_id": batch_id,
            "file_path": file_path,
            "source": "burst_test",
            "timestamp": payload["timestamp"],
            "retry_count": 0
        }

        channel.basic_publish(
            exchange=settings.RABBITMQ_EXCHANGE,
            routing_key="batch.raw",
            body=json.dumps(msg),
            properties=pika.BasicProperties(delivery_mode=pika.DeliveryMode.Persistent)
        )

    connection.close()
    print(f"✅ Successfully enqueued {count} batches into '{settings.RABBITMQ_QUEUE_RAW}'.")
    print(f"📊 Check Grafana at http://localhost:{settings.GRAFANA_PORT} to watch the queue depth.")

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Burst batches into RabbitMQ for scaling proof")
    parser.add_argument("--count", type=int, default=50, help="Number of batches to burst")
    args = parser.parse_args()
    burst_batches(args.count)
