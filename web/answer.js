// Answers are Markdown from an AI that has read somebody's document, so they can't be trusted.
// This is the only place where text becomes HTML.
import { marked } from "./vendor/marked.js";
import DOMPurify from "./vendor/purify.js";

const escapeHtml = (text) => text.replace(/&/g, "&amp;").replace(/</g, "&lt;");

marked.use({
  gfm: true,
  breaks: true,
  renderer: {
    // HTML in an answer is shown as text. The exception is <br>, which AIs use inside tables.
    html: ({ text }) => (/^<br\s*\/?>$/i.test(text.trim()) ? "<br>" : escapeHtml(text)),
  },
  walkTokens(token) {
    // The page uses levels 1 and 2 itself: for the document and for each question
    if (token.type === "heading") token.depth = Math.min(token.depth + 2, 6);
  },
});

const ALLOWED = {
  ALLOWED_TAGS: [
    ..."p br hr strong em del code pre blockquote ul ol li a".split(" "),
    ..."h3 h4 h5 h6 table thead tbody tr th td".split(" "),
  ],
  ALLOWED_ATTR: ["href", "start", "align"],
  ALLOWED_URI_REGEXP: /^https?:\/\//i,
  RETURN_DOM_FRAGMENT: true,
};

DOMPurify.addHook("afterSanitizeAttributes", (element) => {
  if (element.tagName === "A") {
    element.target = "_blank";
    element.rel = "noreferrer";
  }
});

/** Returns the formatted answer, ready to put on the page. */
export function renderAnswer(markdown) {
  return DOMPurify.sanitize(marked.parse(markdown), ALLOWED);
}
