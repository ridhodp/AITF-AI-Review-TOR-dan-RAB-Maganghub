#!/usr/bin/env python3
"""Masking nama orang, NIP, email, dan telepon dengan Presidio. Placeholder konsisten per dokumen.

Nama dikenali dari NER spaCy multibahasa ditambah pola konteks TOR (setelah "Menyetujui", "Nama", jabatan
penanda tangan). Nama unit, program, dan peraturan tidak dimasking.
"""
from __future__ import annotations

import re

from presidio_analyzer import AnalyzerEngine, Pattern, PatternRecognizer, RecognizerResult
from presidio_analyzer.nlp_engine import NlpEngineProvider

NIP = PatternRecognizer(supported_entity="NIP", supported_language="id",
                        patterns=[Pattern("nip", r"(?<!\d)\d{8}\s?\d{6}\s?\d\s?\d{3}(?!\d)", 0.9)])
PHONE = PatternRecognizer(supported_entity="PHONE", supported_language="id",
                          patterns=[Pattern("hp", r"(?<!\d)(?:\+62|62|0)8\d{1,2}[\s.-]?\d{3,4}[\s.-]?\d{4,5}(?!\d)", 0.9),
                                    Pattern("tel", r"\(0\d{2,3}\)\s?\d{3,4}[\s.-]?\d{3,4}", 0.8)])
EMAIL = PatternRecognizer(supported_entity="EMAIL", supported_language="id",
                          patterns=[Pattern("email", r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}", 1.0)])
NAME_WORD = r"(?-i:[A-Z][a-z'.]+|[A-Z]{2,}(?=[ ,\n]))"  # Presidio memakai IGNORECASE, jadi huruf besar dikunci
PERSON_CTX = PatternRecognizer(
    supported_entity="PERSON", supported_language="id",
    patterns=[Pattern("ttd", rf"(?<=(?:Menyetujui|Disetujui oleh|Nama|Penanggung ?[Jj]awab|Dibuat oleh|Diperiksa oleh|Narahubung(?: kegiatan)? adalah|"
                             rf"Bapak|Ibu|Saudara|Saudari)[,:]?\s)"
                             rf"(?:(?:Dr|Ir|Prof|Drs|H)\.?\s)?{NAME_WORD}(?:[ ]{NAME_WORD}){{1,4}}", 0.85),
              Pattern("atas_nip", rf"(?m)^(?:(?:Dr|Ir|Prof|Drs|H)\.?\s)?{NAME_WORD}(?:[ ]{NAME_WORD}){{1,4}}(?:,[ ]?[A-Za-z. ,]+)?"
                                  rf"(?=\n\s*NIP)", 0.85),
              Pattern("gelar", rf"\b{NAME_WORD}(?:\s{NAME_WORD}){{0,3}},\s?(?:S\.[A-Za-z]+|M\.[A-Za-z]+|Ph\.D|MBA|MT|MM|SE|ST)\b", 0.7)])
NOT_PERSON = re.compile(r"(?i)kementerian|direktorat|badan|balai|pusat|sekretariat|komdigi|indonesia|republik|"
                        r"peraturan|undang|keputusan|program|layanan|bidang|bagian|tim|kepala|direktur|menteri|"
                        r"presiden|pengelola|sekretaris|dewan|^SK\b|kegiatan|satker|unit|biro|inspektorat|jakarta|provinsi|kabupaten|kota")
ENTITIES = ["PERSON", "NIP", "PHONE", "EMAIL"]
_engine = None


def engine():
    global _engine
    if _engine is None:
        nlp = NlpEngineProvider(nlp_configuration={"nlp_engine_name": "spacy",
                                                   "models": [{"lang_code": "id", "model_name": "xx_ent_wiki_sm"}]}).create_engine()
        _engine = AnalyzerEngine(nlp_engine=nlp, supported_languages=["id"])
        _engine.registry.remove_recognizer("SpacyRecognizer")  # NER multibahasa terlalu banyak salah pada TOR
        for r in (NIP, PHONE, EMAIL, PERSON_CTX):
            r.global_regex_flags = re.MULTILINE
            _engine.registry.add_recognizer(r)
    return _engine


def find(text: str) -> list[RecognizerResult]:
    hits = engine().analyze(text=text, language="id", entities=ENTITIES)
    keep = []
    for h in hits:
        span = text[h.start:h.end]
        if h.entity_type == "PERSON":
            if NOT_PERSON.search(span) or "[" in span or len(span.split()) < 2 or span.split()[0] in ("NIP", "Jabatan"):
                continue
        keep.append(h)
    keep.sort(key=lambda h: (h.start, -(h.end - h.start)))
    out, end = [], -1
    for h in keep:
        if h.start >= end:
            out.append(h)
            end = h.end
    return out


class DocMasker:
    """Satu instance per dokumen, supaya placeholder konsisten di semua evidence dokumen itu."""

    def __init__(self):
        self.map: dict[tuple[str, str], str] = {}
        self.count: dict[str, int] = {}

    def mask(self, text: str) -> str:
        parts, last = [], 0
        for h in find(text):
            span = re.sub(r"\s+", " ", text[h.start:h.end])
            key = (h.entity_type, span)
            if key not in self.map:
                self.count[h.entity_type] = self.count.get(h.entity_type, 0) + 1
                self.map[key] = f"[{h.entity_type}_{self.count[h.entity_type]}]"
            parts += [text[last:h.start], self.map[key]]
            last = h.end
        return "".join(parts) + text[last:]
