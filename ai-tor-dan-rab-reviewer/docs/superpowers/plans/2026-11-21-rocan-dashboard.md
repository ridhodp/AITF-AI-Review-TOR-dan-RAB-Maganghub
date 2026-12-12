# ROCAN Dashboard Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** ROCAN lands on a Dashboard that summarises one fiscal year: proposal outcomes, master data in use, proposals per satuan kerja, and new proposals over time.

**Architecture:** One endpoint, `GET /api/v1/dashboard?fiscal_year=`, computes every number with SQL aggregates (`api/dashboard.py` → `services/dashboard_service.py`). The page makes one request. It regroups the daily counts into week, month and year buckets in a pure function, and draws them with a plain-SVG bar chart.

**Tech Stack:** FastAPI, SQLAlchemy 2.0, PostgreSQL 16, pytest (integration on real Postgres); React 19, TanStack Query v5, react-router 7, vitest + Testing Library.

**Spec:** `docs/superpowers/specs/2026-11-21-rocan-dashboard-design.md`

## Global Constraints

- ROCAN only in this phase: the endpoint uses `require_role("rocan")`. Satker gets the dashboard in a later phase (spec "Satker phase").
- Count only the **latest version** of each proposal. A latest version is a row that no other row names in `parent_request_id`.
- Status buckets:
  - Lolos = `selesai_disetujui`.
  - Tidak lolos = `selesai_revisi`.
  - Dalam proses = `menunggu_review`, `dalam_proses`, `siap_diverifikasi`, `gagal`.
  - Menunggu verifikasi = `siap_diverifikasi`.
  - Total = Lolos + Tidak lolos + Dalam proses.
- The chart counts **new proposals**: rows with `parent_request_id IS NULL`, grouped per calendar day in WIB (`Asia/Jakarta`).
- No new dependencies, in either the backend or the frontend.
- UI copy is Indonesian and sentence case, matching the app.
- Commits: no `Co-Authored-By` line (user rule). The work stays on branch `feat/dashboard`, and a PR is opened at the end; never push to `main`.

## Review Focus

1. **Same Eselon II code under two Eselon I codes** (codes are unique only within their Eselon I): these are two rows in the per-unit table, not one. The test is in Task 1.
2. **A resubmitted proposal** (v1 `selesai_revisi`, then v2 `selesai_disetujui`): it counts once, as Lolos; the chart counts it once, on v1's day. The test is in Task 1.
3. **Submissions just after midnight WIB** (still the previous day in UTC): they land on the WIB day. The test is in Task 1.
4. **A fiscal year with no proposals**: the endpoint returns zeros and empty lists; the page shows an empty table text and the chart's empty text instead of crashing. The tests are in Task 1 and Task 3.
5. **Week and month edges** (a Sunday belongs to the week starting the Monday before; January follows December): the tests are in Task 2.

---

### Task 1: Backend `GET /dashboard`

**Files:**
- Create: `backend/app/schemas/dashboard.py`
- Create: `backend/app/services/dashboard_service.py`
- Create: `backend/app/api/dashboard.py`
- Modify: `backend/app/api/router.py` (import `dashboard`, `include_router(dashboard.router)` after `review_requests`)
- Test: `backend/tests/integration/test_dashboard.py`
- Docs:
  - `docs/api/contract.md`: new `#### 3.4.3 Dashboard ringkasan (ROCAN)` after §3.4.2.
  - `docs/api/runtime-status.md`: new `### Dashboard — /api/v1/dashboard (rocan)` after "Review requests".

**Interfaces:**
- Produces, for the frontend (Task 3), this JSON shape: `DashboardResponse`.
  ```python
  class RequestCounts(BaseModel): total: int; menunggu_verifikasi: int; lolos: int; tidak_lolos: int; dalam_proses: int
  class ActiveCount(BaseModel): total: int; active: int; inactive: int
  class MasterDataCounts(BaseModel): checklist: ActiveCount; reference_documents: ActiveCount; categories: ActiveCount; master_ro: ActiveCount
  class UnitSummary(BaseModel):
      unit_eselon1_code: str | None; unit_eselon1_name: str | None
      unit_eselon2_code: str | None; unit_eselon2_name: str | None
      total: int; lolos: int; tidak_lolos: int; dalam_proses: int
  class DailyCount(BaseModel): date: date; count: int
  class DashboardResponse(BaseModel):
      fiscal_year: int; requests: RequestCounts; master_data: MasterDataCounts
      units: list[UnitSummary]; daily: list[DailyCount]
  ```
