import pytest

from documents import DocumentLibrary
from fakes import ScriptedLLM, WordEmbeddings, eventually


@pytest.fixture
def llm():
    return ScriptedLLM()


@pytest.fixture
def embeddings():
    return WordEmbeddings()


@pytest.fixture
def library(tmp_path, embeddings):
    library = DocumentLibrary(tmp_path / "data", lambda: embeddings)
    yield library
    eventually(lambda: all(doc["status"] != "indexing" for doc in library.all()))


@pytest.fixture
def ai_settings(monkeypatch):
    monkeypatch.setenv("YANTRA_API_KEY", "test-key")
    monkeypatch.setenv("YANTRA_BASE_URL", "http://127.0.0.1:9/v1")
