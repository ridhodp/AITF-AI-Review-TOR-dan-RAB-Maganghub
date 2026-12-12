"""Batas percobaan login yang gagal, per username (bukan per akun yang ada).

Setelah ``LOGIN_MAX_FAILED_ATTEMPTS`` kali gagal, username itu tidak bisa dicoba lagi
sampai ``LOGIN_LOCKOUT_MINUTES`` sejak kegagalan pertama lewat. Ini jeda sementara,
bukan penguncian akun: penguncian permanen bisa dipakai orang lain untuk mengunci
akun ROCAN dengan sengaja. Login yang berhasil mengosongkan hitungan.

- Hitungan berlaku untuk username apa pun, termasuk yang tidak ada, agar respons
  username terdaftar dan tidak terdaftar tetap sama.
- Penghitung disimpan di Redis (kunci ``login:gagal:<username huruf kecil>``) dengan
  masa berlaku, sehingga hilang sendiri.
- Bila Redis tidak bisa dihubungi, batas ini dilewati (dicatat di log): login sendiri
  tetap butuh Redis untuk menyimpan sesi dan akan dijawab 503.
"""
from __future__ import annotations

import logging

from app.core.config import settings

logger = logging.getLogger(__name__)

_PREFIX = "login:gagal:"


def _key(username: str) -> str:
    return _PREFIX + username.strip().lower()


def _window() -> int:
    return settings.LOGIN_LOCKOUT_MINUTES * 60


def seconds_until_allowed(redis, username: str) -> int | None:
    """Detik sampai username boleh dicoba lagi, atau ``None`` bila belum mencapai batas."""
    if redis is None:
        return None
    try:
        key = _key(username)
        failures = int(redis.get(key) or 0)
        if failures < settings.LOGIN_MAX_FAILED_ATTEMPTS:
            return None
        ttl = redis.ttl(key)
        if ttl is None or ttl < 0:
            # Kunci tanpa masa berlaku (mis. expire gagal dipasang): jangan sampai terkunci selamanya.
            redis.expire(key, _window())
            return _window()
        return max(int(ttl), 1)
    except Exception as exc:  # Redis bermasalah: lebih baik tanpa batas daripada semua orang tidak bisa login
        logger.warning("Batas percobaan login tidak dapat diperiksa: %s", type(exc).__name__)
        return None


def record_failure(redis, username: str) -> None:
    """Catat satu kegagalan. Masa berlaku dihitung dari kegagalan pertama."""
    if redis is None:
        return
    try:
        key = _key(username)
        if redis.incr(key) == 1:
            redis.expire(key, _window())
    except Exception as exc:
        logger.warning("Kegagalan login tidak dapat dicatat: %s", type(exc).__name__)


def clear(redis, username: str) -> None:
    """Login berhasil: hitungan kegagalan username itu dikosongkan."""
    if redis is None:
        return
    try:
        redis.delete(_key(username))
    except Exception as exc:
        logger.warning("Hitungan kegagalan login tidak dapat dikosongkan: %s", type(exc).__name__)