- Produces: `dashboard_service.summary(db: Session, fiscal_year: int) -> dict[str, Any]`, shaped like `DashboardResponse`.

- [ ] **Step 1: Write the failing integration tests** in `tests/integration/test_dashboard.py`.

  Follow `test_review_request_list.py`:
  - a `world` fixture with users, plus a `request(...)` helper that takes `status`, `at`, `year=2027`, `parent=None` and the unit pair;
  - `client` overrides of `get_db` and `get_current_user`;
  - `pytestmark = pytest.mark.integration`.

  The helper's `hierarchy_snapshot` carries `unit_eselon1_code/_name` and `unit_eselon2_code/_name`. A child row gets `parent_request_id=parent.id` and `version_number=parent.version_number + 1`. `URL = f"{API}/dashboard"`.

  ```python
  def test_counts_the_latest_version_of_each_proposal_by_final_status(world, client):
      a1 = world.request(status=SELESAI_REVISI); world.request(status=SELESAI_DISETUJUI, parent=a1)
      world.request(status=SIAP_DIVERIFIKASI); world.request(status=SELESAI_REVISI); world.request(status=GAGAL)
      world.request(status=MENUNGGU_REVIEW, year=2026)           # other fiscal year
      body = client(world.rocan).get(URL, params={"fiscal_year": 2027}).json()
      assert body["requests"] == {"total": 4, "menunggu_verifikasi": 1, "lolos": 1, "tidak_lolos": 1, "dalam_proses": 2}

  def test_units_group_by_snapshot_pair_and_show_the_current_name(world, client, db_session):
      # unit list: E1 "Ditjen" / E2 "Direktorat Baru"; snapshot names are old.
      world.request(unit=("E1", "Ditjen Lama", "12", "Direktorat Lama"), status=SELESAI_DISETUJUI)
      world.request(unit=("E1", "Ditjen Lama", "12", "Direktorat Lama"), status=SIAP_DIVERIFIKASI)
      world.request(unit=("E3", "Itjen", "12", "Inspektorat"), status=SELESAI_REVISI)   # same E2 code, other E1
      units = client(world.rocan).get(URL, params={"fiscal_year": 2027}).json()["units"]
      assert [(u["unit_eselon1_code"], u["unit_eselon2_code"], u["unit_eselon2_name"], u["total"]) for u in units] == [
          ("E1", "12", "Direktorat Baru", 2), ("E3", "12", "Inspektorat", 1)]   # E3/12 not in the list → snapshot name
      assert (units[0]["lolos"], units[0]["tidak_lolos"], units[0]["dalam_proses"]) == (1, 0, 1)

  def test_daily_counts_new_proposals_per_wib_day(world, client):
      first = world.request(at=datetime(2026, 11, 18, 23, 30, tzinfo=WIB), status=SELESAI_REVISI)
      world.request(at=datetime(2026, 11, 19, 0, 30, tzinfo=WIB))          # 18 Nov 17:30 UTC
      world.request(at=datetime(2026, 11, 20, 9, 0, tzinfo=WIB), parent=first)   # resubmission: not new
      daily = client(world.rocan).get(URL, params={"fiscal_year": 2027}).json()["daily"]
      assert daily == [{"date": "2026-11-18", "count": 1}, {"date": "2026-11-19", "count": 1}]

  def test_master_data_counts(world, client, db_session, monkeypatch):
      # categories: K1 inactive (migration seeds K1–K4 active); master RO 2027: 2 active + 1 inactive, 2026 rows ignored;
      # reference documents: active, inactive, failed; checklist items stubbed through items_view.
      monkeypatch.setattr(dashboard_service, "items_view", lambda db: {"items": [{"enabled": True}, {}, {"enabled": False}]})
      body = client(world.rocan).get(URL, params={"fiscal_year": 2027}).json()["master_data"]
      assert body == {
          "checklist": {"total": 3, "active": 2, "inactive": 1},
          "reference_documents": {"total": 3, "active": 1, "inactive": 1},
          "categories": {"total": 4, "active": 3, "inactive": 1},
          "master_ro": {"total": 3, "active": 2, "inactive": 1},
      }

  def test_a_year_without_proposals_returns_zeros(world, client):
      body = client(world.rocan).get(URL, params={"fiscal_year": 2030}).json()
      assert body["requests"] == {"total": 0, "menunggu_verifikasi": 0, "lolos": 0, "tidak_lolos": 0, "dalam_proses": 0}
      assert body["units"] == [] and body["daily"] == []

  def test_only_rocan_reads_the_dashboard(world, client):
      assert client(world.satker).get(URL, params={"fiscal_year": 2027}).status_code == 403
      assert client(SimpleNamespace(id=uuid4(), role=UserRole.SUPER_ADMIN)).get(URL, params={"fiscal_year": 2027}).status_code == 403
      assert client(world.rocan).get(URL).status_code == 422
  ```

  The test file sets up the state each test needs:
  - `world`'s Master RO rows for 2027 (2 active, 1 inactive) and one 2026 row;
  - the unit list `UnitEselon1(code="E1", name="Ditjen")` with `UnitEselon2(code="12", name="Direktorat Baru")`;
  - K1 inactive and the three `ReferenceDocument` rows, built inside `test_master_data_counts`.
