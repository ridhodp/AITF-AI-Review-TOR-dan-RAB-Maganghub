# Front-end Rebuild Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A working UI in Bahasa Indonesia for Satker, ROCAN and Super Admin covering every backend endpoint that is live today.

**Architecture:** React Router routes behind one role guard, inside a shell with a left rail. Each page owns its TanStack Query calls through one API file per resource. Auth is the existing zustand store; nothing else is global.

**Tech Stack:** React 19, TypeScript, Vite, React Router 7, TanStack Query 5, react-hook-form, zustand, axios, Vitest + Testing Library. Plain CSS.

**Spec:** `docs/superpowers/specs/2026-11-10-frontend-design.md`. Read it first; the "Pages" and "Visual identity" sections are the acceptance criteria for each page and are not repeated here. API shapes: `docs/api/runtime-status.md` §3 and `docs/api/contract.md` §3.3, §3.6.

## Global Constraints

- All UI text in Bahasa Indonesia, sentence case, no all-caps labels.
- All API paths start with `/api/v1`.
- New dependencies: `@fontsource/ibm-plex-sans`, `@fontsource/ibm-plex-sans-condensed`. Nothing else.
- No UI library, no mocked data in the app, no gradients, no shadows.
- Colours only through the tokens in `src/index.css` (Task 1). Status is never colour alone: glyph and text label too.
- Every input has a label; focus is visible (2px `--stempel` outline); layout works at 360px wide.
- Every mutation button is disabled while its request is pending.
- Backend error text (`detail`) is shown as returned.
- Tests follow the existing pattern: `vi.mock('../../api/client')` with `get/post/put/patch/delete` as `vi.fn()`.
- All commands run in `frontend/`. Before each commit: `npm test`, `npm run lint`, `npm run build` all pass.
- Commit messages: conventional commits, no `Co-Authored-By` line.
- Four PRs, never push to `main`. PR 1 is the current branch `feat/frontend-rebuild`. Later branches start from `main` once the previous PR is merged, otherwise from the previous branch.

## Review Focus

1. Double click on any send/save button: exactly one request goes out. (Tests in Tasks 5, 9.)
2. Non-PDF or over-limit file: the uploader says why and the form cannot be sent. (Task 5.)
3. Result with `hasil_ai: null`, an item missing `evidence`/`explanation`, or an item in `hasil_final` with no match in `hasil_ai`: the page renders, blanks where data is missing. (Task 9.)
4. Stale session (tokens in `sessionStorage`, refresh rejected): the user lands on `/masuk`, not on a broken page. (Task 2.)
5. NIP and codes with leading zeros (`0812…`, RO `001`) are kept as strings end to end. (Task 3.)

## File map

```text
src/
  index.css                      tokens, base, shared .table/.field/.button/.panel styles
  main.tsx                       font imports, QueryClientProvider, RouterProvider
  routes.tsx                     route table
  test-utils.tsx                 renderAt()
  api/client.ts                  (existing) axios + refresh
  api/errors.ts                  errorMessage()
  api/users.ts  reviewRequests.ts  masterData.ts  results.ts  checklists.ts  referenceDocuments.ts
  hooks/useAuth.ts               (existing) auth store
  components/Shell.tsx  RequireRole.tsx  StatusMark.tsx  FileUploader.tsx
  pages/LoginPage.tsx  AccountsPage.tsx  RequestListPage.tsx  SubmitRequestPage.tsx
        RequestDetailPage.tsx  ChecklistPage.tsx  ReferenceDocumentsPage.tsx  VerificationPage.tsx
  pages/__tests__/<Page>.test.tsx
```

Page-specific CSS goes in `pages/<Page>.css` only when the shared classes are not enough.

---

## PR 1: shell, login, accounts

### Task 1: Tokens, fonts, auth fixes

