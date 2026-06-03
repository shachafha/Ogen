# Ogen Architecture Notes

This directory contains Markdown notes for designing a new app from the old Ogen localization and navigation code. The `old/` directory is reference-only; new implementation code should live under `app/`.

## Files

- `codebase-assessment.md`: reusable components, messy parts, duplicated logic, and missing abstractions in the old codebase.
- `new-app-architecture.md`: proposed clean architecture, module breakdown, responsibilities, data flows, and folder structure for the new app.
- `interface-specification.md`: concrete production interfaces, API contracts, data structures, and module communication flows.
- `localization-refactor.md`: concrete localization refactor file structure and module responsibilities.
- `mobile-ui-design.md`: mobile-first product UI/UX design, flows, components, and interaction rules.
- `deployment-readiness.md`: git, secrets, hosting, and storage notes for preparing a production deployment.

## Development Environment

Use the repo-local virtual environment for all Python commands. This keeps FastAPI, OpenAI, Pinecone, sentence-transformers, and test/runtime dependencies isolated from the system Python.

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
```

Run tests through the virtualenv:

```bash
.venv/bin/python -m unittest discover -q
```

Run the API through the virtualenv:

```bash
.venv/bin/python -m uvicorn app.api.server:app --reload
```

Run the frontend from the repo root in a second terminal:

```bash
npm --prefix frontend install
npm --prefix frontend run dev
```

Open the app on your computer at:

```text
http://localhost:5173
```

For phone testing on the same local network, open the `Network` URL printed by Vite, for example:

```text
http://192.168.0.235:5173
```

You do not need to set `VITE_API_BASE_URL` for normal local development. The Vite dev server already proxies `/v1` and `/health` requests to the backend at `http://127.0.0.1:8000`.

The `.venv/` directory is local developer state and should not be committed.

## Optional Local Room Extraction

The app includes a free local floorplan-to-clickable-room extraction path. It stores extracted room polygons in:

```text
data/floors/<floor_id>/rooms.json
```

The endpoint is:

```text
POST /v1/floors/{floor_id}/rooms/extract
GET /v1/floors/{floor_id}/rooms
```

This path uses optional local dependencies so the rest of the app can run without native computer-vision packages:

```bash
.venv/bin/python -m pip install opencv-python-headless pillow paddleocr pytesseract
```

OCR now prefers PaddleOCR for dense technical floorplan text and falls back to Tesseract when PaddleOCR is unavailable.

Tesseract fallback also requires the Tesseract binary, for example on macOS:

```bash
brew install tesseract
```

If OCR is unavailable, room polygons can still be extracted when OpenCV is installed, but labels may need to be corrected in the map editor.

## Key Constraint

The new app should keep:

- the localization RAG pipeline behavior documented from `old/localization/RAG/pipeline.py`
- the image description prompt text, now copied into `app/domain/localization/prompts/image_description_prompt.txt`

The implementation can be wrapped and reorganized, but those two pieces should remain behaviorally stable. Runtime code should not import from or read from `old/`.
