# CutRepo

**用 Python 定义视频，选中对象再调效果。**

CutRepo 是一个独立运行的 Python 视频创作环境。人和 Coding Agent 在同一个工程里工作。你可以让 Agent 编写特效，决定哪些参数值得手调，然后在浏览器里试到满意。一个有意义的控件可以同时改变画面、动作和声音。

例如，示例工程《月球迫降》只用一个「冲击力」滑块联动闪光亮度、震动幅度和撞击音量。新增这类联动只需要改 Python。网页按脚本声明列出工程对象。选中哪个对象，右侧属性面板就只显示它的控件。

目前只面向 Linux（含 WSL2）。优先优化本地预览和反馈。远程 GPU 渲染仍在规划中。

## 本地启动

已配好的 WSL 工作区可直接运行 `./start.sh`，浏览器访问 http://localhost:8787 。首次克隆后，在项目根目录运行以下命令。

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
./start.sh
```

## 给 Agent 指定语音识别模型

编辑 [PREFERENCES.md](PREFERENCES.md) 即可为整部作品指定 ASR。跨工程的个人偏好可写在 `~/.config/cutrepo/PREFERENCES.md`。本次对话优先，其次是项目偏好，最后是个人默认。只想使用个人默认时，删除项目中指定模型的那句话。

这些文字供遵循 [AGENTS.md](AGENTS.md) 的 Agent 按需读取。网页和渲染器不会自动上传素材或执行转录。硅基流动密钥从环境变量 `SILICONFLOW_KEY` 读取。如果已在 `~/.bashrc` 中导出该变量，从新的交互式 Bash 启动 Agent 即可。也可以临时设置后再启动。

```bash
read -rsp 'SiliconFlow API Key: ' SILICONFLOW_KEY
echo
export SILICONFLOW_KEY
```

模型 ID 和上传限制见[语音转文本接口](https://docs.siliconflow.cn/docs/api/audio-transcriptions-post)，使用前核对[价格](https://www.siliconflow.cn/pricing)。密钥不要写进偏好文件。

## 先试一次调参

1. 等预览生成，在左侧「全部」中选择「撞击效果」。如果已经停在撞击区间，点右侧「定位 4.04s」即可跳到撞击后一帧。
2. 拖动「冲击力」、换色或关闭震动，观察当前帧。「恢复本对象默认值」只影响当前对象。切换对象会保留未应用的值，橙点标记有改动的对象。「撤销全部试调」会撤销所有对象的试调。
3. 点「应用全部改动」，等待带声预览生成。点击「撞击」章节，再按空格播放，听音量变化。第 7 秒可以分别选择「定格画面」和「回放音效」试调。
4. 想要另一种控制方式时，可以告诉 Agent「给这次撞击加一个冷暖色切换，让它同时影响闪光和定格」。控件随工程重新加载。

试调仅在当前页面生效，刷新或代码热更新会丢弃未应用的值。应用后，非默认值写入工程根目录 `parameters.json`，可随作品提交 Git。正式导出、抽帧和重启都读取同一份文件。ID 应保持稳定，变更参数类型或范围后如旧值失效，请修正对应项。

## 选择对象

- 「全部」列出所有对象，绿点标记当前画面里的对象。选择范围外的对象会自动跳到它的定位点。点 × 清空选择。
- 「当前画面」跟随播放头。「选段」只列出时间范围与所选区间相交的对象。对象被筛掉时面板会收起，点击「锁定」可保留它。主动选择其他对象会解除锁定。
- 右侧的参数组可折叠。工程没有声明对象时，已有的独立控件和参数组会归入「全局参数」。
- 选择后可以直接告诉 Agent「把这个对象的效果再弱一点」。当前状态、复制的引用和保存的反馈都会附带选中的对象 ID。

## 用 Python 声明控件

```python
import ui

with ui.object(id="intro", name="开场画面", start=0, end=5, at=2.0):
    with ui.group("曝光"):
        gain = ui.slider("light.gain", "亮度", default=1, min=0, max=2, step=.05)

def brighten(get_frame, t):
    frame = get_frame(t)
    if not 0 <= t < 5:
        return frame
    return (frame * gain.value).clip(0, 255).astype("uint8")

# 在 build() 中用 clip.transform(brighten) 应用到某段素材。
```

对象的 `[start, end)` 按成片秒数筛选，默认覆盖全片。对象只组织界面，效果生效时间由 Python 自己控制。对象 ID 和控件 ID 各自全局唯一。

在模块加载或构建时声明一次，每个控件使用唯一 ID。`at` 是可选的成片定位秒数。可用控件为 `slider`、`number`、`color`、`toggle` 和 `select`，完整示例见 [main.py](main.py)。

- 在逐帧函数中读取 `.value` 可以立即看到画面变化。常驻进程复用已构建的工程，拖动时浏览器优先请求最新参数下的当前帧。
- 构建阶段读取的值（如音量、片段顺序）需应用后重建才生效。音频不做单帧试听。应用参数或保存源码会重新编码整段预览。
- 新进程会再次运行工程。避免在模块加载和 `build()` 里执行下载、付费调用或耗时分析，先把结果存到本地。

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

运行 `.venv/bin/python test_render.py` 检查参数校验和导出后的亮度、音量联动。可选浏览器回归测试需要 Playwright 和 Chromium。在根目录用装有 Playwright 的 Python 执行 `python3 test_review.py`，可用 CHROMIUM 指定浏览器路径。测试使用示例副本和端口 18787。
