import os
import json
import time
import uuid
from datetime import datetime
import pika
from config.settings import settings
from services.common.logging import setup_logger
from services.ingestor.clients.opensky_client import OpenSkyClient
from services.ingestor.clients.metar_client import MetarClient
from services.ingestor.scanner import InboxScanner
from services.ingestor.metrics import IngestionMetrics

logger = setup_logger("ingestor")

class IngestorService:
    def __init__(self):
        self.opensky_client = OpenSkyClient()
        self.metar_client = MetarClient()
        self.scanner = InboxScanner(os.path.join(settings.STAGING_DIR, "inbox"))
        self.metrics = IngestionMetrics(settings.PUSHGATEWAY_HOST, settings.PUSHGATEWAY_PORT)

        # Load airports configuration
        config_path = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(__file__))), "config", "airports.json")
        if not os.path.exists(config_path):
            config_path = "/app/config/airports.json"

        with open(config_path, "r", encoding="utf-8") as f:
            self.airports = json.load(f)["monitored_airports"]

    def run_cycle(self) -> dict:
        start_time = time.time()
        batch_id = f"batch_{datetime.utcnow().strftime('%Y%m%d_%H%M%S')}_{uuid.uuid4().hex[:6]}"
        logger.info("Starting ingestion cycle", batch_id=batch_id)

        # 1. Fetch live OpenSky vectors
        flights = self.opensky_client.fetch_active_flights(self.airports)

        # 2. Fetch live NOAA METAR runway reports
        airport_icaos = [apt["icao"] for apt in self.airports]
        metars = self.metar_client.fetch_metar_reports(airport_icaos)

        # 3. Check for external CSV drop files
        csv_flights = self.scanner.scan_and_consume()
        if csv_flights:
            flights.extend(csv_flights)

        # 4. Save immutable raw staging payload to shared volume
        today_str = datetime.utcnow().strftime("%Y-%m-%d")
        raw_dir = os.path.join(settings.STAGING_DIR, "raw", today_str)
        os.makedirs(raw_dir, exist_ok=True)
        file_path = os.path.join(raw_dir, f"{batch_id}.json")

        payload = {
            "batch_id": batch_id,
            "source": "live_stream",
            "timestamp": datetime.utcnow().isoformat() + "Z",
            "airports": {apt["icao"]: apt for apt in self.airports},
            "flights": flights,
            "metar": metars
        }

        tmp_path = f"{file_path}.tmp"
        with open(tmp_path, "w", encoding="utf-8") as f:
            json.dump(payload, f)
        os.replace(tmp_path, file_path)

        logger.info("Raw batch staged to volume", file_path=file_path, record_count=len(flights))

        # 5. Publish batch reference message to RabbitMQ
        self._publish_to_rabbitmq({
            "batch_id": batch_id,
            "file_path": file_path,
            "source": "live_stream",
            "timestamp": payload["timestamp"],
            "retry_count": 0
        })

        # 6. Push metrics to Prometheus Pushgateway
        self.metrics.record_success("live_stream", len(flights))

        duration = round(time.time() - start_time, 3)
        logger.info("Ingestion cycle complete", batch_id=batch_id, duration_secs=duration)
        return {"batch_id": batch_id, "records": len(flights), "duration": duration}

    def _publish_to_rabbitmq(self, message: dict):
        credentials = pika.PlainCredentials(settings.RABBITMQ_USER, settings.RABBITMQ_PASSWORD)
        parameters = pika.ConnectionParameters(
            host=settings.RABBITMQ_HOST,
            port=settings.RABBITMQ_PORT,
            credentials=credentials,
            heartbeat=60,
            blocked_connection_timeout=300
        )

        connection = None
        for attempt in range(5):
            try:
                connection = pika.BlockingConnection(parameters)
                channel = connection.channel()

                # Declare exchange and queues
                channel.exchange_declare(exchange=settings.RABBITMQ_EXCHANGE, exchange_type="topic", durable=True)

                channel.queue_declare(
                    queue=settings.RABBITMQ_QUEUE_RAW,
                    durable=True,
                    arguments={"x-dead-letter-exchange": settings.RABBITMQ_EXCHANGE, "x-dead-letter-routing-key": "batch.dlq"}
                )
                channel.queue_bind(exchange=settings.RABBITMQ_EXCHANGE, queue=settings.RABBITMQ_QUEUE_RAW, routing_key="batch.raw")

                channel.queue_declare(queue=settings.RABBITMQ_QUEUE_DLQ, durable=True)
                channel.queue_bind(exchange=settings.RABBITMQ_EXCHANGE, queue=settings.RABBITMQ_QUEUE_DLQ, routing_key="batch.dlq")

                # Publish message with persistent delivery mode
                channel.basic_publish(
                    exchange=settings.RABBITMQ_EXCHANGE,
                    routing_key="batch.raw",
                    body=json.dumps(message),
                    properties=pika.BasicProperties(
                        delivery_mode=pika.DeliveryMode.Persistent,
                        content_type="application/json"
                    )
                )
                logger.info("Message enqueued to RabbitMQ", queue=settings.RABBITMQ_QUEUE_RAW, batch_id=message["batch_id"])
                return
            except Exception as e:
                logger.warn("RabbitMQ publish retry", attempt=attempt + 1, error=str(e))
                time.sleep(2)
            finally:
                if connection and connection.is_open:
                    connection.close()

if __name__ == "__main__":
    service = IngestorService()
    service.run_cycle()
