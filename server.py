"""The web version of the PDF assistant. Start it with: python server.py"""
import json
import logging
import mimetypes
import os
from pathlib import Path
from typing import Literal
from urllib.parse import urlsplit

import openai
import uvicorn
from fastapi import Depends, FastAPI, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from langchain_core.messages import AIMessage, HumanMessage
from pydantic import BaseModel
from starlette.middleware.trustedhost import TrustedHostMiddleware

import project
from documents import DocumentError, DocumentLibrary

ROOT = Path(__file__).parent
HISTORY_LIMIT = 20  # messages of the chat so far that are sent along with a question
MEDIA_TYPES = {
    "pdf": "application/pdf",
    "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
}

# What the page may load: its own files and nothing else, so that an answer can't bring in anything from outside
PAGE_POLICY = "default-src 'self'; object-src 'none'; base-uri 'none'; form-action 'self'; frame-ancestors 'none'"

log = logging.getLogger(__name__)


class Message(BaseModel):
    role: Literal["user", "assistant"]
    text: str


class Question(BaseModel):
    question: str
    history: list[Message] = []


def setup_problem():
    """What is missing before questions can be answered, or None."""
    if os.getenv("YANTRA_API_KEY") and os.getenv("YANTRA_BASE_URL"):
        return None
    return "The AI isn't set up yet. Add YANTRA_API_KEY and YANTRA_BASE_URL to the .env file, then restart the server."


def explain(error):
    """Says what went wrong, and what to do about it, for the person who asked the question."""
    log.warning("A question could not be answered: %r", error)
    if isinstance(error, (openai.AuthenticationError, openai.PermissionDeniedError)):
        return "The AI service rejected the API key. Check YANTRA_API_KEY in the .env file, then restart the server."
    if isinstance(error, openai.RateLimitError):
        return "The AI service's usage limit was reached. Wait a minute, then try again."
    if isinstance(error, openai.APIStatusError):
        return (
            f"The AI service returned an error ({error.status_code}). Wait a minute, then try again. "
            "If it keeps happening, check YANTRA_BASE_URL in the .env file."
        )
    if isinstance(error, openai.APITimeoutError):  # a kind of connection error, so it has to come first
        return "The AI service took too long to answer."
    if isinstance(error, openai.APIConnectionError):
        return "Can't reach the AI service. Check your internet connection and YANTRA_BASE_URL in the .env file."
    log.error("This error was not expected", exc_info=error)
    return f"Something went wrong: {error}"


def answer_events(library, doc_id, question, history, llm):
    """The steps of answering a question: the passages found, the answer in pieces, then done or error."""
    try:
        with library.index(doc_id) as index:
            docs = project.find_passages(question, index, llm, history)
        passages = [
            {"page": doc.metadata["page"] + 1 if "page" in doc.metadata else None, "text": doc.page_content}
            for doc in docs
        ]
        yield {"type": "passages", "passages": passages}

        answered = False
        # Straight from the model. A LangChain chain that is stopped early first waits for the rest of the answer.
        for piece in llm.stream(project.build_qa_prompt(question, docs, history)):
            if piece.text:
                answered = True
                yield {"type": "text", "text": piece.text}
        if answered:
            yield {"type": "done"}
        else:
            yield {"type": "error", "message": "The AI service sent back an empty answer."}
    except Exception as error:
        yield {"type": "error", "message": explain(error)}


class EventStream(StreamingResponse):
    """Sends events as one JSON object per line."""

    def __init__(self, events):
        super().__init__((json.dumps(event) + "\n" for event in events), media_type="application/x-ndjson")
        self._events = events

    async def __call__(self, scope, receive, send):
        try:
            await super().__call__(scope, receive, send)
        finally:
            self._events.close()  # if the person pressed Stop, this also ends the request to the AI


def refuse_other_websites(request: Request):
    """Browsers say which website a request comes from. Only this server's own page may use the API."""
    origin = request.headers.get("origin")
    if origin is not None and urlsplit(origin).netloc != request.headers.get("host"):
        raise HTTPException(403, "Other websites can't use this server.")


class Page(StaticFiles):
    """The files in web/."""

    def file_response(self, *args, **kwargs):
        response = super().file_response(*args, **kwargs)
        response.headers["Content-Security-Policy"] = PAGE_POLICY
        response.headers["Cache-Control"] = "no-cache"  # check for a newer version each time
        return response


def create_app(library, get_llm=project.get_llm):
    app = FastAPI(title="PDF Assistant", dependencies=[Depends(refuse_other_websites)])
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=["localhost", "127.0.0.1"])

    def find(doc_id):
        doc = library.get(doc_id)
        if doc is None:
            raise HTTPException(404, "This document no longer exists.")
        return doc

    @app.get("/api/status")
    def status():
        return {"problem": setup_problem()}

    @app.get("/api/documents")
    def list_documents():
        return library.all()

    @app.post("/api/documents", status_code=201)
    def add_document(file: UploadFile):
        try:
            return library.add(file.filename, file.file)
        except DocumentError as error:
            raise HTTPException(400, str(error)) from None

    @app.delete("/api/documents/{doc_id}", status_code=204)
    def remove_document(doc_id: str):
        find(doc_id)
        library.remove(doc_id)

    @app.get("/api/documents/{doc_id}/file")
    def original_file(doc_id: str):
        doc = find(doc_id)
        return FileResponse(
            library.path(doc_id),
            media_type=MEDIA_TYPES[doc["kind"]],
            filename=doc["name"],
            content_disposition_type="inline",
            headers={"X-Content-Type-Options": "nosniff"},
        )

    @app.post("/api/documents/{doc_id}/questions")
    def ask(doc_id: str, body: Question):
        if find(doc_id)["status"] != "ready":
            raise HTTPException(409, "This document isn't ready yet.")
        if problem := setup_problem():
            raise HTTPException(503, problem)
        history = [
            HumanMessage(message.text) if message.role == "user" else AIMessage(message.text)
            for message in body.history[-HISTORY_LIMIT:]
        ]
        return EventStream(answer_events(library, doc_id, body.question, history, get_llm()))

    mimetypes.add_type("text/javascript", ".js")  # on Windows it can be wrong, and browsers then refuse to run scripts
    app.mount("/", Page(directory=ROOT / "web", html=True))
    return app


if __name__ == "__main__":
    port = int(os.getenv("PORT", "8000"))
    print(f"Open http://localhost:{port} in your browser. Press Ctrl+C to stop.")
    uvicorn.run(create_app(DocumentLibrary(ROOT / "data")), host="127.0.0.1", port=port, log_level="warning")
