// The right column: the open document's chat, and the box to ask in.
import { ask } from "./api.js";
import { describe } from "./documents.js";
import { el, icon } from "./dom.js";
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

  /** On a wide screen a passage fits beside its answer, so there the best one is shown without being asked for. */
  function showBestPassage(view) {
    if (getComputedStyle(column).getPropertyValue("--beside") === "1") view?.showPassage(true);
  }

  /** Follows the answer as it grows, unless the person has scrolled up to read something. */
  function updateTurn(turn) {
    const view = views.get(turn);
    if (!view) return; // another document is open
    const following = column.scrollHeight - column.scrollTop - column.clientHeight < 80;
    view.update();
    if (turn.state !== "running") showBestPassage(view);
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

  /** What is shown instead of a chat. The page in the picture is highlighted further down as indexing goes on. */
  function placeholder(isFirst) {
    const picture = el("div", { className: "page-art" }, el("div", { className: "page-art-read" }));
    if (shown.status === "failed") return [picture, el("p", { className: "lead" }, shown.error)];
    if (shown.status === "indexing") {
      return [
        picture,
        el("p", { className: "lead" }, "Reading the document…"),
        el("p", {}, "You can ask questions as soon as it's done."),
        ...(isFirst ? [el("p", { className: "aside" }, "The first document takes longer, because a 90 MB model has to download once.")] : []),
      ];
    }
    const tip = (sign, advice, example) =>
      el("li", { className: sign }, icon(sign), el("div", {}, el("p", {}, advice), el("p", { className: "aside" }, example)));
    return [
      picture,
      el("p", { className: "lead" }, "Ask about anything in ", el("cite", {}, shown.name), "."),
      el(
        "ul",
        { className: "tips" },
        tip("check", "Questions about the content work best.", "“How much notice do I have to give?”"),
        tip("cross", "Naming a section by number often misses.", "“Explain section 7”"),
      ),
    ];
  }

  function renderColumn(isFirst = false) {
    views = new Map();
    const turns = shown.status === "ready" ? turnsOf(shown.id) : [];
    const content = turns.length ? turns.map(addView) : [el("div", { className: `placeholder ${shown.status}` }, ...placeholder(isFirst))];
    column.replaceChildren(...content);
    showBestPassage([...views.values()].at(-1));
    if (turns.length) scrollToEnd();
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

    $("kind").setAttribute("href", `icons.svg#${shown.kind}`);
    column.style.setProperty("--progress", `${shown.progress}%`);
    $("title").textContent = shown.name;
    $("detail").textContent = shown.status === "failed" ? "" : describe(shown);
    $("question-label").textContent = `Question about ${shown.name}`;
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
    for (const view of views.values()) view.showPassage(false); // they would only make the chat longer
    answer(shown, turn);
    if (turns.length === 1) renderColumn();
    else column.append(addView(turn));
    views.get(turn).element.classList.add("new");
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
