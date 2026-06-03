# Deployment Readiness

This project is not deployed yet. These notes capture the work that must be true before production deployment.

## Current Deployable Units

- `frontend/`: Vite React app. This can be deployed to Vercel as a static frontend.
- `app/`: FastAPI backend. This currently runs best as a long-lived Python service, not as-is on Vercel Functions.
- `data/floors/`: checked-in seed/demo floor data, not a production persistence layer.

## Secrets

Never commit `.env` or provider credentials.

The previous local `.env` contained a real-looking Gemini key. Rotate that key in the provider dashboard before using this app in production, then add a new key only through local `.env` or hosted environment variables.

Use `.env.example` and `frontend/.env.example` as templates.

## Recommended Hosting Shape

Phase 1:

- Frontend on Vercel.
- Backend on Render, Fly.io, Railway, or another service that is friendlier to heavier Python dependencies and long-running processes.
- Pinecone remains the vector index.

Phase 2, if the backend must move to Vercel:

- Remove runtime writes to the repository filesystem.
- Move floor metadata, graph JSON, room polygons, and capture status into a database such as Neon Postgres.
- Move floorplan images, node images, and query image artifacts into Vercel Blob or equivalent object storage.
- Avoid local Ollama/model weights in hosted runtime. Use external APIs or a separate model service.

## Storage Plan

Production data should be split by type:

- Database: floors, graph nodes/edges, room extraction results, capture state, image metadata.
- Object storage: floorplans, node images, query images, generated/debug image artifacts.
- Vector index: localization embeddings and search metadata.

`data/floors/` may remain as seed data or be imported into the production database, but new uploads/edits must not depend on writing files into the deployed source tree.

## Supabase Dataset Setup

The app now supports two repository backends:

```text
OGEN_REPOSITORY_BACKEND=local
OGEN_REPOSITORY_BACKEND=supabase
```

Local mode uses `data/floors/`. Supabase mode stores structured data in Postgres and files in Supabase Storage.

Create a Supabase project, then:

1. Create a private or public storage bucket, for example `ogen-floor-assets`.
2. Apply [db/supabase_schema.sql](../db/supabase_schema.sql) in the Supabase SQL editor, or use the import script with `--apply-schema`.
3. Set backend environment variables:

```text
OGEN_REPOSITORY_BACKEND=supabase
SUPABASE_URL=https://<project-ref>.supabase.co
SUPABASE_SERVICE_ROLE_KEY=<service-role-key>
SUPABASE_DATABASE_URL=<pooled-or-direct-postgres-url>
SUPABASE_STORAGE_BUCKET=ogen-floor-assets
```

The `SUPABASE_SERVICE_ROLE_KEY` belongs only on the backend. Do not expose it in Vite or browser environment variables.

Import the existing local seed dataset:

```bash
.venv/bin/python scripts/import_floors_to_supabase.py --apply-schema
```

Preview the import without writing:

```bash
.venv/bin/python scripts/import_floors_to_supabase.py --dry-run
```

## Frontend Vercel Settings

Create a Vercel project with:

- Root directory: `frontend`
- Framework preset: Vite
- Build command: `npm run build`
- Output directory: `dist`
- Environment variable: `VITE_API_BASE_URL=https://<backend-host>`

The checked-in `frontend/vercel.json` includes an SPA rewrite so deep links route to `index.html`.

## Backend Environment Variables

Set these on the backend host:

```text
OGEN_REPOSITORY_BACKEND=supabase
OGEN_PUBLIC_API_BASE_URL=https://<backend-host>
OGEN_CORS_ORIGINS=https://<frontend-host>
SUPABASE_URL=https://<project-ref>.supabase.co
SUPABASE_SERVICE_ROLE_KEY=<service-role-key>
SUPABASE_DATABASE_URL=<postgres-url>
SUPABASE_STORAGE_BUCKET=ogen-floor-assets
GEMINI_API_KEY=<rotated-key-if-used>
OPENAI_API_KEY=<if-used>
PINECONE_API_KEY=<if-used>
OGEN_PINECONE_INDEX_NAME=ogen-localization
```

For local development, Vite proxies `/v1` and `/health` to `http://127.0.0.1:8000`, so `VITE_API_BASE_URL` can stay blank.
