import { $, errorMessage } from "./dom";
import type { AudioInfo, AudioStyle, Span } from "./model";

// The plate already carries build()'s sound. Only independent objects are
// mixed by /audio. One playhead schedules contiguous PCM blocks on Web Audio.
export function setupAudio(video: HTMLVideoElement) {
  let context: AudioContext | undefined;
  let output: GainNode | undefined;
  let active = false,
    generation = 0,
    waiting = false;
  let signature = "",
    rate = 0,
    seconds = 0,
    length = 0;
  let request: { version: string; revision: string; values: Record<string, AudioStyle> };
  const buffers = new Map<number, Promise<AudioBuffer>>();
  const nodes = new Set<AudioBufferSourceNode>();
  let timer: number | undefined;
  const message = $("audio-message");

  function volume() {
    if (output) output.gain.value = video.muted ? 0 : video.volume;
  }
  function stop() {
    generation++;
    clearTimeout(timer);
    for (const node of nodes) node.stop();
    nodes.clear();
  }
  function unlock() {
    if (!context) {
      context = new AudioContext();
      output = context.createGain();
      output.connect(context.destination);
      volume();
    }
    return context.resume();
  }
  async function fetchBlock(block: number) {
    const frames = Math.min(rate * seconds, Math.round(rate * length) - block * rate * seconds);
    const response = await fetch("./audio", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ ...request, block }),
    });
    if (!response.ok) throw Error("音频预览失败，请检查工程版本和音频素材");
    const samples = new Float32Array(await response.arrayBuffer());
    const buffer = context!.createBuffer(2, frames, rate);
    if (!samples.length) return buffer;
    if (samples.length !== frames * 2) throw Error("音频区间长度不匹配");
    const left = buffer.getChannelData(0),
      right = buffer.getChannelData(1);
    for (let i = 0; i < buffer.length; i++) {
      left[i] = samples[i * 2];
      right[i] = samples[i * 2 + 1];
    }
    return buffer;
  }
  function read(block: number) {
    let pending = buffers.get(block);
    if (!pending) {
      pending = fetchBlock(block);
      buffers.set(block, pending);
      pending.catch(() => {
        if (buffers.get(block) === pending) buffers.delete(block);
      });
      if (buffers.size > 3) buffers.delete(buffers.keys().next().value!);
    }
    return pending;
  }
  function report(error: unknown) {
    message.textContent = errorMessage(error);
  }
  async function schedule(block: number, token: number, origin: number) {
    if (block * seconds >= length) return;
    const ctx = context!;
    const buffer = await read(block);
    if (generation !== token || video.paused || video.seeking || waiting) return;
    // Re-anchor on real drift (e.g. a stalled media clock), never on frame jitter.
    if (Math.abs(ctx.currentTime - origin - video.currentTime) > 0.07) {
      sync();
      return;
    }
    const start = origin + block * seconds;
    const offset = Math.max(0, ctx.currentTime - start);
    if (offset < buffer.duration) {
      const node = ctx.createBufferSource();
      node.buffer = buffer;
      node.connect(output!);
      nodes.add(node);
      node.onended = () => nodes.delete(node);
      node.start(Math.max(start, ctx.currentTime), offset);
    }
    const delay = (start + seconds - ctx.currentTime - 1) * 1000;
    timer = window.setTimeout(
      () => {
        schedule(block + 1, token, origin).catch(report);
      },
      Math.max(0, delay),
    );
  }
  function sync() {
    stop();
    if (!active || video.paused || video.seeking || waiting || !context) return;
    schedule(
      Math.floor(video.currentTime / seconds),
      generation,
      context.currentTime - video.currentTime,
    ).catch(report);
  }
  video.addEventListener("volumechange", volume);
  video.addEventListener("pause", stop);
  video.addEventListener("seeking", stop);
  video.addEventListener("waiting", () => {
    waiting = true;
    stop();
  });
  video.addEventListener("playing", () => {
    waiting = false;
    sync();
  });
  video.addEventListener("seeked", sync);
  video.addEventListener("emptied", stop);
  return {
    update(
      version: string,
      revision: string,
      values: Record<string, AudioStyle>,
      clock: { rate: number; block: number } | undefined,
      duration: number,
    ) {
      const next = { version, revision, values };
      const key = JSON.stringify(next);
      if (key === signature) return;
      signature = key;
      request = next;
      message.textContent = "";
      buffers.clear();
      active = !!clock && Object.values(values).some((v) => !v.muted && v.volume > 0);
      if (clock) {
        rate = clock.rate;
        seconds = clock.block / rate;
        length = duration;
      }
      stop();
      if (active && !video.paused) timer = window.setTimeout(sync, 60);
    },
    async play() {
      const key = signature;
      message.textContent = "";
      try {
        if (!Object.keys(request?.values ?? {}).length) return await video.play();
        await unlock();
        if (!active) return await video.play();
        const start = video.currentTime >= length ? 0 : video.currentTime;
        await read(Math.floor(start / seconds));
        if (key === signature) await video.play();
      } catch (error) {
        // A fast pause or a preview replacement can cancel an in-flight play().
        if (error instanceof DOMException && error.name === "AbortError") return;
        report(error);
      }
    },
  };
}

export function setupAudioPanel(edit: (patch: Partial<AudioStyle>) => void) {
  const volume = $("audio-volume", "input");
  volume.oninput = () => edit({ volume: volume.valueAsNumber / 100 });
  const fades = ["fade_in", "fade_out"] as const;
  for (const key of fades) {
    const input = $(key, "input");
    input.onchange = () => {
      if (input.value && input.validity.valid) edit({ [key]: input.valueAsNumber });
    };
  }
  return (info: AudioInfo, v: AudioStyle) => {
    $("audio-file").textContent = info.path;
    volume.valueAsNumber = Math.round(v.volume * 100);
    $("audio-value").textContent = volume.value + "%";
    for (const key of fades) {
      const input = $(key, "input");
      if (document.activeElement !== input) input.valueAsNumber = v[key];
      input.onblur = () => {
        input.valueAsNumber = v[key];
      };
    }
  };
}

// Each visible copy of a source interval shows only its own trimmed window.
export function waveform(
  bar: HTMLElement,
  info: AudioInfo,
  v: AudioStyle,
  [a, b]: Span,
  offset: number,
) {
  const { first, stop } = info.media;
  const peaks = info.peaks;
  if (!peaks?.length) return;
  const canvas = document.createElement("canvas");
  canvas.width = Math.max(1, Math.ceil((peaks.length * (b - a)) / (stop - first)));
  canvas.height = 60;
  canvas.setAttribute("aria-hidden", "true");
  const ctx = canvas.getContext("2d")!;
  ctx.fillStyle = "#7ddaff";
  for (let x = 0; x < canvas.width; x++) {
    const i = Math.floor(
      (peaks.length * (v.in_point - first + offset + (x * (b - a)) / canvas.width)) /
        (stop - first),
    );
    const h = Math.max(1, Math.sqrt((peaks[i] ?? 0) / 255) * canvas.height);
    ctx.fillRect(x, (canvas.height - h) / 2, 1, h);
  }
  bar.prepend(canvas);
}