- [ ] **Step 2: Run the tests to verify they fail**

  Run from `backend/`:
  ```bash
  DATABASE_URL=postgresql+psycopg2://postgres:postgres@localhost:55432/tor_rab_db REDIS_URL=redis://localhost:56379/0 pytest tests/integration/test_dashboard.py -q
  ```
  This uses a throwaway `postgres:16` container on 55432 and `redis:7` on 56379; never the dev database.

  Expected: every test fails with 404 (route missing).

- [ ] **Step 3: Implement the schemas, `summary(db, fiscal_year)` and the router.**

  `dashboard_service`:
  - **Latest versions:** filter on `fiscal_year` and on `~exists().where(child.parent_request_id == ReviewRequest.id)`, with `child = aliased(ReviewRequest)`.
  - **Request counts:** one `select` with `func.count().filter(ReviewRequest.status.in_(...))` per bucket.
  - **Units:**
    - Group the latest versions by `hierarchy_snapshot["unit_eselon1_code"].astext` and `["unit_eselon2_code"].astext`.
    - Outer-join `UnitEselon1` on its code, then `UnitEselon2` on `(eselon1_id, code)`.
    - Name: `coalesce(current name, max(snapshot name))`, for both levels.
    - Order by `total desc`, then the Eselon II name.
  - **Daily:** filter `parent_request_id IS NULL` and `fiscal_year`. Group by `func.date(func.timezone("Asia/Jakarta", ReviewRequest.submitted_at))`, ascending.
  - **Master data:**
    - Checklist: `from app.services.checklist_service import items_view` (module-level import, so the test can patch it). Inactive means `item.get("enabled") is False`.
    - Dokumen acuan: total = all rows; active and inactive by `status`.
    - Kategori: `is_active`.
    - Master RO: rows with `fiscal_year`, by `is_active`.

  Router: `APIRouter(prefix="/dashboard", tags=["Dashboard"])` with `GET ""`, `response_model=DashboardResponse`, `fiscal_year: int = Query(..., ge=2020, le=2100)` and `_user=Depends(require_role("rocan"))`.

- [ ] **Step 4: Run the tests to verify they pass**

  Run the same command, then the full suite with `-q --ignore=tests/test_ingestion_pipeline.py`, then `ruff check .`.

  Expected: `test_dashboard.py` 6 passed; the full suite has no failures; ruff is clean.

- [ ] **Step 5: Write the API docs**

  Write §3.4.3 and the runtime-status section. Cover:
  - the response shape;
  - the status buckets;
  - the latest-version rule, and that the request list shows every version, so its count can be higher;
  - the WIB day rule;
  - that the checklist, reference document and category cards ignore `fiscal_year`.

- [ ] **Step 6: Commit**

  ```bash
  git add backend/app/schemas/dashboard.py backend/app/services/dashboard_service.py backend/app/api/dashboard.py backend/app/api/router.py backend/tests/integration/test_dashboard.py docs/api/contract.md docs/api/runtime-status.md
  git commit -m "feat(dashboard): GET /dashboard summarises one fiscal year for ROCAN"
  ```

### Task 2: Frontend chart buckets

**Files:**
- Create: `frontend/src/periods.ts`
- Test: `frontend/src/__tests__/periods.test.ts`. If `src/__tests__` does not exist, put the test next to `format.ts`'s tests, wherever those live.

