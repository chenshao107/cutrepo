import { $, errorMessage } from "./dom";
import type { Player } from "./model";

interface RequestBody {
  version: string;
  revision: string;
  id: string | null;
  textKey?: string;
  target?: string;
}
// Resolve a paused selection once. Only a deliberate click may launch the editor.
export function setupLocations({
  video,
  current,
  cue,
}: Player & { cue: () => string | undefined }) {
  const host = $("locations");
  let previous: string | undefined,
    generation = 0;

  async function request(
    body: RequestBody,
  ): Promise<Record<string, { path: string; line: number }>> {
    const response = await fetch("./source", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    });
    if (response.status === 422) throw Error((await response.json()).error);
    if (!response.ok) throw Error("源码位置已变更，等预览更新后重试");
    return response.json();
  }

  return async function show(force = false) {
    const { version, layerRevision: revision, object: id } = current();
    const body = { version, revision, id, textKey: cue() };
    const active = id && video.paused && !video.seeking;
    const key = active ? JSON.stringify(body) : "";
    if (key === previous && !force) return;
    previous = key;
    const seq = ++generation;
    host.replaceChildren();
    if (!active) return;
    const message = document.createElement("small");
    async function open(target: string, label: string) {
      try {
        await request({ ...body, target });
        message.textContent = "";
      } catch (error) {
        message.textContent = label + " · " + errorMessage(error);
      }
    }
    try {
      const refs = await request(body);
      if (seq !== generation) return;
      for (const [target, ref] of Object.entries(refs)) {
        const button = document.createElement("button");
        const label = ref.path + ":" + ref.line;
        button.textContent = target + " · " + label + " ↗";
        button.title = "在 VS Code 打开 " + label;
        button.dataset.target = target;
        button.onclick = () => open(target, label);
        host.append(button);
      }
      if (host.childElementCount) {
        host.append(message);
        if (force) host.querySelector("button")!.click();
      } else if (force) {
        message.textContent = "此对象没有可定位的源码";
        host.append(message);
      }
    } catch (error) {
      if (seq !== generation) return;
      previous = undefined;
      if (force) {
        message.textContent = errorMessage(error);
        host.append(message);
      }
    }
  };
}
