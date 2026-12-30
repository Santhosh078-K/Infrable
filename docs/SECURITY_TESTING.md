# INFRABLE Security Testing Guide

## Run All Backend Security & Functional Tests

```bash
cd infrable/backend
.venv/bin/pytest -v
```

## Run Phase 2.1 Security Tests Only

```bash
cd infrable/backend
.venv/bin/pytest tests/test_phase2_1_security.py -v
```

## Verify Database Migrations

```bash
cd infrable/backend
.venv/bin/alembic upgrade head
```

## Verify Frontend TypeScript & Production Build

```bash
cd infrable/frontend
npx tsc --noEmit && npm run build
```
