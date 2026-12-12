# Front-end: every contract feature, with sample data until the backend exists

Date: 10 November 2026. Status: implemented on `feat/frontend-mock-features`; record of endpoints in `docs/frontend/integrasi-backend.md`.

**Update 14 November 2026.** Backend #25–#28 made `/master-data/*` real and replaced Master RO dataset import with manual row management. The sample Master RO data, the sample-request overlay and the simulated pipeline described below were removed (integration doc step 6); `/master-ro` now manages rows. Progress, retry-review, reference tables and curation remain sample-backed. The integration document is the current record; the sections below describe the original design. Builds on
`2026-11-10-frontend-design.md` (pages, visual identity, testing conventions).

## Goal

Every feature in `docs/api/contract.md` §3 has a working screen now. Where the
backend endpoint does not exist yet, a local sample-data layer answers it in
development, so each feature can be tried end to end. When the backend ships an
endpoint, its mock handler is deleted and the screen talks to the backend with no
other change. Everything that is mocked, assumed or deferred is recorded so the
switch does not cause surprises.

Notifications stay out of scope (removed in PR #17). The request list remains the
dashboard.

## Decisions taken in brainstorming

- Sample data runs in the browser, only in `npm run dev`, on by default and turned off
  with `VITE_MOCK_API=false` (no env file: the repo git-ignores `.env.*`). It is never in a production build,
  including the Docker image.
- Endpoints that exist in the backend always go to the backend. The only exception is
  requests that belong to the sample data (see "Overlay").
- A banner "Mode data contoh" is shown on every page while the mock is active.
- Without the mock, a screen whose endpoint is missing says "Fitur ini menunggu
  backend" instead of failing.

## Sample-data layer (`frontend/src/api/mock/`)

**Activation.** `main.tsx` installs the mock before the first render, only when
`import.meta.env.MODE === 'development' && import.meta.env.VITE_MOCK_API !== 'false'`,
through a dynamic `import()`. The condition is written inline: imported from another
module, the bundler kept the mock chunk in production. `npm run build` ends with
`scripts/check-no-mock.mjs`, which fails the build if a marker string from the mock
module appears in `dist/`.

**Interception.** The mock wraps the axios adapter of `apiClient`. Each request is
matched against a route table of `{ method, path pattern, contract section, kind,
handler }`. A handler returns a response, or passes the request on to the real
adapter. Client interceptors (bearer token, 401 refresh) keep working. Error responses
are rejected as `AxiosError` with `response.data.detail`, the same shape the backend
uses, so `errorMessage()` and every page behave the same against mock and backend.

**Route kinds.**

- `missing`: the endpoint is in the contract but not in the backend (list below).
  Delete the handler when the backend implements it.
- `overlay`: the endpoint exists in the backend, but the request id belongs to the
  sample data. The handler answers for sample ids and passes everything else on.
  Delete all overlay handlers together with the `master-data` read handlers (sample
  requests can only be created from sample Master RO rows).

**Missing endpoints mocked** (contract section):

| § | Endpoints |
|---|---|
| 3.3.2 | `GET /master-data/fiscal-years`, `/units`, `/programs`, `/activities`, `/kros`, `/ros` |
| 3.3.3 | `POST /master-data/datasets`, `GET /master-data/datasets`, `GET /master-data/datasets/{id}/issues`, `POST /master-data/datasets/{id}/activate` |
| 3.5 | `POST /review-requests/{id}/retry-review`, `GET /review-requests/{id}/progress` |
| 3.9 | `POST /reference-tables/extractions`, `GET /reference-tables/extractions/{id}`, `GET /reference-tables/extractions/{id}/candidate`, `POST /reference-tables`, `GET /reference-tables`, `GET /reference-tables/{id}/rows`, `POST /reference-tables/{id}/activate` |
| 3.10 | `GET /curation/samples`, `GET /curation/samples/{id}`, `PATCH /curation/samples/{id}`, `POST /curation/exports`, `GET /curation/exports`, `GET /curation/exports/{id}/download` |

**Overlay endpoints** (only for sample request ids): `POST /review-requests` (when
`master_ro_row_id` is a sample row), `GET /review-requests` (backend list plus sample
requests), `GET /review-requests/{id}`, `/versions`, `/documents/{kind}`,
`POST /review-requests/{id}/resubmit`, `GET .../result`, `PATCH .../result/final`,
`GET .../result/history`, `POST .../finalize`.

**Behaviour.**

- Replies are copies (JSON round trip) after 250 ms, like a network response.
- Store: plain objects in memory, saved to `sessionStorage` after each change, so a
  reload keeps the demo. Uploaded files are kept in memory only; after a reload, a
  sample document opens as a one-page placeholder PDF.
- Seed: Master RO datasets for 2026 and 2027 built from about 60 real rows of
  `dokumen-pendukung/Daftar RO, KRO, Program/laporan_renja_2026(Laporan RENJA KL).csv`
  (5 units; 2027 reuses the 2026 rows), copied to `src/api/mock/renja-2026-contoh.csv`;
  three sample requests (ready for verification, failed, approved); one active BAS and
  one active SBM table; curation samples from the approved request.
- Master RO import: the mock parses CSV with the contract's columns, splits code and
  name at the first hyphen, trims spaces and reports `missing_value`,
  `duplicate_combination` and `unparseable_code` issues. XLSX is answered with 422
  "Data contoh hanya membaca CSV".
- Satker filtering: by the pair (Unit Eselon I code, Unit Eselon II code) of the
  account, because Eselon II codes repeat across Eselon I units in the RENJA data
  (for example `12` is both Direktorat Pos dan Penyiaran and Sekretariat Dewan Pers).
- Pipeline: a sample request runs T1–T8 with each stage taking 3 seconds, computed
  from its start time (no timers). It then becomes `siap_diverifikasi` with a generated
  AI result. Retry is accepted only from `gagal` (409 otherwise, as in the contract).
  For a backend request, progress reports all stages `menunggu` with `run_id: null`,
  and retry answers 503 "Pipeline review belum tersedia di backend".
- Finalising a sample request creates one curation sample per result item.
- Extraction and export jobs move `pending → processing → succeeded` over a few seconds.
  The candidate CSV has the contract's columns for the table type. The export download
  is a real zip (stored, uncompressed) with `dataset.jsonl` and `manifest.json`.
- Reference-table import validates the required columns per type (§3.9) and returns
  the version with a validation report.

## Screens

| Route | Role | What is added |
|---|---|---|
| `/master-ro` (new) | ROCAN | Datasets per year with status and counts; import CSV/XLSX with year; issues per dataset; activate a draft |
| `/tabel-acuan` (new) | ROCAN | Versions per type and year; start an extraction from a PDF or a reference document, follow its status, download the candidate CSV; import a verified file with a verification note; validation report; browse and search rows; activate a version without errors |
| `/kurasi` (new) | ROCAN | Samples with filters (status, inspection type); detail with input, AI result and final result side by side; approve or reject with a note; create an export (inspection types, date range), list exports, download |
| `/pengajuan/:id` | Satker, ROCAN | Progress of T1–T8 with status, times and safe message per stage, refreshed every 5 seconds while the request is `menunggu_review` or `dalam_proses`; "Coba ulang reviu" for ROCAN when `gagal` |
| `/akun` form | Super Admin | Unit chosen from `/master-data/units` for the latest active year; falls back to the four text fields when unavailable |
| `/pengajuan` | Satker, ROCAN | Filters for program, kegiatan, KRO, RO, category and submission date range, applied in the browser to the loaded rows |

Rail for ROCAN: Pengajuan, Checklist, Dokumen acuan, Tabel acuan, Master RO, Kurasi data.

Sample requests are marked "Contoh" in the request list and on their detail page.

**Shapes the contract leaves open**, defined here and marked as assumptions in the
integration document: the `ReferenceTableVersion` fields (from
`backend/app/models/reference_table.py`: `id, table_type, fiscal_year,
source_document_id, status, row_count, verification_note, created_at, activated_at`,
plus `validation: { errors: { row_number, column, message }[] }`), the row shape
`{ id, values, source_page }`, and the curation sample detail
(`input_snapshot, hasil_ai_item, hasil_final_item, status, note, reviewed_at`, from
`backend/app/models/curation.py`).

**Missing endpoint without the mock.** `isMissingEndpoint(err)` is true for a 404 with
detail `Not Found` or a 405 with `Method Not Allowed` (FastAPI's replies for an unknown
route; domain 404s carry Indonesian messages). Screens then show "Fitur ini menunggu
backend." in place of their content.

## Development proxy

`vite.config.ts` proxies `/api` to `http://localhost:8000`, and `src/api/client.ts`
uses an empty base URL in development mode, so `npm run dev` is same-origin on any port,
as the nginx image is. Tests run in mode `test` and are not
affected.

## Record keeping

- `docs/frontend/integrasi-backend.md` (Indonesian, like the other repo docs): one row
  per endpoint the front-end calls, with feature, contract section, status (`asli`,
  `contoh`, `overlay`), mock handler location, and what to check when connecting.
  Sections for: turning the mock off, removing one handler, the open-shape assumptions,
  the Eselon II code clash, client-side list filters, and the production check.
- A test fails when the route table and the document disagree (a handler not listed,
  or a listed `contoh`/`overlay` row with no handler).
- `frontend/README.md` and the first spec point to the document.

## Testing

Follows the first spec: one test file per new screen with the main path, double-click
sending once, backend error shown, and the "menunggu backend" state. Mock tests: route
matching and pass-through, error shape, overlay only for sample ids, pipeline timing
(with fake timers), Master RO CSV parsing and issues, Satker unit filtering, zip
output readable, document sync. `npm test`, `npm run lint` and `npm run build`
(including the production check) pass before each commit.

## Delivery

One branch, `feat/frontend-mock-features`, stacked on `feat/frontend-komdigi-theme`.

## Known limits

- Sample data lives in one browser tab's session; two users do not see each other's
  sample changes.
- Overlay requests are invisible to the backend: they cannot be reviewed by a real
  pipeline and disappear when the session ends.
- Client-side list filters move to the server once the backend paginates.
