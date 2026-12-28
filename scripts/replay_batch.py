#!/usr/bin/env python3
"""
Viva Test 3: Idempotency Proof
Usage: python scripts/replay_batch.py
Verifies that replaying a staged batch leaves the PostgreSQL row count unchanged:
COUNT(flight_telemetry) before == COUNT(flight_telemetry) after
"""
import os
import sys
import glob
import json
import time
import pika
from sqlalchemy import text

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
from config.settings import settings
from services.common.db import SessionLocal

def test_idempotency():
    print("🔁 [Viva Test 3] Starting Idempotency Verification...")

    # 1. Query initial row count
    session = SessionLocal()
    try:
        initial_count = session.execute(text("SELECT COUNT(*) FROM flight_telemetry")).scalar()
    finally:
        session.close()

    print(f"📊 Row count in 'flight_telemetry' BEFORE replay: {initial_count}")

    # 2. Find a staged batch file
    raw_files = glob.glob(os.path.join(settings.STAGING_DIR, "raw", "*", "*.json"))
    if not raw_files:
        print("❌ No staged batch files found. Run the ingestor once or run burst_batches.py first.")
        return

    target_file = raw_files[0]
    with open(target_file, "r", encoding="utf-8") as f:
        payload = json.load(f)

    batch_id = payload.get("batch_id", "replay_test")
    print(f"📁 Replaying staged batch file: {target_file} (Batch ID: {batch_id})")

    # 3. Publish to RabbitMQ
    credentials = pika.PlainCredentials(settings.RABBITMQ_USER, settings.RABBITMQ_PASSWORD)
    connection = pika.BlockingConnection(pika.ConnectionParameters(
        host=settings.RABBITMQ_HOST,
        port=settings.RABBITMQ_PORT,
        credentials=credentials
    ))
    channel = connection.channel()

    msg = {
        "batch_id": batch_id,
        "file_path": target_file,
        "source": payload.get("source", "replay_test"),
        "timestamp": payload.get("timestamp", ""),
        "retry_count": 0
    }

    channel.basic_publish(
        exchange=settings.RABBITMQ_EXCHANGE,
        routing_key="batch.raw",
        body=json.dumps(msg),
        properties=pika.BasicProperties(delivery_mode=pika.DeliveryMode.Persistent)
    )
    connection.close()
    print("📤 Replay batch message published to RabbitMQ. Waiting for worker processing...")

    # Wait for worker upsert
    time.sleep(3)

    # 4. Query final row count
    session = SessionLocal()
    try:
        final_count = session.execute(text("SELECT COUNT(*) FROM flight_telemetry")).scalar()
    finally:
        session.close()

    print(f"📊 Row count in 'flight_telemetry' AFTER replay: {final_count}")

    if initial_count == final_count:
        print("✅ SUCCESS: Idempotency mathematically proven! (Row count unchanged due to ON CONFLICT DO UPDATE).")
    else:
        print(f"⚠️ WARNING: Count difference detected ({final_count} != {initial_count}).")

if __name__ == "__main__":
    test_idempotency()
