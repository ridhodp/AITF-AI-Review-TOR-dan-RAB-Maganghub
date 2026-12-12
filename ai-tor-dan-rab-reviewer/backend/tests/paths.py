"""Path bersama untuk test API.

Diambil dari config yang sama dengan aplikasi, sehingga test tidak perlu
diubah bila prefix versi berubah. Pakai: ``from tests.paths import API``.
"""
from app.core.config import settings

API = settings.API_V1_PREFIX
