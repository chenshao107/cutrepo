import { $ } from "./dom";

type Request = { version: string; revision: string; owner: string | null; frame: number };

// One outstanding decode and one replaceable target, even for slow recordings.
export function boundaryPreview() {
  const panel = $("boundary"), image = panel.querySelector("img")!, label = panel.querySelector("span")!;
  let target: Request | undefined, reading = false, timer = 0;
  function hide() {
    clearTimeout(timer);
    target = undefined;
    panel.hidden = true;
    image.hidden = true;
    URL.revokeObjectURL(image.src);
    image.removeAttribute("src");
  }
  async function read() {
    if (reading) return;
    reading = true;
    while (target) {
      const request: Request = target;
      try {
        const res = await fetch("./boundary", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(request),
        });
        if (!res.ok) throw Error();
        const blob = await res.blob();
        if (target === request) {
          URL.revokeObjectURL(image.src);
          image.src = URL.createObjectURL(blob);
          image.hidden = false;
        }
      } catch {
        if (target === request) label.textContent += " · 预览不可用";
      }
      if (target === request) break;
    }
    reading = false;
  }
  return {
    hide,
    show(request: Request, text: string, x: number, y: number) {
      clearTimeout(timer);
      panel.hidden = false;
      panel.style.left = Math.max(4, Math.min(innerWidth - 232, x - 114)) + "px";
      panel.style.bottom = Math.max(4, Math.min(innerHeight - 185, innerHeight - y + 8)) + "px";
      label.textContent = text;
      if (target?.frame === request.frame && target.owner === request.owner && target.version === request.version) return;
      target = request;
      image.hidden = true;
      void read();
    },
    dismiss() {
      timer = window.setTimeout(hide, 1600);
    },
  };
}
