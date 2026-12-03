"""Keeps the web version's documents: the files, their search indexes and what is known about them.

Each document has its own folder, named by its ID, with document.json (its record), the original file
and index/ (its own Chroma index). Removing a document is deleting its folder.
"""
import json
import logging
import os
import queue
import re
import shutil
import threading
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from functools import partial
from pathlib import Path

import chromadb
from chromadb.config import Settings
from langchain_chroma import Chroma
from pypdf.errors import FileNotDecryptedError

import project

MAX_BYTES = 50 * 1024 * 1024
CHUNK_SIZE = 800  # characters, about 130 tokens. The embedding model ignores anything past 256 tokens.
CHUNK_OVERLAP = 120
BATCH_SIZE = 32  # chunks to index between progress updates

log = logging.getLogger(__name__)


class DocumentError(Exception):
    """Something is wrong with a file. The message is shown to the person who added it."""


def read_pages(path):
    """The text of a document, one item per page. A DOCX doesn't store pages, so it is a single item."""
    try:
        pages = project.load_document(str(path))
    except FileNotDecryptedError:
        raise DocumentError("This PDF is password-protected. Remove the password, then add it again.") from None
    except Exception:
        log.warning("Could not read %s", path, exc_info=True)
        raise DocumentError("This file can't be opened. It may be damaged.") from None

    for page in pages:
        # Some PDFs contain halves of two-part characters, which can't be stored
        page.page_content = page.page_content.encode("utf-8", "ignore").decode("utf-8")
        page.metadata = {"page": page.metadata["page"]} if "page" in page.metadata else {}
    if not any(page.page_content.strip() for page in pages):
        raise DocumentError("No text found. If this is a scan, its pages can't be read yet.")
    return pages


