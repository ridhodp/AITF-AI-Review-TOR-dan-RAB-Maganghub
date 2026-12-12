# AITF Linear Workspace Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Mengubah workspace AITF menjadi alur linear `01-source-data → 02-ingestion → 03-retrieval → 04-llm → 05-backend → 06-docs` tanpa kehilangan file.

**Architecture:** Folder 01–03 merepresentasikan pekerjaan Tim Extraction/Chunking dan mengikuti repository private `ingestion-data-acuan`. Folder 04–06 memuat pekerjaan Tim Radish. Migrasi memakai manifest checksum sebelum/sesudah; file lama yang tidak aktif dipindah ke `archive`, bukan dihapus.

**Tech Stack:** macOS filesystem, Python standard library, SHA-256, JSON, Markdown, unittest.

**Spec:** `docs/superpowers/specs/2026-10-23-aitf-linear-workspace-design.md`

## Global Constraints

- Tidak menghapus file apa pun.
- Tidak mengubah isi dokumen PDF, DOCX, XLSX, notebook, JSONL, atau output lama.
- Tidak menyalin credential atau `.env` ke dokumentasi.
- Root `/Users/rpurusa/Downloads/aitf` bukan Git repository; tidak membuat commit.
- Repository GitHub `ingestion-data-acuan` tetap canonical untuk kode Tim Extraction/Chunking.
- Perpindahan harus idempotent dan berhenti bila target sudah berisi file berbeda.

---

### Task 1: Migration manifest and safety check

**Files:**
- Create: `scripts/workspace_manifest.py`
- Create: `tests/test_workspace_manifest.py`
- Create: `archive/manifests/before-migration.json`

**Interfaces:**
- Produces: `build_manifest(root: Path, excluded_roots: set[str]) -> dict`
- Produces: manifest berisi path relatif, size, dan SHA-256 setiap file.

- [ ] Tulis test yang membuat file sementara dan memastikan manifest stabil, mendeteksi isi berbeda, serta mengabaikan manifest output.
- [ ] Jalankan `python3 -m unittest tests.test_workspace_manifest -v`; pastikan gagal karena modul belum ada.
- [ ] Implementasikan `workspace_manifest.py` hanya dengan standard library.
- [ ] Jalankan test sampai lulus.
- [ ] Generate `archive/manifests/before-migration.json` dari workspace saat ini.
- [ ] Catat jumlah file dan total byte pada manifest.

### Task 2: Create linear skeleton and ownership docs

**Files:**
- Create: `README.md`
- Create: `01-source-data/README.md`
- Create: `02-ingestion/README.md`
- Create: `03-retrieval/README.md`
- Create: `04-llm/README.md`
- Create: `05-backend/README.md`
- Create: `06-docs/README.md`
- Create: `archive/README.md`

**Interfaces:**
- Consumes: struktur pada design spec.
- Produces: entry point dan batas ownership per tahap.

- [ ] Buat skeleton folder tanpa memindahkan file.
- [ ] Root README menjelaskan flow linear dan link tiap tahap.
- [ ] README 01–03 menyebut canonical repository `ingestion-data-acuan`, status implemented/proposed, dan handoff Top-K.
- [ ] README 04–06 menjelaskan scope Tim Radish, kontrak LLM, backend integration, dan dokumentasi.
- [ ] README archive menjelaskan bahwa isinya retained, bukan obsolete untuk dihapus.
- [ ] Verifikasi seluruh link relatif menunjuk file yang ada.

### Task 3: Move source data into stage 01

**Files:**
- Move: `Kebutuhan Data UGM Batch 2/1. Checklist review/` → `01-source-data/checklist/`
- Move: `Kebutuhan Data UGM Batch 2/2. Dokumen pendukung (kepmen, dll)/` → `01-source-data/reference/`
- Move: `Kebutuhan Data UGM Batch 2/3. Template TOR dan RAB/` → `01-source-data/templates/`
- Move: `Kebutuhan Data UGM Batch 2/4. TOR yang dimasking/` → `01-source-data/tor/masked/`
- Move: `Kebutuhan Data UGM Batch 2/5. contoh TOR asli (5 TOR)/` → `01-source-data/tor/original/`
- Move: `Kebutuhan Data UGM Batch 2/7. RAB yang dimasking/` → `01-source-data/rab/masked/`
- Move: remaining data folders → `01-source-data/supporting/`

**Interfaces:**
- Produces: canonical local source paths.

- [ ] Buat tabel source→target pada script migrasi.
- [ ] Dry-run: cetak seluruh perpindahan; fail pada collision.
- [ ] Jalankan perpindahan dengan `Path.rename()` pada filesystem yang sama.
- [ ] Pertahankan nama file asli; jangan normalisasi nama dokumen.
- [ ] Pastikan folder `Kebutuhan Data UGM Batch 2` kosong sebelum dipindah ke archive sebagai container lama.

