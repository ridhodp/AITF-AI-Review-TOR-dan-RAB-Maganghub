# Front-end Sample-Data Features Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Every contract feature has a working screen, backed by a dev-only sample-data layer where the backend endpoint is missing, in a refreshed modern visual style.

**Architecture:** An axios adapter wrapper (`src/api/mock/`) answers contract routes that the backend lacks and overlays sample requests on real ones; it is loaded through a dynamic import only in `npm run dev`. Screens call the contract paths through the same `src/api/*.ts` modules and types as before. A record document lists every route and is kept in sync by a test.

**Tech Stack:** As before (React 19, TS, Vite, React Router, TanStack Query, react-hook-form, axios, Vitest). New: `@fontsource/plus-jakarta-sans` (replaces the two IBM Plex packages).

**Spec:** `docs/superpowers/specs/2026-11-10-frontend-mock-features-design.md` (and, for pages/conventions, `2026-11-10-frontend-design.md`).

## Global Constraints

- UI text in Bahasa Indonesia, sentence case. Komdigi colours from the first spec stay.
- Mock active only when `import.meta.env.MODE === 'development' && import.meta.env.VITE_MOCK_API !== 'false'` (on by default in `npm run dev`; `.env.*` files are git-ignored in this repo, so no env file).
- Mock code reachable only through `import()` from `main.tsx`; `npm run build` fails if the marker `__MOCK_LAYER__` is found in `dist/`.
- Mock replies use the backend error shape `{ detail }` and reject as `AxiosError` with `response`.
- Mock paths are written without `/api/v1`, params as `:name`; the record document writes them as `{name}`.
- Every mutation button disabled while pending; every screen handles "menunggu backend" via `isMissingEndpoint`.
- Commits: conventional, no `Co-Authored-By` line (user rule). Add files by path; never stage the user's Docker files, `README.md`, `docker-compose.yml`.
- Before each commit: `npm test`, `npm run lint`, `npm run build` pass in `frontend/`.

## Review Focus

1. Mock state after a reload: sample requests, datasets and jobs survive; uploaded files fall back to the placeholder PDF without errors.
2. A backend request id never reaches a sample handler, and a sample id never reaches the backend.
3. Production bundle contains no mock code (build check), and the banner never shows outside dev.
4. Satker sees only the Master RO rows and sample requests of their own unit pair / account.
5. Jobs and the pipeline advance by time even if the tab was in the background (computed from timestamps, not timers).

---

### Task 1: Visual refresh

**Files:** `package.json`; `src/index.css`; `src/pages/VerificationPage.css`; `src/components/StatusMark.tsx`, `Shell.tsx`, new `Icon.tsx`; `src/pages/LoginPage.tsx`, `RequestListPage.tsx` (tab counts); spec visual section. Tests: `StatusMark.test.tsx` (new), existing suite.

**Decisions:** Plus Jakarta Sans 400/500/600/700 for everything, tabular figures for codes. Page background `--latar #F3F6FB`; content groups in `.kartu` (white, 1px `--garis`, radius 14px, no shadow except dialogs). Radius scale: controls 8px, cards 14px, badges full. Buttons: primary filled, secondary tinted `--stempel-pudar`, ghost text. Inputs 8px radius, focus ring 3px `rgb(0 147 221 / 35%)` plus border `--stempel`. `StatusMark` non-compact becomes a pill badge (`.lencana .lencana-<tone>`, tinted background, glyph + text); compact mode unchanged API. Tables live inside `.kartu`, tinted header row, row hover. Rail: navy, rounded active pill, inline-SVG icon per item (`<Icon name>` with `aria-hidden`). Request-list tabs become pills with a count per status from the loaded "Semua" query. Login: two columns (navy panel with white logo and one line of purpose; form card), single column below 720px. Kepala halaman: title 1.75rem/700, description muted.

