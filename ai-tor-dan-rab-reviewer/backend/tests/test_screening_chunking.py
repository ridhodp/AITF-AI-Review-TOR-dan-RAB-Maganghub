from app.services.retrieval.chunking import chunk_blocks, load_tor_blocks


def test_chunks_carry_the_pages_of_the_rows_they_came_from():
    rows = [
        {"section_title": "Latar Belakang", "context": "alpha " * 30, "page_numbers": [1]},
        {"section_title": "Latar Belakang", "context": "bravo " * 30, "page_numbers": "2"},
        {"section_title": "Dasar Hukum", "context": "charlie " * 30},
    ]
    nodes = chunk_blocks(load_tor_blocks("t", rows), 900, 100)
    pages = {node.metadata["section_title"]: node.metadata["pages"] for node in nodes}
    assert pages == {"Latar Belakang": [1, 2], "Dasar Hukum": []}