**Interfaces:**
- Produces:
  ```ts
  export type Period = 'tanggal' | 'minggu' | 'bulan' | 'tahun'
  export const PERIOD_LABEL: Record<Period, string>   // 'Per tanggal' | 'Per minggu' | 'Per bulan' | 'Per tahun'
  export type Bucket = { key: string; label: string; count: number }
  export function todayInJakarta(now?: Date): string            // 'YYYY-MM-DD'
  export function buckets(daily: { date: string; count: number }[], period: Period, today: string): Bucket[]
  ```

  Bucket keys and labels by period:

  | Period | Key | Label | Number of buckets |
  |---|---|---|---|
  | `tanggal` | the date | `'18 Nov'` | 30 |
  | `minggu` | the week's Monday | the Monday as `'16 Nov'` | 12 |
  | `bulan` | `'YYYY-MM'` | `'Nov 2026'` | 12 |
  | `tahun` | `'YYYY'` | `'2026'` | from the first year with data to today's year |

  Buckets run oldest to newest, end at the bucket that contains `today`, and are zero-filled. Days outside the window are ignored.

- [ ] **Step 1: Write the failing tests**

  ```ts
  const daily = [{ date: '2026-11-16', count: 1 }, { date: '2026-11-22', count: 2 }, { date: '2026-11-23', count: 4 }, { date: '2025-12-31', count: 3 }]
  it('per tanggal: last 30 days ending today, zero-filled', () => {
    const result = buckets(daily, 'tanggal', '2026-11-23')
    expect(result).toHaveLength(30)
    expect(result[0].key).toBe('2026-10-25')
    expect(result.at(-1)).toEqual({ key: '2026-11-23', label: '23 Nov', count: 4 })
    expect(result.find((b) => b.key === '2026-11-17')!.count).toBe(0)
  })
  it('per minggu: weeks start on Monday; a Sunday joins the week before', () => {
    const result = buckets(daily, 'minggu', '2026-11-23')
    expect(result).toHaveLength(12)
    expect(result.slice(-2)).toEqual([{ key: '2026-11-16', label: '16 Nov', count: 3 }, { key: '2026-11-23', label: '23 Nov', count: 4 }])
  })
  it('per bulan: last 12 months across the year edge', () => {
    const result = buckets(daily, 'bulan', '2026-11-23')
    expect(result.map((b) => b.key)).toEqual(['2025-12', '2026-01', '2026-02', '2026-03', '2026-04', '2026-05', '2026-06', '2026-07', '2026-08', '2026-09', '2026-10', '2026-11'])
    expect(result[0]).toEqual({ key: '2025-12', label: 'Des 2025', count: 3 })
    expect(result.at(-1)!.count).toBe(7)
  })
  it('per tahun: from the first year with data to this year; only this year when empty', () => {
    expect(buckets(daily, 'tahun', '2026-11-23')).toEqual([{ key: '2025', label: '2025', count: 3 }, { key: '2026', label: '2026', count: 7 }])
    expect(buckets([], 'tahun', '2026-11-23')).toEqual([{ key: '2026', label: '2026', count: 0 }])
  })
  it('todayInJakarta uses the WIB date', () => {
    expect(todayInJakarta(new Date('2026-11-22T18:30:00Z'))).toBe('2026-11-23')
  })
  ```

- [ ] **Step 2: Run to verify they fail**

  Run from `frontend/`: `npx vitest run src/__tests__/periods.test.ts`

  Expected: FAIL, because the module is not found.

- [ ] **Step 3: Implement `periods.ts`**

  Do date arithmetic on `new Date(key + 'T00:00:00Z')` with `getUTC*` and `setUTC*`, so the browser's own time zone never matters.

  Labels:
  - `Intl.DateTimeFormat('id-ID', { day: 'numeric', month: 'short', timeZone: 'UTC' })` for days and weeks;
  - `{ month: 'short', year: 'numeric', timeZone: 'UTC' }` for months.

  If Intl gives a trailing dot or a different form in this Node version, assert what `id-ID` actually returns and keep that in the code. Keep the test's intent.

  `todayInJakarta`: `new Intl.DateTimeFormat('en-CA', { timeZone: 'Asia/Jakarta' }).format(now)`.

- [ ] **Step 4: Run to verify they pass**

  Run the same command. Expected: 5 passed.

- [ ] **Step 5: Commit**

  `git commit -m "feat(frontend): group daily proposal counts into day, week, month and year buckets"`

### Task 3: Dashboard page, chart, route, menu and home

