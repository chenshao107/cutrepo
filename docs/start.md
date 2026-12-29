[CutRepo](../README.md) / [文档目录](../README.md#使用手册)

# 安装和日常使用

[安装与启动](#安装与启动) · [先试一次调参](#先试一次调参) · [选择对象](#选择对象) · [引擎和作品的边界](#引擎和作品的边界)

## 安装与启动

首次在引擎仓库根目录安装，使用 Python 3.10 以上版本，新建工程和版本管理需要 Linux 版 Git。

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -e .
./start.sh
```

打开 [本地工程列表](http://localhost:8787/)，选择「月球迫降」。启动脚本把 `examples/moon` 登记到最近工程。其他目录可以从网页输入 Linux 绝对路径或 `~/` 路径。点击工程卡片进入编辑器，点左上角「工程列表」切换。各工程有独立 URL，可以在多个标签页同时工作。

**只打开受信任的工程。** 打开工程会用本机账户权限运行 Python 代码。进程隔离用于分离模块和运行状态，不能限制脚本访问文件或网络。服务只监听本机回环地址。

### 启动检查

在仓库根目录执行 `./start.sh --check` 可以单独检查环境。直接执行 `./start.sh` 会先做相同检查，再以前台方式启动服务。脚本使用仓库内的 `.venv`，不会调用 sudo 或自动安装软件。另开终端运行 `cutrepo` 命令前，先执行 `source .venv/bin/activate`。

| 遇到的情况 | 处理方法 |
| --- | --- |
| 没有 Python 或无法创建虚拟环境 | 在使用 Python 3.10+ 的 Debian 或 Ubuntu 中执行 `sudo apt install python3 python3-venv`，再按上面的步骤创建环境 |
| 找不到 CutRepo、MoviePy、NumPy 或 Pillow | 执行 `.venv/bin/python -m pip install -e .`，核对终端里的 Python 路径 |
| 提示找不到 Git | 执行 `sudo apt install git`。新建工程和保存 Git 版本需要 Linux Git，试用已有示例可以继续 |
| FFmpeg 不可用或缺少编码器 | 见下方的 FFmpeg 检查。请核对你指定的可执行文件 |
| 8787 已占用 | 已有 CutRepo 服务时使用 `cutrepo open examples/moon`。需要独立服务时运行 `./start.sh --port 8788` 并访问对应端口 |
| HTML 或 SVG 图层不能渲染 | 见[可选的 Chromium 环境](effects.md#点击文字直接改-html-源码)，在渲染机器上安装浏览器与所需字体 |

### FFmpeg 检查

预览和导出需要 FFmpeg。MoviePy 通常能通过 `imageio-ffmpeg` 找到随包安装的二进制文件。即使终端找不到 `ffmpeg` 命令，只要检查通过，仍可运行示例。检查会打印 MoviePy 实际选用的路径，核对 H.264 视频编码器 `libx264`、网页预览音频编码器 `libmp3lame` 和 MP4 发布音频编码器 `aac`。它不检查每一种可选格式或硬件编码器。

若默认版本不可用，在 Ubuntu 或 Debian 上可以这样改用系统 FFmpeg。

```bash
sudo apt install ffmpeg
export FFMPEG_BINARY=/usr/bin/ffmpeg
./start.sh --check
./start.sh
```

在启动服务或执行 CLI 导出的终端中保留该变量。修改后重新启动已有服务。若之前设置了错误路径，可执行 `unset FFMPEG_BINARY IMAGEIO_FFMPEG_EXE` 后重试。另行调用 `ffmpeg` 或 `ffprobe` 的脚本需要相应命令在 PATH 中。

### 在任何目录创作

激活安装 CutRepo 的虚拟环境后，可以直接使用下列命令。

```bash
cutrepo init ~/Videos/第一部作品
cd ~/Videos/第一部作品
cutrepo open .
cutrepo status .
cutrepo render output/final.mp4
```

- `init` 在空目录或新目录生成 `main.py`、`AGENTS.md` 和 `.gitignore`，并创建首个本地提交。已有工程请直接打开。
- `open` 会复用本机服务，按需在后台启动并打印工程地址。加 `--browser` 可尝试唤起浏览器。前台运行用 `cutrepo serve`，服务命令支持 `--port` 或环境变量 `CUTREPO_PORT`，默认 8787。
- `cutrepo list` 列出最近工程和运行状态，`cutrepo status 路径` 查看指定工程的预览、反馈和错误。
- 关闭页面后工程仍可继续构建。在首页点「关闭工程」或执行 `cutrepo close 路径` 释放该工程的进程。移除记录只影响最近列表。执行 `cutrepo stop` 会关闭整个服务。
- 从其他目录导出用 `cutrepo render --project ~/Videos/第一部作品 ./out.mp4`。相对输出路径按调用命令的目录解析。命令行导出无需启动 Web 服务。

### 控制网页预览更新

顶部选择「自动更新」或「手动更新」。默认自动。手动模式在打开工程时仍生成首次预览，之后保存源码、时间线或全局参数，可等整批改完再点 **↻ 立即更新**。只需浏览器合成的图层位置等调整仍可直接预览。选择按工程保存在本机 `.review/`，同一工程的所有标签页共享。

Agent 可以在已打开的工程中临时暂停预览，避免每次保存都启动渲染。以下命令默认作用于当前目录，也可在动作后带工程路径和 `--port`。

```bash
cutrepo preview pause --seconds 600
# 批量修改工程。需要中途检查时可任选一种方式
cutrepo render output/check.png --frame 4.1
cutrepo preview refresh
cutrepo preview resume
```

- `pause` 停止正在进行的网页预览构建，保留已完成的版本。默认暂停 600 秒，可设 1 至 86400 秒。再次暂停会重新计时。网页显示倒计时，点「结束暂停」或执行 `resume` 可提前恢复。超时、结束暂停和服务重启都保留原来的自动或手动选择。
- `refresh` 只请求一次更新，不结束暂停。切换长期模式用 `cutrepo preview manual` 或 `cutrepo preview auto`。用 `cutrepo status .` 的 `preview` 查看模式、暂停状态、剩余秒数及是否仍在看旧版。暂停仅控制网页预览，不会取消正式导出或阻止命令行渲染。
- 暂停期间或修改待更新时，仍能播放已有预览、选中对象和写反馈。反馈按所见版本定位。为避免覆盖更新，网页保存和导出需等预览同步并结束暂停。

### 从画面跳到 VS Code

在 VS Code 的 Linux、WSL 或 Remote SSH 集成终端中，从当前单文件夹工作区根目录打开工程。预览页可以放在 VS Code 集成浏览器或外部浏览器。

```bash
cutrepo open ./my-video --workspace "$PWD"
```

- 暂停后选中对象，点击属性栏的「内容」「渲染器」「定义」或「动画」链接。Ctrl 点击画面对象直接打开第一个来源。普通点击继续用于选择和拖动。
- 「覆盖」表示当前实例的生效值写在 `scene.json`，改「原文」只会改变默认值。要恢复继承，在网页还原当前文字并保存图层。源码链接指向已保存的内容，浏览器里的草稿请先保存或撤销。
- 通过 `Project.open(path).sources("dialogue", cue="agree")` 可读取同样的位置。文字按项目内已加载 Python 模块中唯一匹配的字符串字面量定位。重复、拼接或动态生成的文字可能只能定位到注册图层的代码。动画定位到函数或可调用对象的方法。
- `--workspace` 指定 VS Code 实际打开的文件夹，须包含工程。省略时，如果当前目录包含工程且不是用户主目录或文件系统根目录，使用当前目录，否则使用工程目录。直接从网页加载且从未绑定的工程使用工程目录。CutRepo 把文件夹和文件行号一同交给 `code`。找不到匹配窗口时 VS Code 可能新开窗口，CLI 无法锁定具体分栏或同目录的多个窗口。多根工作区尚未适配。
- 重连后可在目标终端重新执行同一条 `cutrepo open`，无需重启渲染服务。CLI 和服务应使用相同的 `XDG_DATA_HOME`。工作区和连接信息按服务端口、工程分别保存在本机数据目录的 `cutrepo/editor/` 下。
- Remote SSH 下让素材和 Python 依赖留在远程 Linux。用 VS Code 的「端口」视图转发远程 8787，访问本机实际分配的回环端口并保留 URL 中的工程路径。服务只监听远程回环地址，无需向公网开放。SSH 转发与显卡加速各自独立，当前默认编码器仍为 CPU 上的 libx264。

## 先试一次调参

1. 等预览生成，在左侧「全部」中选择「撞击效果」。如果已经停在撞击区间，点右侧「定位 4.04s」即可跳到撞击后一帧。
2. 拖动「冲击力」、换色或关闭震动，观察当前帧。「恢复本对象默认值」只影响当前对象。切换对象会保留未应用的值，橙点标记有改动的对象。「撤销全部试调」会撤销所有对象的试调。
3. 点「应用全部改动」，等待带声预览生成。点击「撞击」章节，再按空格播放，听音量变化。第 7 秒可以分别选择「定格画面」和「回放音效」试调。
4. 想要另一种控制方式时，可以告诉 Agent「给这次撞击加一个冷暖色切换，让它同时影响闪光和定格」。控件随工程重新加载。

试调仅在当前页面生效，刷新或代码热更新会丢弃未应用的值。应用后，非默认值写入工程根目录 `scene.json`，可随作品提交 Git。正式导出、抽帧和重启都读取同一份文件。ID 应保持稳定，变更参数类型或范围后如旧值失效，请修正对应项。

## 选择对象

- 「全部」列出所有对象，绿点标记当前画面里的对象。选择范围外的对象会自动跳到它的定位点。点 × 清空选择。
- 「当前画面」跟随播放头。「选段」只列出时间范围与所选区间相交的对象。对象被筛掉时面板会收起，点击图钉可固定属性面板。主动选择其他对象会取消固定。
- 右侧的参数组可折叠。工程没有声明对象时，已有的独立控件和参数组会归入「全局参数」。
- 选择后可以直接告诉 Agent「把这个对象的效果再弱一点」。当前状态会记录选中的对象 ID。反馈默认只引用播放头所在时刻有效的选中对象，避免把上一镜的贴图带到下一镜。

## 引擎和作品的边界

引擎和编辑器位于 `src/cutrepo/`。一个作品只需要提供 `main.py` 中的 `build()`。通过 `from cutrepo import Project, ui` 使用 API。在同一个 Python 进程中可分别调用 `Project.open(path)` 打开多个作品。工程检查、预览构建和试调在独立的 Python 子进程里执行，脚本的相对路径以对应工程目录为基准。当前共用启动服务的 Python 环境。

每个工程自己保存 `scene.json`、素材和 `.review/`。最近路径写在 `~/.local/share/cutrepo/recent.json`，设置 `XDG_DATA_HOME` 可更换数据目录。服务重启后按需加载工程。工程移动后，从新路径重新打开，再移除旧记录。旧版脚本将 `import ui` 改为 `from cutrepo import ui`，将 `Project` 和 `Timeline` 从 `cutrepo` 导入。旧工程目录里的引擎副本可以在确认迁移成功后归档。

只要 main.py 提供 build() 并返回带时长和帧率的 MoviePy 视频对象即可。TITLE、CHAPTERS 可选，章节用 build() 输出的秒数升序排列。示例复用本工作区自制的像素游戏片段和撞击音效。素材路径按脚本位置解析。依赖和素材随项目管理，私有素材请自行加入 .gitignore。
