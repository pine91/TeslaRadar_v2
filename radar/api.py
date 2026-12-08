import asyncio
import os
import secrets
from typing import Annotated

from fastapi import FastAPI, Header, HTTPException

from fastapi.responses import JSONResponse

from radar.ops import readiness
from radar.workflow import run_daily

app = FastAPI(title="TeslaRadar")
run_lock = asyncio.Lock()


@app.get("/health")
async def health():
    return {"status": "ok"}


@app.get("/ready")
async def ready():
    checks = await readiness()
    healthy = all(checks.values())
    return JSONResponse({"status": "ready" if healthy else "degraded", "checks": checks},
                        status_code=200 if healthy else 503)


@app.post("/run")
async def run(authorization: Annotated[str, Header()] = ""):
    token = os.getenv("RADAR_TOKEN", "")
    if not token or not secrets.compare_digest(authorization, f"Bearer {token}"):
        raise HTTPException(status_code=401, detail="Invalid token")
    if run_lock.locked():
        raise HTTPException(status_code=409, detail="A run is already in progress")
    async with run_lock:
        return await run_daily()
