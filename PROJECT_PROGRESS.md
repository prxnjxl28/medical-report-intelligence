# Project Progress — AI Family Health Memory

Branch: `feature/family-health-memory` (created 2026-12-28 from local `redesign`;
pre-existing uncommitted work preserved, nothing pushed to `main`).

## Architecture audit
- Frontend: React 18 + Vite (`frontend/src/App.jsx`), i18next English strings,
  on-device Tesseract.js OCR (`frontend/src/ocr.js`), 3D particle body.
- Backend: FastAPI (`backend/app.py`) + zero-dependency server (`backend/server.py`),
  shared rule engine/KB (321 params, 515 medicines), ML line classifier, grounded RAG.
- Deployment: Vercel, root directory `frontend`, backend bundled under
  `frontend/api/_backend/` on GitHub `main` (not present in this local tree —
  sync `backend/family.py` + `backend/app.py` there when pushing).
- Before Phase 1: no database, no accounts; saved trends were localStorage only.

## Completed (Phase 1)
- Database: SQLite stdlib (`backend/family.py`), tables users/sessions/
  family_members/documents/observations; `DATABASE_PATH` env, DB gitignored.
- Auth: register/login/logout, PBKDF2-HMAC-SHA256 passwords, hashed session
  tokens (30-day expiry), Bearer token API.
- Family member profiles: create/list, owner-scoped.
- Document save: existing upload/OCR/parse flow → user confirms values →
  consent-gated save of confirmed values only; original files never stored.
- Report history + health timeline + trend series API; frontend Family screen
  with SVG trend graphs, responsive layout.
- Authorization: every member/document/timeline/trend query is owner-scoped;
  cross-user access returns 404 (tested).

## Files modified
New: `backend/family.py`, `frontend/src/Family.jsx`, `tests/test_family.py`,
`.env.example`, `PROJECT_PROGRESS.md`.
Wired (already dirty before Phase 1, left uncommitted to preserve prior work):
`backend/app.py`, `backend/server.py`, `frontend/src/App.jsx`,
`frontend/src/api.js`, `frontend/src/locales/en.json`, `frontend/src/styles.css`,
`.gitignore` (`*.db`, `.env`).

## API
`POST /api/auth/register|login|logout`, `GET|POST /api/family/members`,
`POST|GET /api/family/members/{id}/documents`,
`GET /api/family/members/{id}/timeline`, `GET /api/family/members/{id}/trends`.
Works on both FastAPI and zero-dependency server via shared `family.handle()`.

## Tests performed (2026-12-28)
- `tests/test_family.py` PASS: register, isolation (cross-user 404), consent
  403, save 2 reports, timeline, trend order, wrong-password 401.
- All 12 test files PASS (FastAPI checks env-skip: fastapi not installed here).
- Zero-dep server E2E: register → member → save document → trends. PASS.
- `npm run build` PASS (pre-existing three.js chunk-size warning only).

## Known issues / required credentials
- SQLite does not persist on Vercel serverless. Production needs a persistent
  volume (`DATABASE_PATH`) or Postgres migration (`DATABASE_URL`, not yet wired).
  No credentials were available/used; none are committed.
- Values-confirm step in Family screen is editable JSON (functional, not polished).
- No email verification, password reset, sharing/permissions between accounts,
  qualitative results, reminders, or Hindi voice yet (later phases).

## Pending modules
Handwriting model training, validation dataset, family sharing permissions,
medicine reminders, Hindi/voice, lab QR/B2B, ABHA/FHIR, Postgres + deployment.

## Phase 2-5 (2026-12-29, branch feature/family-health-memory)
- Phase 2 medicines/reminders: medications (manual or confirmed-prescription
  only; unconfirmed OCR schedule rejected 403), generic/dosage/frequency/times/
  timezone/start-end/food/status/quantity+refill threshold, history, upcoming
  7-day doses, taken/missed/skipped dose logs, refill + treatment-end +
  completion + follow-up appointment notifications (persistent in DB, in-app
  centre, browser Notification + service worker `frontend/public/sw.js`).
  Safety: duplicate-ingredient, recorded-allergy and curated possible-
  interaction verify-first alerts; dose never changed, no substitutes.
- Phase 3 Hindi assistant: en/hi/hinglish grounded answers from the correct
  member's confirmed observations (trend compare with citations, latest-report
  summary, confirmed medicine schedule), no fabrication (clarification when
  missing), diagnosis/dose refusal, voice input/output (Web Speech, hi-IN/en-IN).
