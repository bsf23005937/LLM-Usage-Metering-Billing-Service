# Usage Metering & Billing Engine

A FastAPI backend capstone for metering SaaS usage, enforcing monthly quotas, calculating cost with safe money math, and syncing subscription state from Stripe test-mode webhooks.

## What this system does

- Tracks billable usage for tenants.
- Deduplicates retried billable requests by `Idempotency-Key`.
- Enforces plan quotas before recording usage.
- Calculates costs with integer micro-USD values, never floats.
- Handles simulated AI-token pricing:
  - input tokens
  - cheaper cached input tokens
  - output tokens
  - reasoning tokens priced as output tokens
- Creates Stripe Checkout sessions in test mode.
- Verifies Stripe webhook signatures and ignores replayed events.
- Provides a background reconciliation job that repairs monthly counters from the immutable usage event log.

## Architecture

```mermaid
flowchart LR
    client[Client] --> api[FastAPI_API]
    api --> meter[MeterService]
    meter --> idem[IdempotencyRecords]
    meter --> counter[MonthlyUsageCounters]
    meter --> events[UsageEvents]
    api --> usage[UsageEndpoint]
    usage --> counter
    api --> checkout[StripeCheckout]
    stripe[StripeTestMode] --> webhook[StripeWebhook]
    webhook --> stripeEvents[StripeEvents]
    webhook --> subscription[SubscriptionSync]
    subscription --> tenants[TenantsPlans]
    job[BackgroundJob] --> reconcile[UsageReconciliation]
    reconcile --> events
    reconcile --> counter
```

## Plans

- Free: 1,000 API calls/month and 100,000 AI tokens/month.
- Pro: 100,000 API calls/month and 10,000,000 AI tokens/month.

## Pricing constants

All costs are stored as integer micro-USD.

- API call: `100` micro-USD per call.
- Input tokens: `100,000` micro-USD per 1M tokens.
- Cached input tokens: `25,000` micro-USD per 1M tokens.
- Output tokens: `400,000` micro-USD per 1M tokens.
- Reasoning tokens: priced at the output-token rate.

## Run locally with Docker

1. Copy the environment template:

```powershell
Copy-Item .env.example .env
```

2. Fill Stripe test-mode values in `.env` if you want to use Checkout/webhooks:

```text
STRIPE_SECRET_KEY=sk_test_...
STRIPE_WEBHOOK_SECRET=whsec_...
STRIPE_PRO_PRICE_ID=price_...
```

3. Start the app and database:

```powershell
docker compose up --build
```

The app runs at `http://localhost:8000`. Docker runs Alembic migrations and seeds demo data at startup.

## Seeded demo tenants

- Free tenant: `00000000-0000-4000-8000-000000000001`
- Pro tenant: `00000000-0000-4000-8000-000000000004`

## API examples

Health:

```powershell
curl http://localhost:8000/health
```

Billable request:

```powershell
curl -X POST http://localhost:8000/api/v1/generate `
  -H "Content-Type: application/json" `
  -H "X-Tenant-ID: 00000000-0000-4000-8000-000000000001" `
  -H "Idempotency-Key: demo-request-1" `
  -d "{\"input_tokens\":100,\"cached_input_tokens\":50,\"output_tokens\":25,\"reasoning_tokens\":10}"
```

Retry the same request with the same `Idempotency-Key`; it returns the same response and does not create a second usage event.

Usage summary:

```powershell
curl http://localhost:8000/api/v1/usage `
  -H "X-Tenant-ID: 00000000-0000-4000-8000-000000000001"
```

Create a Stripe Checkout session for Pro:

```powershell
curl -X POST http://localhost:8000/api/v1/billing/checkout `
  -H "X-Tenant-ID: 00000000-0000-4000-8000-000000000001"
```

Forward Stripe webhooks locally:

```powershell
stripe listen --forward-to localhost:8000/webhooks/stripe
```

Trigger a test event:

```powershell
stripe trigger checkout.session.completed
```

For the full Free → Pro proof, create Checkout through `POST /api/v1/billing/checkout` and complete that test Checkout session so Stripe returns the tenant metadata.

Reconcile counters from usage events:

```powershell
curl -X POST http://localhost:8000/api/v1/jobs/reconcile-usage
```

## Tests

Run the test suite:

```powershell
python -m pytest -q
```

Or inside Docker:

```powershell
docker compose exec app pytest -q
```

## Limitations

- AI usage is simulated; no model API key is required.
- Stripe is test-mode only. Live Stripe keys are rejected.
- No invoicing, proration, or overage billing is included in the core.
- The reconciliation job is intentionally local and DB-backed rather than a production queue.
