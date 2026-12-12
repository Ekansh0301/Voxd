from tars.tools.documents import _chunks, index, search


def test_index_and_search(tmp_path):
    (tmp_path / "Documents/notes").mkdir(parents=True)
    (tmp_path / "Documents/notes/os.md").write_text(
        "Paging\n\nVirtual memory uses page tables and a TLB.\n"
    )
    (tmp_path / "Documents/.secret").mkdir()
    (tmp_path / "Documents/.secret/keys.txt").write_text("virtual private key")
    db = tmp_path / "docs.db"
    assert index(tmp_path, [tmp_path / "Documents"], db) == (1, 0)
    assert index(tmp_path, [tmp_path / "Documents"], db) == (0, 1)  # unchanged: not re-read
    hits = search("how does virtual memory work", db_path=db)
    assert hits and hits[0][0].endswith("os.md") and "[Virtual]" in hits[0][2]
    assert all(".secret" not in h[0] for h in hits)


def test_chunks_split_long_text():
    parts = _chunks("\n\n".join(f"para {i} " + "x" * 300 for i in range(10)))
    assert len(parts) > 2 and all(len(p) <= 1800 for p in parts)


def test_plain_speech_text():
    from tars.voice.text import _plain

    assert (
        _plain("- **Speed**: UDP is faster — TCP is `reliable`")
        == "Speed: UDP is faster, TCP is reliable"
    )


def test_index_forgets_deleted_files_and_skips_links_out_of_home(tmp_path):
    import os

    from tars.tools import documents

    home = tmp_path / "home"
    docs = home / "Documents"
    docs.mkdir(parents=True)
    outside = tmp_path / "outside.txt"
    outside.write_text("topsecret words here")
    os.symlink(outside, docs / "link.txt")
    (docs / "a.txt").write_text("hello indexed words")
    db = tmp_path / "idx.db"
    documents.index(home, [docs], db)
    assert documents.search("topsecret", db_path=db) == []
    assert documents.search("indexed", db_path=db)
    (docs / "a.txt").unlink()
    documents.index(home, [docs], db)
    assert documents.search("indexed", db_path=db) == []
