// One question on the page, with its answer, the passages behind it and what can be done with it.
import { renderAnswer } from "./answer.js";
import { fileUrl } from "./api.js";
import { el } from "./dom.js";

function statusOf(turn) {
  if (turn.state === "failed") return turn.error;
  if (turn.state === "stopped") return "Stopped.";
  if (turn.state === "done" || turn.answer) return "";
  return turn.passages ? "Writing the answer…" : "Searching the document…";
}

/** Groups passages by page, best match first. Word files have no pages, so there each passage stands alone. */
function groupByPage(passages) {
  const groups = new Map();
  passages.forEach(({ page, text }, index) => {
    const label = page ? `Page ${page}` : `Passage ${index + 1}`;
    if (!groups.has(label)) groups.set(label, { label, page, texts: [] });
    groups.get(label).texts.push(text);
  });
  return [...groups.values()];
}

function createPassages(passages, documentId) {
  const slip = el("div", { className: "slip", hidden: true });

  const flags = groupByPage(passages).map(({ label, page, texts }) => {
    const flag = el("button", { type: "button", className: "flag", ariaExpanded: "false" }, label);
    flag.onclick = () => {
      const open = flag.ariaExpanded === "false";
      for (const other of flags) other.ariaExpanded = "false";
      flag.ariaExpanded = String(open);
      slip.hidden = !open;
      slip.replaceChildren(...texts.map((text) => el("blockquote", {}, text)));
      if (page) {
        const href = fileUrl(documentId, page);
        slip.append(el("a", { href, target: "_blank" }, `Open page ${page} in the PDF`));
      }
      slip.scrollIntoView({ block: "nearest" });
    };
    return flag;
  });

  return el("div", { className: "passages" }, el("h3", {}, "Passages"), el("div", { className: "flags" }, ...flags), slip);
}

/** Copies the answer with its formatting for word processors, and as Markdown for everything else. */
async function copy(button, markdown, html) {
  const item = new ClipboardItem({
    "text/plain": new Blob([markdown], { type: "text/plain" }),
    "text/html": new Blob([html], { type: "text/html" }),
  });
  button.textContent = await navigator.clipboard.write([item]).then(
    () => "Copied",
    () => "Couldn't copy",
  );
  setTimeout(() => (button.textContent = "Copy"), 2000);
}

/** Returns the turn's element, and a function that brings it up to date after the turn has changed. */
export function createTurn(turn, { documentId, onRetry }) {
  const answer = el("div", { className: "answer" });
  const status = el("p", { className: "turn-status" });
  const after = el("div", { className: "turn-after" });
  const element = el("article", { className: "turn" }, el("h2", {}, turn.question), answer, status, after);

  function update() {
    element.dataset.state = turn.state;
    answer.replaceChildren(renderAnswer(turn.answer));
    status.textContent = statusOf(turn);
    status.hidden = !status.textContent;

    after.replaceChildren();
    if (turn.state === "running") return;
    const buttons = el("div", { className: "turn-buttons" });
    if (turn.answer && turn.state !== "failed") {
      after.append(createPassages(turn.passages, documentId));
      const button = el("button", { type: "button", className: "button quiet" }, "Copy");
      button.onclick = () => copy(button, turn.answer, answer.innerHTML);
      buttons.append(button);
    }
    if (turn.state !== "done") {
      buttons.append(el("button", { type: "button", className: "button retry", onclick: onRetry }, "Try again"));
    }
    after.append(buttons);
  }

  update();
  return { element, update };
}