**Files:**
- Modify: `package.json`, `src/index.css` (replace), `src/api/client.ts:123,152`, `src/hooks/useAuth.ts`
- Create: `src/api/errors.ts`, `src/test-utils.tsx`
- Test: `src/api/__tests__/errors.test.ts`, `src/hooks/__tests__/useAuth.test.ts`; update `src/api/__tests__/client.test.ts` for the new path

**Interfaces — produces:**
- CSS custom properties: `--kertas #FAFBF9`, `--meja #E8ECE9`, `--tinta #17232B`, `--stempel #3F3A9E`, `--paraf #1E7B4F`, `--merah #C4372C`, `--kuning #B7791F`, `--garis` (rule colour, `--tinta` at 14%), `--font` (IBM Plex Sans), `--font-sempit` (IBM Plex Sans Condensed). Shared classes: `.table`, `.field`, `.button`, `.button-primary`, `.button-danger`, `.panel`, `.kode` (condensed, tabular figures), `.pesan-error`, `.kosong` (empty state).
- `errorMessage(err: unknown): string` — `detail` string as is; `detail` array → first `msg`; no response → `"Tidak dapat terhubung ke server"`.
- `AuthUser = { id; nip; nama; role: UserRole; email: string | null; is_active: boolean; unit_eselon1_code; unit_eselon1_name; unit_eselon2_code; unit_eselon2_name: string | null }`.
- `useAuth().login(nip, password)`: `POST /api/v1/auth/login`, set tokens, then `GET /api/v1/auth/me`, then set user. `useAuth().logout()`: fire `POST /api/v1/auth/logout` with the refresh token (ignore its failure), then clear.
- `homeFor(role: UserRole): string` exported from `useAuth.ts` — `/akun` for `super_admin`, else `/pengajuan`.
- `renderAt(ui: ReactElement, opts?: { route?: string; path?: string; user?: AuthUser | null }): RenderResult` — wraps in a fresh `QueryClient` (`retry: false`) and `MemoryRouter`; when `path` is given, mounts `ui` at that route pattern so `useParams` works; sets `useAuth` state from `user`.

- [ ] **Step 1:** `npm install @fontsource/ibm-plex-sans @fontsource/ibm-plex-sans-condensed`
- [ ] **Step 2: Failing tests.**

```ts
// errors.test.ts
expect(errorMessage({ response: { data: { detail: 'NIP sudah terdaftar' } } })).toBe('NIP sudah terdaftar')
expect(errorMessage({ response: { data: { detail: [{ msg: 'Wajib diisi', loc: ['body', 'nama'] }] } } })).toBe('Wajib diisi')
expect(errorMessage(new Error('Network Error'))).toBe('Tidak dapat terhubung ke server')

// useAuth.test.ts (apiClient mocked)
// post resolves { data: { access_token: 'a', refresh_token: 'r' } }, get resolves { data: { id: '1', nip: '0812', nama: 'Rani', role: 'rocan' } }
await useAuth.getState().login('0812', 'rahasia123')
expect(apiClient.post).toHaveBeenCalledWith('/api/v1/auth/login', { nip: '0812', password: 'rahasia123' })
expect(apiClient.get).toHaveBeenCalledWith('/api/v1/auth/me')
expect(useAuth.getState().user?.nip).toBe('0812')
expect(homeFor('super_admin')).toBe('/akun'); expect(homeFor('satker')).toBe('/pengajuan')
```

- [ ] **Step 3:** Run `npm test`; the new tests fail.
- [ ] **Step 4:** Implement. In `client.ts` change both `/api/auth/refresh` strings to `/api/v1/auth/refresh`. Write `index.css` from the spec's Visual identity section: body on `--meja`, content surfaces on `--kertas`, weights 400/500/600 only, base 16px/1.5, `:focus-visible` outline, `@media (prefers-reduced-motion: reduce)` disabling animation.
- [ ] **Step 5:** `npm test` passes.
- [ ] **Step 6:** Commit `feat(frontend): add design tokens and fix auth against v1 API`.