- [ ] Test: `StatusMark` renders `.lencana-ok` with text; compact still `role=img`. Shell items have `aria-hidden` icons. Run → fail.
- [ ] Implement; full suite, lint, build pass; screenshot check (dist served by Playwright route).
- [ ] Commit `style(frontend): refresh visual style`.

### Task 2: Mock core

**Files:** create `src/api/mock/router.ts`, `store.ts`, `index.ts`, `src/api/mockFlag.ts`, `src/components/WaitingForBackend.tsx`, `scripts/check-no-mock.mjs`; modify `src/main.tsx`, `src/api/errors.ts`, `src/components/Shell.tsx`, `package.json` (build script). Tests: `src/api/mock/__tests__/router.test.ts`, `errors.test.ts`.

**Interfaces — produces:**
- `MOCK_ACTIVE: boolean` (`mockFlag.ts`).
- `type MockReply = { status: number; data?: unknown; headers?: Record<string, string> }`; `const PASS: unique symbol`.
- `type MockRequest = { method: string; path: string; params: Record<string, string>; query: URLSearchParams; body: unknown; pass: () => Promise<AxiosResponse> }`.
- `interface MockRoute { method: 'GET' | 'POST' | 'PUT' | 'PATCH' | 'DELETE'; path: string; section: string; kind: 'contoh' | 'overlay'; handle: (req: MockRequest) => MockReply | typeof PASS | Promise<MockReply | typeof PASS> }`.
- `createMockAdapter(routes: MockRoute[], real: AxiosAdapter): AxiosAdapter`; `installMock(client: AxiosInstance): void`; `ROUTES: MockRoute[]` (index, empty list in this task).
- `store.ts`: `mockDb` (typed state), `saveMockDb()`, `resetMockDb()`, `mockId()`, `isMockId(id)`; key `sessionStorage['contoh-db']`; files in a `Map<string, Blob>`.
- `isMissingEndpoint(err): boolean` in `errors.ts`; `<WaitingForBackend />` renders "Fitur ini menunggu backend." with one line on what it needs.
- Banner in Shell when `MOCK_ACTIVE`: "Mode data contoh: fitur yang belum ada di backend memakai data lokal browser ini."

- [ ] Tests: matching with params and query; unmatched → real adapter; handler PASS → real; 4xx → rejects `AxiosError` with `response.data.detail`; JSON string body parsed; `isMissingEndpoint` true for 404 `Not Found`/405, false for 404 with Indonesian detail. Run → fail.
- [ ] Implement; `npm run build` then confirm `check-no-mock` passes and fails when the marker is planted (manual check, then remove).
- [ ] Commit `feat(frontend): add dev-only sample-data layer`.

### Task 3: Master RO sample data

**Files:** create `src/api/mock/renja-2026-contoh.csv` (all rows of 5 units from the RENJA CSV: Sekretariat Dewan Pers, Sekretariat Komisi Informasi Pusat, Direktorat Pos dan Penyiaran, Direktorat Akselerasi Infrastruktur Digital, Direktorat Strategi & Kebijakan Teknologi Pemerintah Digital), `src/api/mock/csv.ts`, `src/api/mock/routes/masterData.ts`; extend `src/api/masterData.ts` (dataset types and calls). Test: `src/api/mock/__tests__/masterData.test.ts`.

**Interfaces — produces:** `parseCsv(text: string): string[][]` (quotes, BOM, CRLF); `splitCode(raw): CodeLabel | null` (first hyphen, trimmed; null when no code); `buildDataset(text, fiscal_year, filename)` → `{ dataset, rows, issues }`. `masterData.ts` adds `MasterRODataset`, `MasterROIssue`, `listDatasets(fiscal_year?)`, `importDataset(form)`, `getDatasetIssues(id)`, `activateDataset(id)`, `getUnits(fiscal_year)`.