- Phase 4 B2B: organisations (lab/hospital/pharmacy kinds), role-based
  owner/admin/staff/viewer, invite by account email, lab dashboard, single-use
  consent-gated lab QR intake (qr_payload token, staff redeem saves confirmed
  values), documented API below, FHIR-shaped Bundle export. ABHA NOT integrated
  (needs official access/approval/testing) and not claimed.
- Phase 5 UX: Hindi/English/Hinglish toggle, elder-friendly mode, member
  switching (Phase 1), notification centre, pending-prescription section,
  health activity feed, expiring/revocable doctor share token, doctor PDF
  summary download, data export (JSON incl. audit log), account deletion.
- Security: owner/org-role scoping on every endpoint (cross-user 404 tested),
  hashed share/intake tokens, audit logs, consent gates. Encryption at rest
  depends on deployment volume/DB; no health data used for ads.
- API (all under existing /api/auth|family routing, FastAPI + zero-dep server):
  members/{id}/medications[/{medId}], dose, appointments, allergies, assistant,
  summary, doctor-pdf, share, share-revoke, lab-intake, pending-prescription(s),
  activity; notifications[/read], push/subscribe, organizations[/{id}/invite|
  dashboard], share/redeem, lab-intake/redeem, export, fhir, account/delete.
- DB changes (SQLite, auto-migrated): medications, dose_logs, appointments,
  notifications, audit_logs, shares, organizations, org_members, lab_intakes,
  pending_prescriptions, push_subscriptions; family_members.allergies.
- Tests: tests/test_platform.py PASS (OCR-confirm gate, duplicate/allergy/
  interaction warnings, isolation, dose log, refill notification, Hindi trend
  compare, dose refusal, share revoke, PDF, export, FHIR note, org/lab intake
  single-use, account deletion). All 13 test files PASS (FastAPI env-skip).
  Zero-dep server E2E register→member→medicine→assistant PASS.
  `npm run build` PASS (pre-existing three.js chunk warning).
- Commits: 6412f0a backend; frontend commit follows. Main untouched, not pushed.
- Required credentials / limitations: Web Push beyond an open session needs
  VAPID_PUBLIC_KEY/VAPID_PRIVATE_KEY (subscription storage + SW ready; in-app/
  browser notifications work without it). SQLite still needs persistent volume
  or Postgres (DATABASE_URL not wired) for Vercel production; sync
  backend/family.py + backend/health_platform.py into frontend/api/_backend/
  when pushing. Interaction list is curated pairs, not a complete database.
  QR payload is issued for lab-counter QR rendering; no third-party QR service
  is used (token never leaves to an external QR API). Voice depends on browser
  Web Speech support. Regional languages beyond Hindi: architecture is
  language-keyed (L dict + lang param), translations pending.

## Production readiness (2026-12-29, branch only, main untouched, not pushed)
- Audit: phases 1-5 present; gaps were SQLite-only persistence, push
  subscription stored but never delivered, frontend never subscribed,
  doctor share required an account, no push preferences/cron, deletion left
  no audit event. Wiring files (app.py/server.py/App.jsx/api.js) remain
  pre-existing dirty work, preserved and not committed here.
- Postgres: backend/db.py adapter (DATABASE_URL, pooled string on serverless,
  statement timeout, transactions/rollback, FK cascades, indexes,
  schema_migrations v1); SQLite kept for local/tests. Verified end-to-end on a
  real embedded PostgreSQL (register→member→document→medicine→dose→assistant
  →notifications→share→org→export→delete) plus tests/test_postgres.py
  (env-gated). psycopg[binary] + pywebpush added to backend/requirements.txt.
- Web Push: backend/push.py VAPID delivery (env keys only), subscription
  validation, preferences endpoint, expired-subscription cleanup, one retry,
  timezone-aware due-dose dispatch, CRON_SECRET cron endpoint; frontend now
  actually subscribes via PushManager. Delivery never marks a dose taken.
- Security: share redeem is token-credential (no account), expiry/revoke
  tested; cross-user/unauth 404/401 across member endpoints; org viewer
  cannot redeem lab intake; login timing equalised; account deletion cascades
  + anonymised audit event.
- Tests: tests/test_production.py (flows A-F, push, cron, isolation) PASS;
  full suite + frontend build re-run. Docs: docs/PRODUCTION.md, .env.example.
- Still manual: provision Postgres + VAPID keys + CRON_SECRET, commit wiring
  files, sync backend into frontend/api/_backend/, preview-deploy and verify.
  ABHA not integrated; cursive handwriting limited.
