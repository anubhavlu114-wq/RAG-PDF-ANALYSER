// The right column: the open document's chat, and the box to ask in.
import { ask } from "./api.js";
import { describe } from "./documents.js";
import { el } from "./dom.js";
import { deleteChat, loadChat, saveChat } from "./store.js";
import { createTurn } from "./turn.js";

const $ = (id) => document.getElementById(id);

/** The questions and answers before a turn, as the AI should remember them. Failed ones are left out. */
function historyBefore(turn, turns) {
  return turns
    .slice(0, turns.indexOf(turn))
    .filter(({ state, answer }) => answer && (state === "done" || state === "stopped"))
    .flatMap(({ question, answer }) => [
      { role: "user", text: question },
      { role: "assistant", text: answer },
    ]);
}

export function createChat({ confirm, onStorageFull }) {
  const column = $("turns");
  const box = $("question");
  const chats = new Map(); // document ID -> its turns
  const running = new Map(); // document ID -> what stops the answer being written
  const drafts = new Map(); // document ID -> a question that was typed but not sent
  let shown = null; // the open document
  let views = new Map(); // turn -> its place on the page, for the open document
  let frame = null;

  function turnsOf(id) {
    if (!chats.has(id)) chats.set(id, loadChat(id));
    return chats.get(id);
  }

  function save(id, turns) {
    if (!saveChat(id, turns)) onStorageFull();
  }

  // Showing

  function scrollToEnd() {
    column.scrollTop = column.scrollHeight;
  }

  /** Follows the answer as it grows, unless the person has scrolled up to read something. */
  function updateTurn(turn) {
    const view = views.get(turn);
    if (!view) return; // another document is open
    const following = column.scrollHeight - column.scrollTop - column.clientHeight < 80;
    view.update();
    if (following) scrollToEnd();
  }

  function updateTurnSoon(turn) {
    frame ??= requestAnimationFrame(() => {
      frame = null;
      updateTurn(turn);
    });
  }

  function addView(turn) {
    const doc = shown;
    const onRetry = () => {
      if (!running.has(doc.id)) answer(doc, turn);
      box.focus();
    };
    const view = createTurn(turn, { documentId: doc.id, onRetry });
    views.set(turn, view);
    return view.element;
  }

  function placeholder(isFirst) {
    if (shown.status === "failed") return [el("p", {}, shown.error)];
    if (shown.status === "indexing") {
      return [
        el("p", {}, "You can ask questions as soon as it's done."),
        ...(isFirst ? [el("p", { className: "aside" }, "The first document takes longer, because a 90 MB model has to download once.")] : []),
      ];
    }
    return [
      el("p", {}, `Ask about anything in ${shown.name}.`),
      el("p", { className: "aside" }, "Questions about the content work best. Naming a section by number, like “section 7”, often misses."),
    ];
  }

  function renderColumn(isFirst = false) {
    views = new Map();
    const turns = shown.status === "ready" ? turnsOf(shown.id) : [];
    const content = turns.length ? turns.map(addView) : [el("div", { className: "placeholder" }, ...placeholder(isFirst))];
    column.replaceChildren(...content);
    scrollToEnd();
  }

  function updateControls() {
    const ready = shown.status === "ready";
    const busy = running.has(shown.id);
    $("ask").hidden = shown.status === "failed";
    $("send").disabled = !ready; // the question itself can be typed while the document is indexed
    $("send").hidden = busy;
    $("stop").hidden = !busy;
    $("clear").hidden = !ready || turnsOf(shown.id).length === 0;
    column.toggleAttribute("data-busy", busy);
  }

  function show(doc, isFirst) {
    const before = shown;
    shown = doc ?? null;
    $("chat-header").hidden = column.hidden = !shown;
    if (before && before.id !== shown?.id) drafts.set(before.id, box.value);
    if (!shown) {
      $("ask").hidden = true;
      return;
    }

    $("title").textContent = shown.name;
    $("detail").textContent = shown.status === "failed" ? "" : describe(shown);
    $("question-label").textContent = `Question about ${shown.name}`;
    box.placeholder = `Ask about ${shown.name}…`;
    if (before?.id !== shown.id) box.value = drafts.get(shown.id) ?? "";
    if (before?.id !== shown.id || before.status !== shown.status) renderColumn(isFirst);
    updateControls();
  }

  // Asking

  async function answer(doc, turn) {
    const turns = turnsOf(doc.id);
    const stopper = new AbortController();
    running.set(doc.id, stopper);
    Object.assign(turn, { answer: "", passages: null, error: null, state: "running" });
    save(doc.id, turns);
    updateTurn(turn);
    updateControls();
    $("announcer").textContent = "Searching the document";

    try {
      await ask(doc.id, turn.question, historyBefore(turn, turns), {
        signal: stopper.signal,
        onPassages(passages) {
          turn.passages = passages;
          updateTurn(turn);
        },
        onText(text) {
          turn.answer += text;
          updateTurnSoon(turn);
        },
      });
      turn.state = "done";
    } catch (error) {
      if (stopper.signal.aborted) turn.state = "stopped";
      else Object.assign(turn, { state: "failed", error: error.message });
    }

    if (chats.get(doc.id) !== turns) return; // the chat was cleared, or the document removed
    running.delete(doc.id);
    save(doc.id, turns);
    updateTurn(turn);
    if (shown?.id !== doc.id) return;
    updateControls();
    $("announcer").textContent = turn.state === "failed" ? turn.error : views.get(turn).element.querySelector(".answer").textContent;
  }

  function send() {
    const question = box.value.trim();
    if (!question || shown.status !== "ready" || running.has(shown.id)) return;
    const turn = { question };
    const turns = turnsOf(shown.id);
    turns.push(turn);
    box.value = "";
    answer(shown, turn);
    if (turns.length === 1) renderColumn();
    else column.append(addView(turn));
    scrollToEnd();
  }

  /** Stops the answer being written and deletes the document's chat. */
  function forget(id) {
    running.get(id)?.abort();
    running.delete(id);
    chats.delete(id);
    drafts.delete(id);
    deleteChat(id);
  }

  $("ask").onsubmit = (event) => {
    event.preventDefault();
    send();
    box.focus();
  };
  box.onkeydown = (event) => {
    if (event.key !== "Enter" || event.shiftKey || event.isComposing) return;
    event.preventDefault();
    send();
  };
  $("stop").onclick = () => {
    running.get(shown.id)?.abort();
    box.focus();
  };
  $("clear").onclick = async () => {
    const doc = shown;
    const text = `This deletes your questions about ${doc.name} and their answers.`;
    if (!(await confirm({ title: "Clear this chat?", text, action: "Clear chat" }))) return;
    forget(doc.id);
    renderColumn();
    updateControls();
    box.focus();
  };

  return { show, forget, focus: () => box.focus() };
}