### Task 4: Organize ingestion and retrieval artifacts

**Files:**
- Move: `docs/llm-pipeline/catalogs/query-substansi.json` → `03-retrieval/queries/query-substansi.json`
- Move: `docs/llm-pipeline/catalogs/criterion-query-mapping.json` → `03-retrieval/queries/criterion-query-mapping.json`
- Move: local `notebook-GT` package if retained → `03-retrieval/ground-truth/`
- Create: `02-ingestion/github-reference.md`
- Create: `03-retrieval/examples/top-k-contract.json`

**Interfaces:**
- Stage 02 documents actual GitHub payload: `document_id`, `title`, `category`, `source_file`, `chunk_index`, `text`, `headings`, `page_numbers`.
- Stage 03 adds: `evidence_id`, `rank`, `score`.

- [ ] Document implemented ingestion endpoints exactly as observed.
- [ ] Mark search API, TOR ingestion, PostgreSQL, and versioning as not implemented.
- [ ] Preserve GT fields under `ground-truth`; label them forbidden from production prompts.
- [ ] Validate all moved JSON with `python3 -m json.tool`.

### Task 5: Consolidate Tim Radish under stage 04

**Files:**
- Move active `radish-pilot/notebook_v2/` → `04-llm/src/notebook_v2/`
- Move `radish-pilot/build_notebook_v2.py` → `04-llm/src/build_notebook_v2.py`
- Move `radish-pilot/AITF_End_to_End_Kaggle_v2.ipynb` → `04-llm/notebooks/`
- Move `radish-pilot/tests/` → `04-llm/tests/`
- Move active output v4/v5 if present → `04-llm/outputs/`
- Move LLM contract examples from `docs/llm-pipeline/examples/` → `04-llm/contracts/examples/`
- Move `docs/llm-pipeline/04-input-output-contract.md` → `04-llm/contracts/README.md`

**Interfaces:**
- Produces: one active location for LLM code, notebook, contracts, tests, outputs.

- [ ] Move files with collision checks.
- [ ] Update `build_notebook_v2.py` root/path assumptions for its new location.
- [ ] Update test imports to resolve `04-llm/src` explicitly.
- [ ] Update Kaggle upload references or preserve a documented export step.
- [ ] Run `python3 -m unittest discover -s 04-llm/tests -v`; expected 20 tests pass.
- [ ] Build notebook; parse every generated code cell after removing notebook magics.

### Task 6: Move backend and consolidate documentation

**Files:**
- Move: `backend/` → `05-backend/implementation/`
- Move cross-team docs from `docs/llm-pipeline/` → `06-docs/`
- Move design/spec/plan documents → `06-docs/design/`
- Update: root and stage README links.

**Interfaces:**
- Produces: stage 05 backend artifact; stage 06 canonical documentation.

- [ ] Move backend directory without changing source contents.
- [ ] Preserve backend internal relative links by keeping its subtree intact.
- [ ] Move documentation by subject: workflow, scope, inventory, decisions.
- [ ] Search for stale `backend/`, `radish-pilot/`, `Kebutuhan Data UGM Batch 2/`, and `docs/llm-pipeline/` references.
- [ ] Update only references whose target moved; retain historical path mentions when explicitly labeled historical.

### Task 7: Archive remaining root clutter

**Files:**
- Move older notebooks → `archive/old-notebooks/`
- Move older Radish outputs → `archive/old-outputs/`
- Move screenshots/images → `archive/screenshots/`
- Move NDA and uncategorized artifacts → `archive/miscellaneous/`
- Move old empty containers → `archive/legacy-folders/`

**Interfaces:**
- Produces: clean root containing only numbered stages, archive, README, and scripts/tests needed for workspace integrity.

- [ ] Classify each remaining root entry explicitly.
- [ ] Do not archive hidden OS files until recorded in manifest.
- [ ] Move entries; do not delete duplicates.
- [ ] List any ambiguous item in `archive/README.md` with its former path.

### Task 8: End-to-end integrity verification

**Files:**
- Create: `archive/manifests/after-migration.json`
- Create: `06-docs/migration-report.md`

**Interfaces:**
- Consumes: before/after manifests.
- Produces: evidence that all original content remains present.

- [ ] Generate after manifest excluding both manifest files themselves.
- [ ] Compare multisets of `(sha256, size)` before and after; every original file must exist exactly once unless explicitly recorded as duplicated before migration.
- [ ] Verify all JSON files under stages 03–04 parse successfully.
- [ ] Run Tim Radish unit tests and notebook build.
- [ ] Search root for unexpected files outside allowed top-level entries.
- [ ] Write migration report with counts, test results, moved paths, and unresolved ambiguities.

## Self-review

- Spec coverage: ownership, no-delete rule, linear stages, GitHub alignment, archive strategy, path repair, and verification covered.
- Placeholder scan: no implementation placeholders.
- Scope: one filesystem migration with dependent path updates; suitable as one plan.
