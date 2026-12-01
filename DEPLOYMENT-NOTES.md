# Fix bundle deployment and acceptance notes

This directory contains proposed replacement files only. Nothing here has been copied into either source repository or deployed.

## Real-sates-engine
1. Install requirements.txt.
2. Apply schema.sql to a dedicated Supabase project. Review RLS, backups, retention and deletion policy first.
3. Configure server-only environment variables: SUPABASE_URL, SUPABASE_SERVICE_ROLE_KEY, RATE_LIMIT_HMAC_SECRET (at least 32 random characters), TELEGRAM_BOT_TOKEN, TELEGRAM_CHAT_ID, CORS_ORIGINS, and optional PROPERTY_CODES. Never put service credentials in the frontend.
4. Run worker.py from a trusted scheduler with those server-side variables. The API persists lead and outbox atomically; the worker sends Telegram a reference only. Notification is at-least-once, so occasional duplicate alerts remain possible if delivery succeeds but the outbox update fails.
5. app.js uses same-origin API when apiBase is empty. If the API is separately hosted, provide a validated HTTPS apiBase at build/deploy time. Do not expose secrets in ESTATE_CONFIG.
6. Configure trusted proxy handling for client IP rate limiting; request.client.host may otherwise be the platform proxy address. The supplied SQL currently limits each fingerprint to five accepted submissions per minute.

## Red Frog
1. Apply supabase/schema.sql to its dedicated Supabase project.
2. Configure server-only SUPABASE_URL, SUPABASE_SERVICE_ROLE_KEY, RATE_LIMIT_HMAC_SECRET (at least 32 random characters), GEMINI_API_KEY, GEMINI_MODEL, TELEGRAM_BOT_TOKEN, TELEGRAM_CHAT_ID and CRON_SECRET.
3. Schedule api/worker.js with POST and Authorization: Bearer <CRON_SECRET>. It sends lead references only. Delivery is at-least-once; duplicate Telegram alerts are possible on an ambiguous network failure.
4. The API enforces five lead submissions/minute and ten plan-generation calls/minute per HMAC fingerprint. Ensure x-real-ip is overwritten by the trusted host; never trust arbitrary client-supplied forwarding headers.
5. Required frontend consent checkbox and submit handler change are documented in FRONTEND-INTEGRATION.md. Until that is implemented, the lead endpoint intentionally rejects submissions without consent.
6. The Gemini model default is configurable, not a guarantee of current availability. Verify the model ID against Google's current official model/deprecation documentation before deployment.

## Validation still required
No repo clone, dependency install, SQL migration, automated test, live API request, Telegram delivery test, deployment, or browser/mobile/RTL test was performed for this bundle. Review each file, run syntax/lint/tests in staging, verify database grants and retention, and obtain owner approval before any production write or deployment.
