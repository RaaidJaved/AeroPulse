#!/usr/bin/env python3
"""
Viva Test 5: Dead-Letter Queue (DLQ) & Failure Alert Proof
Usage: python scripts/inject_bad_batch.py
Stages a malformed payload that fails schema validation.
Demonstrates:
1. Worker retries 3 times.
2. Worker automatically forwards batch to 'batches.dlq'.
3. Grafana 'Dead-Letter Queue' stat counter increments and alert rule fires.
"""
import os
import sys
import json
import time
import uuid
from datetime import datetime
import pika

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
from config.settings import settings

def inject_bad_batch():
    print("🧪 [Viva Test 5] Injecting malformed batch into RabbitMQ...")

    today_str = datetime.utcnow().strftime("%Y-%m-%d")
    raw_dir = os.path.join(settings.STAGING_DIR, "raw", today_str)
    os.makedirs(raw_dir, exist_ok=True)

    batch_id = f"corrupt_{int(time.time())}_{uuid.uuid4().hex[:6]}"
    file_path = os.path.join(raw_dir, f"{batch_id}.json")

    # Deliberately malformed JSON missing required 'batch_id' and containing invalid flight schemas
    with open(file_path, "w", encoding="utf-8") as f:
        f.write("{ INVALID_JSON_SYNTAX: [MISSING_QUOTES] }}")

    print(f"📁 Corrupt payload written to: {file_path}")

    credentials = pika.PlainCredentials(settings.RABBITMQ_USER, settings.RABBITMQ_PASSWORD)
    connection = pika.BlockingConnection(pika.ConnectionParameters(
        host=settings.RABBITMQ_HOST,
        port=settings.RABBITMQ_PORT,
        credentials=credentials
    ))
    channel = connection.channel()

    msg = {
        "batch_id": batch_id,
        "file_path": file_path,
        "source": "malformed_test",
        "timestamp": datetime.utcnow().isoformat() + "Z",
        "retry_count": 0
    }

    channel.basic_publish(
        exchange=settings.RABBITMQ_EXCHANGE,
        routing_key="batch.raw",
        body=json.dumps(msg),
        properties=pika.BasicProperties(delivery_mode=pika.DeliveryMode.Persistent)
    )
    connection.close()

    print("📤 Corrupt batch published to 'batches.raw'.")
    print(f"👀 Watch worker logs (docker compose logs -f worker) to see 3 retry attempts.")
    print(f"🚨 Check Grafana (http://localhost:{settings.GRAFANA_PORT}) as DLQ count increments and DeadLetterGrowing alert fires.")

if __name__ == "__main__":
    inject_bad_batch()
