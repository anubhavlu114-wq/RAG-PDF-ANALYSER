// The left column: every document, its state and a button to remove it.
import { crossIcon, el } from "./dom.js";

/** A document's state in a few words. */
export function describe(doc) {
  if (doc.status === "failed") return doc.error;
  if (doc.status === "indexing") return doc.progress ? `Indexing… ${doc.progress}%` : "Indexing…";
  if (doc.kind === "docx") return "Word document";
  return doc.pages === 1 ? "1 page" : `${doc.pages} pages`;
}

export function createDocumentList({ list, onOpen, onRemove }) {
  const items = new Map();

  function createItem(id) {
    const name = el("span", { className: "document-name" });
    const state = el("span", { className: "document-state" });
    const progress = el("progress", { max: 100 });
    const open = el("button", { type: "button", className: "document-open", onclick: () => onOpen(id) }, name, state);
    const remove = el("button", { type: "button", className: "document-remove", onclick: () => onRemove(id) }, crossIcon());
    const item = el("li", { className: "document" }, open, remove, progress);

    function update(doc, isOpen) {
      item.dataset.status = doc.status;
      name.textContent = open.title = doc.name;
      state.textContent = describe(doc);
      open.ariaCurrent = isOpen ? "true" : null;
      remove.ariaLabel = remove.title = `Remove ${doc.name}`;
      progress.hidden = doc.status !== "indexing";
      progress.value = doc.progress;
      progress.ariaLabel = `Indexing ${doc.name}`;
    }
    return { item, update };
  }

  return {
    /** Brings the list up to date. Items that stay are left in place, so they keep the keyboard focus. */
    update(documents, openId) {
      const current = new Set(documents.map((doc) => doc.id));
      for (const [id, { item }] of items) {
        if (current.has(id)) continue;
        item.remove();
        items.delete(id);
      }
      documents.forEach((doc, position) => {
        if (!items.has(doc.id)) items.set(doc.id, createItem(doc.id));
        const { item, update } = items.get(doc.id);
        update(doc, doc.id === openId);
        if (list.children[position] !== item) list.insertBefore(item, list.children[position] ?? null);
      });
    },
  };
}
