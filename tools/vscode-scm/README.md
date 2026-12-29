# CutRepo · Git

从 CutRepo 的「VS Code Git」按钮切到指定工作区的源代码管理视图。在 VS Code 扩展面板的菜单选择「从 VSIX 安装」，WSL 和远程 SSH 使用远端工作区扩展。仅在受信任的工作区生效。

扩展响应工作区内的 `.review/open.cutrepo-scm` 文件，使用内置 Git 扩展打开对应仓库，再切换到源代码管理。它不提交、暂存或推送文件。多仓库工作区可以从仓库列表选择作品。

安装 `@vscode/vsce` 后，在本目录执行以下命令。使用 WSL 或 Remote SSH 时，从对应 VS Code 集成终端安装到远端。

```bash
node --test test.js
vsce package --no-dependencies --allow-missing-repository --skip-license
code --install-extension ./cutrepo-scm-0.1.0.vsix
```
