# Login And Permissions Design

## Goal

Turn the existing shared-token write protection into a real operator-facing login flow so the system can run in two clear modes:

- read-only when write protection is enabled but the operator is not logged in
- writable after the operator logs in with the shared token

## Context

The project already has a useful minimum-security baseline:

- backend write APIs are protected by `require_write_access`
- `SystemConfig` already supports `auth_enabled` and `operator_token`
- the frontend already stores a local token and automatically sends `X-Operator-Token`
- the Settings page already exposes write-protection switches and token input

What is missing is workflow shape. Today there is no real login page, no route guard, no explicit read-only state, and no clean recovery path when a token is missing or rejected.

That makes the current protection technically present but operationally awkward.

## Selected Design

Keep the current shared-token model and wrap it in a small login/session experience rather than inventing multi-user auth.

### Backend

Add a lightweight auth router:

- `GET /api/auth/status`
- `POST /api/auth/login`
- `POST /api/auth/logout`

Behavior:

- when `auth_enabled` is `false`, status reports write access available without requiring login
- when `auth_enabled` is `true`, status reports whether the provided token is valid
- login validates the submitted token and returns effective auth state
- logout is a frontend convenience endpoint and can remain stateless in this round

This round does not introduce server-side sessions, cookies, password hashing, or named user accounts. The browser keeps storing the shared token locally, just with a proper validation entry point.

### Frontend

Add:

- a dedicated `/login` route and page
- an auth store that loads server auth status and tracks whether the current browser has write access
- a route guard for write-heavy routes
- a 401 recovery path that clears invalid local tokens and redirects back to login

Recommended route policy:

- open read routes remain accessible: dashboard, alarm history, audit log, elevator detail
- write-heavy routes require login when write protection is enabled:
  - settings
  - assignee management
  - work-order console
  - validation workbench
  - onboarding wizard
  - elevator config

The header should visibly show one of:

- write protection disabled
- read-only mode
- logged-in operator mode

This makes the current permission model legible without overstating what it can do.

### Operator Identity

The existing local operator name stays a frontend-only profile field and is reused by the login form.

That means:

- the shared token proves write access
- the operator name remains a locally declared attribution label for notes and workflow actions

This stays honest about the current architecture: it is not true server-authenticated identity yet.

## Alternatives Considered

### Keep Token Entry Only In Settings

Rejected because it leaves the product without a real login entry point. It solves transport, not operator workflow.

### Protect Every Route Behind Login

Rejected because backend reads are intentionally still open in the current minimum-security model. Forcing all pages behind login would imply a stronger permission model than the backend actually enforces.

### Add Local Accounts And Roles Now

Rejected because it would pull in password storage, role modeling, account lifecycle, and fuller audit semantics. That is valuable later, but it is too large for this round.

## Testing

Add backend tests for:

- auth status with protection disabled
- auth status with protection enabled and missing token
- login success and login failure

Add frontend tests for:

- auth store state transitions
- login route presence
- route meta or guard behavior for protected pages

Then browser-smoke:

- `http://127.0.0.1:5174/login`
- protected route redirect behavior
- login success redirect
- logout back to read-only mode
