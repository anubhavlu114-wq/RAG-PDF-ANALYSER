// Starts the page: keeps the list of documents up to date and connects the two columns.
import { addDocument, getStatus, listDocuments, removeDocument } from "./api.js";
import { createChat } from "./chat.js";
import { createDocumentList } from "./documents.js";
import { el } from "./dom.js";
import { deleteChatsExcept } from "./store.js";

const MAX_BYTES = 50 * 1024 * 1024; // the server checks this too, but only after receiving the whole file

const $ = (id) => document.getElementById(id);
let documents = [];

const list = createDocumentList({ list: $("documents"), onOpen: open, onRemove: remove });
const chat = createChat({
  confirm,
  onStorageFull: () => notify("storage", "This browser's storage is full, so new answers won't survive a reload. Clear a chat you no longer need."),
});

// Problems that affect the whole page

const notices = { connection: null, setup: null, storage: null };

function notify(kind, message) {
  notices[kind] = message;
  const text = notices.connection ?? notices.setup ?? notices.storage ?? "";
  if ($("notice").textContent !== text) $("notice").textContent = text; // only changes are read out
  $("notice").hidden = !text;
}

// The list, and which document is open (the part of the address after the #)

function render() {
  let doc = documents.find(({ id }) => id === location.hash.slice(1));
  if (!doc && documents.length) {
    doc = documents[0];
    history.replaceState(null, "", `#${doc.id}`);
  }
  document.title = doc ? `${doc.name} · PDF Assistant` : "PDF Assistant";
  $("welcome").hidden = Boolean(doc);
  list.update(documents, doc?.id);
  chat.show(doc, documents.length === 1);
}

function open(id) {
  if (location.hash.slice(1) !== id) history.pushState(null, "", `#${id}`);
  render();
  chat.focus();
}

let latest = 0;
let timer;

/** Fetches the list, and keeps doing so while something is being indexed or the server can't be reached. */
async function refresh() {
  clearTimeout(timer);
  const request = ++latest;
  try {
    const [status, listed] = await Promise.all([getStatus(), listDocuments()]);
    if (request !== latest) return; // a newer request is on its way
    documents = listed;
    notify("setup", status.problem);
    notify("connection", null);
    render();
  } catch (error) {
    if (request !== latest) return;
    notify("connection", error.message);
  }
  if (notices.connection || documents.some((doc) => doc.status === "indexing")) timer = setTimeout(refresh, 700);
}

// Adding and removing

function refusal(file) {
  if (!/\.(pdf|docx)$/i.test(file.name)) return "Only PDF and DOCX files can be added.";
  if (file.size > MAX_BYTES) return "This file is larger than the 50 MB limit.";
  return null;
}

async function add(files) {
  $("refusals").replaceChildren();
  let opened = false;
  for (const file of files) {
    try {
      const reason = refusal(file);
      if (reason) throw new Error(reason);
      const doc = await addDocument(file);
      await refresh();
      if (!opened) open(doc.id);
      opened = true;
    } catch (error) {
      $("refusals").append(el("p", {}, `${file.name}: ${error.message}`));
    }
  }
}

async function remove(id) {
  const { name } = documents.find((doc) => doc.id === id);
  const text = "This deletes the app's copy of the file, its index and its chat. Your original file isn't touched.";
  if (!(await confirm({ title: `Remove ${name}?`, text, action: "Remove" }))) return;
  $("refusals").replaceChildren();
  try {
    await removeDocument(id);
    chat.forget(id);
  } catch (error) {
    $("refusals").append(el("p", {}, `${name}: ${error.message}`));
  }
  await refresh();
  $("add").focus();
}

/** Asks for confirmation. Resolves to true only if the action was chosen, and not on Cancel or Escape. */
function confirm({ title, text, action }) {
  const dialog = $("confirm");
  $("confirm-title").textContent = title;
  $("confirm-text").textContent = text;
  $("confirm-action").textContent = action;
  dialog.returnValue = "";
  dialog.showModal();
  return new Promise((resolve) => {
    dialog.addEventListener("close", () => resolve(dialog.returnValue === "confirm"), { once: true });
  });
}

// Controls

$("add").onclick = $("choose").onclick = () => $("files").click();
$("files").onchange = () => {
  const files = [...$("files").files];
  $("files").value = ""; // so that the same file can be chosen again
  add(files);
};
$("skip").onclick = () => chat.focus();

const hasFiles = (event) => event.dataTransfer?.types.includes("Files");
addEventListener("dragover", (event) => {
  if (!hasFiles(event)) return;
  event.preventDefault();
  $("drop").hidden = false;
});
addEventListener("dragleave", (event) => {
  if (!event.relatedTarget) $("drop").hidden = true; // the pointer has left the window
});
addEventListener("drop", (event) => {
  if (!hasFiles(event)) return;
  event.preventDefault();
  $("drop").hidden = true;
  add([...event.dataTransfer.files]);
});

addEventListener("popstate", render);
addEventListener("focus", refresh); // something may have changed while the person was elsewhere

await refresh();
if (!notices.connection) deleteChatsExcept(documents.map((doc) => doc.id));
