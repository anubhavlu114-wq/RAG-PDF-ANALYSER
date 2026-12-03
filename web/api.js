// Every call to server.py. When one fails, the error's message can be shown as it is.

const UNREACHABLE = "Can't reach the server. Check that python server.py is still running.";

async function request(path, options) {
  const response = await fetch(path, options).catch(() => {
    throw new Error(UNREACHABLE);
  });
  if (response.ok) return response;
  const { detail } = await response.json().catch(() => ({}));
  throw new Error(typeof detail === "string" ? detail : `Something went wrong (${response.status}).`);
}

export async function getStatus() {
  return (await request("/api/status")).json();
}

export async function listDocuments() {
  return (await request("/api/documents")).json();
}

export async function addDocument(file) {
  const body = new FormData();
  body.append("file", file);
  return (await request("/api/documents", { method: "POST", body })).json();
}

export async function removeDocument(id) {
  await request(`/api/documents/${id}`, { method: "DELETE" });
}

/** Where the browser can open the original PDF at a page. */
export function fileUrl(id, page) {
  return `/api/documents/${id}/file#page=${page}`;
}

/**
 * Asks a question. Calls onPassages once, then onText for each piece of the answer.
 * Resolves when the answer is complete and rejects if it isn't, including when the signal is aborted.
 */
export async function ask(documentId, question, history, { signal, onPassages, onText }) {
  const response = await request(`/api/documents/${documentId}/questions`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ question, history }),
    signal,
  });
  for await (const event of readEvents(response.body)) {
    if (event.type === "passages") onPassages(event.passages);
    if (event.type === "text") onText(event.text);
    if (event.type === "error") throw new Error(event.message);
    if (event.type === "done") return;
  }
  throw new Error(UNREACHABLE); // the reply ended too early
}

/** The reply is one JSON object per line. Pieces of it arrive cut anywhere, not only at line ends. */
async function* readEvents(body) {
  const reader = body.pipeThrough(new TextDecoderStream()).getReader();
  let rest = "";
  while (true) {
    const { value, done } = await reader.read().catch(() => {
      throw new Error(UNREACHABLE);
    });
    if (done) return;
    const lines = (rest + value).split("\n");
    rest = lines.pop();
    for (const line of lines) yield JSON.parse(line);
  }
}
