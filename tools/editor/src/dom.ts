// Fail at the binding site if the HTML template and the controller disagree.
export function $(id: string): HTMLElement;
export function $<T extends keyof HTMLElementTagNameMap>(
  id: string,
  tag: T,
): HTMLElementTagNameMap[T];
export function $(id: string, tag?: string) {
  const node = document.getElementById(id);
  if (!node || (tag && node.localName !== tag)) throw Error(`Expected ${tag ?? "element"}#${id}`);
  return node;
}

export function errorMessage(error: unknown) {
  return error instanceof Error ? error.message : String(error);
}
