// AeroPulse Live Airspace Radar & Operations Dashboard

const HUBS = {
    KJFK: { name: "New York JFK", lat: 40.6413, lon: -73.7781, runway: 44, color: "#38bdf8" },
    EGLL: { name: "London Heathrow", lat: 51.4700, lon: -0.4543, runway: 270, color: "#22c55e" },
    OMDB: { name: "Dubai Intl", lat: 25.2532, lon: 55.3657, runway: 120, color: "#eab308" },
    EDDF: { name: "Frankfurt Main", lat: 50.0379, lon: 8.5622, runway: 70, color: "#a855f7" }
};

const GAUGE_CIRCUMFERENCE = 144.5; // SVG semicircle arc length
const MAX_CHART_POINTS = 30;
const WS_PING_INTERVAL_MS = 25000;
const WS_WATCHDOG_TIMEOUT_MS = 60000;
const WS_RECONNECT_BASE_MS = 2000;
const WS_RECONNECT_MAX_MS = 15000;
const FALLBACK_POLL_INTERVAL_MS = 65000;
const STALE_LIVE_THRESHOLD_MS = 80000;
const MAX_RADAR_BLIPS = 60; // Keep radar crisp in dense hubs (emergencies + closest airborne first)

let ws = null;
let wsConnectedOnce = false;
let wsReconnectTimer = null;
let wsReconnectAttempt = 0;
let wsPingTimer = null;
let wsLastActivityTs = 0;
let lastLiveBatchTs = 0;
let lastBatchIsoMs = 0;
let fallbackPollTimer = null;
let isFetchingInitial = false;

let eventCount = 0;
let allFlights = [];
let selectedAirportFilter = null;
let selectedPhaseFilter = "ALL";
let searchQuery = "";
let radarCenterHub = "KJFK";
let radarRangeKm = 200;
let selectedFlightIcao = null;
let hoveredFlightIcao = null;
let dismissedEmergencyKey = null;
let hazardChart = null;
let radarTargets = []; // Cached screen coordinates for hover/click hit-testing
let sweepAngle = 0;
let seenAlerts = new Set();

// DOM References
const wsStatus = document.getElementById("ws-status");
const eventCounterEl = document.getElementById("event-counter");
const lastUpdateEl = document.getElementById("last-update");
const alertBanner = document.getElementById("alert-banner");
const alertTitle = document.getElementById("alert-title");
const alertDetail = document.getElementById("alert-detail");
const flightsTbody = document.getElementById("flights-tbody");
const visibleCountLabel = document.getElementById("visible-count-label");
const radarCanvas = document.getElementById("radarCanvas");
const radarTooltip = document.getElementById("radar-tooltip");
const radarCenterLabel = document.getElementById("radar-center-label");
const btnClearHub = document.getElementById("btn-clear-hub");

// --- Utility: Deduplicate & Distance ---
function dedupeFlights(flights) {
    const map = new Map();
    flights.forEach(f => {
        if (!f || !f.icao24) return;
        const key = String(f.icao24).trim().toLowerCase();
        const prev = map.get(key);
        if (!prev) {
            map.set(key, f);
            return;
        }
        const prevTs = prev.recorded_at ? Date.parse(prev.recorded_at) : 0;
        const curTs = f.recorded_at ? Date.parse(f.recorded_at) : 0;
        if (curTs >= prevTs) {
            map.set(key, f);
        }
    });
    return Array.from(map.values());
}

function haversineKm(lat1, lon1, lat2, lon2) {
    const toRad = (deg) => (deg * Math.PI) / 180;
    const dLat = toRad(lat2 - lat1);
    const dLon = toRad(lon2 - lon1);
    const a =
        Math.sin(dLat / 2) * Math.sin(dLat / 2) +
        Math.cos(toRad(lat1)) * Math.cos(toRad(lat2)) * Math.sin(dLon / 2) * Math.sin(dLon / 2);
    return 6371 * 2 * Math.atan2(Math.sqrt(a), Math.sqrt(1 - a));
}

// --- 1. Chart.js Hazard Timeline ---
function initHazardChart() {
    if (typeof Chart === "undefined") return;
    const canvas = document.getElementById("hazardChart");
    if (!canvas) return;
    const ctx = canvas.getContext("2d");

    hazardChart = new Chart(ctx, {
        type: "line",
        data: {
            labels: [],
            datasets: [
                ...Object.entries(HUBS).map(([code, hub]) => ({
                    label: code,
                    data: [],
                    borderColor: hub.color,
                    backgroundColor: "transparent",
                    tension: 0.35,
                    borderWidth: 2,
                    pointRadius: 2.5,
                    spanGaps: true
                })),
                {
                    label: "Severe (70)",
                    data: [],
                    borderColor: "rgba(239, 68, 68, 0.7)",
                    borderDash: [5, 5],
                    borderWidth: 1.5,
                    pointRadius: 0,
                    fill: false
                }
            ]
        },
        options: {
            responsive: true,
            maintainAspectRatio: false,
            animation: { duration: 250 },
            plugins: {
                legend: {
                    labels: { color: "#94a3b8", font: { size: 11, family: "JetBrains Mono" } }
                }
            },
            scales: {
                x: {
                    grid: { color: "rgba(30, 41, 59, 0.6)" },
                    ticks: { color: "#64748b", maxTicksLimit: 8, font: { size: 10 } }
                },
                y: {
                    min: 0,
                    max: 100,
                    grid: { color: "rgba(30, 41, 59, 0.6)" },
                    ticks: { color: "#64748b", font: { size: 10 } }
                }
            }
        }
    });
}

