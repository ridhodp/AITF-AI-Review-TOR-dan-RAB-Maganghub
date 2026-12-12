# API Contract

> **SUPERSEDED (27 Oktober 2026)** — Inventaris route lama. Target: `docs/api/contract.md`; status runtime: `docs/api/runtime-status.md`. Sebagian isi di bawah sudah tidak akurat terhadap kode.

Kontrak ini mencatat HTTP interface aplikasi. Endpoint dan schema yang ditandai **implemented** diturunkan dari router FastAPI saat ini; bagian **planned** bukan jaminan bahwa implementasi telah tersedia.

- API base path: `/api` (sebagian router lama tidak konsisten dan perlu dirapikan)
- Format JSON: UTF-8; upload menggunakan `multipart/form-data`
- Auth: `Authorization: Bearer <access_token>` untuk endpoint terproteksi
- Error umum: FastAPI `{"detail": "..."}`
- OpenAPI runtime: `/api/openapi.json`; Swagger UI: `/api/docs`
- Source implementation: `backend/app/api/`, `backend/app/schemas/`

For implementation status and endpoint-by-endpoint input/output details, see [`BACKEND_API_STATUS.md`](BACKEND_API_STATUS.md). The API contract below is the compact route inventory; it is not a readiness claim.

## Implemented endpoints

Istilah produk `Master RO` berarti master pilihan dropdown pengajuan Satker: Program → Kegiatan → KRO → RO beserta metadata Unit Eselon I/II dan Prioritas, bersumber dari dataset RENJA. CRUD `/api/master-ro` di bawah adalah legacy CRUD RO tunggal runtime, bukan implementasi master hierarchy produk. Endpoint hierarchy `/api/v1/master-data/*` masih proposal.

| Method | Path | Auth/role | Request | Response |
|---|---|---|---|---|
| POST | `/api/auth/login` | public | JSON `LoginRequest` | `TokenResponse` |
| POST | `/api/auth/refresh` | public | JSON `RefreshRequest` | `TokenResponse` |
| POST | `/api/auth/logout` | bearer | token/session per auth route | message |
| POST | `/api/users` | `super_admin` | JSON `UserCreate` | `UserResponse`, 201 |
| GET | `/api/users?role=` | `super_admin` | optional role query | `UserResponse[]` |
| PUT | `/api/users/{user_id}` | `super_admin` | JSON `UserUpdate` | `UserResponse` |
| DELETE | `/api/users/{user_id}` | `super_admin` | — | 204 |
| POST | `/api/master-ro` (legacy CRUD RO tunggal) | `rocan` | JSON `MasterROCreate` | `MasterROResponse`, 201 |
| GET | `/api/master-ro?search=&active=` (legacy CRUD RO tunggal) | bearer | optional filters | `MasterROResponse[]` |
| PUT | `/api/master-ro/{master_ro_id}` (legacy CRUD RO tunggal) | `rocan` | JSON `MasterROUpdate` | `MasterROResponse` |
| DELETE | `/api/master-ro/{master_ro_id}` (legacy CRUD RO tunggal) | `rocan` | — | 204 (soft deactivate) |

Catatan: `Master RO` pada definisi produk berarti seluruh master pilihan dropdown pengajuan Satker: Program → Kegiatan → KRO → RO beserta metadata Unit Eselon I/II dan Prioritas. CRUD runtime di atas bukan implementasi master produk; endpoint hierarchy `/api/v1/master-data/*` masih proposal.

| POST | `/api/review-requests` | `satker` | multipart: `nama_program`, `master_ro_id`, `tor_file`, `rab_file`, optional `deskripsi_program` | `ReviewRequestResponse`, 201 |
| GET | `/api/review-requests` | `satker`/`rocan` | optional `status`, `submitted_from`, `submitted_to`, `master_ro_id` | `ReviewRequestResponse[]` |
| POST | `/api/review-requests/{request_id}/resubmit` | `satker` | multipart: `tor_file`, `rab_file` | `ReviewRequestResponse`, 201 |
| POST | `/api/checklists` | `rocan` | multipart: `file` (.xlsx), `nama_versi` | `ChecklistVersionResponse`, 201 |
| GET | `/api/checklists` | `rocan` | — | version array |
| GET | `/api/checklists/active` | `rocan` | — | active checklist version |
| PUT | `/api/checklists/{checklist_id}/items` | `rocan` | JSON `ChecklistItemsUpdate` | checklist version |
| GET | `/api/notifications` | bearer | — | unread notification array |
| PUT | `/api/notifications/{notification_id}/read` | bearer | — | notification |
| POST | `/api/doc-acuan` | `rocan` | multipart: `file` (PDF), `nama` | 202: `{id,status,task_id}` |
| GET | `/api/doc-acuan` | `rocan` | — | document metadata array |
| PUT | `/api/doc-acuan/{doc_id}/deactivate` | `rocan` | — | `{id,status}` |
| GET | `/api/health` | public | — | health object |

## DTO highlights

`LoginRequest`:

```json
{"nip":"<NIP>","password":"<password>"}
```

`TokenResponse`:

```json
{"access_token":"<JWT>","refresh_token":"<JWT>","token_type":"bearer","expires_in":1800}
```

`RefreshRequest`:

```json
{"refresh_token":"<JWT>"}
```

Review-request upload uses multipart field names shown above. PDF extension, MIME and signature are validated. The response currently contains internal storage paths; do not expose these fields to external users until the response schema is revised.

## Implemented but not end-to-end verified

Document-acuan upload records a pending document and dispatches a Celery job. The worker calls campus Docling, normalizes chunks, embeds and upserts to Qdrant, then updates PostgreSQL status. The API has not yet been verified against live Docling/Qdrant, and the worker currently relies on local file storage. The current implementation's validation and maximum upload size also need alignment with the project config before production.

## Known contract issues to resolve

1. `review_requests.py` router prefix is `/review-requests` (without `/api`), while other routes use `/api/...`; thus actual paths are `/review-requests`, not `/api/review-requests` as the API base convention and older requirements expect. Resolve with router prefix before frontend integration; do not treat this document as evidence it is corrected.
2. Notification router is mounted at `/notifications`, actual `/notifications`, not `/api/notifications`.
3. There is no review-execution/results API yet; submission/listing do not mean AI review is implemented.
4. No login UI/session gate or document-acuan UI has been confirmed here; backend contract alone does not imply frontend integration.
5. Checklist upload request/response and authentication should be checked against `/api/openapi.json` at runtime when dependencies are installed and app starts.
6. Ingestion endpoint currently accepts PDF only; deactivate does not yet remove/filter vectors in Qdrant.

## Tim 1 → Tim 2 data integration

The separate integration contract is in `docs/api/team1-team2/README.md`; its machine-readable JSON Schema is `docs/api/team1-team2/tor-rab-review-request.schema.json`. This is a **draft proposal**, not an implemented endpoint. It defines JSON metadata, file references/checksums, ministry/unit/program/KRO/RO components, source locators, extraction provenance, and review options. Both teams must confirm exact official codes, document-transfer mechanism, extraction ownership, auth, idempotency, response and result callback before backend implementation.

## Planned next contract sections

Review jobs/results and citations, task progress/SSE, document versions, audit events, and consistent pagination/error envelopes should be specified against the approved `.kiro` requirements before implementation. Do not silently change `.kiro` requirements/design/tasks as part of contract authoring.
