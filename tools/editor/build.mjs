import { build } from "esbuild";
import { readFileSync, writeFileSync } from "node:fs";

// The wheel must work offline, including CodeMirror and its attribution.
const web = "../../src/cutrepo/web/";
const header = "Generated from tools/editor/src by npm run build. Do not edit.";
const result = await build({
  entryPoints: ["src/review.ts", "src/home.ts"],
  bundle: true,
  minify: true,
  target: "es2022",
  supported: { "template-literal": false },
  outdir: web,
  write: false,
  metafile: true,
  legalComments: "none",
});
const licenses = new Map();
for (const file of Object.keys(result.metafile.inputs)) {
  const dir = file.match(/^node_modules\/(?:@[^/]+\/)?[^/]+/)?.[0];
  if (!dir) continue;
  const text = readFileSync(dir + "/LICENSE", "utf8").trim();
  if (!licenses.has(text)) licenses.set(text, new Set());
  licenses.get(text).add(dir.slice("node_modules/".length));
}
const notices = Array.from(licenses, ([text, names]) => [...names].join(", ") + "\n" + text);
const bundle = (name) =>
  result.outputFiles.find((file) => file.path.endsWith("/" + name + ".js")).text;
const template = readFileSync("src/home.html", "utf8");
const marker = "<!-- entry -->";
if (!template.includes(marker)) throw Error("Missing home script placeholder");
// Keep the project list self-contained, even before a project session exists.
const outputs = {
  "editor.js": "/*! " + header + "\n" + notices.join("\n\n") + "\n*/\n" + bundle("review"),
  "home.html":
    "<!-- " +
    header +
    " -->\n" +
    template.replace(marker, () => "<script>" + bundle("home") + "</script>"),
};
for (const [name, text] of Object.entries(outputs)) {
  if (process.argv.includes("--check")) {
    if (readFileSync(web + name, "utf8") !== text) {
      console.error(name + " is stale. Run npm run build in tools/editor.");
      process.exitCode = 1;
    }
  } else {
    writeFileSync(web + name, text);
  }
}
