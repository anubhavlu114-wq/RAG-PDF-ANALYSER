import io
import threading

import pytest
from langchain_core.documents import Document

import project
from documents import DocumentError, DocumentLibrary
from fakes import PausedEmbeddings, WordEmbeddings, eventually
from samples import HANDBOOK, docx, pdf, protected

@pytest.fixture
def folder(tmp_path, monkeypatch):
    """Where the library fixture keeps its documents."""
    monkeypatch.chdir(tmp_path)
    return tmp_path / "data"


def add(library, name, data):
    return library.add(name, io.BytesIO(data))


def add_and_index(library, name, data):
    added = add(library, name, data)
    return eventually(lambda: (doc := library.get(added["id"]))["status"] != "indexing" and doc)


def search(library, doc, text):
    with library.index(doc["id"]) as index:
        return index.similarity_search(text, k=5)


def files_containing(folder, text):
    return [path for path in folder.rglob("*") if path.is_file() and text.encode() in path.read_bytes()]


def test_pdf_becomes_searchable(library):
    added = add(library, "handbook.pdf", HANDBOOK)
    assert (added["name"], added["kind"], added["status"], added["progress"]) == ("handbook.pdf", "pdf", "indexing", 0)

    doc = eventually(lambda: (doc := library.get(added["id"]))["status"] != "indexing" and doc)

    assert (doc["status"], doc["progress"], doc["pages"], doc["error"]) == ("ready", 100, 3, None)
    best = search(library, doc, "When are the roses watered?")[0]
    assert "roses are watered every Tuesday" in best.page_content
    assert best.metadata == {"page": 1}  # counted from 0, so this is the second page


def test_docx_becomes_searchable_without_page_numbers(library):
    doc = add_and_index(library, "Picnic.DOCX", docx("The annual picnic is held at the river."))

    assert (doc["kind"], doc["status"], doc["pages"]) == ("docx", "ready", None)
    best = search(library, doc, "Where is the picnic?")[0]
    assert "picnic is held at the river" in best.page_content
    assert best.metadata == {}


def test_documents_never_mix(library):
    handbook = add_and_index(library, "handbook.pdf", HANDBOOK)
    recipes = add_and_index(library, "recipes.pdf", pdf("Boil the rice for twelve minutes."))

    assert [hit.page_content for hit in search(library, recipes, "When are the roses watered?")] == [
        "Boil the rice for twelve minutes."
    ]
    assert not any("rice" in hit.page_content for hit in search(library, handbook, "How long does the rice boil?"))


def test_newest_document_is_listed_first(library):
    for name in ("first.pdf", "second.pdf", "third.pdf"):
        add(library, name, HANDBOOK)

    assert [doc["name"] for doc in library.all()] == ["third.pdf", "second.pdf", "first.pdf"]


def test_same_name_twice_gets_a_number(library):
    names = [add(library, "handbook.pdf", HANDBOOK)["name"] for _ in range(3)]

    assert names == ["handbook.pdf", "handbook (2).pdf", "handbook (3).pdf"]


def test_documents_survive_a_restart(library, folder):
    first = add_and_index(library, "handbook.pdf", HANDBOOK)
    second = add_and_index(library, "नियम.pdf", pdf("Bicycles are parked behind the hall."))

    restarted = DocumentLibrary(folder, WordEmbeddings)

    assert restarted.all() == [second, first]
    assert "Tuesday" in search(restarted, first, "When are the roses watered?")[0].page_content
    assert restarted.path(first["id"]).read_bytes() == HANDBOOK


def test_indexing_cut_short_by_a_restart_is_reported(folder):
    stuck = DocumentLibrary(folder, PausedEmbeddings)
    doc = add(stuck, "handbook.pdf", HANDBOOK)

    restarted = DocumentLibrary(folder, WordEmbeddings)

    assert restarted.get(doc["id"])["status"] == "failed"
    assert restarted.get(doc["id"])["error"] == "Indexing was interrupted. Remove this file and add it again."


@pytest.mark.parametrize(
    "name, data, message",
    [
        ("scan.pdf", pdf("", ""), "No text found. If this is a scan, its pages can't be read yet."),
        ("blank.docx", docx(" "), "No text found. If this is a scan, its pages can't be read yet."),
        ("locked.pdf", protected(HANDBOOK, "secret"), "This PDF is password-protected. Remove the password, then add it again."),
        ("damaged.pdf", b"not a PDF at all", "This file can't be opened. It may be damaged."),
        ("cut-off.pdf", HANDBOOK[:300], "This file can't be opened. It may be damaged."),
        ("empty.pdf", b"", "This file can't be opened. It may be damaged."),
        ("damaged.docx", b"not a Word file", "This file can't be opened. It may be damaged."),
    ],
)
def test_unreadable_files_say_why(library, name, data, message):
    doc = add_and_index(library, name, data)

    assert (doc["status"], doc["error"]) == ("failed", message)


def test_pdf_that_only_restricts_printing_works(library):
    doc = add_and_index(library, "official.pdf", protected(HANDBOOK, ""))

    assert (doc["status"], doc["pages"]) == ("ready", 3)


