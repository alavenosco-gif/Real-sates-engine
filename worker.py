"""Run on a trusted scheduled worker; never expose this worker publicly."""
import asyncio
import os
from datetime import datetime, timezone

import httpx

SUPABASE_URL = os.environ["SUPABASE_URL"].rstrip("/")
SERVICE_KEY = os.environ["SUPABASE_SERVICE_ROLE_KEY"]
BOT_TOKEN = os.environ["TELEGRAM_BOT_TOKEN"]
CHAT_ID = os.environ["TELEGRAM_CHAT_ID"]
HEADERS = {"apikey": SERVICE_KEY, "Authorization": f"Bearer {SERVICE_KEY}", "Content-Type": "application/json"}


async def main() -> None:
    async with httpx.AsyncClient(timeout=10.0) as client:
        claimed = await client.post(
            f"{SUPABASE_URL}/rest/v1/rpc/claim_estate_outbox",
            headers=HEADERS, json={"p_limit": 20},
        )
        claimed.raise_for_status()
        for item in claimed.json():
            outbox_id, lead_id = item["id"], item["lead_id"]
            try:
                rows = await client.get(
                    f"{SUPABASE_URL}/rest/v1/estate_leads",
                    headers=HEADERS,
                    params={"id": f"eq.{lead_id}", "select": "id"},
                )
                rows.raise_for_status()
                if not rows.json():
                    raise RuntimeError("lead_not_found")
                tg = await client.post(
                    f"https://api.telegram.org/bot{BOT_TOKEN}/sendMessage",
                    json={"chat_id": CHAT_ID, "text": f"New estate lead received. Reference: {lead_id}"},
                )
                tg.raise_for_status()
                if tg.json().get("ok") is not True:
                    raise RuntimeError("telegram_rejected")
                update = await client.patch(
                    f"{SUPABASE_URL}/rest/v1/estate_lead_outbox",
                    headers={**HEADERS, "Prefer": "return=minimal"},
                    params={"id": f"eq.{outbox_id}"},
                    json={"status": "sent", "sent_at": datetime.now(timezone.utc).isoformat(), "last_error_code": None},
                )
                update.raise_for_status()
            except Exception:
                # Retry is safe for lead persistence; Telegram delivery is at-least-once.
                await client.patch(
                    f"{SUPABASE_URL}/rest/v1/estate_lead_outbox",
                    headers={**HEADERS, "Prefer": "return=minimal"},
                    params={"id": f"eq.{outbox_id}"},
                    json={"status": "pending", "last_error_code": "delivery_failed"},
                )


if __name__ == "__main__":
    asyncio.run(main())