**Decisions:** seed 2026 and 2027 active datasets from the CSV at first load. Activation supersedes the previous active dataset of that year. Rows with issues are excluded from dropdowns. Satker filter by `(unit_eselon1_code, unit_eselon2_code)` of `useAuth` user; ROCAN/Super Admin see all and may pass `unit_eselon2_code`. Same file + year → 409 with `id`. XLSX → 422 "Data contoh hanya membaca CSV."

- [ ] Tests: split `059.GH-Program Komunikasi Publik dan Media ` → `{code:'059.GH', name:'Program Komunikasi Publik dan Media'}`; missing column → 422; duplicate combination and missing value reported with row numbers; cascade queries return only children; Satker of unit (01, 12) does not see rows of (02, 12); activate supersedes. Run → fail.
- [ ] Implement; checks pass. Commit `feat(frontend): add Master RO sample data`.

### Task 4: Master RO page

**Files:** create `src/pages/MasterROPage.tsx`; modify `routes.tsx`, `Shell.tsx`. Test: `src/pages/__tests__/MasterROPage.test.tsx`.

Decisions per spec table; status badges draft/active/superseded ("Draf", "Aktif", "Digantikan"); issues shown in a panel; issue labels: missing_value "Nilai kosong", duplicate_combination "Kombinasi ganda", inconsistent_metadata "Metadata tidak konsisten", unparseable_code "Kode tidak terbaca". Activate asks for confirmation naming the year.

- [ ] Tests: list, import sends `file` + `fiscal_year` once, 409 duplicate message, issues listed, activate, waiting-for-backend state. Fail → implement → pass. Commit `feat(frontend): add Master RO page`.

### Task 5: Unit picker on the account form

**Files:** modify `src/pages/AccountsPage.tsx`; extend its test.

Decisions: fetch fiscal years, take the highest; fetch units; a single select "Unit kerja" listing `Eselon II name (Eselon I name)`; choosing fills the four fields. When either call fails or returns nothing, show the four text fields as now. Editing a Satker whose unit is not in the list keeps the current value as the selected option.

- [ ] Tests: select fills `unit_eselon1_code/name, unit_eselon2_code/name` in the POST; fallback to text fields on 404. Fail → implement → pass. Commit `feat(frontend): pick Satker unit from Master RO`.

### Task 6: Sample requests and pipeline

**Files:** create `src/api/mock/routes/reviewRequests.ts`, `src/api/mock/pipeline.ts`, `src/api/mock/samplePdf.ts`; extend `src/api/reviewRequests.ts` (`Progress`, `getProgress`, `retryReview`, `PIPELINE_STAGES` labels). Test: `src/api/mock/__tests__/reviewRequests.test.ts`.

**Interfaces — produces:** `stageStatesAt(startedAt: number, now: number, failAt?: number)` → stage array; `STAGE_MS = 3000`; `sampleResult(request)` → `ReviewResult`; `getProgress(id): Promise<Progress>`, `retryReview(id)`.

**Decisions:** stage labels: extraction "Ekstraksi TOR dan RAB", format_check "Pemeriksaan format", sectioning "Pemetaan bagian", reference_table_check "Pemeriksaan tabel acuan", retrieval "Pencarian dokumen acuan", substance_assessment "Penilaian substansi", categorization "Screening 2", aggregation "Penggabungan hasil". Sample request status derives from its run (`menunggu_review` for the first second, then `dalam_proses`, then `siap_diverifikasi`; seeded failed request fails at `substance_assessment` with message "Model penilai tidak merespons. Coba ulang reviu."). Overlay handlers per spec; list merge filters sample requests by `status` param and by owner for Satker. Finalize creates curation samples (stored for Task 9). PATCH final enforces `expected_revision` (409) and `change_reason` for status changes (422), same messages style as backend.