### Task 2: Shell, role guard, login, routing

**Files:**
- Create: `src/routes.tsx`, `src/components/Shell.tsx`, `src/components/RequireRole.tsx`, `src/pages/LoginPage.tsx`
- Modify: `src/main.tsx`, `index.html` (`lang="id"`, title "Reviu TOR dan RAB")
- Delete: `src/App.tsx`, `src/App.css`, `src/components/NotificationBell.tsx`, `src/hooks/useNotifications.ts`, `src/pages/ManageMasterROPage.{tsx,css}`, `src/pages/ManageUsersPage.{tsx,css}`, `src/pages/SubmitRequestPage.tsx`, `src/pages/ReviewRequestListPage.tsx`, their tests, `src/assets/{hero.png,react.svg,vite.svg}`
- Test: `src/components/__tests__/RequireRole.test.tsx`, `src/pages/__tests__/LoginPage.test.tsx`

**Interfaces:**
- Consumes: `useAuth`, `homeFor`, `renderAt`, `errorMessage`.
- Produces: `<RequireRole roles={UserRole[]}>` (renders `<Outlet/>`); `<Shell>` (rail + `<Outlet/>`); `routes` array for `createBrowserRouter`. Route table exactly as the spec's Routes section; pages not built yet are omitted and added by their own task. `*` and `/` redirect to `homeFor(role)`.
- Rail menu: satker → "Pengajuan"; rocan → "Pengajuan", "Checklist", "Dokumen acuan"; super_admin → "Akun". Bottom of rail: user's name, role label ("Satker", "ROCAN", "Super Admin"), button "Keluar". At ≤720px the rail becomes a top bar.
- Login copy: heading "Masuk", fields "NIP" and "Kata sandi", button "Masuk". After login navigate to `homeFor(role)`. A signed-in user opening `/masuk` is redirected the same way.

- [ ] **Step 1: Failing tests.**

```tsx
// RequireRole.test.tsx — routes: /masuk → "halaman masuk", /akun → "halaman akun", /pengajuan guarded for ['satker','rocan'] → "isi"
renderRoutes('/pengajuan', null);                 expect(screen.getByText('halaman masuk')).toBeInTheDocument()
renderRoutes('/pengajuan', superAdmin);           expect(screen.getByText('halaman akun')).toBeInTheDocument()
renderRoutes('/pengajuan', satker);               expect(screen.getByText('isi')).toBeInTheDocument()
// stale session: user set, then useAuth.getState().logout() inside act → "halaman masuk"

// LoginPage.test.tsx
// login rejects with { response: { data: { detail: 'NIP atau kata sandi salah' } } }
await user.type(screen.getByLabelText('NIP'), '0812'); await user.type(screen.getByLabelText('Kata sandi'), 'x'); await user.click(screen.getByRole('button', { name: 'Masuk' }))
expect(await screen.findByText('NIP atau kata sandi salah')).toBeInTheDocument()
```

- [ ] **Step 2:** Run; fail.
- [ ] **Step 3:** Implement and delete the listed files.
- [ ] **Step 4:** `npm test && npm run lint && npm run build` pass.
- [ ] **Step 5:** Commit `feat(frontend)!: replace scaffold with routed shell, role guard and login`.

### Task 3: Accounts page

**Files:** Create `src/api/users.ts`, `src/pages/AccountsPage.tsx`; modify `src/routes.tsx`; test `src/pages/__tests__/AccountsPage.test.tsx`.

**Interfaces — produces:** `User` (= `AuthUser` + `created_at`, `updated_at`); `UserInput` (create body per runtime-status §3 Users); `listUsers(role?: UserRole): Promise<User[]>`; `createUser(input: UserInput)`; `updateUser(id: string, patch: Partial<UserInput> & { is_active?: boolean })`; `deactivateUser(id: string)` (DELETE).

