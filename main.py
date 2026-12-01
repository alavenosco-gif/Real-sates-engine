"""Hardened Real-sates-engine API; apply schema.sql before deployment."""
import hashlib
import os
import re
from typing import Annotated, Any

import httpx
from fastapi import FastAPI, Header, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator

SUPABASE_URL = os.getenv("SUPABASE_URL", "").rstrip("/")
SUPABASE_SERVICE_ROLE_KEY = os.getenv("SUPABASE_SERVICE_ROLE_KEY", "")
RATE_LIMIT_HMAC_SECRET = os.getenv("RATE_LIMIT_HMAC_SECRET", "")
MAX_BODY_BYTES = 12000
CORS_ORIGINS = [x.strip().rstrip("/") for x in os.getenv("CORS_ORIGINS", "").split(",") if x.strip()]
PROPERTY_CODES = {x.strip().upper() for x in os.getenv("PROPERTY_CODES", "").split(",") if x.strip()}

app = FastAPI(title="Real Estate Broker API", version="2.0.0")
app.add_middleware(CORSMiddleware, allow_origins=CORS_ORIGINS, allow_credentials=False,
                   allow_methods=["POST", "OPTIONS"], allow_headers=["Content-Type", "Idempotency-Key"], max_age=600)


@app.middleware("http")
async def cap_content_length(request: Request, call_next):
    length = request.headers.get("content-length")
    if length and (not length.isdigit() or int(length) > MAX_BODY_BYTES):
        return JSONResponse({"detail": "Request too large"}, status_code=413)
    return await call_next(request)


class LeadRequest(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")
    name: Annotated[str, Field(min_length=2, max_length=120)]
    email: EmailStr
    phone: Annotated[str, Field(min_length=5, max_length=30)]
    property_code: Annotated[str, Field(max_length=64)] = ""
    message: Annotated[str, Field(min_length=1, max_length=3000)]
    consent: bool

    @field_validator("phone")
    @classmethod
    def phone_format(cls, value: str) -> str:
        if not re.fullmatch(r"[+0-9() .-]{5,30}", value):
            raise ValueError("Invalid phone format")
        return value

    @field_validator("property_code")
    @classmethod
    def property_format(cls, value: str) -> str:
        if value and not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", value):
            raise ValueError("Invalid property code")
        return value.upper()


def supabase_headers() -> dict[str, str]:
    return {"apikey": SUPABASE_SERVICE_ROLE_KEY,
            "Authorization": f"Bearer {SUPABASE_SERVICE_ROLE_KEY}",
            "Content-Type": "application/json"}


@app.post("/api/leads")
async def create_lead(
    lead: LeadRequest,
    request: Request,
    idempotency_key: Annotated[str | None, Header(alias="Idempotency-Key")] = None,
) -> dict[str, Any]:
    if not SUPABASE_URL.startswith("https://") or not SUPABASE_SERVICE_ROLE_KEY or len(RATE_LIMIT_HMAC_SECRET) < 32:
        raise HTTPException(503, "Lead service is not configured")
    if not lead.consent:
        raise HTTPException(400, "Consent is required")
    if lead.property_code and PROPERTY_CODES and lead.property_code not in PROPERTY_CODES:
        raise HTTPException(422, "Unknown property reference")
    if idempotency_key and not re.fullmatch(r"[A-Za-z0-9._:-]{8,128}", idempotency_key):
        raise HTTPException(400, "Invalid idempotency key")
    host = request.client.host if request.client else "unknown"
    fingerprint = hashlib.sha256(f"{RATE_LIMIT_HMAC_SECRET}:{host}".encode()).hexdigest()
    payload = {"p_name": lead.name, "p_email": str(lead.email), "p_phone": lead.phone,
               "p_property_code": lead.property_code or None, "p_message": lead.message,
               "p_consent": True, "p_idempotency_key": idempotency_key,
               "p_client_fingerprint": fingerprint}
    try:
        async with httpx.AsyncClient(timeout=httpx.Timeout(8.0, connect=3.0)) as client:
            response = await client.post(f"{SUPABASE_URL}/rest/v1/rpc/submit_estate_lead",
                                         headers=supabase_headers(), json=payload)
            response.raise_for_status()
            result = response.json()
    except (httpx.HTTPError, ValueError) as exc:
        raise HTTPException(503, "Lead service temporarily unavailable") from exc
    if not isinstance(result, dict):
        raise HTTPException(503, "Invalid lead service response")
    if result.get("rate_limited"):
        raise HTTPException(429, "Too many requests")
    if not result.get("lead_id"):
        raise HTTPException(503, "Invalid lead service response")
    return {"success": True, "lead_reference": result["lead_id"], "notification": "queued"}


@app.get("/health")
async def health() -> dict[str, str]:
    return {"status": "ok"}
