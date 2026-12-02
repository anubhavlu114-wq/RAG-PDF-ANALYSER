import json
import mimetypes

import httpx2
import openai
import pytest
from fastapi.testclient import TestClient

from fakes import eventually
from samples import HANDBOOK, docx, pdf
from server import create_app

@pytest.fixture
def client(library, llm, ai_settings):
    return TestClient(create_app(library, lambda: llm), base_url="http://localhost:8000")


def add(client, name, data):
    return client.post("/api/documents", files={"file": (name, data)})


@pytest.fixture
def handbook(client, library):
    doc = add(client, "handbook.pdf", HANDBOOK).json()
    return eventually(lambda: (ready := library.get(doc["id"]))["status"] == "ready" and ready)


def ask(client, doc, question, history=()):
    response = client.post(f"/api/documents/{doc['id']}/questions", json={"question": question, "history": list(history)})
    assert response.status_code == 200, response.text
    return [json.loads(line) for line in response.text.splitlines()]


def service_error(kind, status):
    response = httpx2.Response(status, request=httpx2.Request("POST", "http://ai/v1/chat/completions"))
    return kind("technical details", response=response, body=None)


# Documents


def test_adding_listing_and_removing(client, library):
    response = add(client, "handbook.pdf", HANDBOOK)
    assert response.status_code == 201
    doc = response.json()
    assert (doc["name"], doc["status"]) == ("handbook.pdf", "indexing")

    eventually(lambda: client.get("/api/documents").json()[0]["status"] == "ready")
    assert client.get("/api/documents").json() == library.all()

    assert client.delete(f"/api/documents/{doc['id']}").status_code == 204
    assert client.get("/api/documents").json() == []


def test_refused_file_says_why(client):
    response = add(client, "notes.txt", b"hello")

    assert response.status_code == 400
    assert response.json() == {"detail": "Only PDF and DOCX files can be added."}


@pytest.mark.parametrize("name", ["handbook.pdf", "नियम पुस्तिका.pdf"])
def test_original_pdf_opens_in_the_browser(client, name):
    doc = add(client, name, HANDBOOK).json()
    assert doc["name"] == name

    response = client.get(f"/api/documents/{doc['id']}/file")

    assert response.content == HANDBOOK
    assert response.headers["content-type"] == "application/pdf"
    assert response.headers["content-disposition"].startswith("inline")
    assert response.headers["x-content-type-options"] == "nosniff"


@pytest.mark.parametrize("method, path", [("DELETE", ""), ("GET", "/file"), ("POST", "/questions")])
def test_unknown_document(client, method, path):
    response = client.request(method, f"/api/documents/{'0' * 32}{path}", json={"question": "Hello?"})

    assert response.status_code == 404
    assert response.json() == {"detail": "This document no longer exists."}


# Questions


def test_answer_arrives_as_passages_then_text(client, llm, handbook):
    llm.replies = [["Every ", "Tuesday."]]

    events = ask(client, handbook, "When are the roses watered?")

    assert [event["type"] for event in events] == ["passages", "text", "text", "done"]
    passages = events[0]["passages"]
    assert passages[0] == {"page": 2, "text": "The roses are watered every Tuesday."}
    assert sorted(passage["page"] for passage in passages) == [1, 2, 3]
    assert [event["text"] for event in events[1:3]] == ["Every ", "Tuesday."]


def test_docx_passages_have_no_page(client, library, llm):
    doc = add(client, "picnic.docx", docx("The annual picnic is held at the river.")).json()
    eventually(lambda: library.get(doc["id"])["status"] == "ready")
    llm.replies = [["At the river."]]

    events = ask(client, doc, "Where is the picnic?")

    assert events[0]["passages"] == [{"page": None, "text": "The annual picnic is held at the river."}]


def test_follow_up_uses_the_chat_so_far(client, llm, handbook):
    llm.replies = [["When does the library close?"], ["At nine."]]
    history = [{"role": "user", "text": "Is there a library?"}, {"role": "assistant", "text": "Yes."}]

    events = ask(client, handbook, "When does it close?", history)

    assert events[0]["passages"][0]["page"] == 1
    for request in llm.requests:
        assert request[1:] == [("human", "Is there a library?"), ("ai", "Yes."), ("human", "When does it close?")]


def test_only_the_latest_20_messages_are_sent(client, llm, handbook):
    llm.replies = [["When does the library close?"], ["At nine."]]
    history = [{"role": ("user", "assistant")[n % 2], "text": f"message {n}"} for n in range(50)]

    ask(client, handbook, "When does it close?", history)

    sent = [text for _, text in llm.requests[1][1:-1]]
    assert sent == [f"message {n}" for n in range(30, 50)]


