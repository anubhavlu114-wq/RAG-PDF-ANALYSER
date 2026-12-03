# Web frontend for the PDF assistant: design

Date: 2026-12-02
Status: approved on 2026-12-02. The look was redone on 2026-12-03, with animations.

## Goal

Use the assistant from a browser instead of a terminal: add documents, ask questions about one of them, and check each answer against the text the AI was given.

It is for one person on their own computer. The terminal version (`python project.py`) keeps working as it does today.

## What the page does

### Documents (left column)

- Add PDF or DOCX files with a button or by dropping them anywhere on the page. Several at once is fine. The limit is 50 MB per file.
- Each file shows its state: indexing with a percentage, ready with its page count, or what went wrong. DOCX files have no page count because the format doesn't store pages.
- Files are indexed one at a time in the background. Documents that are ready can be used meanwhile, and a question can be typed while its document is still being indexed.
- A second file with the same name is listed as `name (2).pdf`.
- Removing a document asks first. It deletes the app's copy of the file, its index and its chat. The original file isn't touched.

### Chat (right column)

- Each document has one chat. Follow-up questions use that chat as memory, as in the terminal version.
- Chats are saved in the browser, so they survive a reload or a server restart. The open document is part of the page address, so a reload returns to it.
- Enter sends and Shift+Enter adds a line. Pressing Enter to confirm a word in an input method, as when typing Hindi, doesn't send.
- While you wait, the page says "Searching the document…", then "Writing the answer…", then shows the text as it arrives. Stop ends the answer and the request to the AI service, and keeps what was written so far.
- Answers are formatted: bold, lists, tables, code and links.
- Under a finished answer there is a button for each page the passages came from, best match first. It opens the passage text and, for a PDF, a link to the file at that page. DOCX passages are numbered instead. In a wide window there is room beside the answer, so there the best match opens by itself.
- Each answer can be copied. "Clear chat" asks first, then deletes the chat.
- An empty chat says that questions about the content work best, and that naming a section by number often misses (see "Known weakness").
- Before the first document is added, the page says that files stay on this computer, and that each question sends the matching passages and the chat so far to the AI service.

### Look

- The page is a reading room. Documents stand on a green shelf, and the open one is joined to the desk beside it like a folder tab. Questions are green bubbles and answers are sheets of paper.
- Light or dark, following the system setting. The two fonts come with the page, so it opens offline and asks no other site for anything.
- The app's and the AI's words are in a sans-serif font and the document's own words are in a serif font, so the two are easy to tell apart.
- Green marks actions. Amber is only for places in the document: page flags that hang from under an answer, and a highlighter.
- In a narrow window the document list moves above the chat. From about 1,470 pixels, passages appear beside their answer instead of under it.
- Movement shows what is going on. The tab glides to the document that was opened, and a light passes over the page while it is indexed. A sent question flies up from the box, and a highlighter goes over lines of text until the answer starts. Then the flags drop out from under the sheet and the passage is highlighted. The page stands still if the system asks for less motion.
- Everything works from the keyboard and in Windows' high contrast themes, and state changes are announced to screen readers.

Text is in English.

## Structure

| File | Job |
|---|---|
| `project.py` | The existing RAG functions and the terminal chat. Small edits, listed below. |
| `documents.py` | Saves uploads, indexes them in the background, keeps the document list. |
| `server.py` | The web API. Also serves the page. `python server.py` starts it on `http://localhost:8000`. |
| `web/index.html`, `web/style.css` | Page structure and look. |
| `web/app.js` | Starts the page and connects the two columns. |
| `web/documents.js` | The left column. |
| `web/chat.js` | The right column. |
| `web/turn.js` | One question with its answer, passages and buttons. |
| `web/answer.js` | Turns an answer into safe, formatted HTML. |
| `web/api.js` | All calls to `server.py`. |
| `web/store.js` | Saves and loads chats in the browser. |
| `web/dom.js` | Two small helpers, for creating elements and for showing icons. |
| `web/icons.svg` | All icons. |
| `web/vendor/` | Local copies of two small libraries, marked (Markdown) and DOMPurify (HTML cleaning), and of the two fonts. |
| `tests/` | Automated tests. |

There is no build step and no Node.

The repo also gets the files its README describes but doesn't contain: `requirements.txt`, `.env.example` and `.gitignore`. `README.md` gets a section on the web app, and a missing code fence at its end is closed.

### Data on disk

Everything the web version stores goes in `data/`, which git ignores. Each document has its own folder there, named by its ID:

- `document.json`: its record (name, status, page count and so on)
- `original.pdf` or `original.docx`: the uploaded file
- `index/`: its own Chroma index

One folder per document keeps the indexes apart and makes removal a folder delete. With one shared index, Chroma leaves a deleted document's text readable in its database file, and leaves the vector files of larger documents behind.

It does not use the terminal version's `chroma_db/`. The terminal version loads that folder whenever it exists, so if the web version created it, the terminal version would search an empty index.

### Changes to project.py

- The AI settings move out of the main block into `get_llm()`.
- `ask_question` is split into steps that both versions call: `find_passages` (rephrase a follow-up, then fetch five chunks), and `build_qa_prompt` (the final prompt). The web version sends that prompt to the model itself and streams the reply. It doesn't use a LangChain chain for this, because a chain that is stopped early first waits for the rest of the answer.
- The prompts, the number of chunks, the messages and the terminal chat's behaviour stay the same.