Decisions: role filter is a `<select>` sent as `?role=`. Create/edit open in a side panel (`.panel`). Password field appears on create only, min 8 characters. When role ≠ `satker` the four unit fields are hidden and sent as `null`. Omit unchanged fields from the PUT body; never send `null` for `nama`/`nip` (known backend quirk). Deactivate uses `window.confirm("Nonaktifkan akun <nama>? Sesi aktifnya akan dicabut.")`. Inactive rows show a "Nonaktif" mark and an "Aktifkan" action (`updateUser(id, { is_active: true })`).

- [ ] **Step 1: Failing tests.**

```tsx
// list
expect(await screen.findByText('Rani ROCAN')).toBeInTheDocument()
// leading zero NIP survives create
await fill({ NIP: '0812', Nama: 'Budi', 'Kata sandi': 'rahasia123', Peran: 'ROCAN' }); await user.click(screen.getByRole('button', { name: 'Buat akun' }))
expect(apiClient.post).toHaveBeenCalledWith('/api/v1/users', expect.objectContaining({ nip: '0812', role: 'rocan', unit_eselon2_code: null }))
// satker shows unit fields and requires them
await user.selectOptions(screen.getByLabelText('Peran'), 'satker')
expect(screen.getByLabelText('Kode Unit Eselon II')).toBeRequired()
// 409 shown as returned
expect(await screen.findByText('NIP sudah terdaftar')).toBeInTheDocument()
```

- [ ] **Step 2:** Run; fail. **Step 3:** Implement. **Step 4:** All checks pass.
- [ ] **Step 5:** Commit `feat(frontend): add account management page`. Open PR 1.

---

## PR 2: Satker request pages

### Task 4: Request list

**Files:** Create `src/api/reviewRequests.ts`, `src/components/StatusMark.tsx`, `src/pages/RequestListPage.tsx`; modify `src/routes.tsx`; test `src/pages/__tests__/RequestListPage.test.tsx`.

**Interfaces — produces:**
- `RequestStatus = 'menunggu_review' | 'dalam_proses' | 'siap_diverifikasi' | 'selesai_revisi' | 'selesai_disetujui' | 'gagal'`; `Category = 'K1' | 'K2' | 'K3' | 'K4'`; `ReviewRequest` (all fields of `ReviewRequestResponse`, runtime-status §3; `hierarchy_snapshot: Record<string, unknown> | null`).
- `listRequests(f: { status?: RequestStatus; fiscal_year?: number })`, `getRequest(id)`, `getVersions(id)`, `createRequest(form: FormData)`, `resubmitRequest(id, form: FormData)`, `fetchDocumentUrl(id, kind: 'tor' | 'rab'): Promise<string>` (GET with `responseType: 'blob'`, returns an object URL; caller revokes).
- `Tone = 'ok' | 'bad' | 'wait' | 'idle'`; `<StatusMark tone label />` (glyphs ✓ ✗ ● ○, colours paraf/merah/kuning/tinta-muted).
- `requestStatus(s: RequestStatus): { tone: Tone; label: string }` — menunggu_review → idle "Menunggu reviu"; dalam_proses → idle "Sedang direviu"; siap_diverifikasi → wait "Siap diverifikasi"; selesai_revisi → bad "Perlu revisi"; selesai_disetujui → ok "Disetujui"; gagal → bad "Gagal".
- `CATEGORY_LABEL: Record<Category, string>` — K1 "RO Wajib", K2 "RO Prioritas Strategis", K3 "RO Strategis/Diskresioner", K4 "RO Non-Strategis".

Decisions: columns and tab order per spec. RO code column reads `hierarchy_snapshot` defensively (show "–" when absent). Year filter options are derived from the loaded rows. Row click goes to `/pengajuan/:id`. Empty states: Satker "Belum ada pengajuan. Ajukan reviu TOR dan RAB pertama Anda."; ROCAN "Tidak ada pengajuan dengan status ini."