- [ ] Tests (fake timers): stages advance every 3 s; status becomes `siap_diverifikasi` after 8 stages; retry from `gagal` restarts, from others 409; backend id progress all `menunggu` and retry 503; POST with sample row creates sample request, with other row passes to backend; Satker sees only own sample requests; PATCH 409 on stale revision; finalize sets decision. Fail → implement → pass. Commit `feat(frontend): add sample requests and pipeline`.

### Task 7: Progress, retry and list filters

**Files:** create `src/components/PipelineProgress.tsx`; modify `RequestDetailPage.tsx`, `RequestListPage.tsx`; extend their tests.

Decisions: progress card lists 8 stages with badge (menunggu idle, berjalan wait, selesai ok, gagal bad, dilewati idle), times, message; `refetchInterval` 5000 while `request_status` is `menunggu_review`/`dalam_proses`; when the status changes, invalidate the request query. "Coba ulang reviu" (ROCAN, `gagal`) sends once. Waiting-for-backend state when progress endpoint missing. "Contoh" badge when `isMockId(id)` — expose `isSampleId` from a non-mock module (`src/api/sample.ts`) that reads a `contoh-` id prefix so pages do not import mock code. List filters: program, kegiatan, KRO, RO (selects from loaded snapshots), category, submitted from/to (date inputs); "Hapus filter".

- [ ] Tests: progress shows stage labels and stops polling when done (fake timers); retry once; filters narrow rows; Contoh badge. Fail → implement → pass. Commit `feat(frontend): show pipeline progress and list filters`.

### Task 8: Reference tables

**Files:** create `src/api/referenceTables.ts`, `src/api/mock/routes/referenceTables.ts`, `src/pages/ReferenceTablesPage.tsx`; modify routes, Shell. Tests: mock test + page test.

Decisions: types per spec assumptions. Extraction form: source = PDF upload or an existing reference document (select from `listReferenceDocuments`), type, year, pages. Job card polls every 2 s until `succeeded`/`failed`; "Unduh kandidat CSV". Import form: file CSV/XLSX, type, year, source document (required by contract), extraction id (prefilled from the last job), verification note (required). Validation report table; draft with errors cannot be activated. Rows view with search (debounced 300 ms), `limit` 50, next/previous. Mock: candidate CSV columns per §3.9; import validates required columns, numeric `besaran`, integer `source_page`.

- [ ] Tests: extraction lifecycle; candidate download; import with missing column shows report; activate disabled with errors; rows search sends `search`. Fail → implement → pass. Commit `feat(frontend): add reference tables`.

### Task 9: Curation

**Files:** create `src/api/curation.ts`, `src/api/mock/routes/curation.ts`, `src/api/mock/zip.ts`, `src/pages/CurationPage.tsx`; modify routes, Shell. Tests: zip test, mock test, page test.

Decisions: samples list filters status and inspection type; "Diubah ROCAN" badge when `changed_by_rocan`; detail panel shows input snapshot (criterion, evidence quotes, reference chunks, versions), AI item and final item side by side; approve/reject with optional note. Export form: inspection types (checkboxes), approved from/to; exports list polls while pending/processing; download as `dataset-<tanggal>.zip`. `zip.ts`: `makeZip(files: { name: string; content: string }[]): Blob` stored method with CRC32.

- [ ] Tests: zip local header signature and file names readable; approve sends `{status:'approved'}` once; export lifecycle and download. Fail → implement → pass. Commit `feat(frontend): add SFT data curation`.

### Task 10: Record keeping

**Files:** create `docs/frontend/integrasi-backend.md`, `src/api/mock/__tests__/record.test.ts`; modify `frontend/README.md`, both specs.

Decisions: document per spec "Record keeping". Test parses rows of the form ``| `METHOD /path` | … | contoh|overlay | …`` and compares the set with `ROUTES` (normalising `:id` ↔ `{id}`).

- [ ] Test first against an empty doc → fail; write doc → pass. Commit `docs: record front-end backend integration status`.

---

Final: whole-branch review by a fresh reviewer, one fix pass, then report.
