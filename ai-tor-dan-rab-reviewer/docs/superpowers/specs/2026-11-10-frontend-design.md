# Front-end rebuild: live endpoints

Date: 10 November 2026. Status: awaiting review.

## Goal

A working web UI for Satker, ROCAN and Super Admin, in Bahasa Indonesia, covering
every backend endpoint that is live today (`docs/api/runtime-status.md`). No mocked
data. Desktop-first; usable on a phone, not optimised for one.

## Out of scope

Pipeline progress, reference tables (BAS/SBM), Master RO import, curation,
notifications, and a separate dashboard page (the request list is the dashboard).
Each waits for its backend.

## Stack

What `frontend/package.json` already has: React 19, TypeScript, Vite, React Router,
TanStack Query, react-hook-form, zustand, axios, Vitest + Testing Library +
axios-mock-adapter. Plain CSS with tokens in `src/index.css`. No UI library.

New dependencies: `@fontsource/ibm-plex-sans` and
`@fontsource/ibm-plex-sans-condensed` only (self-hosted fonts; the app may run
without internet access).

## Existing code

| File | Action |
|---|---|
| `src/api/client.ts` | Keep. Change the refresh path to `/api/v1/auth/refresh`. |
| `src/hooks/useAuth.ts` | Keep the store and `sessionStorage` persistence. Login currently expects a `user` in the login response, which the backend does not send: after `POST /auth/login`, call `GET /auth/me`. `AuthUser` gains the four unit fields. Logout calls `POST /auth/logout`. |
| `src/components/FileUploader.tsx` | Keep. It silently drops a rejected file; make it show why. |
| `NotificationBell`, `useNotifications`, `ManageMasterROPage` and their tests and CSS | Delete. |
| `ManageUsersPage`, `SubmitRequestPage`, `ReviewRequestListPage`, `App.tsx`, `App.css` | Rewrite. |

All API paths are under `/api/v1`. Errors arrive as `{"detail": "..."}` and are shown
as returned (they are already in Indonesian); a 422 with a validation list shows the
first message per field.

## Routes

| Route | Role | Endpoints |
|---|---|---|
| `/masuk` | public | `POST /auth/login`, `GET /auth/me` |
| `/pengajuan` | satker, rocan | `GET /review-requests?status=&fiscal_year=` |
| `/pengajuan/baru` | satker | `GET /master-data/*`, `POST /review-requests` |
| `/pengajuan/:id` | satker (owner), rocan | `GET /review-requests/{id}`, `/versions`, `/documents/{tor\|rab}`, `/result`, `POST /resubmit` |
| `/pengajuan/:id/verifikasi` | rocan | `GET /result`, `PATCH /result/final`, `GET /result/history`, `POST /finalize` |
| `/checklist` | rocan | `GET/POST /checklists`, `GET /checklists/active`, `PUT /{id}/items`, `POST /{id}/activate` |
| `/dokumen-acuan` | rocan | `GET/POST /reference-documents`, `POST /{id}/reingest`, `/activate`, `/deactivate` |
| `/akun` | super_admin | `GET/POST /users`, `PUT/DELETE /users/{id}` |

`/` redirects to the role's first page (`/pengajuan` or `/akun`). One `RequireRole`
wrapper guards routes: signed out goes to `/masuk`, wrong role goes to the role's
first page. The rail shows only the role's own menu. The backend remains the real
access control.

## Pages

**Login.** NIP and password. A 401 shows the backend's message under the form.

**Request list.** Ruled table: title, RO code, year, category, status, submitted date,
version. Filters for status and year. ROCAN sees all requests with the status filter
as tabs in queue order (`siap_diverifikasi`, `gagal`, `dalam_proses`,
`menunggu_review`, then finished). Satker sees only their own and a "Ajukan review"
button. Empty state says what to do next.

**Submit form.** Three parts, as PRD §7.3: hierarchy (year, then Program, Kegiatan,
KRO, RO cascading; unit and priority shown read-only), title, description and
category K1 to K4, then TOR and RAB PDFs (20 MB each). The dropdowns call the
contract's `/master-data/*` endpoints (contract §3.3.2). These are not implemented
yet: when the fiscal-years call fails or returns nothing, the form shows "Data Master
RO belum tersedia" and the send button stays disabled. Sends as multipart; on 201,
goes to the detail page.

**Request detail.** Metadata and hierarchy snapshot, status, TOR/RAB opened in a new
tab (fetched as a blob with the bearer token, since a plain link cannot send it),
version history from `/versions`. When the status is `selesai_revisi`, the viewer is
the owner, this is the latest version and fewer than 3 resubmissions were used: a
resubmit form (two PDFs, optional title, description, category). Final result:
Satker sees items, decision and final category once finalised (404 before that
reads as "Hasil belum tersedia"). ROCAN sees a link to the verification editor.

**Verification editor.** Split view: PDF on the left (TOR/RAB switch), result sheet on
the right. Items are grouped by `inspection_type`, each with code, criterion,
explanation, evidence (source, page, quote), and `calculation` when present. Each
item shows the AI status from `hasil_ai` and the final status from `hasil_final`
side by side in the margin (see Visual identity). ROCAN can change status,
explanation and evidence; changing a status requires a reason. Saving sends only
changed items with `expected_revision`; a 409 shows "Hasil sudah diubah pengguna
lain" and reloads the result without discarding the unsaved text on screen.
Screening 2 shows claimed and recommended category and a final category select.
Finalise asks for decision, final category and an optional note, then returns to the
detail page. A history panel lists `/result/history`. When the status is not
`siap_diverifikasi`, the sheet is read-only. Result items are rendered to the shape
in contract §3.6.1; unknown fields are ignored and missing ones left blank, because
no pipeline writes results yet.