def test_broken_characters_are_dropped(library, monkeypatch):
    pages = [Document("The gate key \ud835 is in the office.", metadata={"page": 0})]
    monkeypatch.setattr(project, "load_document", lambda path: pages)

    doc = add_and_index(library, "odd.pdf", HANDBOOK)

    assert doc["status"] == "ready"
    assert search(library, doc, "Where is the gate key?")[0].page_content == "The gate key  is in the office."


@pytest.mark.parametrize("name", ["notes.txt", "pdf", "handbook.pdf.exe"])
def test_other_file_types_are_refused(library, folder, name):
    with pytest.raises(DocumentError, match="Only PDF and DOCX files can be added."):
        add(library, name, HANDBOOK)

    assert library.all() == []
    assert list(folder.iterdir()) == []


def test_files_over_the_limit_are_refused(library, folder, monkeypatch):
    monkeypatch.setattr("documents.MAX_BYTES", len(HANDBOOK))

    add(library, "just-fits.pdf", HANDBOOK)
    with pytest.raises(DocumentError, match="This file is larger than the 50 MB limit."):
        add(library, "too-big.pdf", HANDBOOK + b" ")

    assert [doc["name"] for doc in library.all()] == ["just-fits.pdf"]
    assert len(list(folder.iterdir())) == 1


def test_failed_model_download_is_reported_and_can_recover(folder):
    online = threading.Event()

    def load_embeddings():
        if not online.is_set():
            raise OSError("We couldn't connect to 'https://huggingface.co'")
        return WordEmbeddings()

    library = DocumentLibrary(folder, load_embeddings)
    doc = add_and_index(library, "handbook.pdf", HANDBOOK)
    assert doc["error"] == (
        "Couldn't download the embedding model. Check your internet connection, then remove this file and add it again."
    )

    online.set()
    assert add_and_index(library, "handbook.pdf", HANDBOOK)["status"] == "ready"


def test_progress_rises_while_indexing(folder):
    embeddings = PausedEmbeddings()
    library = DocumentLibrary(folder, lambda: embeddings)
    doc = add(library, "long.pdf", pdf(*[f"This is page number {n}." for n in range(70)]))

    embeddings.batches.release()
    progress = eventually(lambda: library.get(doc["id"])["progress"])
    assert 0 < progress < 100
    assert library.get(doc["id"])["status"] == "indexing"

    embeddings.batches.release(10)
    eventually(lambda: library.get(doc["id"])["status"] == "ready")
    assert library.get(doc["id"])["progress"] == 100


def test_removing_a_document_leaves_nothing_behind(library, folder):
    handbook = add_and_index(library, "handbook.pdf", HANDBOOK)
    recipes = add_and_index(library, "recipes.docx", docx("Boil the rice for twelve minutes."))
    assert files_containing(folder, "Boil the rice")

    assert library.remove(recipes["id"]) is True

    assert library.get(recipes["id"]) is None
    eventually(lambda: not (folder / recipes["id"]).exists())
    assert not files_containing(folder, "Boil the rice")
    assert library.all() == [handbook]
    assert "Tuesday" in search(library, handbook, "When are the roses watered?")[0].page_content


def test_removing_a_document_while_it_is_being_indexed(folder):
    embeddings = PausedEmbeddings()
    library = DocumentLibrary(folder, lambda: embeddings)
    long = add(library, "long.pdf", pdf(*[f"This is page number {n}." for n in range(70)]))
    waiting = add(library, "waiting.pdf", HANDBOOK)
    last = add(library, "last.pdf", HANDBOOK)
    embeddings.batches.release()
    eventually(lambda: library.get(long["id"])["progress"])

    library.remove(long["id"])
    library.remove(waiting["id"])
    assert [doc["name"] for doc in library.all()] == ["last.pdf"]

    embeddings.batches.release(2)  # one for the batch under way, one for last.pdf
    eventually(lambda: library.get(last["id"])["status"] == "ready")
    eventually(lambda: [path.name for path in folder.iterdir()] == [last["id"]])


def test_removing_an_unknown_document(library):
    assert library.remove("0" * 32) is False


def test_leftovers_of_a_removal_are_cleaned_up_at_the_next_start(library, folder):
    doc = add_and_index(library, "handbook.pdf", HANDBOOK)
    (folder / doc["id"] / "document.json").unlink()  # as if the server stopped halfway through removing it
    (folder / "my own notes").mkdir()

    restarted = DocumentLibrary(folder, WordEmbeddings)

    assert restarted.all() == []
    eventually(lambda: not (folder / doc["id"]).exists())
    assert (folder / "my own notes").exists()


def test_one_damaged_record_does_not_hide_the_others(library, folder):
    good = add_and_index(library, "good.pdf", HANDBOOK)
    bad = add_and_index(library, "bad.pdf", HANDBOOK)
    (folder / bad["id"] / "document.json").write_text("{ half a rec")

    restarted = DocumentLibrary(folder, WordEmbeddings)
    eventually(lambda: add_and_index(restarted, "new.pdf", HANDBOOK))

    assert [doc["name"] for doc in restarted.all()] == ["new.pdf", "good.pdf"]
    assert restarted.get(good["id"]) == good
    assert (folder / bad["id"]).exists()  # kept, in case it can be repaired


def test_terminal_version_index_is_left_alone(library, folder):
    add_and_index(library, "handbook.pdf", HANDBOOK)

    assert not (folder.parent / "chroma_db").exists()