class DocumentLibrary:
    def __init__(self, folder, load_embeddings=project.get_embeddings):
        self._root = Path(folder)
        self._root.mkdir(parents=True, exist_ok=True)
        self._load_embeddings = load_embeddings
        self._embeddings = None
        self._embeddings_lock = threading.Lock()
        self._lock = threading.Lock()  # held while records or document folders are created, changed or deleted
        self._records = self._read_records()
        self._jobs = queue.Queue()
        self._jobs.put(self._delete_leftovers)
        self._jobs.put(self._warm_up)
        threading.Thread(target=self._run_jobs, daemon=True).start()

    def all(self):
        """Every document's record, newest first."""
        with self._lock:
            return [dict(record) for record in reversed(self._records.values())]

    def get(self, doc_id):
        with self._lock:
            return dict(self._records[doc_id]) if doc_id in self._records else None

    def path(self, doc_id):
        """Where the original file is."""
        return self._root / doc_id / f"original.{self._records[doc_id]['kind']}"

    def add(self, name, source):
        """Saves a copy of a file and queues it for indexing. source is a file opened for reading bytes."""
        kind = Path(name).suffix.lower().lstrip(".")
        if kind not in ("pdf", "docx"):
            raise DocumentError("Only PDF and DOCX files can be added.")
        source.seek(0, os.SEEK_END)
        if source.tell() > MAX_BYTES:
            raise DocumentError("This file is larger than the 50 MB limit.")
        source.seek(0)

        doc_id = uuid.uuid4().hex
        with self._lock:
            self._records[doc_id] = record = {
                "id": doc_id,
                "name": self._unused_name(Path(name).name),
                "kind": kind,
                "status": "indexing",
                "progress": 0,
                "pages": None,
                "error": None,
                "added_at": datetime.now(timezone.utc).isoformat(),
            }
            self._write_record(record)
            with open(self.path(doc_id), "wb") as target:
                shutil.copyfileobj(source, target)
            added = dict(record)
        self._jobs.put(partial(self._index, doc_id))
        return added

    def remove(self, doc_id):
        """Returns False if there is no such document."""
        with self._lock:
            if self._records.pop(doc_id, None) is None:
                return False
            (self._root / doc_id / "document.json").unlink()
        self._jobs.put(self._delete_leftovers)
        return True

    @contextmanager
    def index(self, doc_id):
        """The document's search index, open for the length of a with block."""
        embeddings = self._get_embeddings()
        folder = str(self._root / doc_id / "index")
        with chromadb.PersistentClient(folder, Settings(anonymized_telemetry=False)) as client:
            yield Chroma(client=client, collection_name="document", embedding_function=embeddings)

    # Records

    def _read_records(self):
        records = []
        for path in self._root.glob("*/document.json"):
            try:
                record = json.loads(path.read_text(encoding="utf-8"))
            except ValueError:
                log.warning("Skipping a document, because its record is damaged: %s", path)
                continue
            if record["status"] == "indexing":
                record.update(status="failed", error="Indexing was interrupted. Remove this file and add it again.")
            records.append(record)
        return {record["id"]: record for record in sorted(records, key=lambda record: record["added_at"])}

    def _write_record(self, record):
        path = self._root / record["id"] / "document.json"
        path.parent.mkdir(exist_ok=True)
        draft = path.with_suffix(".tmp")  # written in full before it replaces the old one
        draft.write_text(json.dumps(record, ensure_ascii=False, indent=2), encoding="utf-8")
        draft.replace(path)

    def _update(self, doc_id, **changes):
        """Returns False if the document has been removed."""
        with self._lock:
            if doc_id not in self._records:
                return False
            self._records[doc_id].update(changes)
            if "status" in changes:
                self._write_record(self._records[doc_id])
            return True

    def _unused_name(self, name):
        taken = {record["name"] for record in self._records.values()}
        stem, _, extension = name.rpartition(".")
        unused, number = name, 2
        while unused in taken:
            unused, number = f"{stem} ({number}).{extension}", number + 1
        return unused

    # Background work

    def _run_jobs(self):
        """Does all indexing and deleting, one job at a time, so that the two never overlap."""
        while True:
            job = self._jobs.get()
            try:
                job()
            except Exception:
                log.exception("A background job failed")

    def _warm_up(self):
        """Loads the embedding model early, so that the first question isn't slow."""
        try:
            self._get_embeddings()
        except Exception as error:
            log.warning("The embedding model isn't available yet: %s", error)

    def _get_embeddings(self):
        with self._embeddings_lock:
            if self._embeddings is None:
                self._embeddings = self._load_embeddings()
            return self._embeddings

    def _index(self, doc_id):
        doc = self.get(doc_id)
        if doc is None:
            return  # removed while it waited its turn
        try:
            pages = read_pages(self.path(doc_id))
            chunks = project.chunk_data(pages, CHUNK_SIZE, CHUNK_OVERLAP)
            try:
                self._get_embeddings()
            except Exception:
                raise DocumentError(
                    "Couldn't download the embedding model. "
                    "Check your internet connection, then remove this file and add it again."
                ) from None
            with self.index(doc_id) as index:
                for start in range(0, len(chunks), BATCH_SIZE):
                    index.add_documents(chunks[start : start + BATCH_SIZE])
                    done = min(start + BATCH_SIZE, len(chunks))
                    if not self._update(doc_id, progress=100 * done // len(chunks)):
                        return  # removed while it was being indexed
            self._update(doc_id, status="ready", pages=len(pages) if doc["kind"] == "pdf" else None)
        except DocumentError as error:
            self._update(doc_id, status="failed", error=str(error))
        except Exception as error:
            log.exception("Could not index %s", doc["name"])
            self._update(doc_id, status="failed", error=f"Indexing failed: {error}")

    def _delete_leftovers(self):
        """Deletes the folders of removed documents, which are the ones without a record."""
        with self._lock:
            for folder in self._root.iterdir():
                if re.fullmatch("[0-9a-f]{32}", folder.name) and not (folder / "document.json").exists():
                    shutil.rmtree(folder, ignore_errors=True)