- [ ] **Step 1: Failing tests:** rows render with status label "Siap diverifikasi"; clicking ROCAN tab "Gagal" calls `get` with `params: { status: 'gagal' }`; Satker sees link "Ajukan reviu" and ROCAN does not; empty list shows the Satker empty text.
- [ ] **Step 2–4:** Fail, implement, pass.
- [ ] **Step 5:** Commit `feat(frontend): add request list`.

### Task 5: Submit form

**Files:** Create `src/api/masterData.ts`, `src/pages/SubmitRequestPage.tsx`; modify `src/components/FileUploader.tsx`, `src/routes.tsx`; test `src/pages/__tests__/SubmitRequestPage.test.tsx`, `src/components/__tests__/FileUploader.test.tsx`.

**Interfaces — produces:** `CodeLabel = { code: string; name: string }`; `MasterRORow` (contract §3.3.1); `getFiscalYears(): Promise<{ fiscal_year: number }[]>`, `getPrograms(year)`, `getActivities(year, program_code)`, `getKros(year, program_code, activity_code)`, `getRos(year, program_code, activity_code, kro_code): Promise<MasterRORow[]>` — paths and query names per contract §3.3.2 under `/api/v1/master-data/`. `FileUploader` gains internal error text: "File harus berformat PDF" / "Ukuran file melebihi 20 MB" (uses `maxSizeMb`), shown in `.pesan-error`.

Decisions: changing a parent select clears all children. Each child query is `enabled` only when its parents are set. Unit Eselon I/II come from `useAuth().user`; priority from the selected `MasterRORow`. If the fiscal-years query errors or returns `[]`: show "Data Master RO belum tersedia. Pengajuan dapat dikirim setelah ROCAN mengaktifkan data Master RO." and disable "Kirim pengajuan". Multipart field names: `master_ro_row_id`, `fiscal_year`, `title`, `description`, `proposal_category`, `tor_file`, `rab_file`. Let axios set the multipart content type (pass `headers: { 'Content-Type': undefined }` or equivalent, since the client defaults to JSON). On 201 navigate to `/pengajuan/<id>`.

- [ ] **Step 1: Failing tests.**

```tsx
// no master data
get.mockRejectedValue({ response: { status: 404, data: { detail: 'x' } } })
expect(await screen.findByText(/Data Master RO belum tersedia/)).toBeInTheDocument()
expect(screen.getByRole('button', { name: 'Kirim pengajuan' })).toBeDisabled()
// cascade: choosing year then program requests activities with both params
expect(get).toHaveBeenCalledWith('/api/v1/master-data/activities', { params: { fiscal_year: 2026, program_code: '059.GH' } })
// full submit: FormData carries master_ro_row_id of the chosen RO and both files; double click sends once
await user.dblClick(screen.getByRole('button', { name: 'Kirim pengajuan' })); expect(post).toHaveBeenCalledTimes(1)
// FileUploader
upload(new File(['x'], 'a.docx', { type: 'application/msword' })); expect(screen.getByText('File harus berformat PDF')).toBeInTheDocument()
upload(bigPdf(21)); expect(screen.getByText('Ukuran file melebihi 20 MB')).toBeInTheDocument()
```

- [ ] **Step 2–4:** Fail, implement, pass.
- [ ] **Step 5:** Commit `feat(frontend): add submit form wired to master-data contract`.

### Task 6: Request detail, resubmit, Satker result

**Files:** Create `src/api/results.ts` (read side), `src/pages/RequestDetailPage.tsx`; modify `src/routes.tsx`; test `src/pages/__tests__/RequestDetailPage.test.tsx`.