function pushChartSnapshot(timestamp, aptSummary) {
    if (!hazardChart) return;
    const timeLabel = timestamp
        ? new Date(timestamp).toISOString().substring(11, 19)
        : new Date().toISOString().substring(11, 19);

    hazardChart.data.labels.push(timeLabel);
    const hubCodes = Object.keys(HUBS);
    hubCodes.forEach((code, idx) => {
        const val = aptSummary[code] && aptSummary[code].count > 0 ? aptSummary[code].maxHz : null;
        hazardChart.data.datasets[idx].data.push(val);
    });
    hazardChart.data.datasets[hubCodes.length].data.push(70);

    if (hazardChart.data.labels.length > MAX_CHART_POINTS) {
        hazardChart.data.labels.shift();
        hazardChart.data.datasets.forEach(ds => ds.data.shift());
    }
    hazardChart.update("none");
}

// --- 2. Resilient WebSocket Live Stream ---
function setWsStatus(stateClass, label) {
    wsStatus.classList.toggle("connected", stateClass === "connected");
    wsStatus.innerHTML = `<span class="indicator"></span> ${label}`;
}

function stopWsHeartbeat() {
    if (wsPingTimer) {
        clearInterval(wsPingTimer);
        wsPingTimer = null;
    }
}

function startWsHeartbeat(socket) {
    stopWsHeartbeat();
    wsPingTimer = setInterval(() => {
        if (ws !== socket || socket.readyState !== WebSocket.OPEN) {
            stopWsHeartbeat();
            return;
        }
        if (Date.now() - wsLastActivityTs > WS_WATCHDOG_TIMEOUT_MS) {
            console.warn("WebSocket watchdog timeout; reconnecting...");
            socket.close();
            return;
        }
        try {
            socket.send("ping");
        } catch (e) {
            socket.close();
        }
    }, WS_PING_INTERVAL_MS);
}

function scheduleReconnect() {
    if (wsReconnectTimer) return;
    const delay = Math.min(WS_RECONNECT_MAX_MS, WS_RECONNECT_BASE_MS * Math.pow(2, wsReconnectAttempt));
    wsReconnectAttempt++;
    wsReconnectTimer = setTimeout(() => {
        wsReconnectTimer = null;
        connectWebSocket();
    }, delay);
}

function connectWebSocket() {
    if (ws && (ws.readyState === WebSocket.OPEN || ws.readyState === WebSocket.CONNECTING)) {
        return;
    }
    if (wsReconnectTimer) {
        clearTimeout(wsReconnectTimer);
        wsReconnectTimer = null;
    }

    const protocol = window.location.protocol === "https:" ? "wss:" : "ws:";
    const wsUrl = `${protocol}//${window.location.host}/ws/live`;
    const socket = new WebSocket(wsUrl);
    ws = socket;

    socket.onopen = () => {
        if (ws !== socket) return;
        wsReconnectAttempt = 0;
        wsLastActivityTs = Date.now();
        setWsStatus("connected", "LIVE STREAM");
        startWsHeartbeat(socket);

        // Sync missed snapshots when recovering from a dropped connection
        if (wsConnectedOnce) {
            fetchInitialData();
        }
        wsConnectedOnce = true;
    };

    socket.onmessage = (event) => {
        if (ws !== socket) return;
        wsLastActivityTs = Date.now();
        try {
            const data = JSON.parse(event.data);
            if (!data || data.type === "pong") {
                return;
            }
            eventCount++;
            eventCounterEl.innerText = eventCount;
            lastLiveBatchTs = Date.now();
            handleIncomingBatch(data, true);
        } catch (e) {
            console.error("Failed to parse WebSocket message", e);
        }
    };

    socket.onclose = () => {
        if (ws !== socket) return;
        stopWsHeartbeat();
        ws = null;
        setWsStatus("reconnecting", "RECONNECTING");
        scheduleReconnect();
    };

    socket.onerror = () => {
        if (ws !== socket) return;
        try {
            socket.close();
        } catch (e) {
            // handled by onclose
        }
    };
}

function startFallbackPoller() {
    if (fallbackPollTimer) return;
    fallbackPollTimer = setInterval(() => {
        const wsOpen = ws && ws.readyState === WebSocket.OPEN;
        const staleLive = Date.now() - lastLiveBatchTs > STALE_LIVE_THRESHOLD_MS;
        if (!wsOpen || staleLive) {
            fetchInitialData();
        }
    }, FALLBACK_POLL_INTERVAL_MS);
}

