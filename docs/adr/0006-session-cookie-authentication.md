# 0006: Server-side sessions in an HttpOnly cookie

**Status:** accepted

## Context
The first version identified the tenant by an `X-API-Key` that was compiled into the web bundle.
Anyone who opened the site could read the key, so it separated tenants but did not control access.

## Decision
* People sign in with e-mail and password. Passwords are hashed with scrypt (N=2^15, r=8, p=3, per-user salt).
* A sign-in creates a random 256-bit token. The browser gets it in an `HttpOnly`, `SameSite=Lax`, `Secure`
  (behind HTTPS) cookie; the database keeps only its SHA-256 and an expiry.
* `get_tenant` resolves the tenant from the session or from `X-API-Key`. Every route keeps its single
  dependency, so tenant isolation is unchanged. The key stays for scripts and is no longer in the bundle.
* State-changing cookie requests from another origin are refused (`Sec-Fetch-Site`), because `SameSite=Lax`
  still trusts sibling subdomains.
* Unknown e-mail and wrong password give the same answer and take the same time. Repeated failures are throttled.

## Why not a JWT in localStorage
Scripts can read localStorage, and a stateless token stays valid after sign-out. A session row costs one
indexed lookup per request and can be revoked at once.

## Limits
* The throttle lives in process memory, so it applies per worker. Move it to Redis or Postgres when scaling out.
* There is no self-registration, password reset or SSO. For business customers, OIDC would be the next step.