**Files:**
- Create: `frontend/src/api/dashboard.ts`
- Create: `frontend/src/components/BarChart.tsx`
- Create: `frontend/src/pages/DashboardPage.tsx`
- Modify:
  - `frontend/src/routes.tsx`: `{ path: '/dashboard', lazy: page(() => import('./pages/DashboardPage')) }`, first in the `rocan` group.
  - `frontend/src/components/Shell.tsx`: first ROCAN menu item `{ to: '/dashboard', label: 'Dashboard', icon: 'dasbor' }`.
  - `frontend/src/components/Icon.tsx`: `dasbor: 'M4 4h7v7H4zM13 4h7v4h-7zM13 10h7v10h-7zM4 13h7v7H4z'`.
  - `frontend/src/hooks/useAuth.ts`: in `homeFor`, `rocan` → `'/dashboard'`.
  - `frontend/src/index.css`: the dashboard classes below.
- Test:
  - `frontend/src/pages/__tests__/DashboardPage.test.tsx`;
  - `frontend/src/components/__tests__/BarChart.test.tsx`;
  - update `frontend/src/hooks/__tests__/useAuth.test.ts`, and every test that expects ROCAN to land on `/pengajuan` (find them with `grep -rn "pengajuan" src --include=*.test.tsx`, then check the ones signed in as `rocan`).
- Docs: `docs/frontend/integrasi-backend.md`: add a `/dashboard` row ("real").

**Interfaces:**
- Consumes the `DashboardResponse` JSON from Task 1, and `buckets`, `PERIOD_LABEL`, `todayInJakarta` and `Period` from Task 2.
- Produces:
  - `api/dashboard.ts`: TS types mirroring Task 1's schema (`Dashboard`, `ActiveCount`, `UnitSummary`), `DASHBOARD_KEY = ['dashboard']`, and `getDashboard(fiscalYear: number): Promise<Dashboard>`, which calls `apiClient.get('/api/v1/dashboard', { params: { fiscal_year } })`.
  - `BarChart({ label, data }: { label: string; data: Bucket[] })`: an `<svg role="img" aria-label={label}>` with a fixed `viewBox` and `width="100%"`.
    - One `<rect>` per bucket, holding `<title>{`${b.label}: ${b.count}`}</title>`.
    - Gridlines at 0, half and max; the max is at least 1.
    - X labels for every bucket when there are 12 or fewer; otherwise every 5th, plus the last.
    - When every count is 0, render `<p className="kosong">Belum ada pengajuan baru pada rentang ini.</p>` instead of the chart.

- [ ] **Step 1: Write the failing tests**

  `BarChart.test.tsx`:
  - draws one titled bar per bucket: `getByRole('img', { name: 'Jumlah pengajuan' })`, and titles `'23 Nov: 4'`;
  - shows the empty text when all counts are 0.

  `DashboardPage.test.tsx`:
  - Mock `apiClient.get` by URL:
    - `/api/v1/master-data/fiscal-years` returns `[{ fiscal_year: 2026, active_row_count: 1 }, { fiscal_year: 2027, active_row_count: 670 }]`;
    - `/api/v1/dashboard` returns a fixture with the spec's example numbers.
  - Render with `renderAt(<DashboardPage />, { user: testUser('rocan') })`.

  ```tsx
  it('shows proposal and master-data cards for the latest fiscal year', async () => {
    expect(await screen.findByRole('group', { name: 'Total pengajuan' })).toHaveTextContent('3')
    expect(screen.getByRole('group', { name: 'Menunggu verifikasi' })).toHaveTextContent('1')
    expect(screen.getByRole('group', { name: 'Master RO' })).toHaveTextContent('670 aktif · 0 nonaktif')
    expect(apiClient.get).toHaveBeenCalledWith('/api/v1/dashboard', { params: { fiscal_year: 2027 } })
    expect(screen.getByLabelText('Tahun anggaran')).toHaveValue('2027')
  })
  it('lists each satuan kerja with its counts', ...)   // row 'DIREKTORAT INFORMASI PUBLIK' has 3 / 1 / 1 / 1
  it('asks again when another fiscal year is chosen', ...)   // selectOptions → called with { fiscal_year: 2026 }
  it('switches chart period without asking the server again', ...)   // click tab 'Per bulan' → tab aria-selected, get call count unchanged
  it('says so when there is no fiscal year yet', ...)   // years [] → 'Belum ada tahun anggaran. Tambahkan baris Master RO lebih dulu.'
  it('shows the empty-year text in the unit table', ...)   // units [] → 'Belum ada pengajuan pada tahun ini.'
  ```

  `useAuth.test.ts`: `expect(homeFor('rocan')).toBe('/dashboard')`.

- [ ] **Step 2: Run to verify they fail**

  Run: `npx vitest run src/pages/__tests__/DashboardPage.test.tsx src/components/__tests__/BarChart.test.tsx src/hooks/__tests__/useAuth.test.ts`

  Expected: FAIL, because the modules are missing and `homeFor` still returns `/pengajuan`.