// --- 3. Batch Processing & UI State Sync ---
function handleIncomingBatch(data, isLiveEvent = false) {
    const incomingMs = data.timestamp ? Date.parse(data.timestamp) : NaN;
    if (!isNaN(incomingMs)) {
        // Ignore out-of-order older backlog frames so charts/UI never jump backward
        if (isLiveEvent && lastBatchIsoMs > 0 && incomingMs < lastBatchIsoMs - 5000) {
            return;
        }
        lastBatchIsoMs = Math.max(lastBatchIsoMs, incomingMs);
        lastUpdateEl.innerText = new Date(incomingMs).toISOString().substring(11, 19) + " UTC";
    }

    const rawFlights = data.flights || [];
    if (rawFlights.length === 0) return;

    const flights = dedupeFlights(rawFlights);
    allFlights = flights;

    const aptSummary = computeAirportSummary(flights);
    updateAirportWidgets(aptSummary);
    updateKpiStrip(flights);
    pushChartSnapshot(data.timestamp, aptSummary);
    logAnomalies(flights, data.batch_id, isLiveEvent);
    renderFlightsTable();
    updateRadarHeader();
    refreshInspectorIfOpen();
}

function computeAirportSummary(flights) {
    const summary = {};
    Object.keys(HUBS).forEach(code => {
        summary[code] = { maxCw: 0, maxHz: 0, count: 0 };
    });

    flights.forEach(f => {
        const apt = f.airport;
        if (apt && summary[apt]) {
            summary[apt].count++;
            if ((f.crosswind_kts || 0) > summary[apt].maxCw) summary[apt].maxCw = f.crosswind_kts;
            if ((f.hazard_index || 0) > summary[apt].maxHz) summary[apt].maxHz = f.hazard_index;
        }
    });
    return summary;
}

function updateAirportWidgets(aptSummary) {
    Object.keys(HUBS).forEach(apt => {
        const stats = aptSummary[apt];
        const cwEl = document.getElementById(`cw-${apt}`);
        const hzEl = document.getElementById(`hz-${apt}`);
        const apEl = document.getElementById(`ap-${apt}`);
        const badgeEl = document.getElementById(`badge-${apt}`);
        const arcEl = document.getElementById(`gauge-arc-${apt}`);

        if (cwEl) cwEl.innerText = `${Number(stats.maxCw).toFixed(1)} kts`;
        if (hzEl) hzEl.innerText = `${Number(stats.maxHz).toFixed(1)}`;
        if (apEl) apEl.innerText = stats.count;

        const clampedHz = Math.min(Math.max(stats.maxHz, 0), 100);
        const offset = GAUGE_CIRCUMFERENCE - (clampedHz / 100) * GAUGE_CIRCUMFERENCE;
        const color = clampedHz >= 70 ? "#ef4444" : (clampedHz >= 35 ? "#eab308" : "#22c55e");

        if (arcEl) {
            arcEl.style.strokeDashoffset = offset;
            arcEl.style.stroke = color;
        }

        if (badgeEl) {
            if (clampedHz >= 70) {
                badgeEl.className = "badge severe";
                badgeEl.innerText = "SEVERE HAZARD";
            } else if (clampedHz >= 35) {
                badgeEl.className = "badge caution";
                badgeEl.innerText = "HIGH CROSSWIND";
            } else {
                badgeEl.className = "badge normal";
                badgeEl.innerText = "NORMAL";
            }
        }
    });
}

function updateKpiStrip(flights) {
    let emergencies = 0, climbing = 0, descending = 0, cruising = 0, hazardSum = 0;
    let firstEmergency = null;

    flights.forEach(f => {
        if (f.emergency) {
            emergencies++;
            if (!firstEmergency) firstEmergency = f;
        }
        if (f.phase === "CLIMBING") climbing++;
        else if (f.phase === "DESCENDING") descending++;
        else cruising++;
        hazardSum += Number(f.hazard_index || 0);
    });

    document.getElementById("count-total").innerText = flights.length;
    document.getElementById("count-emergencies").innerText = emergencies;
    document.getElementById("count-climbing").innerText = climbing;
    document.getElementById("count-descending").innerText = descending;
    document.getElementById("count-cruising").innerText = cruising;
    document.getElementById("avg-hazard").innerText = flights.length ? (hazardSum / flights.length).toFixed(1) : "0.0";

    if (firstEmergency) {
        const emKey = `${firstEmergency.icao24}-${firstEmergency.squawk || "HAZ"}-${firstEmergency.airport || ""}`;
        if (dismissedEmergencyKey !== emKey) {
            alertBanner.classList.remove("hidden");
            alertTitle.innerText = `CRITICAL AIRSPACE ALERT • ${firstEmergency.callsign || firstEmergency.icao24}`;
            alertDetail.innerText = `Squawk ${firstEmergency.squawk || "N/A"} | Hazard Index ${firstEmergency.hazard_index} near ${firstEmergency.airport || "En-route"} (${firstEmergency.crosswind_kts || 0} kts crosswind)`;
        }
    } else {
        dismissedEmergencyKey = null;
        alertBanner.classList.add("hidden");
    }
}

