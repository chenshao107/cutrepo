const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");
const { test } = require("node:test");

function host() {
  const events = [];
  const editor = { document: { uri: { path: "/projects/film/.review/open.cutrepo-scm" } } };
  const api = { openRepository: async (uri) => events.push(uri.path) };
  const vscode = {
    workspace: {
      isTrusted: true,
      getWorkspaceFolder: () => "/projects",
      fs: { stat: async () => ({}) },
    },
    commands: { executeCommand: async (command) => events.push(command) },
    Uri: { joinPath: (uri, part) => ({ path: path.posix.join(uri.path, part) }) },
    extensions: { getExtension: () => ({ activate: async () => ({ getAPI: () => api }) }) },
    window: { activeTextEditor: editor, onDidChangeActiveTextEditor: fn => fn },
  };
  const module = {};
  vm.runInNewContext(fs.readFileSync(path.join(__dirname,"extension.js"), "utf8"),
    { module, require: () => vscode });
  return { vscode, events, editor, run: () => module.exports.activate({ subscriptions: [] }) };
}

test("opens the matching repository and focuses Source Control", async () => {
  const { events, run } = host();
  await run();
  assert.deepEqual(events, ["/projects/film", "workbench.action.closeActiveEditor", "workbench.view.scm"]);
});

test("ignores unrelated documents and untrusted workspaces", async () => {
  const { vscode, events, editor, run } = host();
  vscode.workspace.isTrusted = false;
  await run();
  vscode.workspace.isTrusted = true;
  editor.document.uri.path = "/projects/unrelated.cutrepo-scm";
  await run();
  assert.deepEqual(events, []);
});

test("does not close an editor switched during Git activation", async () => {
  const { vscode, events, run } = host();
  const task = run();
  vscode.window.activeTextEditor = undefined;
  await task;
  assert.deepEqual(events, ["/projects/film"]);
});
