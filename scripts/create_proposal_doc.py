import os
import sys

def build_proposal_docx(output_path: str):
    import docx
    from docx import Document
    from docx.shared import Inches, Pt, RGBColor
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.enum.table import WD_TABLE_ALIGNMENT
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn

    doc = Document()

    # Set 0.75-inch margins for clean 2-page layout
    for section in doc.sections:
        section.top_margin = Inches(0.75)
        section.bottom_margin = Inches(0.75)
        section.left_margin = Inches(0.75)
        section.right_margin = Inches(0.75)

    # Color Palette: Deep Navy (#0F172A), Teal/Blue (#0284C7), Dark Slate (#334155)
    NAVY = RGBColor(15, 23, 42)
    TEAL = RGBColor(2, 132, 199)
    CHARCOAL = RGBColor(51, 65, 85)
    MUTED = RGBColor(100, 116, 139)

    # Helper for cell shading
    def set_cell_background(cell, hex_color):
        tcPr = cell._tc.get_or_add_tcPr()
        shd = OxmlElement('w:shd')
        shd.set(qn('w:val'), 'clear')
        shd.set(qn('w:color'), 'auto')
        shd.set(qn('w:fill'), hex_color)
        tcPr.append(shd)

    # 1. Document Title & Header
    title_p = doc.add_paragraph()
    title_p.paragraph_format.space_before = Pt(0)
    title_p.paragraph_format.space_after = Pt(2)
    title_run = title_p.add_run("PROJECT PROPOSAL: AEROPULSE")
    title_run.font.name = "Arial"
    title_run.font.size = Pt(17)
    title_run.font.bold = True
    title_run.font.color.rgb = NAVY

    sub_p = doc.add_paragraph()
    sub_p.paragraph_format.space_after = Pt(8)
    sub_run = sub_p.add_run("A Distributed, Event-Driven Real-Time Airspace Radar & Runway Meteorology Pipeline")
    sub_run.font.name = "Arial"
    sub_run.font.size = Pt(11)
    sub_run.font.italic = True
    sub_run.font.color.rgb = TEAL

    # Meta Table (Course, Student, Date)
    meta_table = doc.add_table(rows=1, cols=3)
    meta_table.alignment = WD_TABLE_ALIGNMENT.CENTER
    meta_table.autofit = False
    col_widths = [Inches(2.5), Inches(2.5), Inches(2.0)]
    for i, col in enumerate(meta_table.columns):
        col.width = col_widths[i]

    row_cells = meta_table.rows[0].cells
    fields = [
        ("Course:", "Distributed Systems / Cloud Data Eng."),
        ("Author:", "Student Project Candidate"),
        ("Architecture:", "10-Container Microservices")
    ]
    for i, (k, v) in enumerate(fields):
        p = row_cells[i].paragraphs[0]
        p.paragraph_format.space_after = Pt(2)
        r1 = p.add_run(k + " ")
        r1.bold = True
        r1.font.size = Pt(8.5)
        r1.font.color.rgb = MUTED
        r2 = p.add_run(v)
        r2.font.size = Pt(8.5)
        r2.font.color.rgb = CHARCOAL
        set_cell_background(row_cells[i], "F1F5F9")

    doc.add_paragraph().paragraph_format.space_after = Pt(4)

    # Helper for Section Headers
    def add_section_header(title):
        p = doc.add_paragraph()
        p.paragraph_format.space_before = Pt(8)
        p.paragraph_format.space_after = Pt(3)
        run = p.add_run(title)
        run.font.name = "Arial"
        run.font.size = Pt(11.5)
        run.font.bold = True
        run.font.color.rgb = NAVY
        return p

    # Helper for standard body paragraph
    def add_body_paragraph(text, space_after=4):
        p = doc.add_paragraph()
        p.paragraph_format.space_after = Pt(space_after)
        p.paragraph_format.line_spacing = 1.15
        run = p.add_run(text)
        run.font.name = "Arial"
        run.font.size = Pt(9.5)
        run.font.color.rgb = CHARCOAL
        return p

    # 2. Executive Summary & Problem Statement
    add_section_header("1. Executive Summary & Problem Motivation")
    add_body_paragraph(
        "Modern aviation telemetry demands sub-second, fault-tolerant data streaming to monitor high-density airspace corridors "
        "and alert traffic controllers to extreme runway weather hazards. Traditional batch processing architectures fail under "
        "burst conditions, lack horizontal scalability, and create catastrophic single points of failure when databases become unavailable. "
        "AeroPulse addresses these limitations by establishing a resilient, 100% production-grade distributed pipeline that ingests live "
        "aircraft transponder state vectors, cross-correlates flight approaches with real-time airport runway meteorological reports (METARs), "
        "and streams enriched flight health alerts over persistent WebSockets with zero data loss."
    )

    # 3. Multi-Source Live Data Ingestion
    add_section_header("2. Dual Live Public APIs & Local Staging Architecture")
    add_body_paragraph(
        "AeroPulse gathers real-time heterogeneous data from two completely open, unauthenticated public API sources, supplemented "
        "by a local file-drop staging mechanism for offline batch ingestion:"
    )

    api_table = doc.add_table(rows=4, cols=3)
    api_table.alignment = WD_TABLE_ALIGNMENT.CENTER
    api_table.autofit = False
    api_widths = [Inches(1.8), Inches(1.8), Inches(3.4)]
    for i, col in enumerate(api_table.columns):
        col.width = api_widths[i]

    headers = ["Data Source", "API Type / Protocol", "Captured Telemetry & Role"]
    for i, h in enumerate(headers):
        cell = api_table.rows[0].cells[i]
        p = cell.paragraphs[0]
        p.paragraph_format.space_after = Pt(2)
        r = p.add_run(h)
        r.bold = True
        r.font.size = Pt(9)
        r.font.color.rgb = RGBColor(255, 255, 255)
        set_cell_background(cell, "0F172A")

    rows_data = [
        ("OpenSky Network API", "Public REST API (states/all)", "Live aircraft transponder vectors: ICAO24, callsign, altitude, speed, vertical rate, squawk code, heading."),
        ("NOAA Aviation Weather (AWC)", "Official Gov REST API (METAR)", "Real-time runway weather: wind angle, speed, gust velocity, visibility, cloud ceiling, altimeter."),
        ("CSV Drop Inbox", "File System Volume (staging/inbox)", "Scheduled airline timetables and historical replay datasets for backtesting and batch audits.")
    ]
    for row_idx, rdata in enumerate(rows_data):
        for col_idx, text in enumerate(rdata):
            cell = api_table.rows[row_idx + 1].cells[col_idx]
            p = cell.paragraphs[0]
            p.paragraph_format.space_after = Pt(2)
            r = p.add_run(text)
            r.font.size = Pt(8.5)
            r.font.color.rgb = CHARCOAL
            if row_idx % 2 == 1:
                set_cell_background(cell, "F8FAFC")

    # 4. System Architecture & Topology
    add_section_header("3. System Architecture & 10-Container Topology")
    add_body_paragraph(
        "The system is organized into decoupled microservices deployed via Docker Compose with dedicated container networks and volumes:"
    )

    bullets = [
        ("Ingestor (Python 3.11):", " Ephemeral 60s cron job querying APIs, staging immutable raw payloads to disk, and publishing AMQP batch pointers. Completely decoupled from PostgreSQL."),
        ("RabbitMQ 3.13:", " AMQP message broker with topic exchange (batches.raw), prefetch_count=1 fair dispatch, and automatic dead-letter queue (batches.dlq)."),
        ("Worker Pool (Python Replicas):", " Competing consumers dynamically scalable (worker=1 to worker=4) performing schema validation, transformation, and idempotent upserts."),
        ("PostgreSQL 16 & Redis 7.2:", " PostgreSQL stores clean flight records with unique constraints; Redis Pub/Sub distributes sub-second events."),
        ("FastAPI & Live UI:", " ASGI gateway broadcasting events over WebSockets (/ws/live) to a cockpit radar dashboard served by Nginx."),
        ("Prometheus & Grafana:", " Prometheus scraping metrics and Pushgateway; Grafana displaying queue depth, worker throughput, and backlog alerts.")
    ]
    for b_title, b_desc in bullets:
        bp = doc.add_paragraph()
        bp.paragraph_format.left_indent = Inches(0.2)
        bp.paragraph_format.space_after = Pt(2)
        r_b = bp.add_run("• " + b_title)
        r_b.bold = True
        r_b.font.size = Pt(9)
        r_b.font.color.rgb = NAVY
        r_d = bp.add_run(b_desc)
        r_d.font.size = Pt(9)
        r_d.font.color.rgb = CHARCOAL

    # 5. Domain Mathematics & Transformations
    add_section_header("4. Domain Engineering & Analytical Transformations")
    add_body_paragraph(
        "Workers execute three rigorous domain calculations on every incoming batch before committing to the database:"
    )

    math_bullets = [
        ("Haversine Proximity:", " Determines great-circle distance between aircraft coordinates and international hub runways (KJFK, EGLL, OMDB, EDDF)."),
        ("Runway Crosswind Component (Trigonometric Vector):", " Resolves the perpendicular wind speed relative to runway heading: Crosswind = V_wind * |sin(θ_wind - θ_runway)|."),
        ("Landing Hazard Index (0 - 100):", " Weighted composite index combining crosswind severity, visibility degradation, and excessive vertical descent rate into Normal (0-34), Caution (35-69), or Severe (70-100) operational alerts."),
        ("Emergency Squawk Decoding:", " Real-time identification of standard aviation transponder emergency codes (7700 General Emergency, 7600 Radio Loss).")
    ]
    for m_title, m_desc in math_bullets:
        mp = doc.add_paragraph()
        mp.paragraph_format.left_indent = Inches(0.2)
        mp.paragraph_format.space_after = Pt(2)
        r_mb = mp.add_run("• " + m_title)
        r_mb.bold = True
        r_mb.font.size = Pt(9)
        r_mb.font.color.rgb = TEAL
        r_md = mp.add_run(m_desc)
        r_md.font.size = Pt(9)
        r_md.font.color.rgb = CHARCOAL

    # 6. The 5 Formal Viva Distributed Demonstrations
    add_section_header("5. Rigorous Distributed Systems Proofs (Viva Evaluation Matrix)")
    add_body_paragraph(
        "To ensure zero vulnerability during the evaluation, the project includes automated demonstration scripts for all 5 core properties:"
    )

    viva_table = doc.add_table(rows=6, cols=3)
    viva_table.alignment = WD_TABLE_ALIGNMENT.CENTER
    viva_table.autofit = False
    v_widths = [Inches(1.5), Inches(2.7), Inches(2.8)]
    for i, col in enumerate(viva_table.columns):
        col.width = v_widths[i]

    v_headers = ["Property", "Architectural Mechanism", "Viva Test Command & Verification"]
    for i, h in enumerate(v_headers):
        cell = viva_table.rows[0].cells[i]
        p = cell.paragraphs[0]
        p.paragraph_format.space_after = Pt(2)
        r = p.add_run(h)
        r.bold = True
        r.font.size = Pt(8.5)
        r.font.color.rgb = RGBColor(255, 255, 255)
        set_cell_background(cell, "0F172A")

    v_data = [
        ("1. Horizontal Scalability", "RabbitMQ competing consumers with prefetch_count=1 fair dispatch; dynamic Docker Compose scaling.", "python scripts/burst_batches.py --count 50. Throughput jumps 4x when scaling from 1 to 4 workers in Grafana."),
        ("2. Fault Tolerance", "AMQP manual basic_ack sent strictly after DB commit. Unacked messages auto-requeued on worker crash.", "docker compose stop worker-1 mid-batch. RabbitMQ reassigns batch to worker-2 with zero data loss."),
        ("3. Mathematical Idempotency", "Composite constraint UNIQUE (icao24, recorded_at) paired with PostgreSQL ON CONFLICT DO UPDATE.", "python scripts/replay_batch.py. Verifies initial_count == final_count in DB before and after replay."),
        ("4. Strict Decoupling", "Ingestor has zero database driver or connection. Only interacts with disk staging volume and RabbitMQ.", "docker compose stop postgres. Ingestor continues staging and queuing; workers flush queue when DB resumes."),
        ("5. Observability & DLQ", "Prometheus alert rules (QueueBacklog, DeadLetterGrowing); 3-retry dead-letter routing.", "python scripts/inject_bad_batch.py. Corrupt payload moves to batches.dlq after 3 tries; Grafana alert turns RED.")
    ]
    for row_idx, rdata in enumerate(v_data):
        for col_idx, text in enumerate(rdata):
            cell = viva_table.rows[row_idx + 1].cells[col_idx]
            p = cell.paragraphs[0]
            p.paragraph_format.space_after = Pt(2)
            r = p.add_run(text)
            r.font.size = Pt(8.0)
            r.font.color.rgb = CHARCOAL
            if row_idx % 2 == 1:
                set_cell_background(cell, "F8FAFC")

    # 7. Project Deliverables & Summary
    add_section_header("6. Expected Deliverables & Impact")
    add_body_paragraph(
        "The project will deliver: (1) A clean, modular codebase organized under microservices conventions; (2) A one-command deployment "
        "via docker compose up --build -d; (3) A live interactive cockpit UI displaying sub-second flight telemetry and runway crosswind alerts; "
        "(4) A pre-provisioned Grafana observability suite; and (5) An automated test harness mathematically proving all 5 distributed system qualities. "
        "AeroPulse demonstrates advanced distributed systems engineering applied to safety-critical global airspace monitoring."
    )

    # Save document
    doc.save(output_path)
    print(f"[SUCCESS] Proposal document created at: {output_path}")

if __name__ == "__main__":
    out = sys.argv[1] if len(sys.argv) > 1 else "AeroPulse_Project_Proposal.docx"
    build_proposal_docx(out)
