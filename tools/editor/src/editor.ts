// A document is scoped to one object and field. The host owns preview and persistence.
import { EditorState } from "@codemirror/state";
import { EditorView, keymap, lineNumbers, highlightActiveLine } from "@codemirror/view";
import { history, historyKeymap, defaultKeymap, indentWithTab } from "@codemirror/commands";
import { search, searchKeymap, openSearchPanel } from "@codemirror/search";
import {
  bracketMatching,
  indentOnInput,
  syntaxHighlighting,
  HighlightStyle,
} from "@codemirror/language";
import { tags as t } from "@lezer/highlight";
import { html } from "@codemirror/lang-html";
import { css } from "@codemirror/lang-css";
import { json } from "@codemirror/lang-json";
import { xml } from "@codemirror/lang-xml";
import { python } from "@codemirror/lang-python";

const languages = new Map(Object.entries({ html, css, json, svg: xml, xml, python, py: python }));
const colors = HighlightStyle.define([
  { tag: [t.tagName, t.keyword, t.bool, t.null], color: "#ff95aa" },
  { tag: [t.attributeName, t.propertyName, t.function(t.variableName)], color: "#92d9ff" },
  { tag: [t.string, t.attributeValue, t.className], color: "#a6efc3" },
  { tag: [t.number, t.color, t.unit], color: "#ffcd82" },
  { tag: [t.angleBracket, t.punctuation, t.operator], color: "#b5b5ce" },
  { tag: t.comment, color: "#9399ad", fontStyle: "italic" },
]);
const extensions = [
  EditorView.theme(
    {
      "&": { backgroundColor: "#101114", color: "#edf1fc" },
      ".cm-gutters": { backgroundColor: "#15171d", color: "#868da4", border: "none" },
      ".cm-activeLine": { backgroundColor: "#ffffff08" },
      ".cm-cursor": { borderLeftColor: "#99f6ce" },
      ".cm-searchMatch": { backgroundColor: "#846526" },
      ".cm-searchMatch-selected": { backgroundColor: "#984431" },
    },
    { dark: true },
  ),
  EditorState.tabSize.of(2),
  EditorView.lineWrapping,
  lineNumbers(),
  highlightActiveLine(),
  history(),
  indentOnInput(),
  bracketMatching(),
  syntaxHighlighting(colors),
  search({ top: true }),
  keymap.of([...searchKeymap, ...historyKeymap, ...defaultKeymap, indentWithTab]),
  EditorState.phrases.of({
    Find: "查找",
    Replace: "替换",
    next: "下一个",
    previous: "上一个",
    all: "全选",
    replace: "替换",
    "replace all": "替换全部",
    "match case": "区分大小写",
    regexp: "正则",
    "by word": "整词",
    close: "关闭",
  }),
];

export function createSourceEditor<Key>(
  host: HTMLElement,
  onChange: (key: Key, value: string) => void,
  onFocus: () => void,
) {
  host.classList.add("source-editor");
  const bar = document.createElement("div");
  bar.className = "source-bar";
  const mode = document.createElement("span");
  bar.append(mode);
  host.append(bar);
  function button(name: string, handler: () => void) {
    const b = document.createElement("button");
    b.type = "button";
    b.textContent = name;
    b.onclick = handler;
    bar.append(b);
    return b;
  }
  let view: EditorView, identity: string;
  button("查找", () => openSearchPanel(view)).title = "查找和替换 (Ctrl+F)";
  const expand = button("展开", () => {
    const wide = host.classList.toggle("expanded");
    expand.textContent = wide ? "收起" : "展开";
    expand.setAttribute("aria-expanded", String(wide));
    view.focus();
  });
  host.addEventListener("focusin", onFocus);
  return {
    set(key: Key, language: string, value: string, label: string) {
      const id = JSON.stringify([key, language]);
      if (view && identity === id && view.state.doc.toString() === value) return;
      const switched = identity !== id;
      identity = id;
      mode.textContent = language.toUpperCase();
      const syntax = languages.get(language.toLowerCase());
      const state = EditorState.create({
        doc: value,
        extensions: [
          extensions,
          syntax ? syntax() : [],
          EditorView.contentAttributes.of({ "aria-label": label, spellcheck: "false" }),
          EditorView.updateListener.of((update) => {
            if (update.docChanged) onChange(key, update.state.doc.toString());
          }),
        ],
      });
      if (!view) view = new EditorView({ parent: host, state });
      else {
        view.setState(state);
        if (switched) {
          view.scrollDOM.scrollTop = 0;
          view.scrollDOM.scrollLeft = 0;
        }
      }
    },
    destroy() {
      view?.destroy();
      host.removeEventListener("focusin", onFocus);
      host.replaceChildren();
    },
  };
}
