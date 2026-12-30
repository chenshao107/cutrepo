# <img src="src/cutrepo/web/logo.svg" width="36" height="36" align="absmiddle" alt=""> CutRepo

[![CI](https://github.com/chenshao107/cutrepo/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/chenshao107/cutrepo/actions/workflows/ci.yml)

[English](README.en.md) · [快速开始](#快速开始) · [示例工程](#示例工程) · [使用手册](#使用手册) · [架构设计](ARCHITECTURE.md) · [MIT 许可](LICENSE)

**让 Coding Agent 用 Python 写剪辑逻辑，在浏览器里亲手调效果。**

比如，给一次撞击加上闪光、镜头震动和音效。你可以让 Agent 把三者的强度绑到一个「冲击力」滑块上。选中撞击效果，右侧就会出现这个滑块。换个对象，面板会跟着变。

![月球迫降示例中，左侧选中了撞击效果，右侧显示冲击力、闪光和镜头控件，底部是可修剪的时间线](docs/images/moon.png)

CutRepo 在 Linux 和 WSL2 上本地运行。网页编辑器和 Python 脚本共用同一份工程。自带示例无需模型密钥、Node.js 或 GPU。需要 AI 协作时，在工程目录中使用你自己的 Coding Agent。

## 快速开始

准备 Python 3.10+ 和 Linux Git。在 Linux 终端或 WSL2 里执行以下命令。

```bash
git clone https://github.com/chenshao107/cutrepo.git
cd cutrepo
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -e .
./start.sh
```

打开 [localhost:8787](http://localhost:8787/)，选择「月球迫降」。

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

- **剪辑**　原片保持不变。拖动主轨两端修剪，松手自动保存。贴图、音频和脚本参数可以单独试调。
- **审片**　选中对象或时间段，按 **M** 写反馈，按 **Ctrl + Enter** 保存。看完后点「复制批量指令」，交给 Agent 一次处理。
- **继续开发**　效果逻辑在 `main.py`，已保存的剪点和参数在 `scene.json`。人和 Agent 都能读取、修改和回看版本。

网页不会自行调用模型。转录、检索和素材获取由 Agent 根据你的工具、[偏好](PREFERENCES.md)和授权执行。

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
