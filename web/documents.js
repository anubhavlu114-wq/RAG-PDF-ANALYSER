// The left column: every document, its state and a button to remove it.
import { el, icon } from "./dom.js";

/** A document's state in a few words. */
export function describe(doc) {
  if (doc.status === "failed") return doc.error;
  if (doc.status === "indexing") return doc.progress ? `Indexing… ${doc.progress}%` : "Indexing…";
  if (doc.kind === "docx") return "Word document";
  return doc.pages === 1 ? "1 page" : `${doc.pages} pages`;
}

/** The open document looks like a folder tab. This makes the tab glide over from the one that was open before. */
function slideTab(from, to) {
  if (matchMedia("(prefers-reduced-motion: reduce)").matches) return;
  const before = from.getBoundingClientRect();
  const after = to.getBoundingClientRect();
  const frames = { top: [`${before.top - after.top}px`, "0px"], bottom: [`${after.bottom - before.bottom}px`, "0px"] };
  for (const pseudoElement of ["::before", "::after"]) {
    to.animate(frames, { pseudoElement, duration: 380, easing: "cubic-bezier(0.3, 1.25, 0.4, 1)" });
  }
}

export function createDocumentList({ list, onOpen, onRemove }) {
  const items = new Map();
  let opened = null;

  function createItem({ id, kind }) {
    const name = el("span", { className: "document-name" });
    const state = el("span", { className: "document-state" });
    const progress = el("progress", { max: 100 });
    const text = el("span", { className: "document-text" }, name, state);
    const open = el("button", { type: "button", className: "document-open", onclick: () => onOpen(id) }, icon(kind, "tile"), text);
    const remove = el("button", { type: "button", className: "document-remove", onclick: () => onRemove(id) }, icon("cross"));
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
      let added = false;
      documents.forEach((doc, position) => {
        if (!items.has(doc.id)) items.set(doc.id, createItem(doc));
        const { item, update } = items.get(doc.id);
        update(doc, doc.id === openId);
        if (list.children[position] === item) return;
        list.insertBefore(item, list.children[position] ?? null);
        added = true;
      });

      const open = items.get(openId)?.item ?? null;
      if (open && (added || open !== opened)) open.scrollIntoView({ block: "nearest", inline: "nearest" });
      if (open && opened?.isConnected && open !== opened) slideTab(opened, open);
      opened = open;
    },
  };
}
