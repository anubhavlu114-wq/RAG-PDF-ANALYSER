# Web Frontend Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task by task. Steps use checkbox (`- [x]`) syntax for tracking.
>
> **Never commit, stage, branch or push.** The user makes all commits. Where a skill says "commit", run the tests and move on.

**Goal:** A browser page for the PDF assistant: add documents, ask questions about one, and check answers against the passages the AI was given.

**Architecture:** `server.py` (FastAPI) serves a plain HTML/CSS/JS page and a small API. `documents.py` owns uploaded files and their Chroma indexes. Both reuse the functions in `project.py`, which is split just enough for the web version to stream answers with the same prompts. Chats live in the browser.

**Tech Stack:** Python 3.11+, FastAPI, uvicorn, LangChain, Chroma, pytest, Playwright with the installed Chrome. Browser side: ES modules, marked, DOMPurify. No Node and no build step.

**Spec:** `docs/superpowers/specs/2026-12-02-web-frontend-design.md` has the behaviour, wording and API. This plan doesn't repeat it. It was written to be carried out in the same session, so it fixes interfaces, decisions and tests rather than listing every line of code.

---

## Decisions that are easy to get wrong

- `project.py` uses CRLF line endings. Keep them, or the diff shows every line as changed.
- The web version must never create `./chroma_db`. The terminal version loads that folder if it exists and would then search an empty index.
- Each document has its own folder and its own Chroma index, opened only while it is used (about 0.1 s). Don't share one index between documents: Chroma leaves deleted text and vector files on disk.
- One worker thread does all indexing and deleting, so the two never overlap. Requests only read.
- At startup, delete only folders that are named like a document ID and have no `document.json`. Never delete anything else in `data/`.
- `APITimeoutError` is a subclass of `APIConnectionError`, so check for it first.
- Windows can serve `.js` files as `text/plain`, which browsers refuse to run as modules. Register the type at startup.
- Answers are untrusted HTML. Only `renderAnswer` may turn one into elements; everything else uses `textContent`.

## Interfaces

```python
# project.py
get_llm() -> ChatOpenAI
find_passages(q, vector_store, llm, chat_history) -> list[Document]
build_qa_prompt(q, docs, chat_history) -> PromptValue   # the web version streams it with llm.stream, so that Stop works at once
ask_question(q, vector_store, llm, chat_history) -> str   # unchanged

# documents.py
class DocumentError(Exception)                      # its message is shown to the user
class DocumentLibrary(folder, load_embeddings=project.get_embeddings)
    .all() -> list[dict]                            # newest first
    .get(doc_id) -> dict | None
    .add(name, source) -> dict                      # source: open binary file
    .remove(doc_id) -> bool
    .path(doc_id) -> Path
    .index(doc_id)                                  # context manager giving a Chroma store to search

# server.py
setup_problem() -> str | None
explain(error) -> str
create_app(library, get_llm=project.get_llm) -> FastAPI
```

```js
// store.js      loadChat(id)  saveChat(id, turns)  deleteChat(id)  deleteChatsExcept(ids)
// api.js        getStatus()  listDocuments()  addDocument(file)  removeDocument(id)  fileUrl(id, page)
//               ask(id, question, history, { signal, onPassages, onText })
// answer.js     renderAnswer(markdown) -> DocumentFragment
// documents.js  createDocumentList({ list, onOpen, onRemove }) -> { update(documents, openId) }
// chat.js       createChat({ ... }) -> { show(document), forget(id) }
// A turn is { question, answer, passages, state, error }, state: running | done | stopped | failed
```

---

### Task 1: Project files

**Files:** create `requirements.txt`, `requirements-dev.txt`, `.env.example`, `.gitignore`

- [x] Pin the versions tested while designing. Add `cryptography`. The dev file adds pytest, httpx, playwright and reportlab.
- [x] `.gitignore`: the rules from `git_ignore_rules.md`, plus `.venv/`, `data/` and `.pytest_cache/`.
- [x] `.env.example`: the two variables with placeholder values.
- [x] Check: `git status` no longer offers `.env`, `data/` or `chroma_db/` when those exist.

### Task 2: Split `ask_question` without changing the terminal version

**Files:** create `tests/conftest.py`, `tests/test_project.py`; modify `project.py`

- [x] `conftest.py`: `ScriptedLLM` (a chat model that records prompts and returns scripted pieces, events to wait for, or exceptions) and `WordEmbeddings` (texts sharing words get similar vectors).
- [x] Write tests for what `ask_question` does **today**: a first question is searched as typed; a follow-up is rephrased first and the rephrased text is searched; the final prompt holds five passages, the history and the original question; an error comes back as `⚠️ Error aaya: …`.
- [x] Run `pytest tests/test_project.py`. Expected: pass against the unedited file.
- [x] Add failing tests for `find_passages`, `build_qa_prompt`, and `get_llm` settings.
- [x] Split the function and extract `get_llm`. Expected: all pass, and `git diff` shows only the lines that moved.

### Task 3: Document library

**Files:** create `documents.py`, `tests/test_documents.py`

- [x] Write failing tests: a PDF becomes ready with its page count; a DOCX becomes ready with no page count; two documents never mix; a restart keeps documents; an interrupted file is marked failed; scan, locked, damaged, empty, wrong type and too large each give the spec's message; a restricted PDF works; broken characters are dropped; the same name twice gets `(2)`; a failed model download gives its message; progress rises; removal deletes the file, the index and every trace of its text on disk; removal during indexing does the same; `chroma_db` is never created.
- [x] Implement. Expected: all pass.

### Task 4: Server

**Files:** create `server.py`, `tests/test_server.py`

- [x] Write failing tests: every API row in the spec; the event order of a streamed answer; pages numbered from 1; history reaches the AI and is cut to 20 messages; each error class gives the spec's message, before and during an answer; an empty answer is an error; a document that isn't ready is refused; missing settings are reported; other host names and other websites are refused; the PDF is served for viewing in the browser; a Hindi file name survives; the page has its security policy and `.js` files have a JavaScript type.
- [x] Implement. Expected: all pass.

### Task 5: The page

**Files:** create `tests/test_page.py`, everything in `web/`

- [x] Write the Chrome test for the flow in the spec, finding elements by role and label. Expected: fails, there is no page.
- [x] Copy marked and DOMPurify into `web/vendor/` with their licences and versions.
- [x] Build `index.html`, `store.js`, `api.js`, `answer.js`, `documents.js`, `chat.js`, `app.js`, `style.css` until the test passes.
- [x] Add tests for hostile answers (script, image, `javascript:` link), Enter during text composition, and the server going away.

### Task 6: Use it for real

- [x] Start `python server.py` with the real embedding model against a local imitation of the AI service. Walk through the flow in Chrome.
- [x] Switch the imitation to: rejected key, usage limit, outage, no reply, stall, dropped connection. Check each message.
- [x] Look at screenshots: light, dark, narrow, empty, long answer, every document state. Fix what looks wrong.
- [x] Check that Stop ends the request to the AI service, so a stopped answer doesn't keep costing money.
- [x] Run `python project.py` with a document, to confirm the terminal version still works.

### Task 7: README and final check

**Files:** modify `README.md`

- [x] Add the web app section: install, `.env`, start, where data is kept, how to run the tests. Close the open code fence. Update the file list.
- [x] Follow the README in a fresh copy of the repo with a new virtual environment. (Made with `uv`, because `python3-venv` isn't installed on this computer.)
- [x] Run the tests on Python 3.13 as well, the version the README names.
- [x] Compare the result with the spec line by line.
