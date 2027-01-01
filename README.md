<h1 align="center"><img src="src/cutrepo/web/logo.svg" width="44" height="44" align="absmiddle" alt=""> CutRepo</h1>
<p align="center"><strong>Video Editing as Code</strong></p>
<p align="center">
  <a href="https://github.com/chenshao107/cutrepo/actions/workflows/ci.yml"><img src="https://github.com/chenshao107/cutrepo/actions/workflows/ci.yml/badge.svg?branch=main" alt="CI"></a>
  <br>
  <a href="README.en.md">English</a> · <a href="#快速开始">快速开始</a> · <a href="#和-agent-一起剪片">Agent 协作</a> · <a href="#示例工程">示例工程</a> · <a href="#使用手册">使用手册</a> · <a href="ARCHITECTURE.md">架构设计</a> · <a href="LICENSE">MIT</a>
</p>

**CutRepo 是一个本地视频剪辑器。你和 Coding Agent 共同编辑同一份 Python 工程。** 让 Agent 先粗剪，你在浏览器里拖动剪点、调效果，再让它接着你保存的版本改。

> “保留我调好的节奏。第一次落地时显示得分，接着把同一段再放一遍，回放的撞击声轻一点。”

![进场、撞击、回放三个片段，得分贴图只出现一次，两次撞击声可以分别调整](docs/images/timeline.png)

[迫降回放](examples/cuts/main.py) 用了两次同一段原片。得分贴图跟着 `clip("impact")`，较轻的音效跟着 `clip("replay")`。你可以在时间线上分别修剪这两次落地。原片保持不变，松手保存后，Agent 就能通过 Python 读到新的剪点。

## 把已有的工具接进剪辑工程

**Agent 能从命令行调用的工具、能在 Python 里导入的库，都可以参与剪辑。** 比如，你想从几小时的录播里找到观众的一句神回复，在主播读到它时放大那条弹幕。

| 这一步要做什么 | 可以怎样组合工具 |
| --- | --- |
| 找到那几秒 | 让大模型读已有字幕，用[本地 OCR](tools/ocr.py) 核对画面中的弹幕。缺字幕时，可让 Agent 调用本地 Whisper 或你授权的语音识别 API。 |
| 做一个能手调的放大镜 | 用 MoviePy 和 NumPy 从原帧取出局部画面，把倍率暴露为滑块。用 [HTML/CSS 做说明卡、SVG 画箭头](examples/layout/main.py)，在网页里分别调整位置。 |
| 试两版，选一版交付 | 从网页跳到 [VS Code](docs/start.md) 改效果逻辑，用 [Git 检查点](docs/agents.md) 对比同一帧，再用 [FFmpeg 导出](docs/rendering.md)。 |

