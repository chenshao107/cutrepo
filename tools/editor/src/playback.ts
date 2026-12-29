import { $ } from "./dom";
import type { ReadyStatus } from "./model";

// The stage element is the uninterrupted audio clock. Decode the current and
// next picture runs separately, leaving the normal HTML overlay stack intact.
export function mappedPlayback(clock: HTMLVideoElement, warn: (text: string) => void) {
  const canvas = $("mapped-video", "canvas");
  const ctx = canvas.getContext("2d")!;
  let release = () => {};
  return (s: ReadyStatus) => {
    release();
    const cut = s.cut;
    // A simple split already plays in the correct order on the current plate.
    const unchanged = cut?.runs?.every((run, i) => run.shot === null &&
      run.first === (i === 0 ? 0 : cut.runs![i-1].first + cut.runs![i-1].count))
      && Math.abs(clock.duration - s.meta.duration) < .5 / s.meta.fps
      && clock.getAttribute("src") === "./" + s.version + ".mp4";
    canvas.hidden = !cut?.runs || !!unchanged;
    clock.preload = canvas.hidden ? "auto" : "metadata";
    if (!cut?.runs || unchanged) return "./" + s.version + ".mp4";
    const { fps, size, timeline } = s.meta;
    [canvas.width, canvas.height] = size;
    let length = 0;
    const runs = cut.runs.map(run => {
      const offset = length;
      length += run.count;
      return { ...run, offset };
    });
    const decoders = [0, 1].map(() => {
      const video = document.createElement("video");
      video.muted = video.playsInline = true;
      video.preload = "auto";
      video.onerror = () => warn("浏览器无法直接解码此素材，请更新完整预览");
      return { video, index: -1 };
    });
    let index = 0, animation = 0, disposed = false;
    function prepare(i: number) {
      const slot = decoders[i % 2], v = slot.video, run = runs[i];
      if (slot.index !== i) {
        slot.index = i;
        v.pause();
        const url = run.shot === null ? "./" + s.version + ".mp4"
          : "./recording/" + s.version + "/" + run.shot + ".mp4";
        if (v.getAttribute("src") !== url) v.src = url;
        v.currentTime = run.first / fps;
      }
      return v;
    }
    function paint() {
      if (disposed) return;
      cancelAnimationFrame(animation);
      const frame = Math.min(length - 1, Math.floor(clock.currentTime * fps + 1e-5));
      while (index && runs[index].offset > frame) index--;
      while (index + 1 < runs.length && runs[index + 1].offset <= frame) index++;
      const run = runs[index], video = prepare(index);
      const other = decoders[(index + 1) % 2].video;
      if (!other.paused) other.pause();
      if (index + 1 < runs.length) prepare(index + 1);
      const t = (run.first + frame - run.offset) / fps;
      const playing = !clock.paused && !clock.seeking && clock.readyState >= 3;
      if (!playing) video.pause();
      if (video.readyState && !video.seeking && Math.abs(video.currentTime - t) > (playing ? .08 : .0001)) {
        video.currentTime = t;
      }
      if (playing && video.paused && !video.ended) void video.play().catch(() => {});
      if (!video.seeking && video.readyState >= 2) {
        const shot = run.shot === null ? undefined : timeline.shots![run.shot];
        const [x, y, w, h] = shot?.crop ?? [0, 0, video.videoWidth, video.videoHeight];
        const [width, height] = shot?.size ?? size;
        const scale = Math.min(canvas.width / width, canvas.height / height);
        const dw = width * scale, dh = height * scale;
        ctx.fillStyle = cut!.background;
        ctx.fillRect(0, 0, canvas.width, canvas.height);
        ctx.drawImage(video, x, y, w, h, (canvas.width-dw)/2, (canvas.height-dh)/2, dw, dh);
        canvas.dataset.run = String(index);
        canvas.dataset.frame = String(frame);
      }
      if (playing) animation = requestAnimationFrame(paint);
    }
    for (const { video } of decoders) video.onloadeddata = video.onseeked = paint;
    const events = ["loadedmetadata", "seeking", "seeked", "playing", "pause", "waiting"];
    for (const event of events) clock.addEventListener(event, paint);
    release = () => {
      disposed = true;
      cancelAnimationFrame(animation);
      for (const event of events) clock.removeEventListener(event, paint);
      for (const { video } of decoders) {
        video.onloadeddata = video.onseeked = video.onerror = null;
        video.removeAttribute("src");
        video.load();
      }
      delete canvas.dataset.frame;
      delete canvas.dataset.run;
    };
    return "./cut/" + cut.id + ".wav";
  };
}
