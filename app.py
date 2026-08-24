import asyncio
import os

import httpx
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates
from fastapi.staticfiles import StaticFiles
from pathlib import Path
import pandas as pd

BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "data"
SERVICE_URL = os.getenv("REMINDER_SERVICE_URL", "http://127.0.0.1:8000").rstrip("/")

app = FastAPI(title="Reminder That Reaches Dashboard")
app.mount("/static", StaticFiles(directory=str(BASE_DIR / "static")), name="static")
templates = Jinja2Templates(directory=str(BASE_DIR / "templates"))


def read_csv(name: str) -> pd.DataFrame:
    path = DATA_DIR / name
    if not path.exists():
        return pd.DataFrame()
    return pd.read_csv(path)


async def fetch_service_data() -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    endpoints = {
        "appointments": "/appointments",
        "contacts": "/contacts",
        "preferences": "/preferences",
        "reminder_log": "/reminder-log",
    }
    try:
        async with httpx.AsyncClient(base_url=SERVICE_URL, timeout=10.0) as client:
            responses = await asyncio.gather(*(client.get(path) for path in endpoints.values()))
        for response in responses:
            response.raise_for_status()
        payloads = [response.json() for response in responses]
    except (httpx.HTTPError, ValueError) as exc:
        raise HTTPException(status_code=502, detail=f"Reminder service unavailable: {exc}") from exc

    return tuple(pd.DataFrame(payload.get(key, [])) for payload, key in zip(payloads, endpoints))


@app.get("/", response_class=HTMLResponse)
async def dashboard_page(request: Request):
    appointments, contacts, preferences, reminder_log = await fetch_service_data()

    if not appointments.empty:
        appointments["appointment_datetime"] = pd.to_datetime(appointments["appointment_datetime"], errors="coerce")
    if not reminder_log.empty:
        reminder_log["sent_at"] = pd.to_datetime(reminder_log["sent_at"], errors="coerce")

    total = len(appointments)
    scheduled = int((appointments["status"].astype(str).str.lower() == "scheduled").sum()) if not appointments.empty else 0
    confirmed = int((appointments["status"].astype(str).str.lower() == "confirmed").sum()) if not appointments.empty else 0
    cancelled = int((appointments["status"].astype(str).str.lower() == "cancelled").sum()) if not appointments.empty else 0
    opted_out = int(appointments["opt_out"].astype(str).str.lower().eq("true").sum()) if not appointments.empty else 0

    failed = reminder_log[reminder_log["status"].isin(["failed", "blocked"])] if not reminder_log.empty else pd.DataFrame()

    return templates.TemplateResponse(
        "dashboard.html",
        {
            "request": request,
            "title": "Reminder That Reaches",
            "appointments": appointments.to_dict(orient="records"),
            "contacts": contacts.to_dict(orient="records"),
            "reminder_log": reminder_log.to_dict(orient="records"),
            "preferences": preferences.to_dict(orient="records"),
            "total": total,
            "scheduled": scheduled,
            "confirmed": confirmed,
            "cancelled": cancelled,
            "opted_out": opted_out,
            "failed_count": len(failed),
        },
    )


if __name__ == "__main__":
    import uvicorn

    uvicorn.run("app:app", host="127.0.0.1", port=8010, reload=True)