换模型时，Agent 可以直接在工程里写适配代码，把时间段转成剪点，把识别文本转成独立字幕层，无需为每个模型开发编辑器插件。外部模型和 OCR 按需配置，HTML/SVG 排版需要[安装 Chromium](docs/effects.md#静态-html-面板与-svg-图层)。

## 用 Python 给效果配一个控制面板

在[月球迫降](examples/moon/main.py)里，一个「冲击力」滑块同时控制闪光亮度、镜头震幅和撞击音量。选中撞击效果才显示这些控件，切换对象时面板也跟着换。

<table>
<tr><th>工程里的 Python 声明（节选）</th><th>网页里的实际控件</th></tr>
<tr><td>

```python
from cutrepo import ui

with ui.object("hit", "撞击效果", start=4, end=5.5):
    impact = ui.slider(
        "hit.power", "冲击力",
        default=60, min=0, max=100
    )
```

脚本在绘制画面和设置音量时读取 <code>impact.value</code>。颜色、开关和分组也由 Python 声明，新增这类控件无需改前端。

</td><td><img src="docs/images/controls.png" width="245" alt="冲击力、闪光颜色、持续时间、衰减方式和镜头震动"></td></tr>
</table>

网页把你应用的修改写入 `scene.json`。比如你已调好冲击力，想让 Agent 只关掉震动，它可以在仓库根目录这样做。

```python
from cutrepo import Project

project = Project.open("examples/moon")
hit = project.objects["hit"].parameters
print(hit.power)
hit.shake = False
project.save()
```

## 快速开始

准备 Linux 或 WSL2、Python 3.10+ 和 Linux Git。第一个示例在本机运行，无需模型密钥、Node.js 或 GPU。

```bash
git clone https://github.com/chenshao107/cutrepo.git
cd cutrepo
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -e .
./start.sh
```

打开 [localhost:8787](http://localhost:8787/)，选择「月球迫降」。

![月球迫降示例中，左侧选中了撞击效果，右侧显示冲击力、闪光和镜头控件，底部是可修剪的时间线](docs/images/moon.png)

1. 在左侧选「撞击效果」，拖动右侧的「冲击力」，观察当前帧。
2. 点「应用全部改动」。等预览更新后，点「撞击」章节，按空格播放，听听声音的变化。
3. 在「设置与导出」里点「导出成片」。文件保存在 `examples/moon/output/`。

启动时会检查 Python 依赖、Git 和 MoviePy 实际调用的 FFmpeg。只检查环境可运行 `./start.sh --check`。通常可以直接使用随 Python 依赖安装的 FFmpeg。遇到问题请看[安装与排错](docs/start.md#启动检查)。

**只打开你信任的工程。** 预览、导出和历史版本对比会用本机账户权限执行工程里的 Python 代码。

## 和 Agent 一起剪片

另开一个终端，在仓库根目录激活环境，创建你自己的作品。

```bash
source .venv/bin/activate
cutrepo init ~/Videos/my-cut
cd ~/Videos/my-cut
cutrepo open .
```

把原片放进作品目录，在同一个目录启动 Agent。比如，给它一份录播和字幕，再告诉它你想要什么。

> 用 replay.mp4 和 replay.srt 找出三个有反转的片段。先给我看候选时间和理由。选定后做一条 40 秒的粗剪，保留完整直播画面。把关键弹幕做成可选中的局部放大镜，让我自己调倍率。

想让 Agent 自己选题，可以在 CutRepo 仓库根目录启动它，直接用内置的[选材 Skill](.agents/skills/cutrepo-select-footage/SKILL.md)。其中有 [VTuber 选材原则和实剪案例](.agents/skills/cutrepo-select-footage/references/vtuber.md)。

> 帮我把 workspace/live 里的虚拟主播录播剪成 B 站切片，给没看过这场的人看。直接出可编辑的粗剪，条数看内容。

**看完整片，再集中交给 Agent 改。** 选中对象或时间段，按 **M** 写反馈，按 **Ctrl + Enter** 保存。每条意见都会带上时间位置和选中的对象。看完点「复制批量指令」，粘贴给 Agent，也可以直接这样说。

> 用 `cutrepo notes list` 读取待办。先保存一个 Git 检查点，保留我手调的剪点，一次处理这些意见。只归档已经完成的反馈 ID。

网页不会自行调用模型。转录、检索和素材获取由你自己的 Agent 根据可用工具、[偏好](PREFERENCES.md)和授权执行。

## 示例工程

在仓库根目录运行 `cutrepo open examples/cuts`，或把路径换成下面的任一示例。

| 工程 | 可以试什么 |
| --- | --- |
| [月球迫降](examples/moon/main.py) | 改一个 Python 参数，同时控制画面和声音 |
| [迫降回放](examples/cuts/main.py) | 比较两种开场、补回几帧、导出不同版本 |
| [落点练习](examples/sound/main.py) | 拖动独立音轨，试听两次撞击的落点 |
| [镜头时长](examples/chart/main.py) | 直接编辑 CSV，让 Python 重绘图表 |
| [弹幕卡片](examples/layout/main.py) | 修改 HTML 和 SVG，分别调整位置。需[安装 Chromium](docs/effects.md#点击文字直接改-html-源码) |

## 使用手册

| 你想做什么 | 从这里开始 |
| --- | --- |
| 安装、管理工程、连接 VS Code 或远程 Linux | [启动与排错](docs/start.md) |
| 选择协作模式、批量改稿、比较 Git 版本 | [Agent 协作](docs/agents.md) |
| 从长录播挑片段、搜索转录和 OCR、管理素材 | [素材与选材](docs/footage.md) |
| 调整剪点、查回原片、操作时间线和编组 | [剪辑与对象](docs/editing.md) |
| 定义控件、字幕、动画、视频叠加和独立音轨 | [Python 与图层](docs/effects.md) |
| 设置画布、优化预览、检查响度、多版本交付 | [渲染与交付](docs/rendering.md) |
| 理解 Python 与网页如何共享工程、映射原片和更新预览 | [架构设计](ARCHITECTURE.md) |
| 修改引擎、构建前端、运行测试 | [开发指南](docs/development.md) |

## 许可证

CutRepo 的代码和文档使用 [MIT 许可证](LICENSE)。可以商用、修改和分发。分发软件副本或其中的实质性部分时，请保留版权和许可声明。

第三方依赖沿用各自的许可证，前端依赖的声明见 [editor.js 文件头](src/cutrepo/web/editor.js)。使用 CutRepo 剪辑视频不会改变原片、音乐或贴图的授权范围。