function logAnomalies(flights, batchId, isLiveEvent) {
    const container = document.getElementById("alerts-container");
    const empty = container.querySelector(".empty-alerts");
    let added = false;

    flights.forEach(f => {
        const isSquawkEmergency = ["7700", "7600", "7500"].includes(String(f.squawk));
        if (f.emergency || (f.hazard_index || 0) >= 60) {
            const key = `${f.icao24}-${f.squawk}-${Math.round((f.hazard_index || 0) / 5) * 5}`;
            if (seenAlerts.has(key)) return;
            seenAlerts.add(key);

            if (empty) empty.remove();
            added = true;

            const item = document.createElement("div");
            item.className = `alert-item ${f.emergency ? "severe" : ""}`;
            const timeStr = new Date().toISOString().substring(11, 19) + " UTC";
            const reason = isSquawkEmergency
                ? `SQUAWK ${f.squawk} EMERGENCY`
                : `HIGH LANDING HAZARD (${f.hazard_index}/100)`;

            item.innerHTML = `
                <div class="alert-time">${timeStr} • ${f.airport || "AIRSPACE"}</div>
                <div><strong>${f.callsign || f.icao24}</strong>: ${reason} — Crosswind ${f.crosswind_kts || 0} kts</div>
            `;
            container.prepend(item);
        }
    });

    if (isLiveEvent && batchId && !added) {
        if (empty) empty.remove();
        const item = document.createElement("div");
        item.className = "alert-item info";
        const timeStr = new Date().toISOString().substring(11, 19) + " UTC";
        item.innerHTML = `
            <div class="alert-time">${timeStr} • BATCH COMMITTED</div>
            <div>Processed <strong>${flights.length}</strong> airborne vectors (${batchId})</div>
        `;
        container.prepend(item);
    }

    if (seenAlerts.size > 200) {
        seenAlerts.clear();
    }

    while (container.children.length > 20) {
        container.removeChild(container.lastChild);
    }
}

// --- 4. Filtered Telemetry Table ---
function getFilteredFlights() {
    return allFlights.filter(f => {
        if (selectedAirportFilter && f.airport !== selectedAirportFilter) return false;
        if (selectedPhaseFilter === "EMERGENCY" && !f.emergency) return false;
        if (["CLIMBING", "DESCENDING", "CRUISING"].includes(selectedPhaseFilter) && f.phase !== selectedPhaseFilter) return false;
        if (searchQuery) {
            const hay = `${f.icao24} ${f.callsign || ""} ${f.country || ""} ${f.airport || ""} ${f.squawk || ""}`.toLowerCase();
            if (!hay.includes(searchQuery)) return false;
        }
        return true;
    });
}

function renderFlightsTable() {
    const filtered = getFilteredFlights();
    visibleCountLabel.innerText = `${filtered.length} OF ${allFlights.length} FLIGHTS`;

    if (filtered.length === 0) {
        flightsTbody.innerHTML = `<tr><td colspan="12" class="loading-row">No flights match the active filters.</td></tr>`;
        return;
    }

    flightsTbody.innerHTML = "";
    const frag = document.createDocumentFragment();
    filtered.forEach(f => {
        const row = document.createElement("tr");
        if (f.emergency) row.classList.add("emergency-row");
        if (selectedFlightIcao === f.icao24) row.classList.add("selected-row");

        const phase = f.phase || "CRUISING";
        const phaseClass = `phase-${phase.toLowerCase()}`;
        const hz = Number(f.hazard_index || 0);
        const hazardClass = hz >= 70 ? "danger" : (hz >= 35 ? "descending" : "climbing");
        const altPct = Math.min(100, Math.max(4, Math.round(((f.altitude || 0) / 12000) * 100)));
        const isEmergSquawk = ["7700", "7600", "7500"].includes(String(f.squawk));

        row.innerHTML = `
            <td><strong>${f.icao24}</strong></td>
            <td><strong>${f.callsign || "UNKNOWN"}</strong></td>
            <td>${f.country || "N/A"}</td>
            <td>
                <div class="alt-bar-wrap">
                    <span>${f.altitude != null ? Math.round(f.altitude) + "m" : "-"}</span>
                    <div class="alt-bar"><span style="width:${altPct}%"></span></div>
                </div>
            </td>
            <td>${f.velocity != null ? Number(f.velocity).toFixed(1) + " m/s" : "-"}</td>
            <td>${f.true_track != null ? Math.round(f.true_track) + "°" : "-"}</td>
            <td>${f.vertical_rate != null ? (f.vertical_rate > 0 ? "+" : "") + Number(f.vertical_rate).toFixed(1) : "-"}</td>
            <td><span class="tag-phase ${phaseClass}">${phase}</span></td>
            <td>${f.airport || "-"} <span class="muted">(${f.distance_km != null ? f.distance_km + "km" : "-"})</span></td>
            <td>${f.crosswind_kts != null ? f.crosswind_kts + " kts" : "-"}</td>
            <td class="${hazardClass}"><strong>${hz.toFixed(1)}</strong></td>
            <td><span class="squawk-pill ${isEmergSquawk ? "emergency" : ""}">${f.squawk || "1200"}</span></td>
        `;

        row.addEventListener("click", () => selectFlight(f));
        frag.appendChild(row);
    });
    flightsTbody.appendChild(frag);
}

