// Chats are kept in this browser, one per document. A chat is a list of turns:
// { question, answer, passages, state, error }, where state is running, done, stopped or failed.

const PREFIX = "pdf-assistant:chat:";

export function loadChat(documentId) {
  const turns = JSON.parse(localStorage.getItem(PREFIX + documentId) ?? "[]");
  for (const turn of turns) {
    if (turn.state === "running") Object.assign(turn, { state: "failed", error: "This answer was interrupted." });
  }
  return turns;
}

/** Returns false if the browser has no room left. */
export function saveChat(documentId, turns) {
  try {
    localStorage.setItem(PREFIX + documentId, JSON.stringify(turns));
    return true;
  } catch {
    return false;
  }
}

export function deleteChat(documentId) {
  localStorage.removeItem(PREFIX + documentId);
}

export function deleteChatsExcept(documentIds) {
  const kept = new Set(documentIds.map((id) => PREFIX + id));
  for (const key of Object.keys(localStorage)) {
    if (key.startsWith(PREFIX) && !kept.has(key)) localStorage.removeItem(key);
  }
}