**Checklist.** Version list with the active one marked. Open a version to edit items
in two groups: Screening 1 (one or more items; inspection type, code, criterion,
instructions, pass criteria, source) and Screening 2 (exactly one categorisation
item). "Simpan sebagai versi baru" posts a new version; "Simpan perubahan" updates
in place; "Aktifkan" activates. `evidence_requirements` and `parent_item_id` are
preserved on save but not editable.

**Reference documents.** Table with title, type, number, year, validity, ingestion
status, chunk count and error message. Upload form: file (PDF, DOCX, XLSX), title,
type (the values in the backend's `VALID_CATEGORIES`), validity, number, year. A 409
duplicate links to the existing document. While any row is `pending` or
`processing`, the list refetches every 5 seconds. Row actions: re-ingest, activate,
deactivate.

**Accounts.** Table of users with a role filter. Create and edit in a side panel:
NIP, name, role, email, password (create only), active. For role `satker`, four unit
fields (Eselon I and II, code and name) as plain text and all required; for other
roles they are hidden and sent empty. Deactivate asks for confirmation.

## Structure

```
src/
  api/        client.ts, plus one file per resource (types and calls)
  hooks/      useAuth.ts
  components/ shell (rail + outlet), RequireRole, FileUploader, StatusMark, small form parts
  pages/      one file per route, with its test in __tests__/
  index.css   tokens, base, shared table and form styles
```

Each page owns its queries through TanStack Query. No global state beyond auth.

## Visual identity: Komdigi colours, "Meja Periksa" structure

Colours and logo follow komdigi.go.id (changed 10 November 2026 at the user's request;
the first palette was a violet "stamp ink" scheme). The structure stays a reviewer's
desk: documents that are checked, initialled in the margin, stamped.

| Token | Hex | Source on komdigi.go.id | Use |
|---|---|---|---|
| `--navy` | `#00336C` | footer | rail, login backdrop |
| `--stempel` | `#015198` | links and headings | primary actions, links, focus ring, stamp |
| `--cyan` | `#0093DD` | logo, accents | active nav marker, login card edge (never text) |
| `--tinta` | `#00070E` | body text | text |
| `--tinta-redup` | `#666A6E` | secondary text | secondary text |
| `--garis` | `#E5E7EB` | borders | table rules |
| `--stempel-pudar` | `#E6ECFE` | light tint | selected row |
| `--kertas` | `#FFFFFF` | page | content surface |
| `--paraf` | `#1E7B4F` | (app) | "Sesuai", approved, active |
| `--merah` | `#C4372C` | (app) | "Tidak sesuai", failed, destructive |
| `--kuning` | `#8F5E14` | (app) | waiting, needs ROCAN, process error |

Status colours are the app's own: Komdigi's red `#FE000B` and teal `#00B5AA` fail AA
as text on white. Logo: the white logo (as in the site footer) on the navy rail and on
the navy side of the login page; the colour logo is the favicon. Files in
`frontend/src/assets/` and `frontend/public/favicon.png`, downloaded from komdigi.go.id.

Refreshed on 10 November 2026 at the user's request ("terlalu kaku"): content sits in
white cards (14px radius, 1px border, no shadow) on `--latar #F3F6FB`; controls have an
8px radius; status marks are tinted pill badges; ROCAN queue tabs are pills with a count
per status; the rail has an icon per item; the login page is a navy side panel plus the
form. The side panel carries an inline SVG of a review desk (TOR and RAB pages with small
faces, a magnifier over a budget cell, a checklist card, a "Disetujui" stamp, and squares in
the Komdigi logo colours); decorative only, hidden below 720px. Shadows only on overlays (dialogs, the floating save bar).

Status is never colour alone: each mark has a glyph and a text label.

Type: Plus Jakarta Sans (an Indonesian typeface, Tokotype) for everything, weights
400–700; tabular figures for codes and money. Sentence case; no all-caps labels.

Layout: left-aligned. Rail with the role's menu and the signed-in name; content to the
right, max line length about 75 characters for prose. Tables sit inside a card with a
tinted header row.

Signature element: the margin of initials in the verification editor. Each item has
two marks, AI and ROCAN. When they agree, one quiet mark; when they differ, both,
with the AI's struck through.

Motion: one moment only, the stamp that lands on the result after finalising
("Disetujui" or "Perlu revisi"). Skipped under `prefers-reduced-motion`.

Floor: visible keyboard focus, labelled inputs, contrast AA, works at 360 px wide
(the editor stacks PDF above the sheet).

## Testing

Vitest, mocking `api/client` the way the existing page tests do. One test file per page covering its main path, plus:
the role guard (signed out, wrong role), login followed by `/auth/me`, the submit
form's disabled state without master data, and the editor's 409 path. `npm run
build`, `npm run lint` and `npm test` pass before each PR.

## Delivery

Four PRs, each on its own branch:

1. Shell, tokens, login, role guard, accounts. Removes the old pages.
2. Request list, submit form, detail, resubmit.
3. Checklist and reference documents.
4. Verification editor.

## Known limits

- The submit form cannot be completed until `/master-data/*` exists.
- The verification editor cannot be tried against real results until the pipeline
  writes them.
- Unit fields on accounts are free text until `/master-data/units` exists.
