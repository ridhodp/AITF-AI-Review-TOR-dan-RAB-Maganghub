# ROCAN dashboard

Date: 21 November 2026. Status: approved 21 November 2026 and implemented on
`feat/dashboard`. At the user's request the Satker phase (below) was built in the
same branch.

## Intent

ROCAN gets a **Dashboard** page that summarises what is in the app for one fiscal
year: how many proposals there are and how they ended, how much master data is in
use, which satuan kerja submitted, and when proposals came in. The user showed a
reference screenshot (another app's dashboard) with this layout. The page follows
this app's own look (colours, cards, tables, `Panel`-era components), not the
reference app's.

## Decisions taken with the user

- **Purpose:** a summary of what is on the website. Not a work queue, not a report
  export.
- **Approach A:** one endpoint, `GET /api/v1/dashboard?fiscal_year=YYYY`, returns
  every number on the page. The frontend makes one request and regroups the daily
  counts for the chart tabs without new requests.
- **Lolos / Tidak lolos count final statuses only:** `selesai_disetujui` is Lolos,
  `selesai_revisi` is Tidak lolos.
- Proposals that were not corrected stand as proposed (see "Calls" below):
  count only the latest version of each proposal; `gagal` counts as Dalam proses;
  the dashboard becomes ROCAN's first page.

## Approaches considered

| | Approach | Trade-off | |
|---|---|---|---|
| A | One summary endpoint | One request; all numbers from one query set, so they agree; easy to test | **chosen** |
| B | One endpoint per page section | More code; sections can disagree if a proposal arrives between requests | |
| C | Existing list endpoints | Lists are paged: the per-unit table and the chart need every row, so a new endpoint is needed anyway | |

## Goals

1. Fiscal-year selector; every number on the page follows it, except the checklist,
   reference document and category cards, which have no year.
2. Four proposal cards: **Total pengajuan**, **Menunggu verifikasi**, **Lolos**,
   **Tidak lolos**.
3. Four master-data cards, each a total with "N aktif · M nonaktif":
   **Checklist**, **Dokumen acuan**, **Kategori**, **Master RO** (selected year).
4. Table **Ringkasan per satuan kerja**: Satuan kerja, Total, Lolos, Tidak lolos,
   Dalam proses.
5. Bar chart **Jumlah pengajuan** with tabs **Per tanggal / Per minggu / Per bulan /
   Per tahun**.
6. ROCAN lands on the dashboard after login; it is the first menu item.

## Non-goals

- Clicking a card or row to open the filtered request list.
- Satker dashboard in this phase (designed below, built later). Super Admin
  dashboard.
- Export, printing, live refresh. The page refetches like every other query (on
  focus) and shows when it was last updated.

## Anti-goals

- Numbers that contradict each other on the page (for example a unit table that
  does not add up to the total card).
- A new chart dependency for a few bars.

## Definitions

A **proposal** is a chain of versions linked by `review_requests.parent_request_id`
(resubmission creates a new row). The dashboard counts **the latest version of
each proposal**: a row that no other row names as its parent.

```sql
NOT EXISTS (SELECT 1 FROM review_requests c WHERE c.parent_request_id = r.id)
```

The request list shows every version, so its count can be higher than the
dashboard's total. That difference is intended and is stated in the API docs.

Status buckets for latest versions in the selected `fiscal_year`:

| Bucket | Statuses |
|---|---|
| Lolos | `selesai_disetujui` |
| Tidak lolos | `selesai_revisi` |
| Dalam proses | `menunggu_review`, `dalam_proses`, `siap_diverifikasi`, `gagal` |
| Menunggu verifikasi (card only) | `siap_diverifikasi` (a subset of Dalam proses) |

Total = Lolos + Tidak lolos + Dalam proses.

Master data:

| Card | Total | Aktif / Nonaktif |
|---|---|---|
| Checklist | items of the checklist in force, as on the Checklist page | `enabled is not false` / `enabled is false` (same rule as the page's status filter) |
| Dokumen acuan | every document | `status = active` / `status = inactive`; documents still processing or failed count in the total only |
| Kategori | K1–K4 | `is_active` |
| Master RO | rows with the selected `fiscal_year` | `is_active` |

Per satuan kerja: latest versions grouped by the unit pair in
`hierarchy_snapshot` (`unit_eselon1_code`, `unit_eselon2_code`), the unit at the
time of submission. The name shown is the unit's current name from
`unit_eselon2`; when the pair is no longer in the unit list, the snapshot name.
Only units with at least one proposal appear, ordered by total descending, then
name.

Chart: **new proposals**, which are version-1 rows (`parent_request_id IS NULL`) of the
selected year, counted per calendar day in WIB (`Asia/Jakarta`, the same day rule
as the request list date filter). The sum of all days equals Total pengajuan.

## API

`GET /api/v1/dashboard?fiscal_year=2027`, role `rocan` only (others 403);
`fiscal_year` required, 2020–2100 (422 otherwise).

```json
{
  "fiscal_year": 2027,
  "requests": { "total": 3, "menunggu_verifikasi": 1, "lolos": 1, "tidak_lolos": 1, "dalam_proses": 1 },
  "master_data": {
    "checklist": { "total": 41, "active": 41, "inactive": 0 },
    "reference_documents": { "total": 10, "active": 10, "inactive": 0 },
    "categories": { "total": 4, "active": 4, "inactive": 0 },
    "master_ro": { "total": 670, "active": 670, "inactive": 0 }
  },
  "units": [
    {
      "unit_eselon1_code": "...", "unit_eselon1_name": "...",
      "unit_eselon2_code": "...", "unit_eselon2_name": "DIREKTORAT INFORMASI PUBLIK",
      "total": 3, "lolos": 1, "tidak_lolos": 1, "dalam_proses": 1
    }
  ],
  "daily": [{ "date": "2026-11-18", "count": 2 }]
}
```

`daily` lists only days with at least one new proposal, ascending. A year with no
proposals returns zeros, empty `units` and empty `daily`.

Backend layout follows the codebase: `api/dashboard.py` (router),
`schemas/dashboard.py`, `services/dashboard_service.py` (the queries). Counting
happens in SQL (`COUNT ... FILTER`, `GROUP BY`), not by loading rows.

## Frontend

```text
/dashboard  (RequireRole rocan, lazy like the other pages)
<DashboardPage>
  header: "Dashboard", "Ringkasan tahun anggaran {year} · diperbarui {time}"
          <select Tahun anggaran>   ← GET /master-data/fiscal-years, default the latest; kept in ?tahun=
  Pengajuan:   [Total] [Menunggu verifikasi] [Lolos] [Tidak lolos]
  Data master: [Checklist] [Dokumen acuan] [Kategori] [Master RO]
  <section Ringkasan per satuan kerja> table
  <section Jumlah pengajuan> tabs + <BarChart>
```

- Cards: a responsive grid, four across on wide screens and one or two across on a
  phone. Proposal cards use the existing status tones (waiting, ok, error).
- `BarChart`: plain SVG with no new dependency. Bars have a `<title>` with the
  exact count; the chart has an accessible name, and a text fallback when every
  bucket is zero ("Belum ada pengajuan baru pada rentang ini.").
- Chart buckets are built in the frontend from `daily`, ending today (WIB):
  - Per tanggal: the last 30 days.
  - Per minggu: the last 12 weeks, starting Monday.
  - Per bulan: the last 12 months.
  - Per tahun: every year from the first day with data to this year.

  Empty buckets show as zero. The grouping is a pure function with its own tests.
- Menu: **Dashboard** first for ROCAN, with a new icon. `homeFor('rocan')` becomes
  `/dashboard`. Page title "Dashboard".
- No fiscal years (no Master RO yet): the page says so instead of showing the
  cards.

## Testing

- Backend integration tests (PostgreSQL), each with a setup of a few requests:
  - status buckets;
  - latest-version rule (an approved resubmission counts once, as Lolos);
  - `fiscal_year` filter;
  - unit grouping by snapshot and current name, with fallback to the snapshot name;
  - WIB day boundary for `daily`;
  - master-data counts;
  - 403 for Satker and Super Admin, 422 without `fiscal_year`.
- Frontend:
  - page renders cards, table and chart from a mocked response;
  - year change refetches;
  - tab switch regroups without a request;
  - unit tests for the bucket function (week starts Monday, month and year edges,
    zero fill);
  - ROCAN's home is `/dashboard`.
- Docs: `docs/api/contract.md`, `docs/api/runtime-status.md`,
  `docs/frontend/integrasi-backend.md`.

## Satker phase (later, agreed shape)

The user wants Satker to have a dashboard too, built after the ROCAN one.
Agreed shape:

- **Same page, same endpoint**, content by role. No second page.
- **Satker counts per account**: requests filtered by `satker_id = current user`,
  the same rule as the Satker request list, so the numbers match that list.
  Not per unit.
- Satker sees the four proposal cards and the chart. The endpoint leaves out
  `master_data` and `units` for Satker (master data is ROCAN's; a per-unit table
  would have one row), and the page hides those sections.
- Satker's home and first menu item become Dashboard, then Pengajuan.

To keep this phase cheap, the ROCAN build keeps the request counting in one
function that takes the base query, so the Satker phase only adds the
`satker_id` filter and the role check.

## Calls made without the user (open to change)

1. Only the latest version of each proposal counts; the chart counts new proposals
   by first submission date.
2. `gagal` counts as Dalam proses.
3. Checklist, Dokumen acuan and Kategori cards ignore the year; Master RO follows it.
4. Dokumen acuan still processing or failed count in the total only.
5. Units without proposals in that year are not listed.
6. Chart windows: 30 days, 12 weeks, 12 months, all years, each ending today. For an
   older fiscal year the daily view can be empty; Per bulan or Per tahun show it.
7. Default year is the latest fiscal year in Master RO; the choice is kept in the URL.
8. Dashboard replaces Pengajuan as ROCAN's first page.
