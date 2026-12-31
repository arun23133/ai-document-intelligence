# AI Document Intelligence Platform

A document intelligence platform in **pure Python (stdlib only, zero dependencies)**
that ingests text documents — invoices, contracts, resumes, reports, emails — and
turns them into structured, searchable data: **TF-IDF classification**, **entity
extraction** (emails, phones, amounts, validated dates, GSTIN/PAN-like identifiers),
**key-value and domain field extraction** (invoice totals, resume skills, contract
parties), **extractive summarisation**, **ranked search**, a
pending → processed → verified workflow, and analytics. REST API, web demo UI and
CLI are built in.

> Demo data in this repo is fictional and labelled as such. This is a deterministic
> reference implementation of document-intelligence patterns, not an OCR product or
> a trained ML model — see Limitations.

## The problem

Every business runs on documents that arrive as unstructured text: an invoice in an
email, a contract PDF someone pasted into a ticket, a resume in an inbox. Humans
re-type the same fields — invoice number, total, due date, candidate skills — into
systems of record, slowly and with typos. Production document intelligence needs:

1. **Classification first** — an invoice and a resume need completely different
   fields extracted.
2. **Validated extraction** — amounts parsed to numbers with currency, dates that
   are real calendar dates, identifiers matched by pattern and labelled as such.
3. **A human verification step** — extraction you cannot audit is extraction you
   cannot bill from; documents move pending → processed → verified.
4. **Search over the corpus** — ranked by relevance (TF-IDF), with snippets, not
   substring grep.

That is what this platform implements, in a small, readable, fully tested codebase.

## Features

| Area | What is implemented |
|---|---|
| Ingestion | Text documents with title/source; auto-process on ingest or leave pending |
| Classification | TF-IDF cosine similarity against labelled category prototypes + keyword signals: invoice, contract, resume, report, email, other — with per-category scores and a normalised confidence |
| Entity extraction | Emails, phone numbers, amounts (₹/Rs/INR/$/USD/€/EUR parsed to values), dates (ISO, DD/MM/YYYY, "5 January 2027" — invalid dates rejected), GSTIN-like and PAN-like identifiers (pattern matches, labelled as such), URLs, percentages |
| Field extraction | Invoices: number, dates, vendor, buyer, subtotal, tax, total, currency. Resumes: name, skills (vocabulary match), years of experience, education. Contracts: parties, effective date, term, governing law. Plus generic `Key: Value` pairs for any document |
| Summarisation | Extractive: highest-scoring sentences (term frequency + lead bonus) in original order — sentences are copied, never invented |
| Search | TF-IDF ranked search over title+text with snippets and category/status filters |
| Workflow | pending → processed → verified, or rejected → re-queue to pending (extraction cleared); full status history with actor |
| Analytics | Documents by status/category, processed/verified rates, average confidence, entities extracted, invoice totals by currency, top resume skills |
| API | REST JSON API on stdlib `http.server` (threaded), typed errors, 1 MiB body-size cap, security headers |
| Web demo UI | Dashboard: stats, ingest form, ranked search, document list with process/verify actions, analytics |
| CLI | `demo`, `serve`, `ingest`, `analyse`, `list`, `show`, `process`, `verify`, `search`, `analytics` |
| Persistence | Thread-safe JSON store with atomic replace; in-memory mode for tests |

## How classification works

