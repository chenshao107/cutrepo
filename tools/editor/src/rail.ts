import { $ } from "./dom";
import type { Timeline } from "./model";

interface Overview extends Pick<Timeline, "segments" | "owners"> {
  length: number;
  tiles: [number, string][];
  peaks: number[];
}

// During instant playback the saved preview may still be from before a trim.
// Map cached samples by source frame, leaving newly exposed material blank.
function decorate(data: Overview, timeline: Timeline) {
  let offset = 0;
  const ranges = data.segments.map(([a, b], i) => {
    const row = { a, b, owner: data.owners[i], shift: offset - a };
    offset += b - a;
    return row;
  });
  const density = data.peaks.length / data.length;
  $("segments").querySelectorAll("button").forEach((button, i) => {
    const [start, end] = timeline.segments[i];
    const canvas = document.createElement("canvas");
    canvas.width = Math.min(2048, Math.ceil((end - start) * density));
    canvas.height = 18;
    const ctx = canvas.width && canvas.getContext("2d");
    let image: HTMLImageElement | undefined;
    for (const { a, b, owner, shift } of ranges) {
      if (owner !== timeline.owners[i] || b <= start || a >= end) continue;
      const lo = Math.max(start, a), hi = Math.min(end, b);
      if (!image) {
        const sample = data.tiles.find(([f]) => f >= lo + shift && f < hi + shift);
        if (sample) {
          image = new Image();
          image.alt = "";
          image.src = "data:image/jpeg;base64," + sample[1];
          button.querySelector(".clip-label")!.prepend(image);
        }
      }
      if (!ctx) continue;
      ctx.fillStyle = "#9eedd6";
      const scale = canvas.width / (end - start);
      for (let x = Math.floor((lo - start) * scale); x < (hi - start) * scale; x++) {
        const frame = Math.max(lo, start + x / scale);
        const level = data.peaks[Math.floor((frame + shift) * density)] / 255;
        ctx.fillRect(x, 9 - level * 9, 1, 18 * level);
      }
    }
    if (ctx) button.prepend(canvas);
  });
}

export function setupRail() {
  const viewport = $("rail-window"), rail = $("rail");
  const fit = $("zoom-fit", "button"), minus = $("zoom-out", "button"), plus = $("zoom-in", "button");
  let zoom = 1, duration = 0, version = "", generation = 0;
  let overview: Promise<Overview | null>;

  function ticks() {
    if (!duration || !rail.clientWidth) return;
    const target = duration * 90 / rail.clientWidth;
    const unit = Math.pow(10, Math.floor(Math.log10(target)));
    const step = [1, 2, 5, 10].find(n => n * unit >= target)! * unit;
    const count = Math.floor((duration - 36 * duration / rail.clientWidth) / step);
    $("ruler").style.setProperty("--tick", 20 * step / duration + "%");
    $("ticks").replaceChildren(...Array.from({ length: count + 1 }, (_, i) => {
      const label = document.createElement("span");
      label.style.left = i * step * 100 / duration + "%";
      const t = +(step * i).toFixed(4);
      const seconds = +(t % 60).toFixed(4);
      label.textContent = t < 60 ? t + "s" :
        Math.floor(t / 60) + ":" + (seconds < 10 ? "0" : "") + seconds;
      return label;
    }));
  }
  new ResizeObserver(ticks).observe(rail);
  function resize(value: number) {
    const x = $("cursor").getBoundingClientRect().left - viewport.getBoundingClientRect().left;
    const anchor = x >= 0 && x <= viewport.clientWidth ? x : viewport.clientWidth / 2;
    const fraction = (viewport.scrollLeft + anchor) / rail.clientWidth;
    zoom = value;
    rail.style.width = zoom * 100 + "%";
    viewport.scrollLeft = rail.clientWidth * fraction - anchor;
    fit.textContent = zoom + "×";
    minus.disabled = fit.disabled = zoom === 1;
    plus.disabled = zoom === 64;
  }
  minus.onclick = () => resize(zoom / 2);
  plus.onclick = () => resize(zoom * 2);
  fit.onclick = () => resize(1);
  minus.disabled = fit.disabled = true;

  function position(fraction: number, playing: boolean) {
    $("cursor").style.left = fraction * 100 + "%";
    if (!playing || zoom === 1) return;
    const x = fraction * rail.clientWidth;
    if (x < viewport.scrollLeft || x >= viewport.scrollLeft + viewport.clientWidth)
      viewport.scrollLeft = x - viewport.clientWidth * .1;
  }

  function load(next: string, timeline: Timeline) {
    duration = timeline.segments.reduce((t, [a, b]) => t + b - a, 0) / timeline.fps;
    ticks();
    if (next !== version) {
      version = next;
      overview = fetch("./" + version + ".strip.json")
        .then(r => r.ok ? r.json() : null).catch(() => null);
    }
    const token = ++generation;
    void overview.then(data => {
      if (token === generation && data) decorate(data, timeline);
    });
  }
  return { load, position };
}
