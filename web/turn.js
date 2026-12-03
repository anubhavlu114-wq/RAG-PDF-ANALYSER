// One question on the page, with its answer, the passages behind it and what can be done with it.
import { renderAnswer } from "./answer.js";
import { fileUrl } from "./api.js";
import { el, icon } from "./dom.js";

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

/** The page flags under an answer, the slip that shows the passages of one of them, and a function that chooses it. */
function createPassages(passages, documentId) {
  const slip = el("div", { className: "slip", hidden: true });
  const groups = groupByPage(passages);
  const flags = groups.map(({ label }, index) => {
    const onclick = () => {
      choose(flags[index].ariaExpanded === "true" ? null : index);
      slip.scrollIntoView({ block: "nearest" });
    };
    return el("button", { type: "button", className: "flag", ariaExpanded: "false", onclick }, label);
  });

  function choose(chosen) {
    flags.forEach((flag, index) => (flag.ariaExpanded = String(index === chosen)));
    slip.hidden = !groups[chosen];
    if (slip.hidden) return;
    const { label, page, texts } = groups[chosen];
    slip.replaceChildren(el("h4", {}, label), ...texts.map((text) => el("blockquote", {}, el("mark", {}, text))));
    if (page) {
      const href = fileUrl(documentId, page);
      slip.append(el("a", { href, target: "_blank" }, `Open page ${page} in the PDF`, icon("open")));
    }
  }

  const row = el("div", { className: "passages" }, el("h3", {}, "From the document"), el("div", { className: "flags" }, ...flags));
  return { row, slip, choose };
}

/** Copies the answer with its formatting for word processors, and as Markdown for everything else. */
async function copy(button, label, markdown, html) {
  const item = new ClipboardItem({
    "text/plain": new Blob([markdown], { type: "text/plain" }),
    "text/html": new Blob([html], { type: "text/html" }),
  });
  const copied = await navigator.clipboard.write([item]).then(
    () => true,
    () => false,
  );
  label.textContent = copied ? "Copied" : "Couldn't copy";
  button.firstChild.replaceWith(icon(copied ? "check" : "cross"));
  setTimeout(() => {
    label.textContent = "Copy";
    button.firstChild.replaceWith(icon("copy"));
  }, 2000);
}

/**
 * Returns the turn's element, a function that brings it up to date after the turn has changed,
 * and one that shows its best passage (true) or none (false).
 */
export function createTurn(turn, { documentId, onRetry }) {
  let passages = null;
  const answer = el("div", { className: "answer" });
  const status = el("div", { className: "turn-status" });
  const sheet = el("div", { className: "sheet" }, answer, status);
  const after = el("div", { className: "turn-after" });
  const element = el("article", { className: "turn" }, el("h2", {}, turn.question), sheet, after);

  function update() {
    element.dataset.state = turn.state;
    answer.replaceChildren(renderAnswer(turn.answer));
    status.replaceChildren(el("p", {}, statusOf(turn)));
    status.hidden = !status.textContent;
    if (turn.state === "stopped" || turn.state === "failed") {
      status.append(el("button", { type: "button", className: "button retry", onclick: onRetry }, icon("retry"), "Try again"));
    }

    after.replaceChildren();
    passages = null;
    if (!turn.answer || turn.state === "running" || turn.state === "failed") return;
    const label = el("span", {}, "Copy");
    const button = el("button", { type: "button", className: "button quiet copy" }, icon("copy"), label);
    button.onclick = () => copy(button, label, turn.answer, answer.innerHTML);
    passages = createPassages(turn.passages, documentId);
    after.append(passages.row, button, passages.slip);
  }

  update();
  return { element, update, showPassage: (show) => passages?.choose(show ? 0 : null) };
}