Each category has a labelled prototype text (e.g. invoice: *"invoice number bill to
amount due subtotal tax gst total payable…"*). The document and prototypes are
vectorised with TF-IDF, cosine similarity is computed per category, and explicit
keyword hits (e.g. `gstin`, `whereas`, `work experience`) add a small boost.
Confidence is the winning score's share of the total — a relative ranking signal,
not a calibrated probability. Documents scoring under the threshold are `other`.

## Architecture

```
doc_intel/
  extract.py    classification, entities, fields, summary, TF-IDF search (pure functions)
  service.py    DocumentService — ingest, workflow, search, analytics
  store.py      thread-safe atomic JSON persistence
  server.py     REST API + static web UI (stdlib http.server)
  cli.py        argparse CLI
  demo_data.py  labelled fictional seed: invoice/contract/resume/report/pending
  web/index.html vanilla-JS demo dashboard (no build step)
tests/          50 unittest tests (classification, extraction, workflow, API, persistence)
examples/       runnable demo + sample invoice
```

Errors are typed (`ValidationError` 422, `NotFoundError` 404, `ConflictError` 409);
numeric inputs reject booleans, NaN and infinity; the web UI escapes all rendered
values (`esc()` / `textContent`).

## Quickstart

Requires Python 3.10+. No dependencies to install.

```bash
git clone https://github.com/arun23133/ai-document-intelligence.git && cd ai-document-intelligence

# 1) Seed labelled fictional demo documents
python -m doc_intel --data /tmp/doc-demo.json demo

# 2) Run the API + web demo UI
python -m doc_intel --data /tmp/doc-demo.json serve --seed-demo --port 8768
# open http://127.0.0.1:8768

# 3) Ranked search over the stored documents
python -m doc_intel --data /tmp/doc-demo.json search "invoice total due"

# 4) Ingest + process the sample invoice
python -m doc_intel --data /tmp/doc-demo.json ingest examples/sample_invoice.txt

# 5) Run the tests
python -m unittest discover -s tests -v
```

Real output from step 1:

```
Demo documents (fictional):
  doc-0001 status=verified  category=invoice   confidence=0.8994 title=[demo] Demo Cloud invoice INV-DEMO-2026-001
  doc-0002 status=processed category=contract  confidence=0.9836 title=[demo] Service agreement
  doc-0003 status=processed category=resume    confidence=0.951 title=[demo] Candidate resume
  doc-0004 status=processed category=report    confidence=0.9733 title=[demo] Quarterly report
  doc-0005 status=pending   category=None      confidence=None title=[demo] Design studio invoice (pending)
```

Step 3 ranks `doc-0001` first (score 0.4882), ahead of the pending `doc-0005`
(0.2994). Step 4 creates `doc-0006`, classified `invoice` with total `11800.0` INR
extracted.

## API reference

| Method | Path | Description |
|---|---|---|
| GET | `/health`, `/api/analytics` | Analytics summary |
| POST | `/api/documents` | Ingest (`title`, `text`, optional `source`, `auto_process`, `summary_sentences`) |
| GET | `/api/documents?status=pending&category=invoice&limit=100` | Document summaries |
| GET | `/api/documents/{id}` | One document with entities, fields, summary, history |
| POST | `/api/documents/{id}/process` | pending → processed (runs extraction) |
| POST | `/api/documents/{id}/transition` | `{status: verified\|rejected\|pending, by}` |
| GET | `/api/search?q=invoice+total&category=invoice&limit=10` | TF-IDF ranked search with snippets |
| POST | `/api/analyse` | Stateless classification + extraction for one text |

```bash
curl -s -X POST localhost:8768/api/documents -H 'Content-Type: application/json' \
  -d '{"title":"Invoice","auto_process":true,"text":"TAX INVOICE\nInvoice Number: INV-1\nTotal: ₹11,800.00"}'
```

## Configuration

| Env var | Default | Purpose |
|---|---|---|
| `DOCINTEL_HOST` / `DOCINTEL_PORT` | `127.0.0.1` / `8768` | API bind address |
| `DOCINTEL_DATA` | `data/documents.json` | JSON persistence file |

Docker (local demo only — see Limitations): `docker build -t doc-intel . && docker run -p 127.0.0.1:8768:8768 doc-intel`

## Limitations (honest)

- **No authentication, TLS or rate limiting.** The API can read every stored
  document; bind to localhost (the default) and never publish it on an untrusted
  network. The Docker image binds `0.0.0.0` inside the container, so publish it as
  `-p 127.0.0.1:8768:8768` as above.
- **Text in, text out**: no OCR, PDF or image parsing — documents must already be
  text. Classification/extraction are deterministic patterns and TF-IDF, not a
  trained model; no accuracy figures are claimed, and unusual layouts will
  misclassify or miss fields. That is exactly why the verified step exists.
- GSTIN/PAN extraction is **pattern matching only** (`gstin_like` / `pan_like`): a
  match does not prove the identifier is registered, valid or belongs to the named
  party. Phone/amount/date extraction is similarly heuristic.
- Stored document text is kept in the JSON data file in plain text — treat it as
  sensitive. JSON persistence suits demo/single-instance use, not multi-writer
  production traffic.

## Roadmap

- [ ] PDF/image ingestion via OCR ahead of the same extraction pipeline
- [ ] Table extraction for invoice line items (description, qty, rate, amount)
- [ ] Trained classifier behind the same interface, with labelled-set evaluation
- [ ] Duplicate detection (same invoice number + total) and amount reconciliation
- [ ] Human-in-the-loop correction UI feeding field-level accuracy metrics
- [ ] Multi-language documents (Hindi/Indic scripts) and transliteration

## Author

Built by **Arun Patil** — Web3/blockchain & fintech. MIT licensed; see `LICENSE` and `CONTRIBUTING.md`.
