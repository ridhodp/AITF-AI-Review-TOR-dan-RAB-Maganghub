"""Data-acuan ingestion pipeline using Docling direct library + HybridChunker + Qdrant.

Import submodules directly (docling, pipeline, categories): eager imports here would load
Docling and torch into every process that only needs the category list, such as the API.
"""