// --- 5. Flight Inspector ---
function selectFlight(f) {
    selectedFlightIcao = f.icao24;
    if (f.airport && HUBS[f.airport]) {
        setRadarHub(f.airport);
    }
    const inspector = document.getElementById("flight-inspector");
    inspector.classList.remove("hidden");

    const phase = f.phase || "CRUISING";
    const phaseBadge = document.getElementById("insp-phase");
    phaseBadge.innerText = phase;
    phaseBadge.className = `tag-phase phase-${phase.toLowerCase()}`;

    document.getElementById("insp-callsign").innerText = f.callsign || "UNKNOWN";
    document.getElementById("insp-icao").innerText = `ICAO24: ${f.icao24}`;
    document.getElementById("insp-country").innerText = f.country || "Unknown";
    document.getElementById("insp-alt").innerText = f.altitude != null ? `${Math.round(f.altitude)} m` : "--";
    document.getElementById("insp-vel").innerText = f.velocity != null ? `${Number(f.velocity).toFixed(1)} m/s` : "--";
    document.getElementById("insp-hdg").innerText = f.true_track != null ? `${Math.round(f.true_track)}°` : "--";
    document.getElementById("insp-vs").innerText = f.vertical_rate != null ? `${f.vertical_rate} m/s` : "--";
    document.getElementById("insp-coords").innerText = (f.lat != null && f.lon != null)
        ? `${Number(f.lat).toFixed(3)}, ${Number(f.lon).toFixed(3)}`
        : "N/A";
    document.getElementById("insp-apt").innerText = f.airport ? `${f.airport} (${f.distance_km ?? "?"} km)` : "En-route";
    document.getElementById("insp-cw").innerText = `${f.crosswind_kts ?? 0} kts`;
    document.getElementById("insp-hz").innerText = `${f.hazard_index ?? 0} / 100`;
    document.getElementById("insp-squawk").innerText = f.squawk || "1200";

    renderFlightsTable();
}

function refreshInspectorIfOpen() {
    if (!selectedFlightIcao) return;
    const match = allFlights.find(f => f.icao24 === selectedFlightIcao);
    if (match) selectFlight(match);
}

// --- 6. Animated PPI Airspace Radar Canvas ---
function getRadarFlights() {
    const hub = HUBS[radarCenterHub];
    const inRange = [];

    allFlights.forEach(f => {
        if (f.lat != null && f.lon != null) {
            const distKm = haversineKm(hub.lat, hub.lon, f.lat, f.lon);
            if (distKm <= radarRangeKm) {
                inRange.push({ flight: f, distKm });
            }
        } else if (f.airport === radarCenterHub) {
            inRange.push({ flight: f, distKm: f.distance_km ?? radarRangeKm * 0.5 });
        }
    });

    // Prioritize emergencies, selected flight, then closest airborne aircraft
    inRange.sort((a, b) => {
        const aSel = a.flight.icao24 === selectedFlightIcao ? 1 : 0;
        const bSel = b.flight.icao24 === selectedFlightIcao ? 1 : 0;
        if (aSel !== bSel) return bSel - aSel;
        const aEm = a.flight.emergency ? 1 : 0;
        const bEm = b.flight.emergency ? 1 : 0;
        if (aEm !== bEm) return bEm - aEm;
        return a.distKm - b.distKm;
    });

    return {
        totalInRange: inRange.length,
        plotted: inRange.slice(0, MAX_RADAR_BLIPS)
    };
}

function updateRadarHeader() {
    const hub = HUBS[radarCenterHub];
    if (!hub || !radarCenterLabel) return;
    const { totalInRange, plotted } = getRadarFlights();
    const suffix = totalInRange > plotted.length
        ? `${plotted.length}/${totalInRange} SHOWN`
        : `${totalInRange} IN RANGE`;
    radarCenterLabel.innerText = `CENTER: ${radarCenterHub} • ${radarRangeKm} KM • ${suffix}`;
}

function projectToRadar(lat, lon, hub, cx, cy, maxR) {
    const dLatKm = (lat - hub.lat) * 111.32;
    const dLonKm = (lon - hub.lon) * 111.32 * Math.cos(hub.lat * Math.PI / 180);
    const distKm = Math.sqrt(dLatKm * dLatKm + dLonKm * dLonKm);
    const scale = maxR / radarRangeKm;
    const angle = Math.atan2(dLonKm, dLatKm); // North = 0
    return {
        x: cx + Math.sin(angle) * distKm * scale,
        y: cy - Math.cos(angle) * distKm * scale
    };
}

