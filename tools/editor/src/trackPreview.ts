import { $ } from "./dom";

type Picture = HTMLImageElement | HTMLCanvasElement;
type Preview = { image: Picture; grid?: number; tile?: number };

// Reuse the overlay sheets, source drafts and waveform already used by the player.
export function setupTrackPreview() {
  const tip = $("track-tip");
  const canvas = tip.querySelector("canvas")!;
  const ctx = canvas.getContext("2d")!;
  const name = tip.querySelector("strong")!,
    times = tip.querySelector("small")!;
  let current: Picture | undefined;
  let lastTile: number | undefined;
  function hide() {
    tip.hidden = true;
    current = undefined;
  }
  function draw({ image, grid = 1, tile = 0 }: Preview) {
    if (image !== current || tile !== lastTile) return;
    const w = (image instanceof HTMLImageElement ? image.naturalWidth : image.width) / grid;
    const h = (image instanceof HTMLImageElement ? image.naturalHeight : image.height) / grid;
    if (!w || !h) return;
    const scale = Math.min(canvas.width / w, canvas.height / h);
    ctx.drawImage(
      image,
      (tile % grid) * w,
      Math.floor(tile / grid) * h,
      w,
      h,
      (canvas.width - w * scale) / 2,
      (canvas.height - h * scale) / 2,
      w * scale,
      h * scale,
    );
  }
  function show(x: number, y: number, label: string, range: string, preview?: Preview) {
    name.textContent = label;
    times.textContent = range;
    canvas.hidden = !preview;
    if (preview && (current !== preview.image || lastTile !== (preview.tile ?? 0))) {
      current = preview.image;
      lastTile = preview.tile ?? 0;
      ctx.clearRect(0, 0, canvas.width, canvas.height);
      if (current instanceof HTMLImageElement && !current.complete)
        current.addEventListener("load", () => draw(preview), { once: true });
      else draw(preview);
    }
    tip.hidden = false;
    tip.style.left =
      Math.max(4, Math.min(x - tip.offsetWidth / 2, innerWidth - tip.offsetWidth - 4)) + "px";
    tip.style.top = (y > tip.offsetHeight + 12 ? y - tip.offsetHeight - 10 : y + 16) + "px";
  }
  window.addEventListener("scroll", hide, true);
  window.addEventListener("blur", hide);
  return { hide, show };
}