@pytest.mark.parametrize(
    "error, message",
    [
        (
            service_error(openai.AuthenticationError, 401),
            "The AI service rejected the API key. Check YANTRA_API_KEY in the .env file, then restart the server.",
        ),
        (
            service_error(openai.PermissionDeniedError, 403),
            "The AI service rejected the API key. Check YANTRA_API_KEY in the .env file, then restart the server.",
        ),
        (
            service_error(openai.RateLimitError, 429),
            "The AI service's usage limit was reached. Wait a minute, then try again.",
        ),
        (
            service_error(openai.InternalServerError, 503),
            "The AI service returned an error (503). Wait a minute, then try again. "
            "If it keeps happening, check YANTRA_BASE_URL in the .env file.",
        ),
        (
            openai.APITimeoutError(httpx2.Request("POST", "http://ai/v1")),
            "The AI service took too long to answer.",
        ),
        (
            openai.APIConnectionError(request=httpx2.Request("POST", "http://ai/v1")),
            "Can't reach the AI service. Check your internet connection and YANTRA_BASE_URL in the .env file.",
        ),
        (ValueError("odd"), "Something went wrong: odd"),
    ],
    ids=lambda value: type(value).__name__ if isinstance(value, Exception) else "",
)
def test_failures_are_explained(client, llm, handbook, error, message):
    llm.replies = [[error]]
    assert ask(client, handbook, "When are the roses watered?")[1:] == [{"type": "error", "message": message}]

    llm.replies = [["Every ", error]]  # fails partway through the answer
    assert ask(client, handbook, "When are the roses watered?")[1:] == [
        {"type": "text", "text": "Every "},
        {"type": "error", "message": message},
    ]

    llm.replies = [[error]]  # fails while rephrasing a follow-up, so before searching
    history = [{"role": "user", "text": "Hello"}, {"role": "assistant", "text": "Hello."}]
    assert ask(client, handbook, "And the roses?", history) == [{"type": "error", "message": message}]


def test_empty_answer_is_a_failure(client, llm, handbook):
    llm.replies = [[""]]

    assert ask(client, handbook, "When are the roses watered?")[1:] == [
        {"type": "error", "message": "The AI service sent back an empty answer."}
    ]


def test_question_about_a_document_that_could_not_be_read(client, library):
    doc = add(client, "scan.pdf", pdf("")).json()
    eventually(lambda: library.get(doc["id"])["status"] == "failed")

    response = client.post(f"/api/documents/{doc['id']}/questions", json={"question": "What is this?"})

    assert response.status_code == 409
    assert response.json() == {"detail": "This document isn't ready yet."}


# Setup


def test_status_when_the_ai_is_set_up(client):
    assert client.get("/api/status").json() == {"problem": None}


@pytest.mark.parametrize("variable", ["YANTRA_API_KEY", "YANTRA_BASE_URL"])
@pytest.mark.parametrize("value", [None, ""])
def test_missing_settings_are_reported(client, handbook, monkeypatch, variable, value):
    if value is None:
        monkeypatch.delenv(variable)
    else:
        monkeypatch.setenv(variable, value)
    problem = "The AI isn't set up yet. Add YANTRA_API_KEY and YANTRA_BASE_URL to the .env file, then restart the server."

    assert client.get("/api/status").json() == {"problem": problem}
    response = client.post(f"/api/documents/{handbook['id']}/questions", json={"question": "Hello?"})
    assert (response.status_code, response.json()) == (503, {"detail": problem})


# The page


def test_page_may_only_load_its_own_files(client):
    response = client.get("/")

    assert "<title>PDF Assistant</title>" in response.text
    policy = response.headers["content-security-policy"]
    assert "default-src 'self'" in policy
    assert "frame-ancestors 'none'" in policy
    assert "unsafe" not in policy


def test_browser_checks_for_a_newer_page(client):
    first = client.get("/app.js")
    assert first.headers["cache-control"] == "no-cache"

    again = client.get("/app.js", headers={"if-none-match": first.headers["etag"]})
    assert again.status_code == 304


def test_scripts_run_even_where_windows_mislabels_them(library):
    mimetypes.add_type("text/plain", ".js")  # some Windows programs register this, and browsers then refuse the scripts

    client = TestClient(create_app(library), base_url="http://localhost:8000")

    for path in ("/app.js", "/vendor/marked.js", "/vendor/purify.js"):
        assert client.get(path).headers["content-type"].startswith("text/javascript")


# Safety


def test_other_host_names_are_refused(client, handbook):
    """A website can point its own name at 127.0.0.1 and then read whatever answers there."""
    for path in ("/api/documents", f"/api/documents/{handbook['id']}/file"):
        assert client.get(path, headers={"host": "evil.example"}).status_code == 400


@pytest.mark.parametrize("origin", ["https://evil.example", "http://localhost:9999", "null"])
def test_other_websites_are_refused(client, library, handbook, origin):
    headers = {"origin": origin}

    assert client.post("/api/documents", files={"file": ("x.pdf", HANDBOOK)}, headers=headers).status_code == 403
    assert client.delete(f"/api/documents/{handbook['id']}", headers=headers).status_code == 403
    assert library.all() == [handbook]


def test_the_page_itself_is_not_refused(client):
    response = client.post(
        "/api/documents", files={"file": ("x.pdf", HANDBOOK)}, headers={"origin": "http://localhost:8000"}
    )
    assert response.status_code == 201
