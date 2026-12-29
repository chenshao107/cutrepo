// Shared 24 px SVG paths. No fonts, network requests or user markup.
const glyphs = {
  minus: "M5 12h14",
  plus: "M5 12h14M12 5v14",
  keep: "M7 4H3v16h4 M17 4h4v16h-4 M8 12l3 3 5-6",
  "remove-range": "M7 4H3v16h4 M17 4h4v16h-4 M9 9l6 6m0-6-6 6",
  "copy-group": "M9 9h12v12H9z M5 15H3V3h12v2 M15 12v6m-3-3h6",
  eye: "M2 12Q6 4 12 4T22 12Q18 20 12 20T2 12Z M15.5 12a3.5 3.5 0 1 1-7 0a3.5 3.5 0 1 1 7 0",
  "eye-off":
    "M3 3l18 18M9 4.5C14 3 19 6 22 12q-1 2.5-3.5 4.5M5.5 7.5Q3 10 2 12q6 11 15 6.5M9.5 9.5a3.5 3.5 0 0 0 5 5",
  lock: "M5 10h14v11H5z M8 10V7a4 4 0 0 1 8 0v3M12 14v3",
  unlock: "M5 10h14v11H5z M8 10V7a4 4 0 0 1 8 0M12 14v3",
  play: "M6 4l13 8-13 8Z",
  pause: "M6 4h3v16H6z M15 4h3v16h-3z",
  prev: "M5 5v14 M19 5 9 12l10 7z",
  next: "M19 5v14 M5 5l10 7-10 7z",
  volume: "M3 9h4l5-5v16l-5-5H3z M16 8q4 4 0 8 M19 5q6 7 0 14",
  muted: "M3 9h4l5-5v16l-5-5H3z M16 9l6 6m0-6-6 6",
  full: "M4 9V4h5m6 0h5v5m0 6v5h-5m-6 0H4v-5",
  "mark-in": "M11 3H6v18h5 M10 12h11",
  "mark-out": "M13 3h5v18h-5 M3 12h11",
  range: "M8 4H3v16h5 M16 4h5v16h-5 M7 12h10",
  loop: "M3 11V9q0-3 3-3h14l-3-3 M20 6l-3 3 M21 13v2q0 3-3 3H4l3 3 M4 18l3-3",
  magnet: "M4 3v10a8 8 0 0 0 16 0V3h-5v10a3 3 0 0 1-6 0V3z M4 8h5m6 0h5",
  undo: "M8 4 3 9l5 5 M4 9h10a7 7 0 0 1 7 7v3",
  redo: "M16 4l5 5-5 5 M20 9H10a7 7 0 0 0-7 7v3",
  restore: "M3 5v6h6 M3 11a9 9 0 1 1 2 7 M12 7v5l3 2",
  split:
    "M9 6a3 3 0 1 1-6 0a3 3 0 1 1 6 0 M9 18a3 3 0 1 1-6 0a3 3 0 1 1 6 0 M8.5 8 21 20 M8.5 16 21 4",
  left: "M21 12H3l7-7 M3 12l7 7",
  right: "M3 12h18l-7-7 M21 12l-7 7",
  copy: "M9 9h12v12H9z M5 15H3V3h12v2",
  trash: "M3 6h18M9 6V3h6v3 M5 6l1 15h12l1-15 M10 10v7m4-7v7",
  center: "M5 5h14v14H5z M12 2v6m0 8v6 M2 12h6m8 0h6 M12 12h.01",
  raise: "M5 4h14M12 21V8l-6 6m6-6 6 6",
  lower: "M5 20h14M12 3v13l-6-6m6 6 6-6",
  pin: "M14 3l7 7-2 1-4 4-1 4-9-9 4-1 4-4z M10 14l-7 7",
  close: "M6 6l12 12 M6 18 18 6",
};
export function iconButton(
  button: HTMLButtonElement,
  name: keyof typeof glyphs,
  label: string,
  title = label,
  pressed?: boolean,
) {
  let path = button.querySelector("svg path");
  if (!path) {
    const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
    svg.setAttribute("viewBox", "0 0 24 24");
    svg.setAttribute("aria-hidden", "true");
    path = document.createElementNS("http://www.w3.org/2000/svg", "path");
    svg.append(path);
    button.replaceChildren(svg);
    button.classList.add("icon");
  } else if (
    button.dataset.icon === name &&
    button.title === title &&
    button.getAttribute("aria-label") === label &&
    (pressed === undefined || button.getAttribute("aria-pressed") === String(pressed))
  ) {
    return;
  }
  button.dataset.icon = name;
  path.setAttribute("d", glyphs[name]);
  button.setAttribute("aria-label", label);
  button.title = title;
  if (pressed !== undefined) button.setAttribute("aria-pressed", String(pressed));
}
for (const button of document.querySelectorAll<HTMLButtonElement>("button[data-icon]")) {
  const label = button.getAttribute("aria-label") || button.textContent!.trim();
  iconButton(button, button.dataset.icon as keyof typeof glyphs, label, button.title || label);
}
