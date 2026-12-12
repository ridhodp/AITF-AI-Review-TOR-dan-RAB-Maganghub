"""Pecah section TOR menjadi chunk dan selalu ambil Top-K, walaupun skornya rendah.

Hanya pustaka standar. Peringkat memakai BM25 ditambah bonus section dari Panduan Pengecekan.
Ini pengganti sementara sampai retriever tim retrieval dipakai.
"""
from __future__ import annotations

import math
import re
from collections import Counter

MAX_WORDS = 120
SECTION_BONUS = 2.0
TOKEN = re.compile(r"[a-z0-9]+")


def chunk_section(section, max_words=MAX_WORDS):
    """Baris tidak dipotong, jadi satu baris tabel atau jadwal tetap utuh."""
    title = section["bagian"]
    lines = [line for line in section["teks"].split("\n") if line.strip() and line.strip() != title]
    chunks, current, words = [], [], 0
    for line in lines:
        size = len(line.split())
        if current and words + size > max_words:
            chunks.append("\n".join(current))
            current, words = [], 0
        current.append(line)
        words += size
    if current:
        chunks.append("\n".join(current))
    return [{"bagian": title, "halaman": section["halaman"], "teks": text, "section_index": None} for text in chunks]


def _tokens(text):
    return TOKEN.findall(text.casefold())


def rank_chunks(chunks, query, section_patterns=(), k=5, k1=1.5, b=0.75):
    """Mengembalikan paling banyak k chunk dengan skor, urut dari tertinggi. Tidak ada ambang skor."""
    documents = [Counter(_tokens(f"{c['bagian']} {c['teks']}")) for c in chunks]
    lengths = [sum(d.values()) for d in documents]
    average = sum(lengths) / len(lengths) if lengths else 1
    terms = set(_tokens(query))
    scored = []
    for chunk, document, length in zip(chunks, documents, lengths):
        score = 0.0
        for term in terms:
            frequency = document[term]
            if frequency:
                containing = sum(term in d for d in documents)
                idf = math.log(1 + (len(documents) - containing + 0.5) / (containing + 0.5))
                score += idf * frequency * (k1 + 1) / (frequency + k1 * (1 - b + b * length / average))
        if any(re.search(pattern, chunk["bagian"], re.IGNORECASE) for pattern in section_patterns):
            score += SECTION_BONUS
        scored.append({**chunk, "skor": round(score, 4)})
    scored.sort(key=lambda c: -c["skor"])
    return scored[:k]
