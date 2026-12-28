import json
import time
from datetime import datetime
import pika
import redis
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import OperationalError, InterfaceError
from config.settings import settings
from services.common.logging import setup_logger
from services.common.db import SessionLocal, wait_for_postgres
from services.common.models import FlightTelemetryDB, BatchAuditDB
from services.worker.validator import PayloadValidator
from services.worker.transformer import FlightTransformer
from services.worker.metrics_server import WorkerMetrics

logger = setup_logger("worker-consumer")

class BatchConsumer:
    def __init__(self):
        self.metrics = WorkerMetrics()
        self.transformer = FlightTransformer()
        self.redis_client = self._build_redis_client()

    @staticmethod
    def _build_redis_client() -> redis.Redis:
        return redis.Redis(
            host=settings.REDIS_HOST,
            port=settings.REDIS_PORT,
            decode_responses=True,
            socket_connect_timeout=5,
            socket_timeout=5,
            health_check_interval=30,
            retry_on_timeout=True,
        )

    def start_consuming(self):
        logger.info("Worker waiting for PostgreSQL readiness...")
        wait_for_postgres(timeout=60)
        logger.info("PostgreSQL is ready. Connecting to RabbitMQ...")

        credentials = pika.PlainCredentials(settings.RABBITMQ_USER, settings.RABBITMQ_PASSWORD)
        parameters = pika.ConnectionParameters(
            host=settings.RABBITMQ_HOST,
            port=settings.RABBITMQ_PORT,
            credentials=credentials,
            heartbeat=60,
            blocked_connection_timeout=300
        )

        while True:
            connection = None
            try:
                connection = pika.BlockingConnection(parameters)
                channel = connection.channel()

                channel.exchange_declare(exchange=settings.RABBITMQ_EXCHANGE, exchange_type="topic", durable=True)
                channel.queue_declare(
                    queue=settings.RABBITMQ_QUEUE_RAW,
                    durable=True,
                    arguments={"x-dead-letter-exchange": settings.RABBITMQ_EXCHANGE, "x-dead-letter-routing-key": "batch.dlq"}
                )
                channel.queue_bind(exchange=settings.RABBITMQ_EXCHANGE, queue=settings.RABBITMQ_QUEUE_RAW, routing_key="batch.raw")

                channel.queue_declare(queue=settings.RABBITMQ_QUEUE_DLQ, durable=True)
                channel.queue_bind(exchange=settings.RABBITMQ_EXCHANGE, queue=settings.RABBITMQ_QUEUE_DLQ, routing_key="batch.dlq")

                # Enforce fair dispatch (prefetch_count = 1) for scaling
                channel.basic_qos(prefetch_count=settings.WORKER_PREFETCH_COUNT)
                channel.basic_consume(
                    queue=settings.RABBITMQ_QUEUE_RAW,
                    on_message_callback=self._process_message,
                    auto_ack=False
                )

                logger.info("Worker consumer active and waiting for batches", prefetch=settings.WORKER_PREFETCH_COUNT)
                channel.start_consuming()
            except pika.exceptions.AMQPConnectionError as e:
                logger.warning("RabbitMQ connection lost, retrying in 5 seconds...", error=str(e))
                time.sleep(5)
            except Exception as e:
                logger.error("Unexpected worker loop error", error=str(e))
                time.sleep(5)
            finally:
                if connection and connection.is_open:
                    try:
                        connection.close()
                    except Exception:
                        pass

    def _process_message(self, ch, method, properties, body):
        start_time = time.time()
        try:
            msg_data = json.loads(body.decode("utf-8"))
        except Exception:
            logger.error("Unparseable AMQP payload, acknowledging and dropping")
            ch.basic_ack(delivery_tag=method.delivery_tag)
            return

        batch_id = msg_data.get("batch_id", "unknown")
        file_path = msg_data.get("file_path", "")
        retry_count = msg_data.get("retry_count", 0)

        logger.info("Processing batch", batch_id=batch_id, retry=retry_count)

        # Configurable processing delay for Viva Test 2 (Fault tolerance interruption window)
        if settings.WORKER_PROCESSING_DELAY_SECS > 0:
            time.sleep(settings.WORKER_PROCESSING_DELAY_SECS)

        # 1. Validate payload
        is_valid, payload, error_msg = PayloadValidator.validate_file(file_path)
        if not is_valid:
            logger.warning("Payload validation failed", batch_id=batch_id, error=error_msg)
            self._handle_failure(ch, method, msg_data, error_msg)
            return

        # 2. Transform records
        try:
            records = self.transformer.transform_batch(payload)
        except Exception as e:
            logger.error("Transformation error", batch_id=batch_id, error=str(e))
            self._handle_failure(ch, method, msg_data, f"Transformation error: {str(e)}")
            return

        # 3. Idempotent PostgreSQL Upsert
        try:
            self._persist_to_db(batch_id, file_path, msg_data.get("source", "stream"), records)
        except (OperationalError, InterfaceError) as e:
            logger.error("Database connection error, rejecting for requeue", batch_id=batch_id, error=str(e))
            # Requeue on DB outage so message is not lost (Decoupling & Fault tolerance)
            ch.basic_nack(delivery_tag=method.delivery_tag, requeue=True)
            time.sleep(2)
            return
        except Exception as e:
            # Non-connectivity error (e.g. bad row data): retry up to max retries then move to DLQ
            # so a single bad batch cannot deadlock live processing forever.
            logger.error("Database data error, scheduling retry/DLQ", batch_id=batch_id, error=str(e))
            self._handle_failure(ch, method, msg_data, f"Database error: {str(e)}")
            return

        # 4. Publish real-time events to Redis Pub/Sub for WebSockets
        event_ts = payload.timestamp.isoformat() if payload.timestamp else datetime.utcnow().isoformat() + "Z"
        self._publish_to_redis(batch_id, event_ts, records)

        # 5. Acknowledge message only AFTER DB commit & Redis publish
        ch.basic_ack(delivery_tag=method.delivery_tag)

        # Telemetry metrics
        duration = time.time() - start_time
        self.metrics.batches_processed.labels(status="success").inc()
        self.metrics.records_processed.inc(len(records))
        self.metrics.processing_latency.observe(duration)

        logger.info("Batch committed successfully", batch_id=batch_id, records=len(records), duration=round(duration, 3))

    def _persist_to_db(self, batch_id: str, file_path: str, source: str, records: list):
        session = SessionLocal()
        try:
            # Upsert telemetry records
            for r in records:
                insert_stmt = insert(FlightTelemetryDB).values(
                    icao24=r.icao24,
                    callsign=r.callsign,
                    origin_country=r.origin_country,
                    longitude=r.longitude,
                    latitude=r.latitude,
                    baro_altitude=r.baro_altitude,
                    velocity=r.velocity,
                    true_track=r.true_track,
                    vertical_rate=r.vertical_rate,
                    flight_phase=r.flight_phase,
                    nearest_airport=r.nearest_airport,
                    airport_distance_km=r.airport_distance_km,
                    runway_crosswind_kts=r.runway_crosswind_kts,
                    landing_hazard_index=r.landing_hazard_index,
                    squawk=r.squawk,
                    emergency_flag=r.emergency_flag,
                    source=r.source,
                    recorded_at=r.recorded_at
                )
                upsert_stmt = insert_stmt.on_conflict_do_update(
                    constraint="uq_flight_recorded",
                    set_={
                        "callsign": insert_stmt.excluded.callsign,
                        "longitude": insert_stmt.excluded.longitude,
                        "latitude": insert_stmt.excluded.latitude,
                        "baro_altitude": insert_stmt.excluded.baro_altitude,
                        "velocity": insert_stmt.excluded.velocity,
                        "true_track": insert_stmt.excluded.true_track,
                        "vertical_rate": insert_stmt.excluded.vertical_rate,
                        "flight_phase": insert_stmt.excluded.flight_phase,
                        "nearest_airport": insert_stmt.excluded.nearest_airport,
                        "airport_distance_km": insert_stmt.excluded.airport_distance_km,
                        "runway_crosswind_kts": insert_stmt.excluded.runway_crosswind_kts,
                        "landing_hazard_index": insert_stmt.excluded.landing_hazard_index,
                        "squawk": insert_stmt.excluded.squawk,
                        "emergency_flag": insert_stmt.excluded.emergency_flag
                    }
                )
                session.execute(upsert_stmt)

            # Audit ledger entry
            batch_record = session.query(BatchAuditDB).filter_by(batch_id=batch_id).first()
            if not batch_record:
                batch_record = BatchAuditDB(
                    batch_id=batch_id,
                    source=source,
                    file_path=file_path,
                    record_count=len(records),
                    status="COMPLETED",
                    processed_at=datetime.utcnow()
                )
                session.add(batch_record)
            else:
                batch_record.status = "COMPLETED"
                batch_record.record_count = len(records)
                batch_record.processed_at = datetime.utcnow()

            session.commit()
        except Exception:
            session.rollback()
            raise
        finally:
            session.close()

    def _publish_to_redis(self, batch_id: str, event_ts: str, records: list):
        event = {
            "batch_id": batch_id,
            "timestamp": event_ts,
            "flights": [
                {
                    "icao24": r.icao24,
                    "callsign": r.callsign,
                    "country": r.origin_country,
                    "lat": r.latitude,
                    "lon": r.longitude,
                    "altitude": r.baro_altitude,
                    "velocity": r.velocity,
                    "true_track": r.true_track,
                    "vertical_rate": r.vertical_rate,
                    "phase": r.flight_phase,
                    "airport": r.nearest_airport,
                    "distance_km": r.airport_distance_km,
                    "crosswind_kts": r.runway_crosswind_kts,
                    "hazard_index": r.landing_hazard_index,
                    "squawk": r.squawk,
                    "emergency": r.emergency_flag
                }
                for r in records
            ]
        }
        serialized = json.dumps(event, allow_nan=False)

        for attempt in range(2):
            try:
                subscribers = self.redis_client.publish(settings.REDIS_CHANNEL, serialized)
                logger.info("Published live event to Redis", batch_id=batch_id, subscribers=subscribers)
                return
            except Exception as e:
                logger.warning("Failed to publish to Redis Pub/Sub", attempt=attempt + 1, error=str(e))
                if attempt == 0:
                    try:
                        self.redis_client.close()
                    except Exception:
                        pass
                    self.redis_client = self._build_redis_client()
                    time.sleep(0.5)

    def _handle_failure(self, ch, method, msg_data: dict, error_msg: str):
        retry_count = msg_data.get("retry_count", 0) + 1
        msg_data["retry_count"] = retry_count
        self.metrics.retries_count.inc()

        if retry_count >= settings.WORKER_MAX_RETRIES:
            logger.error("Max retries reached. Routing to Dead-Letter Queue (DLQ)", batch_id=msg_data.get("batch_id"))
            # Route to DLQ
            ch.basic_publish(
                exchange=settings.RABBITMQ_EXCHANGE,
                routing_key="batch.dlq",
                body=json.dumps(msg_data),
                properties=pika.BasicProperties(delivery_mode=pika.DeliveryMode.Persistent)
            )
            ch.basic_ack(delivery_tag=method.delivery_tag)
            self.metrics.batches_processed.labels(status="dlq").inc()
        else:
            logger.warning("Re-queueing batch for retry attempt", retry=retry_count)
            ch.basic_publish(
                exchange=settings.RABBITMQ_EXCHANGE,
                routing_key="batch.raw",
                body=json.dumps(msg_data),
                properties=pika.BasicProperties(delivery_mode=pika.DeliveryMode.Persistent)
            )
            ch.basic_ack(delivery_tag=method.delivery_tag)
