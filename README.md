# FrameNote · Python 视频工程实验

用 Python 剪辑，用浏览器选段和审片。

目前只面向 Linux（含 WSL2），暂不适配原生 Windows。优先在本机跑通剪辑、预览和反馈，重点优化选段预览的等待时间和渲染性能。后续计划让同一套工程也能在租用的 Linux GPU 服务器上无界面渲染，通过浏览器远程审片。

## 本地启动

已配好的 WSL 工作区可直接运行 `./start.sh`，浏览器访问 http://localhost:8787 。首次克隆后，在项目根目录运行以下命令。

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
./start.sh
```

## 用一分钟试一次反馈

1. 点击「撞击」或拖动时间尺选段。空格播放，左右键逐帧，I 和 O 设置入点和出点。
2. 输入「闪光只保留前 4 帧，撞击声不变」，点保存反馈。也可以直接复制选段引用。
3. 告诉 Codex 读取这个工程的反馈并修改 main.py。页面不会主动调用模型。
4. 等预览更新，播放位置与选区按原时间保留。旧版反馈可以跳回原时间码，内容发生移位时请重新确认。

只要 main.py 提供 build() 并返回带时长和帧率的 MoviePy 视频对象即可。TITLE、CHAPTERS 可选，章节用成片秒数升序排列。示例复用本工作区自制的像素游戏片段和撞击音效。素材路径按脚本位置解析。依赖和素材随项目管理，私有素材请自行加入 .gitignore。

## 脚本与数据

```bash
.venv/bin/python render.py output/final.mp4
.venv/bin/python render.py output/preview.mp4 --preview
.venv/bin/python render.py output/cut.mp4 --start 3.5 --end 5
.venv/bin/python render.py output/frame.png --frame 4.1
```

当前选区写入 .review/state.json，明确保存的多条意见写入 .review/notes.json。单位为秒，起点包含、终点不包含。该目录不提交 Git。单用户单页面使用，多页面会覆盖同一份当前选区。最后两个预览版本保留在本机。

服务监听根目录 Python 文件以及 assets、analysis、scenes、effects 下的文件。每次重建单独执行 Python，整段编码 H.264/AAC 预览，最高 540p。请只运行信任的工程。建议先剪短片，长回放先在 build 中截取目标段。语法错误时保留上版预览。浏览器的逐帧操作按秒数寻址，精确检查用 render.py 抽帧。

可选回归测试需要 Playwright 和 Chromium。在根目录用装有 Playwright 的 Python 执行 `python3 test_review.py`，可用 CHROMIUM 指定浏览器路径。测试使用示例副本和端口 18787。
