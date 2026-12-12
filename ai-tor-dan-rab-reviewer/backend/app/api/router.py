"""Pengumpul seluruh router API publik.

Setiap router hanya menyebut nama resource-nya (mis. ``/auth``). Prefix versi
dipasang sekali di ``main.py`` lewat ``settings.API_V1_PREFIX``, sehingga router
baru cukup didaftarkan di sini tanpa menulis ``/api/v1`` lagi.
"""
from fastapi import APIRouter

from app.api import auth, categories, checklist_items, checklists, dashboard, health, master_ro, reference_documents, reference_tables, results, review_request_drafts, review_requests, units, users

api_router = APIRouter()
api_router.include_router(auth.router)
api_router.include_router(users.router)
api_router.include_router(units.router)
api_router.include_router(master_ro.router)
api_router.include_router(review_requests.router)
api_router.include_router(review_request_drafts.router)
api_router.include_router(dashboard.router)
api_router.include_router(results.router)
api_router.include_router(checklists.router)
api_router.include_router(checklist_items.router)
api_router.include_router(categories.router)
api_router.include_router(reference_documents.router)
api_router.include_router(reference_tables.router)
api_router.include_router(health.router)
