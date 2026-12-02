# Local RAG PDF Assistant with Conversational Memory

A robust, cost-optimized Retrieval-Augmented Generation (RAG) application built with Python and LangChain, for the browser or the terminal. It allows users to query PDF documents locally with persistent vector storage and contextual conversation memory for seamless follow-up questions.

---

## 🚀 Key Features

* **Web Version:** Add PDF and Word files in the browser, chat with each one, and check every answer against the passages it came from.
* **Modern LCEL Architecture:** Built using pure LangChain Expression Language (LCEL) to avoid legacy module deprecation issues.
* **Cost-Optimized Hybrid Approach:** Utilizes local HuggingFace embeddings (`all-MiniLM-L6-v2`) to save API costs and protect data privacy, paired with a cloud-based LLM.
* **Persistent Vector Storage:** Automatically stores and loads vector embeddings locally using **Chroma DB**, avoiding redundant processing.
* **Conversational Memory:** Implements context-aware history rephrasing so you can ask natural follow-up questions (e.g., *"Explain the second one"*).

---

## 🛠️ Tech Stack

* **Language:** Python 3.13
* **Orchestration:** LangChain, LangChain Core, LangChain Community
* **Vector Database:** Chroma DB
* **Embeddings:** HuggingFace Sentence Transformers (`all-MiniLM-L6-v2`)
* **LLM:** OpenAI-compatible API (configured via Yantra API / `gpt-4o-mini`)
* **Web Version:** FastAPI, with a page in plain HTML, CSS and JavaScript (no build step)

---

## ⚙️ Setup

You need Python 3.12 or 3.13, and an API key for the AI service.

1. Create an environment and install the packages:

   ```bash
   python3 -m venv .venv
   source .venv/bin/activate    # on Windows: .venv\Scripts\activate
   pip install -r requirements.txt
   ```

   On Linux without an NVIDIA graphics card, run this before the last line. It avoids a very large download:

   ```bash
   pip install torch --index-url https://download.pytorch.org/whl/cpu
   ```

   If Ubuntu says that `ensurepip` is not available, run `sudo apt install python3-venv` first.

2. Copy `.env.example` to `.env`, then fill in `YANTRA_API_KEY` and `YANTRA_BASE_URL`.

The embedding model (about 90 MB) is downloaded once, the first time you start either version.

---

## 🌐 Web Version

```bash
python server.py
```

Open http://localhost:8000 and add a PDF or Word file. Press Ctrl+C in the terminal to stop the server.

* Each document has its own chat, which follow-up questions refer back to.
* The buttons under an answer show the passages the AI was given. For a PDF, they also link to the page in the file.
* Questions about the content work best. Naming a section by number, like "section 7", often misses.
* Scanned pages can't be read. The file has to contain text.

**Where your data goes:** Added files and their indexes are kept in `data/`, and chats are kept in your browser. Each question sends the matching passages and the chat so far to the AI service. The page can only be opened on the computer that runs the server, and there is no login.

**If port 8000 is taken:** Start it with `PORT=8001 python server.py` (in PowerShell: `$env:PORT=8001; python server.py`).

---

## 💻 Terminal Version

Put a PDF named `constitution.pdf` next to `project.py`, then run:

```bash
python project.py
```

Type `exit` to stop. The index is kept in `chroma_db/`. Delete that folder when you switch to another PDF, or the old one is searched.

---

## 🧪 Tests

```bash
pip install -r requirements-dev.txt
pytest
```

The tests need no API key and no internet connection. The ones for the page use Google Chrome, which has to be installed.

---

## 📂 Project Structure

```text
├── project.py            # RAG functions and the terminal chat
├── server.py             # Web version: the API, which also serves the page
├── documents.py          # Web version: stores and indexes documents
├── web/                  # Web version: the page
├── tests/                # Automated tests
├── docs/                 # Design and plan of the web version
├── requirements.txt      # Python dependencies
├── requirements-dev.txt  # The same, plus what the tests need
├── .env.example          # Template for environment variables
├── .gitignore            # Files and folders ignored by Git
└── constitution.pdf      # Document for the terminal version (add your own)
```