function rectsOverlap(a, b) {
    return !(a.x2 < b.x1 || a.x1 > b.x2 || a.y2 < b.y1 || a.y1 > b.y2);
}

function drawRadarFrame() {
    if (!radarCanvas) return;
    const ctx = radarCanvas.getContext("2d");
    const w = radarCanvas.width;
    const h = radarCanvas.height;
    const cx = w / 2;
    const cy = h / 2;
    const maxR = Math.min(cx, cy) - 24;

    ctx.clearRect(0, 0, w, h);

    // Concentric range rings
    const rings = [0.25, 0.5, 0.75, 1.0];
    ctx.strokeStyle = "rgba(34, 197, 94, 0.18)";
    ctx.lineWidth = 1;
    rings.forEach(frac => {
        ctx.beginPath();
        ctx.arc(cx, cy, maxR * frac, 0, Math.PI * 2);
        ctx.stroke();

        ctx.fillStyle = "rgba(148, 163, 184, 0.55)";
        ctx.font = "10px 'JetBrains Mono', monospace";
        ctx.fillText(`${Math.round(radarRangeKm * frac)}km`, cx + 4, cy - maxR * frac + 11);
    });

    // Crosshairs & cardinal points
    ctx.strokeStyle = "rgba(34, 197, 94, 0.14)";
    ctx.beginPath();
    ctx.moveTo(cx - maxR, cy); ctx.lineTo(cx + maxR, cy);
    ctx.moveTo(cx, cy - maxR); ctx.lineTo(cx, cy + maxR);
    ctx.stroke();

    ctx.fillStyle = "rgba(56, 189, 248, 0.7)";
    ctx.font = "bold 11px 'JetBrains Mono', monospace";
    ctx.fillText("N", cx - 4, cy - maxR - 7);
    ctx.fillText("S", cx - 4, cy + maxR + 15);
    ctx.fillText("E", cx + maxR + 6, cy + 4);
    ctx.fillText("W", cx - maxR - 16, cy + 4);

    // Sweeping radar beam
    sweepAngle = (sweepAngle + 0.022) % (Math.PI * 2);
    ctx.save();
    ctx.translate(cx, cy);
    ctx.rotate(sweepAngle);
    const beamGrad = ctx.createLinearGradient(0, 0, maxR, 0);
    beamGrad.addColorStop(0, "rgba(34, 197, 94, 0.35)");
    beamGrad.addColorStop(1, "rgba(34, 197, 94, 0.04)");
    ctx.fillStyle = beamGrad;
    ctx.beginPath();
    ctx.moveTo(0, 0);
    ctx.arc(0, 0, maxR, -0.45, 0);
    ctx.closePath();
    ctx.fill();

    ctx.strokeStyle = "rgba(74, 222, 128, 0.75)";
    ctx.lineWidth = 1.5;
    ctx.beginPath();
    ctx.moveTo(0, 0);
    ctx.lineTo(maxR, 0);
    ctx.stroke();
    ctx.restore();

    // Hub airport runway marker at center
    const hub = HUBS[radarCenterHub];
    ctx.save();
    ctx.translate(cx, cy);
    ctx.rotate(((hub.runway || 0) * Math.PI) / 180);
    ctx.strokeStyle = "#38bdf8";
    ctx.lineWidth = 3;
    ctx.beginPath();
    ctx.moveTo(0, -10);
    ctx.lineTo(0, 10);
    ctx.stroke();
    ctx.restore();

    ctx.fillStyle = "#e2e8f0";
    ctx.font = "bold 11px 'JetBrains Mono', monospace";
    ctx.fillText(radarCenterHub, cx + 10, cy - 8);

    // Plot only aircraft inside active range with label collision avoidance
    const { plotted } = getRadarFlights();
    const placedLabels = [{ x1: cx + 6, y1: cy - 20, x2: cx + 48, y2: cy - 4 }];
    radarTargets = [];

    plotted.forEach(({ flight: f }, idx) => {
        let pos;
        if (f.lat != null && f.lon != null) {
            pos = projectToRadar(f.lat, f.lon, hub, cx, cy, maxR);
        } else {
            const fallbackAngle = (idx * 2.1) % (Math.PI * 2);
            const fallbackR = maxR * (0.28 + ((idx % 5) * 0.12));
            pos = { x: cx + Math.cos(fallbackAngle) * fallbackR, y: cy + Math.sin(fallbackAngle) * fallbackR };
        }

        const color = f.emergency
            ? "#ef4444"
            : (f.phase === "CLIMBING" ? "#22c55e" : (f.phase === "DESCENDING" ? "#eab308" : "#38bdf8"));

        const isSelected = selectedFlightIcao === f.icao24;
        const isHovered = hoveredFlightIcao === f.icao24;
        const isPriority = isSelected || isHovered || f.emergency;

        // Selection / emergency ring
        if (isPriority) {
            ctx.strokeStyle = color;
            ctx.lineWidth = 1.4;
            ctx.beginPath();
            ctx.arc(pos.x, pos.y, isSelected || isHovered ? 11 : 9, 0, Math.PI * 2);
            ctx.stroke();
        }

        // Directional aircraft chevron
        ctx.save();
        ctx.translate(pos.x, pos.y);
        ctx.rotate((((f.true_track || 0)) * Math.PI) / 180);
        ctx.fillStyle = color;
        ctx.beginPath();
        ctx.moveTo(0, -6);
        ctx.lineTo(4.5, 5);
        ctx.lineTo(0, 2.5);
        ctx.lineTo(-4.5, 5);
        ctx.closePath();
        ctx.fill();
        ctx.restore();

        // Non-overlapping callsign labels (always show for selected/hovered/emergency)
        const label = f.callsign || f.icao24;
        ctx.font = isPriority ? "bold 10px 'JetBrains Mono', monospace" : "10px 'JetBrains Mono', monospace";
        const labelW = ctx.measureText(label).width;
        const box = {
            x1: pos.x + 7,
            y1: pos.y - 8,
            x2: pos.x + 9 + labelW,
            y2: pos.y + 5
        };

        const overlaps = !isPriority && placedLabels.some(existing => rectsOverlap(box, existing));
        if (!overlaps) {
            ctx.fillStyle = isPriority ? "#ffffff" : "rgba(226, 232, 240, 0.85)";
            ctx.fillText(label, pos.x + 8, pos.y + 3);
            placedLabels.push(box);
        }

        radarTargets.push({ x: pos.x, y: pos.y, flight: f });
    });

    requestAnimationFrame(drawRadarFrame);
}

