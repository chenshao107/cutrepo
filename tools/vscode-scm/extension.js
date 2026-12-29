// Use the file delivered to the bound workspace. A system-wide URI handler
// could route the action to whichever editor window happens to be on top.
const vscode = require("vscode");

function activate(context) {
  let busy = false;
  async function open(editor) {
    const doc = editor?.document;
    if (busy || !doc || doc.isDirty || !vscode.workspace.isTrusted ||
        !doc.uri.path.endsWith("/.review/open.cutrepo-scm") ||
        !vscode.workspace.getWorkspaceFolder(doc.uri)) return;
    busy = true;
    try {
      const root = vscode.Uri.joinPath(doc.uri, "../..");
      await vscode.workspace.fs.stat(vscode.Uri.joinPath(root, "main.py"));
      const git = vscode.extensions.getExtension("vscode.git");
      if (!git) throw Error("请启用内置 Git 扩展");
      const api = (await git.activate()).getAPI(1);
      const nested = await vscode.workspace.fs.stat(vscode.Uri.joinPath(root, ".git"))
        .then(() => true, () => false);
      if (nested) await api.openRepository(root);
      if (vscode.window.activeTextEditor !== editor || doc.isDirty) return;
      await vscode.commands.executeCommand("workbench.action.closeActiveEditor");
      await vscode.commands.executeCommand("workbench.view.scm");
    } catch (err) {
      vscode.window.showErrorMessage("CutRepo 无法打开源代码管理 · " + err.message);
    } finally {
      busy = false;
    }
  }
  context.subscriptions.push(vscode.window.onDidChangeActiveTextEditor(open));
  return open(vscode.window.activeTextEditor);
}

module.exports = { activate };