**Interfaces — produces:** `ResultStatus = 'Sesuai' | 'Tidak Sesuai atau perlu revisi' | 'Terjadi Kesalahan pada proses'`; `Evidence`, `ResultItem` (contract §3.6.1, every field except `item_id` optional in the type); `HasilFinal`; `ReviewResult` (contract §3.6.2, `hasil_ai` nullable); `Decision = 'selesai_revisi' | 'selesai_disetujui'`; `getResult(id): Promise<ReviewResult>` (Satker receives the subset; missing keys are `undefined`); `resultStatus(s?: ResultStatus): { tone: Tone; label: string }` — Sesuai → ok "Sesuai"; Tidak Sesuai… → bad "Tidak sesuai"; Terjadi Kesalahan… → wait "Gagal diperiksa"; undefined → idle "–".

Decisions: document buttons "Buka TOR"/"Buka RAB" call `fetchDocumentUrl` then `window.open`. Result query has `retry: false`; a 404 renders "Hasil belum tersedia." Resubmit form shows only when all four spec conditions hold (latest = this id is the last entry of `/versions`); it shows "Sisa kesempatan revisi: N" with N = 3 − `resubmission_count`; on 201 navigate to the new version. ROCAN sees link "Buka verifikasi" to `/pengajuan/:id/verifikasi` when status is `siap_diverifikasi`, "Lihat hasil" otherwise when a result exists. Satker result is a read-only list grouped as in Task 9 (extract the grouping into `groupItems(items: ResultItem[]): { type: string; label: string; items: ResultItem[] }[]` in `results.ts`; labels: format_completeness "Format dan kelengkapan", substance "Substansi", tor_rab_alignment "Kesesuaian TOR dan RAB", reference_table "Tabel acuan", other/missing "Lainnya").

- [ ] **Step 1: Failing tests:** metadata and both file names render; result 404 → "Hasil belum tersedia."; resubmit form visible for owner Satker on latest `selesai_revisi` with count 1 ("Sisa kesempatan revisi: 2") and hidden when count is 3, when status differs, and for ROCAN; version list shows "Versi 1", "Versi 2".
- [ ] **Step 2–4:** Fail, implement, pass.
- [ ] **Step 5:** Commit `feat(frontend): add request detail, resubmit and final result`. Open PR 2.

---

## PR 3: checklist and reference documents

### Task 7: Checklist page

**Files:** Create `src/api/checklists.ts`, `src/pages/ChecklistPage.tsx`; modify `src/routes.tsx`; test `src/pages/__tests__/ChecklistPage.test.tsx`.

**Interfaces — produces:** `ChecklistItem` (fields of `ChecklistItemInput` in `backend/app/schemas/checklist.py`, plus index signature for unknown keys); `ChecklistVersion`; `listChecklists()`, `createChecklist(body: { nama_versi; screening_1_items; screening_2_items; activate: boolean })`, `updateChecklistItems(id, body)`, `activateChecklist(id)`.

Decisions: use `useFieldArray` for Screening 1. Inspection type select for Screening 1 offers "Format dan kelengkapan", "Substansi", "Kesesuaian TOR dan RAB"; the single Screening 2 item is fixed to `categorization` and cannot be removed. Items round-trip untouched keys (`item_id`, `parent_item_id`, `evidence_requirements`). The last Screening 1 item cannot be removed. "Simpan sebagai versi baru" asks for a version name and sends `activate: false`. With no versions: "Belum ada checklist. Buat versi pertama untuk memulai reviu." and an empty editor with one blank item in each group.

- [ ] **Step 1: Failing tests:** active version is marked "Aktif"; saving an edited criterion calls `put('/api/v1/checklists/<id>/items', …)` with `evidence_requirements` of the untouched item preserved; "Aktifkan" posts to `/activate`; remove button is disabled when one Screening 1 item remains; 422 detail is shown.
- [ ] **Step 2–4:** Fail, implement, pass.
- [ ] **Step 5:** Commit `feat(frontend): add checklist editor`.

### Task 8: Reference documents page

