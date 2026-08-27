# Evidence

This file records one proof per capstone requirement.

## Metering

Requirement: A billable action creates exactly one usage event under retries.

Proof:

```text
python -m pytest -q
13 passed, 1 warning in 0.69s
```

Covered by:

- `tests/test_metering.py::test_same_idempotency_key_creates_one_usage_event_and_mirrors_response`
- `tests/test_metering.py::test_reusing_idempotency_key_with_different_body_is_rejected`

## Quotas

Requirement: Usage is checked against the tenant plan; over-limit requests are rejected with clear status codes/messages.

Proof:

```text
python -m pytest -q
13 passed, 1 warning in 0.69s
```

Covered by:

- `tests/test_metering.py::test_quota_boundary_allows_last_call_and_rejects_next`
- `tests/test_metering.py::test_inactive_paid_subscription_returns_payment_required`

## Cost calculation

Requirement: Monthly usage rolls up into a cost figure; cached input and reasoning-token rules are handled correctly.

Proof:

```text
python -m pytest -q
13 passed, 1 warning in 0.69s
```

Covered by:

- `tests/test_pricing.py::test_cached_input_is_cheaper_and_reasoning_counts_as_output`
- `tests/test_metering.py::test_usage_is_isolated_by_tenant`

## Stripe integration

Requirement: Checkout/webhooks are test-mode only; webhooks verify signatures, ignore duplicate events, and update tenant plan/status.

Proof:

```text
python -m pytest -q
13 passed, 1 warning in 0.69s
```

Covered by:

- `tests/test_stripe_webhooks.py::test_forged_stripe_webhook_returns_400_and_changes_nothing`
- `tests/test_stripe_webhooks.py::test_completed_checkout_updates_plan_and_replayed_event_is_ignored`
- `tests/test_stripe_webhooks.py::test_subscription_updated_marks_past_due_without_downgrading_plan`
- `tests/test_stripe_webhooks.py::test_subscription_deleted_downgrades_tenant_to_free`

## Data model, tests, and documentation

Requirement: Database includes tenants, plans, subscriptions, usage events, tenant isolation, setup docs, and required files.

Proof:

```text
python -m pytest -q
13 passed, 1 warning in 0.69s
```

Covered by:

- `tests/test_metering.py::test_usage_is_isolated_by_tenant`
- `tests/test_jobs.py::test_reconciliation_job_repairs_monthly_counter`
- `tests/test_jobs.py::test_reconciliation_job_retries_transient_failure`
- `README.md`
- `capstone.yaml`
- `.env.example`
- `BUILDLOG.md`

Migration and seed proof:

```text
python -m alembic upgrade head
INFO  [alembic.runtime.migration] Running upgrade  -> 0001_initial_schema

python scripts/seed.py
Seeded plans and demo tenants.
```

Source compile proof:

```text
python -m compileall app scripts
Listing 'app'...
Listing 'scripts'...
Compiling 'scripts\\seed.py'...
```