- [ ] **Step 3: Implement**

  `DashboardPage`:
  - `usePageTitle('Dashboard')`.
  - Years: `useQuery({ queryKey: ['master-data', 'years'], queryFn: getFiscalYears, retry: false })`, the same key as `MasterROPage`.
  - The selected year comes from `?tahun=`, defaulting to the largest `fiscal_year`. It is a `<select id="tahun">` labelled "Tahun anggaran", in the `.kepala` header.
  - The dashboard query is `[...DASHBOARD_KEY, year]`, enabled when there is a year.
  - Subtitle: `Ringkasan tahun anggaran {year} · diperbarui {waktu(new Date(dataUpdatedAt).toISOString())}`.

  Sections, in order:
  1. **Pengajuan** cards. Each card is `<div className="angka …" role="group" aria-label={label}>` with a label `<p>` and a value `<strong>`. Tones:
     - Total: plain.
     - Menunggu verifikasi: `angka-kuning`.
     - Lolos: `angka-hijau`.
     - Tidak lolos: `angka-merah`.
  2. `<h2>Data master</h2>`, then 4 cards with the caption `{active} aktif · {inactive} nonaktif`.
  3. `.dasbor-dua`, a two-column grid:
     - `<section className="bagian">` "Ringkasan per satuan kerja": a table with the columns Satuan kerja | Total | Lolos | Tidak lolos | Dalam proses. The Eselon II name, with the Eselon I name in `<small>`; `–` when a name is null.
     - `<section className="bagian">` "Jumlah pengajuan": the subtitle "Pengajuan baru menurut tanggal diajukan"; a `.tab` tablist with the 4 periods (copy `RequestListPage`'s tab markup); and `<BarChart label={`Jumlah pengajuan baru ${PERIOD_LABEL[period].toLowerCase()}`} data={buckets(data.daily, period, todayInJakarta())} />`.
  - Errors use `errorMessage` in `p.pesan-error`, like the other pages.

  CSS (`index.css`; use only the existing tokens):
  - `.angka-grid`: `display: grid; grid-template-columns: repeat(auto-fit, minmax(13rem, 1fr)); gap: 1rem`.
  - `.angka`: `--kertas` background, `--garis` border, `--sudut` radius, `1.25rem` padding. The `strong` is about `2rem`.
  - Tone variants: `-kuning`, `-hijau`, `-merah`, using `--kuning-pudar`/`--kuning`, `--paraf-pudar`/`--paraf` and `--merah-pudar`/`--merah`.
  - `.dasbor-dua`: a two-column grid from `60rem` up, one column below.
  - Bars: `fill: var(--stempel)`.
  - Axis text: `fill: var(--tinta-redup)`, at a small font size.

- [ ] **Step 4: Run to verify they pass, then the whole frontend**

  Run, in this order:
  1. the Step 2 command;
  2. `npx tsc -b --noEmit`;
  3. `npx eslint src`;
  4. `npx vitest run`.

  Expected: all pass; tsc and eslint print nothing.

- [ ] **Step 5: Check it in the real app**

  Setup:
  - throwaway Postgres and Redis, as in Task 1;
  - `alembic upgrade head`;
  - `uvicorn app.main:app --port 8010` against that database;
  - a ROCAN user inserted with `hash_password`;
  - a few Master RO rows, units and review requests in two statuses;
  - Vite pointed at 8010 through a temporary config.

  Check:
  - after login, ROCAN lands on `/dashboard`;
  - the cards, table and chart show the seeded numbers;
  - the tabs regroup the chart;
  - the layout stacks on a phone-width window.

  Remove the containers, the temporary config and the screenshots afterwards.

- [ ] **Step 6: Write the integration doc, then commit**

  Add the `/dashboard` row to `docs/frontend/integrasi-backend.md`, then:

  ```bash
  git add frontend/src docs/frontend/integrasi-backend.md
  git commit -m "feat(frontend): ROCAN dashboard with proposal, master-data, unit and per-period summaries"
  ```

### Task 4: Pull request

- [ ] **Step 1:** Push `feat/dashboard`. Open the PR with `gh pr create --body-file`, using the pr skill template (Summary / Evidence / Merge Danger), ending with "🤖 Generated with [Claude Code](https://claude.com/claude-code)".
- [ ] **Step 2:** Wait for CI (backend and frontend). Report to the user and ask whether they merge it or want me to.