**Files:** Create `src/api/referenceDocuments.ts`, `src/pages/ReferenceDocumentsPage.tsx`; modify `src/routes.tsx`; test `src/pages/__tests__/ReferenceDocumentsPage.test.tsx`.

**Interfaces — produces:** `ReferenceDocument` (per `backend/app/schemas/reference_document.py`); `DOC_TYPES: Record<string, string>` copied from `backend/app/services/ingestion_data_acuan/categories.py` (rpjmn, rkp, renstra, sbm_bas, kepmen, pmk, perpres, direktif_presiden, pkpn, pn, lainnya with their labels); `listReferenceDocuments()`, `uploadReferenceDocument(form: FormData)`, `reingest(id)`, `setActive(id, active: boolean)` (POST `/activate` or `/deactivate`).

Decisions: `FileUploader` with `accept=".pdf,.docx,.xlsx"`, `maxSizeMb={100}`. Multipart fields: `file`, `title`, `doc_type`, `validity` (berlaku "Berlaku", draf "Draf", historis "Historis"), `number`, `effective_year` (omit when blank). Ingestion status labels: pending → idle "Menunggu"; processing → idle "Sedang diproses"; active → ok "Aktif"; failed → bad "Gagal" with `error_message` beneath; inactive → idle "Nonaktif". `refetchInterval` is 5000 while any row is pending/processing, else `false`. Actions per status: failed → "Proses ulang"; active → "Nonaktifkan"; inactive → "Aktifkan". On 409 the body is `{ detail, id }`; read `id` and show "Dokumen ini sudah pernah diunggah." while highlighting that row.

- [ ] **Step 1: Failing tests:** rows render with "Sedang diproses"; failed row shows its error message and "Proses ulang" posts to `/reingest`; upload sends FormData with `doc_type: 'pmk'` and no `effective_year` when blank; 409 shows the duplicate message.
- [ ] **Step 2–4:** Fail, implement, pass.
- [ ] **Step 5:** Commit `feat(frontend): add reference document management`. Open PR 3.

---

## PR 4: verification editor

### Task 9: Result sheet and saving

**Files:** Modify `src/api/results.ts`, `src/routes.tsx`; create `src/pages/VerificationPage.tsx`, `src/pages/VerificationPage.css`; test `src/pages/__tests__/VerificationPage.test.tsx`.

**Interfaces — produces:** `ItemEdit = { item_id: string; status?: ResultStatus; explanation?: string; evidence?: Evidence[]; change_reason?: string }`; `patchFinal(id, body: { expected_revision: number; items?: ItemEdit[]; final_category?: Category }): Promise<ReviewResult>`.

Decisions:
- Layout: grid, PDF pane (iframe on the `fetchDocumentUrl` blob, TOR/RAB toggle; object URLs revoked on change/unmount) and sheet pane; stacks at ≤900px. Clicking an evidence entry with source `tor`/`rab` and a page switches the pane and sets the iframe `src` to `<blobUrl>#page=<n>`.
- Items come from `hasil_final.items`, grouped by `groupItems`. AI status for an item = the `hasil_ai.items` entry with the same `item_id`; none → idle "–".
- Margin: two fixed columns headed "AI" and "ROCAN". Equal status → one `StatusMark` in the ROCAN column, AI column empty. Different → both, the AI mark with `text-decoration: line-through` and an accessible label "AI: <label>, diubah ROCAN".
- Edits live in local state `Record<item_id, ItemEdit>`. An item is dirty when any field differs from the server value. Status change shows a required "Alasan perubahan" field; "Simpan perubahan" is disabled while any dirty status lacks a reason or nothing is dirty. Evidence editing: remove an entry, or add one (source, page, quote).
- Save sends only dirty items and `expected_revision: hasil_final.revision`. Success: replace the query data, clear drafts. 409: show "Hasil sudah diubah pengguna lain. Data terbaru dimuat; periksa lalu simpan ulang." and refetch, keeping drafts.
- Screening 2 block: claimed category, recommended category, status, explanation, and a "Kategori final" select bound to `final_category` (saved through the same PATCH).
- Read-only (no inputs, no save) when the request status is not `siap_diverifikasi`.

