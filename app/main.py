import os
import time
import random
import asyncio
from datetime import datetime, timezone
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request, Response
from fastapi.responses import JSONResponse, PlainTextResponse
import uvicorn
from prometheus_client import (
    Counter, Histogram, Gauge,
    generate_latest, CONTENT_TYPE_LATEST,
    CollectorRegistry,
)

# ── env config ────────────────────────────────────────────────────────────────
MODE        = os.getenv("MODE", "stable")          # stable | canary
APP_VERSION = os.getenv("APP_VERSION", "1.0.0")
APP_PORT    = int(os.getenv("APP_PORT", "3000"))
START_TIME  = time.time()

# ── chaos state ───────────────────────────────────────────────────────────────
chaos_state: dict = {"mode": None}   # {"mode": "slow"|"error"|None, ...}

# ── prometheus metrics ────────────────────────────────────────────────────────
# Use a fresh registry to avoid duplicate errors on module reload
REGISTRY = CollectorRegistry()

REQUEST_COUNT = Counter(
    "http_requests_total",
    "Total HTTP requests",
    ["method", "path", "status_code"],
    registry=REGISTRY,
)

REQUEST_LATENCY = Histogram(
    "http_request_duration_seconds",
    "HTTP request latency",
    ["method", "path"],
    buckets=[0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1.0, 2.5, 5.0, 10.0],
    registry=REGISTRY,
)

UPTIME_GAUGE = Gauge(
    "app_uptime_seconds",
    "Seconds since application start",
    registry=REGISTRY,
)

MODE_GAUGE = Gauge(
    "app_mode",
    "Current deployment mode (0=stable, 1=canary)",
    registry=REGISTRY,
)

CHAOS_GAUGE = Gauge(
    "chaos_active",
    "Active chaos mode (0=none, 1=slow, 2=error)",
    registry=REGISTRY,
)


# ── app lifecycle ─────────────────────────────────────────────────────────────
@asynccontextmanager
async def lifespan(app: FastAPI):
    yield


app = FastAPI(title="SwiftDeploy Service", version=APP_VERSION, lifespan=lifespan)



# ── middleware: inject X-Mode header in canary ────────────────────────────────
@app.middleware("http")
async def mode_header_middleware(request: Request, call_next):
    response = await call_next(request)
    if MODE == "canary":
        response.headers["X-Mode"] = "canary"
    return response


# ── chaos middleware ───────────────────────────────────────────────────────────
@app.middleware("http")
async def chaos_middleware(request: Request, call_next):
    # only apply chaos in canary mode, and never on /healthz or /chaos itself
    path = request.url.path
    if MODE == "canary" and path not in ("/healthz", "/chaos", "/metrics"):
        c = chaos_state.get("mode")

        if c == "slow":
            duration = chaos_state.get("duration", 2)
            await asyncio.sleep(duration)

        elif c == "error":
            rate = chaos_state.get("rate", 0.5)
            if random.random() < rate:
                return JSONResponse(
                    status_code=500,
                    content={
                        "error": "Chaos-induced failure",
                        "mode": "error",
                        "rate": rate,
                    },
                )

    return await call_next(request)


    # ── middleware: metrics instrumentation ──────────────────────────────────────
@app.middleware("http")
async def metrics_middleware(request: Request, call_next):
    path = request.url.path
    method = request.method
    start = time.time()

    response = await call_next(request)

    duration = time.time() - start
    status = str(response.status_code)

    # record for all paths except /metrics itself to avoid self-referential noise
    if path != "/metrics":
        REQUEST_COUNT.labels(method=method, path=path, status_code=status).inc()
        REQUEST_LATENCY.labels(method=method, path=path).observe(duration)

    # keep gauges fresh on every request
    UPTIME_GAUGE.set(time.time() - START_TIME)
    MODE_GAUGE.set(1 if MODE == "canary" else 0)
    chaos_map = {"slow": 1, "error": 2}
    CHAOS_GAUGE.set(chaos_map.get(chaos_state.get("mode"), 0))

    return response


# ── routes ────────────────────────────────────────────────────────────────────
@app.get("/")
async def root():
    return {
        "message": f"Welcome to SwiftDeploy Service — running in {MODE} mode",
        "mode":    MODE,
        "version": APP_VERSION,
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }

@app.get("/healthz")
async def healthz():
    uptime = round(time.time() - START_TIME, 2)
    return {
        "status": "ok",
        "uptime_seconds": uptime,
        "mode": MODE,
        "version": APP_VERSION,
    }


@app.post("/chaos")
async def chaos(request: Request):
    if MODE != "canary":
        return JSONResponse(
            status_code=403,
            content={"error": "Chaos endpoint only available in canary mode"},
        )

    body = await request.json()
    requested_mode = body.get("mode")

    if requested_mode == "slow":
        duration = int(body.get("duration", 2))
        chaos_state.update({"mode": "slow", "duration": duration})
        return {"status": "chaos activated", "mode": "slow", "duration": duration}

    elif requested_mode == "error":
        rate = float(body.get("rate", 0.5))
        if not 0.0 <= rate <= 1.0:
            return JSONResponse(
                status_code=422,
                content={"error": "rate must be between 0.0 and 1.0"},
            )
        chaos_state.update({"mode": "error", "rate": rate})
        return {"status": "chaos activated", "mode": "error", "rate": rate}

    elif requested_mode == "recover":
        chaos_state.clear()
        chaos_state["mode"] = None
        return {"status": "chaos cleared", "mode": "recover"}

    else:
        return JSONResponse(
            status_code=422,
            content={"error": f"Unknown chaos mode: {requested_mode!r}. Use slow | error | recover"},
        )


@app.get("/metrics", include_in_schema=False)
async def metrics():
    # refresh gauges at scrape time too (in case of low traffic)
    UPTIME_GAUGE.set(time.time() - START_TIME)
    MODE_GAUGE.set(1 if MODE == "canary" else 0)
    chaos_map = {"slow": 1, "error": 2}
    CHAOS_GAUGE.set(chaos_map.get(chaos_state.get("mode"), 0))

    return PlainTextResponse(
        content=generate_latest(REGISTRY).decode("utf-8"),
        media_type=CONTENT_TYPE_LATEST,
    )


# ── entrypoint ────────────────────────────────────────────────────────────────
if __name__ == "__main__":
    uvicorn.run("main:app", host="0.0.0.0", port=APP_PORT, reload=False)