The web version cuts documents into 800-character chunks with a 120-character overlap. The terminal version keeps 256 and 50. In a test on the US Constitution, asking how a bill becomes a law returned all of Section 7 at 800 characters and about half of it at 256. All chunks were within the embedding model's 256-token limit.

## API

| Request | Does |
|---|---|
| `GET /api/status` | Returns `{"problem": null}`, or a message if the API key or address isn't set. |
| `GET /api/documents` | Lists documents, newest first. |
| `POST /api/documents` | Saves one uploaded file, queues it for indexing and returns its record. |
| `DELETE /api/documents/{id}` | Removes a document. |
| `GET /api/documents/{id}/file` | Returns the original file. |
| `POST /api/documents/{id}/questions` | Answers a question as a stream. |

A document record has `id`, `name`, `kind` (`pdf` or `docx`), `status` (`indexing`, `ready` or `failed`), `progress` (0 to 100), `pages` (null for DOCX), `error` and `added_at`. A file waiting its turn is `indexing` at 0. Failed requests return `{"detail": "a plain message"}`.

A question is sent as `{"question": "…", "history": [{"role": "user", "text": "…"}, {"role": "assistant", "text": "…"}]}`. The server passes on the last 20 messages. The reply is one JSON object per line:

```
{"type": "passages", "passages": [{"page": 4, "text": "…"}]}
{"type": "text", "text": "Congress "}
{"type": "text", "text": "can declare war."}
{"type": "done"}
```

If something fails, the last line is `{"type": "error", "message": "…"}`. A reply that ends without `done` or `error` means the connection was lost.

## When something goes wrong

| Situation | What the page says |
|---|---|
| Not a PDF or DOCX | Only PDF and DOCX files can be added. |
| Over 50 MB | This file is larger than the 50 MB limit. |
| No text in the file | No text found. If this is a scan, its pages can't be read yet. |
| Password-protected PDF | This PDF is password-protected. Remove the password, then add it again. |
| Damaged file | This file can't be opened. It may be damaged. |
| Server stopped during indexing | Indexing was interrupted. Remove this file and add it again. |
| First use without internet | Couldn't download the embedding model. Check your internet connection, then remove this file and add it again. |
| API key or address missing | The AI isn't set up yet. Add YANTRA_API_KEY and YANTRA_BASE_URL to the .env file, then restart the server. |
| API key rejected | The AI service rejected the API key. Check YANTRA_API_KEY in the .env file, then restart the server. |
| Usage limit reached | The AI service's usage limit was reached. Wait a minute, then try again. |
| AI service too slow | The AI service took too long to answer. |
| AI service unreachable, or the connection dropped during an answer | Can't reach the AI service. Check your internet connection and YANTRA_BASE_URL in the .env file. |
| Any other error from the AI service | The AI service returned an error (503). Wait a minute, then try again. If it keeps happening, check YANTRA_BASE_URL in the .env file. |
| Empty reply from the AI service | The AI service sent back an empty answer. |
| Local server not running, or stopped during an answer | Can't reach the server. Check that `python server.py` is still running. |
| Page reloaded during an answer | This answer was interrupted. |
| No room left in the browser's storage | This browser's storage is full, so new answers won't survive a reload. Clear a chat you no longer need. |

A failed answer keeps the question on screen with a "Try again" button. Failed questions are not sent as memory with later ones. (The terminal version does send them, as if the AI had said the error message.) A stopped answer is sent as far as it got, because it is still on screen to refer to.

PDFs that open without a password but restrict printing or copying must work. They need the `cryptography` package, which the other packages don't install. Some PDFs also contain broken characters that Chroma refuses to store, so those characters are dropped before indexing.

## Safety

- The server listens on `127.0.0.1` only. It also refuses requests addressed to any other host name and changes requested by other websites, so a web page open in another tab can't read or alter the documents.
- A PDF from a stranger can contain text that steers the AI's answer. The page therefore allows only a fixed list of formatting tags in answers, and its content security policy blocks everything from other sites, including images. A document can't run code in the page or send its contents elsewhere through an image link.

## Testing

- **Terminal version:** tests record what `ask_question` does now, before it is edited, and must still pass afterwards.
- **`documents.py` and `server.py`:** tests use stand-ins for the embedding model and the AI, so they are quick and need no key or internet. They cover every row of the table above that those files handle, separate indexes per document, restarts, and removing a file while it is being indexed.
- **The page:** tests use it in Chrome the way a person would: add, index, ask, follow up, open a passage, reload, stop, fail and retry, clear, remove. They also cover wide and narrow windows, reduced motion and high contrast.
- **By hand:** the real embedding model, then a local imitation of the AI service that stalls, drops the connection and rejects the key. The final check against the real Yantra service needs a `.env` with a working key.

## Not in this version

- Several chats per document
- One question across all documents
- Reading scanned pages
- Logins, or use from another computer

## Known weakness

Questions that name a section by number or title often don't find the right text. The four questions in the repo's screenshots ("section 1", "explain section 7 with examples", "explain preamble of rights", "what is article 2 about") all missed it when replayed on the National Archives text of the US Constitution, with chunks of 256, 800 and 1,000 characters. Nine questions about content all found it at those sizes. The cause is the search step, not the page, so it is a separate piece of work after this one.