function setRadarHub(hubCode) {
    if (!HUBS[hubCode]) return;
    radarCenterHub = hubCode;
    document.querySelectorAll(".hub-tab").forEach(btn => {
        btn.classList.toggle("active", btn.dataset.hub === hubCode);
    });
    updateRadarHeader();
}

function setRadarRange(rangeKm) {
    radarRangeKm = rangeKm;
    document.querySelectorAll(".range-tab").forEach(btn => {
        btn.classList.toggle("active", Number(btn.dataset.range) === rangeKm);
    });
    updateRadarHeader();
}

// --- 7. Interactive Listeners ---
function bindUiEvents() {
    // Airport card click -> filter table & focus radar
    document.querySelectorAll(".airport-card").forEach(card => {
        card.addEventListener("click", () => {
            const apt = card.dataset.airport;
            if (selectedAirportFilter === apt) {
                selectedAirportFilter = null;
                btnClearHub.classList.add("hidden");
            } else {
                selectedAirportFilter = apt;
                btnClearHub.classList.remove("hidden");
                setRadarHub(apt);
            }
            document.querySelectorAll(".airport-card").forEach(c => {
                c.classList.toggle("active-filter", c.dataset.airport === selectedAirportFilter);
            });
            renderFlightsTable();
        });
    });

    btnClearHub.addEventListener("click", () => {
        selectedAirportFilter = null;
        btnClearHub.classList.add("hidden");
        document.querySelectorAll(".airport-card").forEach(c => c.classList.remove("active-filter"));
        renderFlightsTable();
    });

    // Radar hub & range tabs
    document.querySelectorAll(".hub-tab").forEach(btn => {
        btn.addEventListener("click", () => setRadarHub(btn.dataset.hub));
    });
    document.querySelectorAll(".range-tab").forEach(btn => {
        btn.addEventListener("click", () => setRadarRange(Number(btn.dataset.range)));
    });

    // Radar canvas hover & click
    radarCanvas.addEventListener("mousemove", (e) => {
        const rect = radarCanvas.getBoundingClientRect();
        const scaleX = radarCanvas.width / rect.width;
        const scaleY = radarCanvas.height / rect.height;
        const mx = (e.clientX - rect.left) * scaleX;
        const my = (e.clientY - rect.top) * scaleY;

        const hit = radarTargets.find(t => Math.hypot(t.x - mx, t.y - my) < 13);
        if (hit) {
            const f = hit.flight;
            hoveredFlightIcao = f.icao24;
            radarTooltip.classList.remove("hidden");
            radarTooltip.style.left = `${e.clientX - rect.left + 12}px`;
            radarTooltip.style.top = `${e.clientY - rect.top - 10}px`;
            radarTooltip.innerHTML = `<strong>${f.callsign || f.icao24}</strong> • ${Math.round(f.altitude || 0)}m • ${f.phase}<br/>Hazard: ${f.hazard_index ?? 0} | Squawk: ${f.squawk || "1200"}`;
        } else {
            hoveredFlightIcao = null;
            radarTooltip.classList.add("hidden");
        }
    });

    radarCanvas.addEventListener("mouseleave", () => {
        hoveredFlightIcao = null;
        radarTooltip.classList.add("hidden");
    });

    radarCanvas.addEventListener("click", (e) => {
        const rect = radarCanvas.getBoundingClientRect();
        const scaleX = radarCanvas.width / rect.width;
        const scaleY = radarCanvas.height / rect.height;
        const mx = (e.clientX - rect.left) * scaleX;
        const my = (e.clientY - rect.top) * scaleY;

        const hit = radarTargets.find(t => Math.hypot(t.x - mx, t.y - my) < 15);
        if (hit) selectFlight(hit.flight);
    });

    // Search & Phase filter buttons
    document.getElementById("search-input").addEventListener("input", (e) => {
        searchQuery = e.target.value.trim().toLowerCase();
        renderFlightsTable();
    });

    document.querySelectorAll(".filter-btn").forEach(btn => {
        btn.addEventListener("click", () => {
            selectedPhaseFilter = btn.dataset.phase;
            document.querySelectorAll(".filter-btn").forEach(b => b.classList.remove("active"));
            btn.classList.add("active");
            renderFlightsTable();
        });
    });

    document.getElementById("btn-close-inspector").addEventListener("click", () => {
        selectedFlightIcao = null;
        document.getElementById("flight-inspector").classList.add("hidden");
        renderFlightsTable();
    });

    document.getElementById("btn-dismiss-alert").addEventListener("click", () => {
        const firstEmergency = allFlights.find(f => f.emergency);
        if (firstEmergency) {
            dismissedEmergencyKey = `${firstEmergency.icao24}-${firstEmergency.squawk || "HAZ"}-${firstEmergency.airport || ""}`;
        }
        alertBanner.classList.add("hidden");
    });

    // Batch Ledger Modal
    const modal = document.getElementById("batch-modal");
    document.getElementById("btn-batch-ledger").addEventListener("click", async () => {
        modal.classList.remove("hidden");
        await loadBatchLedger();
    });
    document.getElementById("btn-close-modal").addEventListener("click", () => modal.classList.add("hidden"));
    modal.addEventListener("click", (e) => {
        if (e.target === modal) modal.classList.add("hidden");
    });

    // Auto-recover live updates when tab wakes up or network returns
    document.addEventListener("visibilitychange", () => {
        if (document.visibilityState === "visible") {
            if (!ws || ws.readyState !== WebSocket.OPEN) {
                connectWebSocket();
            }
            fetchInitialData();
        }
    });
    window.addEventListener("online", () => {
        connectWebSocket();
        fetchInitialData();
    });
}

