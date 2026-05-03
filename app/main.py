import os
import time
import random
import asyncio
from datetime import datetime, timezone
from contextlib import asynccontextmanager
 
from fastapi import FastAPI, Request, Response
from fastapi.responses import JSONResponse
import uvicorn
 
# ── env config ────────────────────────────────────────────────────────────────
MODE        = os.getenv("MODE", "stable")          # stable | canary
APP_VERSION = os.getenv("APP_VERSION", "1.0.0")
APP_PORT    = int(os.getenv("APP_PORT", "3000"))
START_TIME  = time.time()
 
# ── chaos state ───────────────────────────────────────────────────────────────
chaos_state: dict = {"mode": None}   # {"mode": "slow"|"error"|None, ...}
 
 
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
    if MODE == "canary" and path not in ("/healthz", "/chaos"):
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
 
 
# ── entrypoint ────────────────────────────────────────────────────────────────
if __name__ == "__main__":
    uvicorn.run("main:app", host="0.0.0.0", port=APP_PORT, reload=False)
 