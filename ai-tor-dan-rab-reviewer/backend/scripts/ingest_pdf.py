"""
Standalone ingestion script: PDF -> Docling -> Qdrant -> verify retrieval.

Usage (dari direktori backend/):
    python scripts/ingest_pdf.py <path_ke_pdf> --category <kategori> [--title "Judul"] [--id doc-001]

Kategori yang tersedia:
    renstra           Rencana Strategis
    sbm_bas           Standar Biaya Masukan / BAS
    kepmen            Keputusan Menteri
    pmk               Peraturan Menteri Keuangan
    direktif_presiden Direktif Presiden
    pkpn              PKPN
    pn                Prioritas Nasional
    lainnya           Lainnya

Contoh:
    python scripts/ingest_pdf.py data/sbm_2025.pdf --category sbm_bas --title "SBM 2025"
    python scripts/ingest_pdf.py data/renstra_komdigi.pdf --category renstra --title "Renstra Komdigi 2025-2029"
"""
from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

# Tambahkan backend/ ke sys.path agar import app.* bisa berjalan
sys.path.insert(0, str(Path(__file__).parent.parent))

from app.services.ingestion_data_acuan.categories import DOC_ACUAN_CATEGORIES, VALID_CATEGORIES
from app.services.ingestion_data_acuan.docling import convert_pdf
from app.services.ingestion_data_acuan.pipeline import ingest_response
from app.services.retrieval.retrieval_screening1 import pencari_acuan


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Ingest PDF ke Qdrant doc_acuan collection",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("pdf", help="Path ke file PDF")
    parser.add_argument("--title", default=None, help="Judul dokumen (default: nama file)")
    parser.add_argument(
        "--category",
        choices=VALID_CATEGORIES,
        default="lainnya",
        metavar="KATEGORI",
        help=f"Kategori dokumen. Pilihan: {', '.join(VALID_CATEGORIES)} (default: lainnya)",
    )
    parser.add_argument("--id", dest="doc_id", default=None, help="Document ID (default: nama file tanpa ekstensi)")
    parser.add_argument("--query", default=None, help="Query untuk verifikasi retrieval setelah ingest")
    args = parser.parse_args()

    pdf_path = Path(args.pdf)
    if not pdf_path.exists():
        print(f"[ERROR] File tidak ditemukan: {pdf_path}")
        sys.exit(1)

    document_id = args.doc_id or pdf_path.stem
    title = args.title or pdf_path.stem

    # ── 1. Ekstraksi + Chunking ───────────────────────────────────────────────
    print(f"\n[1/3] Mengekstrak dan men-chunk '{pdf_path.name}' ...")
    print("      (PDF/DOCX dikonversi Doclingo; butuh DOCLING_BASE_URL dan DOCLING_API_KEY)")
    t0 = time.monotonic()
    payload = convert_pdf(pdf_path, args.category)
    chunks = payload["chunks"]
    elapsed = time.monotonic() - t0
    print(f"      Selesai dalam {elapsed:.1f}s — {len(chunks)} chunk dihasilkan")

    print("\n      Contoh 2 chunk pertama:")
    for c in chunks[:2]:
        print(f"      Chunk {c['chunk_index']} | hal. {c['page_numbers']} | headings: {c['headings']}")
        print(f"      '{c['text'][:120]}...'\n")

    # ── 2. Embed + Upsert ke Qdrant ───────────────────────────────────────────
    category_label = DOC_ACUAN_CATEGORIES[args.category]
    print(f"[2/3] Mengindeks ke Qdrant (doc_id={document_id!r}, category={args.category!r} — {category_label}) ...")
    t1 = time.monotonic()
    indexed = ingest_response(payload, document_id=document_id, title=title, category=args.category)
    elapsed2 = time.monotonic() - t1
    print(f"      Berhasil: {indexed} chunk diindeks dalam {elapsed2:.1f}s")

    # ── 3. Verifikasi retrieval ───────────────────────────────────────────────
    query = args.query or title
    print(f"\n[3/3] Verifikasi retrieval dengan query: '{query}'")
    results = pencari_acuan().search("query", [{"section_title": "", "context": query}], categories=[args.category], limit=3)
    if results:
        print(f"      Top {len(results)} hasil:")
        for i, r in enumerate(results, 1):
            print(f"\n      [{i}] score={r['skor']:.4f} | chunk_id={r['chunk_id'][:8]}...")
            print(f"           headings: {r['payload'].get('headings', [])}")
            print(f"           '{(r['payload'].get('chunk_text') or '')[:150]}...'")
    else:
        print("      [!] Tidak ada hasil — cek apakah Qdrant berjalan di localhost:6333")

    print(f"\nSelesai. Total chunk: {indexed} | Document ID: {document_id}")


if __name__ == "__main__":
    main()
