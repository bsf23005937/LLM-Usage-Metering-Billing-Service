# Build Log

## AI assistance used

- Read and summarized the capstone PDF.
- Planned the FastAPI/PostgreSQL implementation from the assignment requirements.
- Generated the project scaffold, tests, implementation, and documentation.
- Used test failures to drive the implementation.

## Important corrections made during the build

- The initial PDF read returned raw PDF bytes, so text was extracted with Python `pypdf`.
- The workspace was not a git repository, so the work was implemented in place and kept repo-ready.
- The first behavior test run failed because the `app` package did not exist yet; this confirmed the new tests were red before implementation.
- The documented `python scripts/seed.py` path initially failed because Python put `scripts/` on `sys.path`; the script now prepends the project root before importing `app`.
- Docker is not available in this local PATH, so Docker Compose could not be executed here. The Compose file is included for environments with Docker installed.
- Final review found missing retry behavior for the reconciliation job, a concurrent idempotency conflict risk, and Compose env placeholders overriding `.env`; those were corrected and covered with expanded tests where practical.
- A second review identified that the reconciliation endpoint should not reuse the request-scoped SQLAlchemy session; it now schedules a standalone session runner for production and uses monkeypatching in tests to keep the test database isolated.

## What to review manually

- Replace Stripe placeholders in `.env` with test-mode values before running Checkout/webhook flows against Stripe.
- Use only Stripe test mode; never put live keys in this project.
- Confirm the public GitHub repository is separate from other work before submission.
