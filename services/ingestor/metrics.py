from prometheus_client import CollectorRegistry, Counter, Gauge, push_to_gateway

class IngestionMetrics:
    def __init__(self, pushgateway_host: str, pushgateway_port: int):
        self.gateway = f"{pushgateway_host}:{pushgateway_port}"
        self.registry = CollectorRegistry()

        self.batches_ingested = Counter(
            "aeropulse_ingestor_batches_total",
            "Total batches ingested by Ingestor service",
            ["source"],
            registry=self.registry
        )
        self.records_ingested = Counter(
            "aeropulse_ingestor_records_total",
            "Total telemetry records ingested",
            ["source"],
            registry=self.registry
        )
        self.last_batch_timestamp = Gauge(
            "aeropulse_ingestor_last_timestamp_seconds",
            "Timestamp of the most recent batch ingestion",
            registry=self.registry
        )

    def record_success(self, source: str, record_count: int):
        import time
        self.batches_ingested.labels(source=source).inc()
        self.records_ingested.labels(source=source).inc(record_count)
        self.last_batch_timestamp.set(time.time())

        try:
            push_to_gateway(self.gateway, job="aeropulse-ingestor", registry=self.registry)
        except Exception:
            pass  # Decoupled: Ingestor continues even if pushgateway is unreachable