- [ ] **Step 1: Failing tests.**

```tsx
// agree → one mark; differ → struck AI mark
expect(within(row('B.3')).getAllByRole('img')).toHaveLength(1)
expect(within(row('B.4')).getByLabelText('AI: Tidak sesuai, diubah ROCAN')).toBeInTheDocument()
// reason required
await user.selectOptions(within(row('B.5')).getByLabelText('Status'), 'Sesuai')
expect(screen.getByRole('button', { name: 'Simpan perubahan' })).toBeDisabled()
await user.type(within(row('B.5')).getByLabelText('Alasan perubahan'), 'Rasio sudah dikoreksi')
await user.dblClick(screen.getByRole('button', { name: 'Simpan perubahan' }))
expect(patch).toHaveBeenCalledTimes(1)
expect(patch).toHaveBeenCalledWith('/api/v1/review-requests/r1/result/final', { expected_revision: 3, items: [{ item_id: 'i5', status: 'Sesuai', change_reason: 'Rasio sudah dikoreksi' }] })
// 409 keeps the draft
patch.mockRejectedValueOnce({ response: { status: 409, data: { detail: 'x' } } })
expect(await screen.findByText(/Hasil sudah diubah pengguna lain/)).toBeInTheDocument()
expect(within(row('B.5')).getByLabelText('Alasan perubahan')).toHaveValue('Rasio sudah dikoreksi')
// sparse data: hasil_ai null, item with only item_id → renders, no throw
// read-only when request status is 'selesai_disetujui': no 'Simpan perubahan' button
```

- [ ] **Step 2–4:** Fail, implement, pass.
- [ ] **Step 5:** Commit `feat(frontend): add verification editor with AI and ROCAN margin`.

### Task 10: History, finalise, stamp

**Files:** Modify `src/api/results.ts`, `src/pages/VerificationPage.tsx`, `src/pages/VerificationPage.css`, `src/pages/RequestDetailPage.tsx`; extend `VerificationPage.test.tsx`.

**Interfaces — produces:** `HistoryEntry` (contract §3.6.3); `getHistory(id): Promise<HistoryEntry[]>`; `finalize(id, body: { decision: Decision; final_category: Category; note?: string }): Promise<ReviewResult>`.

Decisions: history is a collapsible "Riwayat perubahan" list (revision, field, old → new, reason, time), fetched when opened. "Finalisasi" is disabled while drafts are dirty ("Simpan perubahan terlebih dahulu"). It opens a `<dialog>` with decision radios ("Disetujui" / "Perlu revisi"), final category select prefilled from `hasil_final.final_category`, optional note (max 5000). On success navigate to `/pengajuan/:id` with router state `{ stamped: true }`; the detail page then plays the stamp once on its decision mark: a bordered, slightly rotated `--stempel` label reading "Disetujui" or "Perlu revisi", scaling 1.4 → 1 with opacity 0 → 1 over 300ms. No animation under reduced motion. The decision mark itself (without animation) shows on every finalised request.

- [ ] **Step 1: Failing tests:** opening history lists an entry "status: Tidak Sesuai atau perlu revisi → Sesuai"; "Finalisasi" disabled while a draft is dirty; confirming posts `{ decision: 'selesai_disetujui', final_category: 'K2' }` (no `note` key when blank) exactly once on double click; detail page of a finalised request shows the "Disetujui" mark.
- [ ] **Step 2–4:** Fail, implement, pass.
- [ ] **Step 5:** Commit `feat(frontend): add finalisation and change history`. Open PR 4.

---

## After PR 4

Update `frontend/README.md` (replace the Vite template text with: how to run, `VITE_API_BASE_URL`, the route table) in PR 4's last commit.
