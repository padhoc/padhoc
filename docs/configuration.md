# Configuration

All settings are environment variables prefixed `PADHOC_` (a `.env` file in the working
directory is read too). Defaults are chosen so that `docker compose up` works without anything
external.

## Required

| Variable | Meaning |
| --- | --- |
| `PADHOC_DATABASE_URL` | `postgresql://user:pass@host:5432/db`. Plain Postgres 14+; direct connection or session-mode pooler. |
| `PADHOC_MASTER_KEY` | Base64 of 32 random bytes. Encrypts every per-workspace key. Generate with `padhoc-server keygen`. Losing it means losing access to all secrets and signing keys. |
| `PADHOC_S3_ENDPOINT` | e.g. `https://ams3.digitaloceanspaces.com`, `https://s3.eu-central-1.amazonaws.com`, `http://storage:9000` |
| `PADHOC_S3_BUCKET` | Private bucket |
| `PADHOC_S3_ACCESS_KEY`, `PADHOC_S3_SECRET_KEY` | Credentials for the bucket |
| `PADHOC_BASE_URL` | Public URL of the API and console, used in notification links and destination callbacks (default `http://localhost:8000`) |

## Storage options

| Variable | Default | Meaning |
| --- | --- | --- |
| `PADHOC_S3_REGION` | `us-east-1` | Signing region (`ams3` for DigitalOcean) |
| `PADHOC_S3_PATH_STYLE` | `false` | `true` for MinIO/RustFS and some providers; `false` for Spaces/S3/R2 |
| `PADHOC_S3_PUBLIC_ENDPOINT` | unset | Endpoint used in presigned URLs when it differs from the one the server uses (Docker, private networks) |
| `PADHOC_PRESIGN_TTL_SECONDS` | `900` | Lifetime of grant download URLs (60–3600) |
| `PADHOC_DELIVERY_PRESIGN_TTL_SECONDS` | `21600` | Lifetime of the file URL handed to Brevo |

Checksums: boto3 ≥ 1.36 sends CRC checksums that some S3-compatible services reject; Padhoc
sets `request_checksum_calculation` and `response_checksum_validation` to `when_required`.
Never-overwrite is enforced with `If-None-Match: *` plus a HEAD check, so providers that ignore
the header are still safe.

## Policy defaults (overridable per workspace in the console)

| Variable | Default | Meaning |
| --- | --- | --- |
| `PADHOC_DEFAULT_TTL_DAYS` | `7` | Retention when the request and the source say nothing |
| `PADHOC_MAX_TTL_DAYS` | `30` | Upper bound for any snapshot |
| `PADHOC_DEFAULT_MAX_ROWS` | `1000000` | Default row cap for new sources |
| `PADHOC_K_ANONYMITY` | `100` | Below this many rows reports carry counts only, and tokens get only that the list is smaller; a question's groups with fewer people are withheld (ADR 0013) |
| `PADHOC_AUDIT_RETENTION_DAYS` | `730` | Audit log retention |
| `PADHOC_PREVIEW_SAMPLE_ROWS` | `10000` | Rows a preview inspects for distributions and examples |
| `PADHOC_RATE_LIMIT_PREVIEWS_PER_HOUR` | `120` | Per token, for previews and, counted separately, for questions |
| `PADHOC_RATE_LIMIT_SNAPSHOTS_PER_HOUR` | `30` | Per token |
| `PADHOC_EXPORT_CHUNK_ROWS` | `50000` | Server-side cursor fetch size |
| `PADHOC_EXPORT_PART_ROWS` | `250000` | Rows per Parquet part (approximate) |
| `PADHOC_DEFAULT_STATEMENT_TIMEOUT_MS` | `120000` | Default statement timeout for new sources |

## Login and sessions

| Variable | Default | Meaning |
| --- | --- | --- |
| `PADHOC_SESSION_TTL_HOURS` | `336` | Session cookie lifetime (14 days) |
| `PADHOC_SECURE_COOKIES` | `false` | Set `true` behind HTTPS |
| `PADHOC_MAGIC_LINK_TTL_MINUTES` | `15` | |
| `PADHOC_SETUP_TOKEN_TTL_HOURS` | `24` | Lifetime of the first-run setup link |

## E-mail (optional)

Leave both unset to run without e-mail: the inbox in the console always works and the first
admin is created through the setup link.

| Variable | Meaning |
| --- | --- |
| `PADHOC_SMTP_URL` | `smtp://user:pass@host:587?starttls=true` or `smtps://user:pass@host:465`. Any provider: Brevo, Resend (`smtp.resend.com`), SES, Postmark, Mailgun, your own server. |
| `PADHOC_RESEND_API_KEY` | Use the Resend HTTPS API instead of SMTP (for hosts that block outbound SMTP) |
| `PADHOC_EMAIL_FROM` | Sender, e.g. `Padhoc <padhoc@example.com>` |

## Other

| Variable | Default | Meaning |
| --- | --- | --- |
| `PADHOC_ENVIRONMENT` | `development` | `production` disables auto-creating the bucket at start |
| `PADHOC_LOG_LEVEL` | `INFO` | |
| `PADHOC_LOG_FORMAT` | plain | `json` for structured logs |
| `PADHOC_CONSOLE_DIR` | `/app/console` in the image | Directory with the built console; unset to run the API without it |
| `PADHOC_CORS_ORIGINS` | empty | JSON list of extra origins allowed to call the API with credentials (the console is same-origin and needs none) |
