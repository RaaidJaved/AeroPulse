# AeroPulse • Live Airspace Radar & Telemetry Pipeline

> **A live distributed data engineering pipeline: collect, stage, queue, transform, store, and stream.**  
> Built for zero-vulnerability Viva demonstration, strict architectural decoupling, horizontal scalability, and sub-second live streaming.

---

## 1. Quick Start (One Command Startup)

To start the complete 10-container system:

```bash
docker compose up --build -d
```

### Access URLs
| Service | URL | Credentials / Notes |
| :--- | :--- | :--- |
| **Airspace Radar Dashboard** | [http://localhost:8080](http://localhost:8080) | Live flight radar table, SVG gauges, Squawk alerts |
| **Grafana Health Dashboard** | [http://localhost:3000](http://localhost:3000) | User: `admin`, Pass: `admin` (Pre-provisioned) |
| **RabbitMQ Management UI** | [http://localhost:15672](http://localhost:15672) | User: `aeropulse`, Pass: `aeropulse_secret` |
| **FastAPI REST API & Docs** | [http://localhost:8000/docs](http://localhost:8000/docs) | Swagger UI for REST endpoints |
| **Prometheus Telemetry** | [http://localhost:9090](http://localhost:9090) | Scrape targets & active alert rules |

---

## 2. System Architecture

```text
OpenSky Network API (Aircraft Vectors) ──┐
NOAA Aviation Weather API (Runway METARs)─┼──► Ingestor ──► Staging Volume (/app/staging/raw/)
Flight Schedule CSV Drop Inbox          ──┘         │
                                                   ▼
                                       RabbitMQ (batches.raw)
                                                   │
                                    ┌──────────────┼──────────────┐
                                    ▼              ▼              ▼
                                 Worker 1       Worker 2       Worker 3 ... (4 Replicas)
                                    │              │              │
                                    └──────────────┬──────────────┘
                                                   │ (Clean, Haversine, Crosswinds, Upsert)
                                                   ▼
                                             PostgreSQL 16 (flight_telemetry & batches)
                                                   │
                                                   ▼
                                              Redis Pub/Sub (events:flight_telemetry)
                                                   │
                                                   ▼
                                            FastAPI Server (WebSockets: /ws/live)
                                                   │
                                                   ▼
                                        Browser Radar UI (Nginx :8080)
```

---

## 3. Official Viva Test Execution Guide

During the Viva evaluation, run these exact test procedures to demonstrate all 5 architectural qualities:

### Viva Test 1: Scaling Proof
> *"Queue 50 batches. Process with 1 worker, then 4. Show the throughput difference."*

1. Scale worker tier down to 1 worker:
   ```bash
   docker compose up -d --scale worker=1
   ```
2. Queue 50 batches into RabbitMQ:
   ```bash
   python scripts/burst_batches.py --count 50
   ```
3. Open Grafana at [http://localhost:3000](http://localhost:3000). Show that **Queue depth** climbs to 50 and processing throughput is moderate.
4. Scale workers up to 4:
   ```bash
   docker compose up -d --scale worker=4
   ```
5. **Examiner takeaway:** Show that throughput (**Batches / min**) jumps 4x and the queue rapidly drains to 0.

---

### Viva Test 2: Fault Tolerance Proof
> *"Stop a worker container mid-batch. Its message returns to the queue and another worker finishes it."*

1. Ensure 4 workers are running:
   ```bash
   docker compose up -d --scale worker=4
   ```
2. Trigger a batch burst:
   ```bash
   python scripts/burst_batches.py --count 10
   ```
3. Immediately kill a worker container while it is processing:
   ```bash
   docker compose stop aeropulse-worker-1
   # (or use: docker compose kill worker)
   ```
4. **Examiner takeaway:** RabbitMQ detects the abrupt TCP termination. The unacknowledged message is automatically returned to the `Ready` state and picked up by `worker-2` without data loss.

---

### Viva Test 3: Idempotency Proof
> *"Replay a staged batch. The row count in the database does not change (unique key + upsert)."*

1. Execute the automated idempotency verification script:
   ```bash
   python scripts/replay_batch.py
   ```
2. **Examiner takeaway:** The script queries `SELECT COUNT(*) FROM flight_telemetry` before, inserts the batch, replays the exact same batch, and confirms the row count does not increase (`initial_count == final_count`).

---

### Viva Test 4: Decoupling Proof
> *"Stop the database. Ingestion keeps staging and queueing; workers catch up when it returns."*

1. Stop PostgreSQL:
   ```bash
   docker compose stop postgres
   ```
2. Trigger manual ingestion or wait for the 1-minute cron tick:
   ```bash
   docker compose exec ingestor python -c "from services.ingestor.main import IngestorService; IngestorService().run_cycle()"
   ```
3. Check RabbitMQ UI or staging folder: Ingestion ran cleanly, saved raw files, and published messages to `batches.raw`. Ingestor did **not** crash because it has zero dependency on PostgreSQL.
4. Restart PostgreSQL:
   ```bash
   docker compose start postgres
   ```
5. **Examiner takeaway:** Workers reconnect automatically and drain the accumulated queue into the database.

---

### Viva Test 5: Observability & Alerts Proof
> *"Grafana shows workers up, queue depth, throughput and failures, and an alert fires when the queue backs up."*

1. Burst 50 batches:
   ```bash
   python scripts/burst_batches.py --count 50
   ```
2. Open Grafana [http://localhost:3000](http://localhost:3000):
   * **Queue depth** panel spikes above 20.
   * **Alert rules** panel shows `QueueBacklog` firing in RED.
3. Test Dead-Letter Queue (DLQ):
   ```bash
   python scripts/inject_bad_batch.py
   ```
4. Worker retries the corrupt file 3 times, then moves it to `batches.dlq`.
5. **Dead-letter** tile in Grafana increments to 1, and `DeadLetterGrowing` alert fires.

---

## 4. Key Viva Questions & Answers

* **Q: Why prefetch=1?**  
  *A:* By default, RabbitMQ sends round-robin messages without waiting for acks. Setting `prefetch_count=1` enforces fair dispatch so faster workers handle more batches, and if a worker crashes, only 1 unacked message needs requeuing.
* **Q: How is idempotency enforced?**  
  *A:* PostgreSQL table `flight_telemetry` has a composite constraint `UNIQUE (icao24, recorded_at)`. All writes use `INSERT ... ON CONFLICT (...) DO UPDATE`.
* **Q: Why does Ingestor use Pushgateway instead of direct Prometheus scraping?**  
  *A:* The Ingestor runs as an ephemeral cron job that completes in seconds and terminates. Prometheus scrapes every 5s/15s, which would miss short-lived jobs. Pushgateway preserves ephemeral metrics.
* **Q: What is the Landing Hazard Index?**  
  *A:* A composite mathematical calculation combining runway perpendicular crosswind components ($V_{\text{wind}} \cdot |\sin(\theta_{\text{wind}} - \theta_{\text{runway}})|$), airport visibility, and aircraft descent rate into a 0–100 operational safety score.
