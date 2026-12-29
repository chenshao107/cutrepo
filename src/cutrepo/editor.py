"""Optional VS Code adapter. Socket bindings come exclusively from the local CLI."""
import json
import os
from pathlib import Path
import shutil
import subprocess
from tempfile import NamedTemporaryFile

from .library import data_dir, project_id


def binding(root, port):
    return data_dir()/'editor'/f'{port}-{project_id(root)}.json'


def bind(root, port, workspace=None):
    if workspace is None:
        cwd = Path.cwd()
        workspace = cwd if root.is_relative_to(cwd) and cwd not in (Path('/'), Path.home()) else root
    workspace = workspace.expanduser().resolve()
    if not workspace.is_dir() or not root.is_relative_to(workspace):
        raise ValueError('VS Code 工作区必须是当前工程或其父目录')
    hook = os.environ.get('VSCODE_IPC_HOOK_CLI')
    code = shutil.which('code')
    if not code or (hook and not Path(hook).is_socket()):
        return
    path = binding(root, port)
    path.parent.mkdir(exist_ok=True, parents=True, mode=0o700)
    with NamedTemporaryFile('w', dir=path.parent, delete=False) as tmp:
        json.dump(dict(hook=hook, code=code, workspace=str(workspace),
                       authority=os.environ.get('VSCODE_CLI_AUTHORITY')), tmp)
    os.replace(tmp.name, path)


def open_source(root, port, ref):
    path = (root / ref['path']).resolve()
    if (not path.is_relative_to(root) or not path.is_file()
            or ':' in str(path) or any(c in str(path) for c in '\r\n')):
        raise ValueError('无法定位工程内的源码文件')
    env = os.environ.copy()
    file = binding(root, port)
    if file.exists():
        config = json.loads(file.read_text())
        code = config['code']
        workspace = Path(config['workspace'])
        for name, key in [('VSCODE_IPC_HOOK_CLI', 'hook'), ('VSCODE_CLI_AUTHORITY', 'authority')]:
            if config[key]:
                env[name] = config[key]
    else:
        workspace = root
        code = shutil.which('code')
    if not workspace.is_dir() or not path.is_relative_to(workspace):
        raise ValueError('工作区已改变，请重新运行 cutrepo open')
    hook = env.get('VSCODE_IPC_HOOK_CLI')
    if not code or (hook and not Path(hook).is_socket()):
        raise ValueError('请在目标 VS Code 终端重新运行 cutrepo open')
    target = f"{path}:{ref['line']}:{ref.get('column', 1)}"
    try:
        # File-only --reuse-window can steal focus in an unrelated workspace.
        # Give VS Code a folder to match first, including over its remote CLI.
        result = subprocess.run([code, str(workspace), '--goto', target],
                                stdin=subprocess.DEVNULL, capture_output=True, timeout=6, env=env)
    except (OSError, subprocess.TimeoutExpired):
        raise ValueError('无法启动 code，请在目标 VS Code 终端重新运行 cutrepo open') from None
    if result.returncode or b'Unable to connect' in result.stderr or b'Error when invoking' in result.stderr:
        raise ValueError('VS Code 连接失败，请在目标终端重新运行 cutrepo open')


def open_git(root, port):
    """Activate the optional workspace extension through the same CLI window binding."""
    from .checkpoints import Checkpoints
    if not (root / 'main.py').is_file():
        raise ValueError('工程缺少 main.py')
    checkpoints = Checkpoints(root)
    with checkpoints._locked():
        checkpoints.history.ensure(create=True)
    marker = root / '.review' / 'open.cutrepo-scm'
    if marker.resolve() != marker:
        raise ValueError('无效的工程目录')
    marker.parent.mkdir(exist_ok=True)
    if not marker.exists():
        with marker.open('x') as target:
            target.write('CutRepo · Git\n\n按 Ctrl+Shift+G 打开 VS Code 源代码管理。\n'
                         '多仓库工作区请选中当前作品，也可用“Git: 打开存储库”指定作品目录。\n'
                         '安装可选的 CutRepo Git 工作区扩展后，点击按钮即可自动进入。\n')
    open_source(root, port, dict(path=str(marker.relative_to(root)), line=1))
