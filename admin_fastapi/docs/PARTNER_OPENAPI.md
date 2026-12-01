# Partner OpenAPI deployment and integration

The partner interface is served by FastAPI under `/openapi/v1`. It is a
server-to-server surface and does not use App login tokens or the H5 RingFM
proxy.

The complete returned-data dictionary, null semantics, pagination rules, and
partner error handling are in [QKeer_第三方开放接口数据说明_V1.0_20261016.md](../../../qkApp/QKeer_第三方开放接口数据说明_V1.0_20261016.md).

## Required production configuration

Generate two independent secrets before enabling the service:

```env
OPENAPI_TOKEN_HASH_SECRET=<random secret used to hash opaque tokens>
OPENAPI_CURSOR_SECRET=<different random secret used to sign cursors>
RINGFM_BRIDGE_SECRET=<existing server-to-server RingFM HMAC secret>
OPENAPI_RINGFM_ALLOWED_FIELDS=["data.status","data.score"]
```

`OPENAPI_RINGFM_ALLOWED_FIELDS` must contain only the externally approved
RingFM field paths. With no allowlist, RingFM calls fail closed with
`UPSTREAM_CONTRACT_ERROR`; the upstream response is never passed through.
Do not place partner client secrets in `.env`, source code, HTTP URLs, or logs.

## Production release checklist

Complete the following on the production server before sending anything to a
partner:

1. Deploy this FastAPI code and restart the service. The first successful
   startup, or either provisioning command below, creates the `openapi_*`
   operational tables in the production database.
2. Configure production values for `DATABASE_URL`, `RINGFM_BASE_URL`, the
   existing `RINGFM_BRIDGE_SECRET`, and the two new independent secrets:

   ```bash
   OPENAPI_TOKEN_HASH_SECRET="$(openssl rand -hex 32)"
   OPENAPI_CURSOR_SECRET="$(openssl rand -hex 32)"
   ```

   Save those values in the production secret store or protected `.env`; never
   give them to a partner. Keep `OPENAPI_FIXED_EXTERNAL_USER_ID=231` and
   `OPENAPI_FIXED_INTERNAL_USER_ID=231` during this single-user integration.
3. Expose the exact `/openapi/` path through the production HTTPS reverse
   proxy to this FastAPI service. A proxy that preserves the path can use:

   ```nginx
   location /openapi/ {
       proxy_pass http://127.0.0.1:8128;
       proxy_set_header Host $host;
       proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
       proxy_set_header X-Forwarded-Proto $scheme;
   }
   ```

   Verify the final public base URL after Nginx is deployed. It may be
   `https://<your-domain>/openapi/v1`, or include an existing gateway prefix;
   do not ask a partner to guess it.
4. Decide the first scope set. Start with `collected_data:read`. Add
   `ringfm:read` only after RingFM maintenance supplies the approved response
   field dictionary and `OPENAPI_RINGFM_ALLOWED_FIELDS` is configured. Add
   `raw_frames:read` only when the partner has a separate raw-frame agreement.
5. Generate a unique client secret for the partner, store it in the secret
   manager, then run the partner and fixed-user grant commands below.
6. Run the smoke test using the production base URL: obtain a token, call
   `GET /collected-data` for a small authorised time range, verify the response
   contains `user_id: "231"`, and confirm a legacy `/users/<other>/...` path
   returns 404. Keep the request IDs for the release record.

The interface requires HTTPS at the public gateway. Do not expose the backend
port directly to the Internet.

## Trusted provisioning

There is deliberately no public route for partner or consent management. An
operator creates a partner identity and then its explicit user consent mapping:

```powershell
$env:PARTNER_CLIENT_SECRET = "<new secret stored in the secret manager>"
.venv\Scripts\python.exe scripts\provision_partner_openapi.py partner `
  --partner-id partner-a --client-id partner-a-prod `
  --scopes collected_data:read,ringfm:read `
  --purposes contracted_health_service

.venv\Scripts\python.exe scripts\provision_partner_openapi.py grant `
  --partner-id partner-a --user-id 231 --internal-user-id 231 `
  --scopes collected_data:read,ringfm:read `
  --purpose contracted_health_service --consent-revision consent-v1 `
  --data-available-from 2026-10-01T00:00:00+08:00
```

The grant stores the external-to-internal data owner mapping, scope, purpose,
consent version, expiry, and allowed history period. Updating or disabling the
grant takes effect for future calls and for RingFM responses that arrive after
the re-check.

For the initial 231-only release, an operator should use an explicit historical
start date in `--data-available-from` and grant only the scopes that have been
approved. The command rejects any mapping other than `231 -> 231`.

## Partner endpoints

| Method | Path | Required auth |
| --- | --- | --- |
| `POST` | `/openapi/v1/auth/token` | HTTP Basic client credentials |
| `GET` | `/openapi/v1/collected-data` | Bearer + `collected_data:read` |
| `GET` | `/openapi/v1/raw-frames` | Bearer + `raw_frames:read` |
| `GET` | `/openapi/v1/ringfm/dashboard?days=30` | Bearer + `ringfm:read` |
| `GET` | `/openapi/v1/ringfm/diseases/{signal_id}?days=30` | Bearer + `ringfm:read` |

The deployment is temporarily fixed to external/internal user `231`: data
routes do not accept a user ID and a token request may omit `user_id`. Supplying
any value other than `231`, or provisioning another mapping, is rejected.
Tokens are opaque, stored only as HMAC digests, and expire after 900 seconds by default.
Data routes use RFC 3339 `start_time` (inclusive) and `end_time` (exclusive),
an optional `updated_since`, `limit` from 1 to 500, and an opaque signed
cursor. Successful envelopes are `code`, `request_id`, and `data`; failure
envelopes keep the same outer keys but use actual HTTP statuses.

All responses send `Cache-Control: no-store`. The external data record uses a
stable `record_id` and a non-reversible `device_ref`; it never returns a MAC
address. Raw BLE frames are returned only from the separately scoped endpoint.
The audit table stores endpoint metadata, authorization version, status, count,
and duration only; it does not store bearer tokens, client secrets, health
values, raw frames, or the RingFM response body.

RingFM is requested on demand for the actual internal data owner. It accepts
only 7, 15, 30, or 90 days, does not persist a result snapshot, has a default
per-user rate limit of six calls per minute, and re-checks authorization after
the upstream call before returning its response.

## What to give the partner

Give the partner these items through the agreed secure channel:

1. The verified HTTPS API base URL, including any gateway prefix.
2. Their `client_id` and a one-time `client_secret` delivered separately from
   the URL and documentation.
3. The approved `purpose` string and scope list. For example,
   `contracted_health_service` with `collected_data:read`.
4. The [returned-data dictionary](../../../qkApp/QKeer_第三方开放接口数据说明_V1.0_20261016.md), including pagination, retry, and error rules.
5. The single-user rule: do not send a user ID on data routes; this deployment
   always returns user `231` data.
6. A non-production test window and acceptance contact, if the partner needs
   their integration verified before production use.

Never give the partner `OPENAPI_TOKEN_HASH_SECRET`, `OPENAPI_CURSOR_SECRET`,
`RINGFM_BRIDGE_SECRET`, database credentials, an internal user ID other than
the agreed public `231` identifier, or another partner's credential.
