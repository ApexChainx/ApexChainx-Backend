# API Versioning and Deprecation Policy

This policy defines how ApexChainx Backend introduces and communicates API
changes. The current public API version is **v1**, served under `/api/v1`.

## 1. Versioning Scheme

- The API version is part of the URL path: `/api/v1/<resource>`.
- The path prefix is controlled by `API_V1_PREFIX` (default `/api/v1`) and must
  start with `/`.
- The application release version (`VERSION`, shown in OpenAPI) is separate from
  the API version and does not change the URL.
- Additive changes that stay backward compatible are made inside the current
  major version. They do **not** require a new version prefix.

### Breaking changes (require a new major version, e.g. `/api/v2`)

- Removing or renaming an endpoint.
- Removing or renaming a request field, response field, or query parameter.
- Changing a field type, format, enum value, or meaning.
- Changing default behaviour in a way existing clients depend on (for example
  pagination defaults, status codes, or SLA calculation semantics).
- Making a previously optional field or header required.
- Changing authentication or authorization requirements for an existing route.

### Non-breaking changes (allowed in the current major version)

- Adding a new endpoint.
- Adding a new optional request field or optional query parameter.
- Adding a new response field.
- Adding a new enum value that clients can safely ignore.
- Adding a new optional header.
- Fixing a bug that makes behaviour match the documented contract.

## 2. Introducing a New Major Version

1. **Open a design issue** that lists every breaking change and the affected
   endpoints. Link the frontend and contract repositories.
2. **Add the new prefix** (for example `/api/v2`) next to the existing one. Keep
   `/api/v1` running; do not remove it in the same release.
3. **Share code where possible.** Keep version-specific schemas in their own
   modules so both versions can run side by side.
4. **Update documentation**: add a new version section in `docs/API.md` and
   record the migration steps. Update `README.md` route lists.
5. **Update the frontend** (`apexchainx-fe`) before the old version is removed.
6. **Test both versions** in CI. Add contract tests for the new version and keep
   regression tests for the old version until it is removed.

## 3. Deprecation Lifecycle

A deprecated endpoint or field stays available for a minimum of **90 days**
before removal. The lifecycle has four stages:

| Stage | Action | Minimum duration |
|-------|--------|------------------|
| 1. Announce | Open an issue, add a deprecation note to `docs/API.md` and the OpenAPI description, and notify the frontend team. | 30 days |
| 2. Signal | Return `Deprecation` and `Sunset` response headers on the old endpoint. | 60 days |
| 3. Dual-run | Serve the old and new versions together and monitor old-version traffic. | Until traffic is near zero |
| 4. Remove | Delete the old route, update docs and tests, and note the removal in the release notes. | — |

### Deprecation response headers

Once a route is marked deprecated, responses must include:

```http
Deprecation: true
Sunset: Tue, 31 Mar 2027 00:00:00 GMT
Link: <https://docs.apexchainx.com/api/v2>; rel="successor-version"
```

`Sunset` uses an HTTP date (RFC 9110). The date must match the removal date in
the deprecation issue.

## 4. Communication

Deprecations are communicated through:

- A GitHub issue labelled `deprecation` that links the replacement endpoint.
- `docs/API.md` and the OpenAPI endpoint description (`deprecated: true`).
- The `Deprecation` and `Sunset` headers described above.
- Release notes in the PR description and commit body.

Security-sensitive deprecations (for example auth or payment changes) are also
announced through the security contact process in `SECURITY.md`.

## 5. Security and Operational Considerations

- Never keep an insecure endpoint alive past its agreed sunset date. Security
  fixes may shorten the deprecation window, with explicit maintainer sign-off.
- Monitor traffic to the deprecated endpoint before removal. Use the structured
  logging fields (`route`, `request_id`, `correlation_id`) to find callers.
- Do not log credentials, tokens, or full query strings while tracing callers.
- Removing a major version is a breaking deployment change. Announce it in the
  runbook and check the frontend release first.
- Migration scripts or data backfills must be idempotent and tested on a copy
  of production data before the old version is turned off.

## 6. Verification Steps

For a breaking-change PR:

1. Confirm the new route is reachable under the new prefix and the old route
   still responds.
2. Confirm the old route returns `Deprecation` and `Sunset` headers (when
   signalling is active).
3. Run the test suite: `pytest tests/`.
4. Run the post-deploy smoke test: `python scripts/smoke_test.py --base-url <url>`.
5. Check `docs/API.md`, `README.md`, and OpenAPI output for stale references to
   removed routes or fields.