async function loadBatchLedger() {
    const tbody = document.getElementById("batches-tbody");
    tbody.innerHTML = `<tr><td colspan="5" class="loading-row">Fetching batch audit ledger...</td></tr>`;
    try {
        const res = await fetch("/api/flights/batches");
        if (!res.ok) throw new Error("Failed");
        const batches = await res.json();
        if (!batches.length) {
            tbody.innerHTML = `<tr><td colspan="5" class="loading-row">No batches committed yet.</td></tr>`;
            return;
        }
        tbody.innerHTML = batches.map(b => `
            <tr>
                <td><strong>${b.batch_id}</strong></td>
                <td>${b.source}</td>
                <td>${b.record_count}</td>
                <td><span class="tag-phase phase-climbing">${b.status}</span></td>
                <td>${b.processed_at ? new Date(b.processed_at).toISOString().replace("T", " ").substring(0, 19) + "Z" : "-"}</td>
            </tr>
        `).join("");
    } catch (e) {
        tbody.innerHTML = `<tr><td colspan="5" class="loading-row">Unable to load ledger from /api/flights/batches.</td></tr>`;
    }
}

// --- 8. Initial Bootstrap / Sync Fallback ---
async function fetchInitialData() {
    if (isFetchingInitial) return;
    isFetchingInitial = true;
    try {
        const res = await fetch("/api/flights/latest");
        if (res.ok) {
            const records = await res.json();
            if (records && records.length > 0) {
                handleIncomingBatch({
                    timestamp: records[0].recorded_at,
                    flights: records.map(r => ({
                        icao24: r.icao24,
                        callsign: r.callsign,
                        country: r.country,
                        lat: r.latitude,
                        lon: r.longitude,
                        altitude: r.altitude,
                        velocity: r.velocity,
                        true_track: r.true_track,
                        vertical_rate: r.vertical_rate,
                        phase: r.phase,
                        airport: r.nearest_airport,
                        distance_km: r.airport_distance_km,
                        crosswind_kts: r.runway_crosswind_kts,
                        hazard_index: r.landing_hazard_index,
                        squawk: r.squawk,
                        emergency: r.emergency_flag,
                        recorded_at: r.recorded_at
                    }))
                }, false);
            }
        }
    } catch (e) {
        console.warn("Initial REST fetch error", e);
    } finally {
        isFetchingInitial = false;
    }
}

window.addEventListener("DOMContentLoaded", () => {
    initHazardChart();
    bindUiEvents();
    updateRadarHeader();
    fetchInitialData();
    connectWebSocket();
    startFallbackPoller();
    requestAnimationFrame(drawRadarFrame);
});
