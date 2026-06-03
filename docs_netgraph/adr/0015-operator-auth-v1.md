# ADR-0015 — Operator authentication (v1)

**Status**: Accepted
**Date**: 2026-05-27

---

## Context

The operator UI requires authentication to:
- Identify which operator approved or denied a plan
- Enforce role boundaries (operator vs auditor vs admin)
- Audit operator actions

The reference commercial product uses OIDC against corporate IDPs in production. That requires infrastructure (Keycloak, certificates, IDP integration) not needed for v1 single-user sandbox use.

## Decision

V1 operator authentication:

1. **Credentials** stored in `data/operators.json` (single file, git-ignored, file permissions 0600)
2. **Hashing** via argon2id (default Python `argon2-cffi`)
3. **Sessions** stored in Postgres `sessions` table; cookie-based session token
4. **Token TTL** 8 hours sliding window since last activity; absolute max 24 hours
5. **Roles**: `operator` (full operate), `auditor` (read + verify), `admin` (operator + manage credentials + reload constraints)
6. **Rate limiting**: 5 failed login attempts → 30 min lockout per source IP

Login flow:

```
POST /agents/auth/login
  body: { username, password }
  →
  1. Look up user in operators.json
  2. Verify argon2 hash
  3. Insert sessions row
  4. Set HttpOnly Secure SameSite=Strict cookie
  5. Return user object (without password_hash)
```

Subsequent requests:

```
Middleware:
  1. Read session cookie
  2. Look up sessions row; verify expires_at > now()
  3. Sliding-window update: expires_at = now() + 8h
  4. Bind user + role to request.state
```

## Production swap (deferred)

V1 design preserves the swap path to OIDC:

- The auth middleware accepts a session token; OIDC swap replaces "look up in sessions table" with "validate JWT against IDP JWKS"
- Roles map directly: OIDC group claims → operator/auditor/admin
- No code change in protected endpoints — they read `request.state.user` and `request.state.role` regardless of auth provider

Configuration switch (deferred):

```
AUTH_PROVIDER=local      # v1 default
AUTH_PROVIDER=oidc       # production
OIDC_ISSUER=https://idp.example.com
OIDC_CLIENT_ID=...
OIDC_CLIENT_SECRET=...
```

## Alternatives considered

| Alternative | Why rejected |
|---|---|
| No auth (single-user assumption) | No audit attribution; non-starter for telco-shaped system |
| OIDC from day one | Requires IDP infrastructure; over-engineered for v1 sandbox |
| Basic Auth via HTTP | Credentials sent every request; less safe than cookie session |
| Per-request bearer token | Token management burden on operator; cookies are standard for browser UIs |

## Consequences

Positive:
- Operator can log in immediately in v1 — no IDP setup
- Audit identifies operators per action
- Role boundaries enforceable
- Production swap to OIDC is config-only; no code change

Negative:
- Local credentials require local management (admin must rotate, distribute)
- No SSO experience in v1
- Lockout policy per IP is simplistic (no user-based lockout)

## Security notes

- `operators.json` permissions enforced at startup (`os.chmod(0o600)`); UI process refuses to start if file world-readable
- Password complexity policy: minimum 12 characters, requires letters + digits + special; enforced at create/change time
- argon2id parameters: `memory_cost=64MB, time_cost=3, parallelism=4` (default safe values)
- Session cookie attributes: `HttpOnly`, `Secure` (when HTTPS), `SameSite=Strict`
- CSRF protection via SameSite=Strict + double-submit cookie on state-changing requests

## Reversibility

Easy. Pluggable auth provider interface in `src/common/auth_provider.py`. Switching to OIDC requires only config and dependency install (`authlib`).

## References

- `04-tenant_propagation.md` — tenant + user model
- `05-approval_flow.md` — approval requires authenticated operator
