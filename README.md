# Threadline

Threadline is a lightweight, AI-assisted visual library for fashion teams. Designers can upload a garment reference, enrich it with structured multimodal metadata, rediscover it through natural text search and data-driven filters, and add their own searchable annotations without mixing human notes into model output.

![Threadline uses a quiet editorial interface: dynamic filters on the left, natural-language search on top, and a visual reference grid.](app/static/demo/scarlet-dress.svg)

## What works

- Upload JPEG, PNG, WebP, or GIF files up to 10 MB.
- Classify with a real multimodal model through the OpenAI Responses API, or run the entire workflow in deterministic offline demo mode.
- Store a natural-language description plus garment type, style, material, palette, pattern, season, occasion, consumer profile, trend notes, model confidence, and location context.
- Search across descriptions, AI attributes, location, designer, and designer-entered tags/notes.
- Filter by fashion attributes, continent/country/city, capture year/month, designer, and user tags. Every option and count is generated from stored data.
- Edit tags and notes in a detail view; human annotations are visually labeled and persisted separately from AI fields.
- Responsive, keyboard-accessible interface with useful empty, loading, and error states.

## Run locally

Requires Python 3.11 or newer. There are no required third-party packages.

```bash
python run.py
```

Open [http://127.0.0.1:8000](http://127.0.0.1:8000). On first start the app seeds six editorial demo references. Uploaded files and the SQLite database live under `data/` and are ignored by Git.

Useful configuration:

| Variable | Default | Purpose |
| --- | --- | --- |
| `HOST` | `127.0.0.1` | Bind address |
| `PORT` | `8000` | HTTP port |
| `DATA_DIR` | `./data` | SQLite database and upload location |
| `SEED_DEMO` | `1` | Set to `0` for an empty library |
| `CLASSIFIER_MODE` | `demo` | `demo` or `openai` |
| `OPENAI_MODEL` | `gpt-4.1-mini` | Vision-capable model used in OpenAI mode |

### Use a real vision model

The default mode intentionally works without credentials. It infers low-confidence fixture metadata from the filename and user-supplied context; it is a product/demo fallback, not a trained image classifier.

PowerShell:

```powershell
$env:CLASSIFIER_MODE = "openai"
$env:OPENAI_API_KEY = "your-key"
$env:OPENAI_MODEL = "gpt-4.1-mini"
python run.py
```

Bash:

```bash
CLASSIFIER_MODE=openai OPENAI_API_KEY=your-key python run.py
```

The provider adapter sends the image as a data URL, asks for a strict JSON schema, and validates/normalizes the returned object before persistence. The prompt avoids inferring protected traits and asks for empty arrays when an attribute is not visually supportable. Location is passed as explicit user context rather than guessed from the image.

## Tests

```bash
python -m unittest discover -s tests -v
```

The suite contains the three layers requested in the brief:

- `tests/test_parser.py`: unit coverage for fenced/noisy model JSON, scalar-to-list normalization, confidence clamping, and malformed output.
- `tests/test_filters.py`: integration coverage for combined continent/country/city + year/month filters, OR-within/AND-across behavior, dynamic counts, and annotation search.
- `tests/test_e2e.py`: starts the real HTTP server, uploads an image, runs classification, filters the created item, adds annotations, and finds them through search.

## Evaluation

`eval/labels.json` contains 60 labeled records with expected garment type, style, material, color, pattern, occasion, and location context. Generate the dependency-free image fixtures and score them with:

```bash
python eval/generate_synthetic_set.py
python eval/evaluate.py --mode demo
```

To exercise the real multimodal adapter:

```bash
CLASSIFIER_MODE=openai OPENAI_API_KEY=your-key python eval/evaluate.py --mode openai
```

The report is written to `eval/report.json` and includes per-attribute accuracy, macro accuracy, elapsed time, and every mismatch. `--limit N` is useful for prompt iteration before spending on all 60 samples.

### Current timeboxed result

| Attribute | Offline fixture accuracy |
| --- | ---: |
| Garment type | 100% |
| Style | 100% |
| Material | 100% |
| Color palette | 100% |
| Pattern | 100% |
| Occasion | 100% |
| Location context | 100% |

This is a **pipeline smoke result, not evidence of vision-model quality**. The synthetic cards are project-generated CC0 fixtures and their filenames contain expected attributes, which the offline classifier intentionally reads. They are useful for catching schema, scoring, and reporting regressions; they are not representative of street photography, layered outfits, occlusion, ambiguous material, or culturally specific style cues.

For a hiring-grade model result, the next evaluation pass should replace `eval/images/` with 50–100 license-compatible images sampled across Fashionpedia/DeepFashion categories, relabel each image blindly with two fashion-domain reviewers, adjudicate disagreements, and run OpenAI mode. I would report both exact-match and relaxed taxonomy match, confidence calibration, missing-value rate, cost/image, and slices for occlusion, multi-garment scenes, darker skin tones, and non-Western dress. The evaluator is already provider-independent at the scoring boundary; only the image files and labels need replacing.

Expected strengths of a modern vision model are garment type, dominant palette, and broad occasion. Expected weak points are visually indistinguishable materials, fine-grained construction, layered garments, location inference, and subjective trend language. The UI therefore exposes the source of every field and lets a designer add—not silently overwrite—human knowledge.

## Architecture

```text
Browser (HTML/CSS/JS)
        │ JSON + multipart
        ▼
ThreadingHTTPServer ── upload validation / static files
        │
        ├── Classifier interface
        │     ├── DemoClassifier (offline fixtures)
        │     └── OpenAIClassifier (Responses API + strict schema)
        │
        └── Repository ── SQLite + JSON attributes/annotations
```

The code is split by responsibility:

```text
/app
  classifier.py       provider boundary, parsing, normalization
  models.py           metadata contract
  repository.py       persistence, search, dynamic filter aggregation
  server.py           HTTP routes, validation, seeding
  /static             responsive single-page UI and demo artwork
/eval                  60-label fixture set, generator, evaluator
/tests                 unit, integration, end-to-end tests
run.py                 local entry point
```

### API surface

| Method | Route | Purpose |
| --- | --- | --- |
| `GET` | `/api/health` | Runtime/model status |
| `GET` | `/api/items` | Search and filter items; filters may repeat |
| `GET` | `/api/filters` | Dynamic option values and counts |
| `GET` | `/api/items/{id}` | Retrieve one item |
| `POST` | `/api/upload` | Upload, classify, and persist an image |
| `PATCH` | `/api/items/{id}/annotations` | Save user tags and notes |

### Search and filter semantics

- Natural text search currently tokenizes on whitespace and requires every term to occur somewhere in a denormalized item view. It searches both AI and user fields.
- Multiple values inside one facet are ORed (`Paris OR Tokyo`). Different facets are ANDed (`Europe AND 2026 AND Coat`).
- Attribute lists and location context are stored as JSON to preserve the model response while keeping the schema flexible during discovery.

For thousands rather than hundreds of images, I would move full-text search to SQLite FTS5 first, then to Postgres + `tsvector`/`pg_trgm`. At larger scale I would add embeddings for semantic retrieval, object storage with signed URLs, background classification jobs, retry/dead-letter handling, thumbnail generation, and cursor pagination.

## Product and engineering trade-offs

- **Zero-install stack:** standard-library HTTP and SQLite make reviewer setup almost frictionless. The trade-off is less routing/migration ergonomics than FastAPI + SQLAlchemy.
- **Synchronous classification:** easiest end-to-end proof. Production uploads should return immediately and classify in a durable queue with progress/retry states.
- **Flexible JSON metadata:** right for prompt/taxonomy iteration. Mature analytics would normalize high-value facets and add controlled vocabularies plus aliases.
- **Literal full-text matching:** transparent and deterministic for a POC. Semantic search is the obvious next step once relevance can be evaluated with real queries.
- **Separate provenance:** AI output and designer annotations never share storage fields. This costs a little UI complexity but preserves trust and auditability.
- **Local uploads:** appropriate for a take-home. Multi-user deployment needs object storage, malware scanning, EXIF stripping, access control, quotas, and retention rules.

## Known limitations / next steps

1. A real vision-model evaluation was not run because no API key or licensed real-image subset was provided; the committed 60-sample result is explicitly a synthetic smoke benchmark.
2. Authentication and multi-tenant permissions are out of scope. Anyone who can reach the server can see and edit the library.
3. Search is lexical, not semantic, and filter aggregation scans the POC result set in Python.
4. Upload validation checks MIME type/size but does not decode images or strip EXIF. Production should verify magic bytes, re-encode media, and scan content asynchronously.
5. The optional provider call is synchronous and has no retry/backoff or cost telemetry.
6. The demo SVGs are original editorial fixtures, not photographs. They keep the repository small and make the first-run experience useful.

## Assumptions

- Location, capture time, and designer identity are authoritative user-entered context.
- The POC serves one trusted design team on a local machine.
- A garment image may have multiple values for most fashion attributes.
- “Consumer profile” describes intended styling/market positioning, never inferred sensitive personal characteristics of a photographed person.

