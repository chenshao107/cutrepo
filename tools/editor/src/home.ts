import { $, errorMessage } from "./dom";
interface ProjectInfo {
  id: string;
  exists: boolean;
  title: string;
  path: string;
  cover: string | null;
  duration: number | null;
  active: boolean;
  error: boolean;
  busy: boolean;
}

const dialog = $("dialog", "dialog");
let previous: string,
  working = false;
function add<T extends keyof HTMLElementTagNameMap>(
  parent: HTMLElement,
  tag: T,
  cls: string,
  text?: string,
) {
  const el = document.createElement(tag);
  el.className = cls;
  if (text) el.textContent = text;
  parent.append(el);
  return el;
}
async function action(
  op: "open" | "create" | "close" | "forget",
  data: { path: string } | { id: string },
) {
  if (working) return;
  working = true;
  $("error").textContent = $("invalid").textContent = "";
  try {
    const response = await fetch("/api/" + op, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(data),
    });
    const result: { url?: string; error?: string } = await response.json();
    if (!response.ok) throw Error(result.error || "操作失败");
    if (result.url) location.assign(result.url);
    else await refresh();
  } catch (e) {
    $(dialog.open ? "invalid" : "error").textContent = errorMessage(e);
  } finally {
    working = false;
  }
}
function card(p: ProjectInfo) {
  const article = add($("projects"), "article", "");
  article.dataset.id = p.id;
  const open = add(article, "button", "card");
  open.disabled = !p.exists;
  open.onclick = () => action("open", { path: p.path });
  const poster = add(open, "div", "poster", "main.py");
  if (p.cover) {
    const img = add(poster, "img", "");
    img.alt = "";
    img.src = "/covers/" + p.id + "/" + p.cover + ".jpg";
    img.onerror = () => img.remove();
  }
  if (p.duration) {
    let t = Math.round(p.duration);
    add(
      poster,
      "span",
      "time",
      [Math.floor(t / 60), t % 60].map((n) => String(n).padStart(2, "0")).join(":"),
    );
  }
  const summary = add(open, "div", "summary");
  add(summary, "strong", "", p.title).title = p.title;
  const shortPath = p.path.length > 49 ? "…/" + p.path.split("/").slice(-3).join("/") : p.path;
  add(summary, "code", "", shortPath).title = p.path;
  const bar = add(article, "footer", "");
  const info = !p.exists
    ? "目录不可用"
    : p.error
      ? "构建失败"
      : p.busy
        ? "渲染中"
        : p.active
          ? "已打开"
          : "未打开";
  add(bar, "span", "state " + (!p.exists || p.error ? "warn" : p.active ? "on" : ""), info);
  const end = add(bar, "button", "", p.active ? "关闭工程" : "从列表移除");
  end.onclick = () => {
    if (p.active && !confirm("关闭此工程的预览进程？其他页面中未保存的修改可能丢失。")) return;
    action(p.active ? "close" : "forget", { id: p.id });
  };
}
async function refresh() {
  try {
    const { projects }: { projects: ProjectInfo[] } = await (await fetch("/api/projects")).json();
    $("count").textContent =
      "本地工作区　/　" + projects.filter((p) => p.active).length + " 个工程运行中";
    const key = JSON.stringify(projects);
    if (key === previous) return;
    $("projects").replaceChildren();
    $("empty").hidden = projects.length > 0;
    projects.forEach(card);
    previous = key;
  } catch (e) {
    $("count").textContent = "服务连接中断";
  }
}
function show(create: boolean) {
  dialog.dataset.op = create ? "create" : "open";
  dialog.querySelector("h2")!.textContent = create ? "新建工程" : "打开本地工程";
  $("go", "button").textContent = create ? "创建并打开" : "打开";
  $("hint").textContent =
    (create ? "请填写空目录或新目录。" : "请填写包含 main.py 的目录。") +
    "支持 Linux 绝对路径与 ~/ 开头的路径。";
  $("invalid").textContent = $("path", "input").value = "";
  dialog.showModal();
  $("path", "input").focus();
}
$("open", "button").onclick = () => show(false);
$("new", "button").onclick = () => show(true);
$("cancel", "button").onclick = () => dialog.close();
dialog.querySelector("form")!.onsubmit = (e) => {
  e.preventDefault();
  action(dialog.dataset.op === "create" ? "create" : "open", { path: $("path", "input").value });
};
refresh();
setInterval(refresh, 2500);
