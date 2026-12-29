[CutRepo](../README.md) / [文档目录](../README.md#使用手册)

# 用 Python 定义控件和图层

[用 Python 声明控件](#用-python-声明控件) · [让 Agent 写动画，在网页里调布局](#让-agent-写动画在网页里调布局) · [把第二条视频叠在主轨上](#把第二条视频叠在主轨上) · [独立音频对象](#独立音频对象)

## 用 Python 声明控件

```python
from cutrepo import ui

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

在模块加载或构建时声明一次，每个控件使用唯一 ID。`at` 是可选的成片定位秒数。可用控件为 `slider`、`number`、`color`、`toggle`、`select` 和 `source`，完整示例见 [示例脚本](../examples/moon/main.py)。

- 在逐帧函数中读取 `.value` 可以立即看到画面变化。常驻进程复用已构建的工程，拖动时浏览器优先请求最新参数下的当前帧。
- 构建阶段读取的值（如音量、片段顺序）需应用后重建才生效。音频不做单帧试听。应用参数或保存源码会重新编码整段预览。
- 新进程会再次运行工程。避免在模块加载和 `build()` 里执行下载、付费调用或耗时分析，先把结果存到本地。

## 让 Agent 写动画，在网页里调布局

打开《月球迫降》，点左侧「奖励星光」。暂停时拖动画面里的星光，拖角点等比缩放，拖上方圆点旋转。播放后星光沿脚本定义的轨迹运动。可以直接播放图层草稿，点「保存图层」后再导出。普通图层操作无需重新编码底片。

- **显隐与锁定**　左侧每行的眼睛表示可见，划线眼睛表示隐藏。点击眼睛或锁可直接切换该层状态，保留当前选择和播放位置。图层锁定后先解锁才能改动。悬停图标可查看操作说明。调整可撤销，点「保存图层」写入工程。
- **时间与层级**　拖动已展开轨道上的色块，拖两端修剪，右侧可以精确输入帧号。吸附目标包括播放头、主轨切点和其他图层的边缘。用上移、下移控制遮挡顺序，锁定可防止误拖。选中被遮住的贴图可用左侧图层列表。
- **快捷键**　左右键逐帧。Alt + 方向键移动 1 像素，Shift + 方向键移动 10 像素。旋转时按 Shift 吸附到 15° 的倍数，拖动时按 Alt 暂停吸附。Ctrl/Cmd + Z 撤销本轮调整，加 Shift 重做。Esc 取消当前拖动或退出选择。
- **临时加图**　选择「跟随原片」或「固定成片」，点「添加 PNG」或将本地静态 PNG 拖进预览画面。文件最大 8 MiB、1600 万像素。默认从播放头开始最多 3 秒，放在画面中央。导入和移除会立即更新 `scene.json`，移除后本地图片仍保留。Python 可用 `p.add_image(png_bytes, "贴图", anchor="output", start=12)` 导入。
- **草稿**　图层和脚本参数仍使用草稿。请先保存或放弃草稿，再操作自动保存的主轨。图层改动保存在 `scene.json`。多人或多页同时修改时，请先核对版本。不要把未保存的画面当成最终导出结果。

在 `main.py` 中声明图层，原有的 `build()` 接口不变。素材可以是项目相对路径或 Python 生成的 Pillow 图像。图层 ID 与 `ui.object` 共用命名空间。

```python
import math
from cutrepo import ui

class Pulse(ui.Motion):
    strength = ui.Slider("跳动强度", default=10, min=0, max=50)

    def __call__(self, t):
        return {"dy": -20*t, "scale": 1 + self.strength/100*math.sin(12*t)}


ui.layer("bonus", "额外奖励", "assets/score.png",
         position=(320, 150), start=4, end=5.5, anchor="source",
         scale=0.8, rotation=-8, opacity=1, z=3, motion=Pulse())
```

- 坐标单位为原分辨率像素，原点在左上，位置表示图层中心，顺时针为正角度。声明时用秒，按帧率取最近帧，含入帧、不含出帧。高 z 遮挡低 z，同层级后声明的在上面。可编辑图层均在 `build()` 的合成结果上方。
- `source` 跟随 `build()` 时间，同一段被主轨复制后，贴图也会重复并共用调整。若跨多个切点，色块会分成多段。要做单独一次的装饰，可用 `output` 固定在剪后时间上。
- `ui.Motion` 的滑块只在选中该实例时显示。调整时由本机 Python 进程重新采样，浏览器继续使用原视频。也可直接传入普通函数。
- `motion(t)` 的 t 是距该图层入点的秒数。可返回 `dx`、`dy`、`rotation` 增量和 `scale`、`opacity` 倍数。函数应当确定且轻量，按脚本声明的时长逐帧采样，向后拉长超出采样范围时保持最后的姿态。浏览器使用这些样本，Python 导出时按同一函数计算。
- 网页保存相对脚本的位移、旋转增量和缩放倍数，其余改动按绝对值保存。保留 ID 即可在重写脚本时延续手调结果。用「恢复脚本默认值」并保存可清除该对象的调整。
- 网页中的底片和可编辑图层分开渲染。直接拷贝 `.review/` 下的 MP4 会缺少叠加层。使用下面的 `cutrepo render` 命令导出成片或抽帧。浏览器缩放与正式导出的抗锯齿可能有细微差异。

交互参考了 [Kdenlive 的监视器操作](https://docs.kdenlive.org/en/user_interface/monitors.html)、[时间线编辑](https://docs.kdenlive.org/en/cutting_and_assembling/editing.html)和 [OpenShot 的片段变换](https://www.openshot.org/static/files/user-guide/clips.html)。这些文档用于选择常见操作，未引入第三方编辑器代码。

### 让动态面板可以单独选中

例如左侧有一张遮住弹幕的计分牌。让 `build()` 保留下方的录播画面，用 `ui.layer` 声明计分牌，在图层内部按时间换图。暂停后点选画面或图层列表即可调整整块面板。关掉眼睛可以看到原画。从播放器下方的时间条看，同一图层可能跨越多个剪辑点。

```python
from PIL import Image, ImageDraw
from cutrepo import ui

def card(score):
    image = Image.new("RGB", (240, 200), "#1b1d3a")
    ImageDraw.Draw(image).text((120, 100), score, fill="white", anchor="mm", font_size=42)
    return image

ui.layer("scoreboard", "计分牌", {0: card("0 : 0"), 1.5: card("0 : 1")},
         start=0, end=3, position=(120, 100))
```

换图时间从图层起点算起，单位为秒，从第 0 帧开始。每幅图保持到下一次切换或图层结束。各图尺寸要一致，换算到工程帧后不能重叠。预览只为每次换图生成一张图。画面需要跟随控件实时变化时，可以传入无参函数，例如 `{0: lambda: card(str(points.value))}`。让跨越面板的字幕使用更高的 `z`，这样挪动或隐藏面板时字幕会留在原位。

### 给对象添加源码编辑器

在 `ui.object` 内用 `ui.source` 暴露一段源码。例如要在几个镜头间共用一组颜色，可以把以下代码放进 `main.py`，在逐帧绘制函数里调用 `palette()`。

```python
import json
from functools import lru_cache
from cutrepo import ui

with ui.object("art", "画面配色"):
    colors = ui.source("art.colors", "配色", language="json",
                       default='{"ink": "#211630", "accent": "#ffdf4a"}')

@lru_cache(maxsize=16)
def parse_colors(source):
    return json.loads(source)

def palette():
    return parse_colors(colors.value)
```

选中「画面配色」即可查看和修改。试调会调用工程代码渲染当前帧，预览失败时保留草稿供修正。点「应用全部改动」保存并重建预览。逐帧读取 `.value` 才能即时试调，只在 `build()` 里读取的值要等重建才会生效。当前帧预览无法验证其他帧或尚未执行的分支。

Agent 可通过 `p.objects["art"].parameters.colors` 读取或赋值，再调用 `p.save()`。如果内容需要在画面上独立选中、移动和复制，使用下节的源码图层。

编辑器内置离线 CodeMirror，支持查找替换（Ctrl+F）、缩进（Tab / Shift+Tab）、撤销（Ctrl+Z）和展开。支持 HTML、CSS、JSON、XML、SVG 和 Python 语法高亮，其他语言按纯文本显示。`language` 只影响编辑方式，解析和执行由受信任的项目代码决定。源码字段支持多行、LF 换行、最多 65536 字，单次编辑请求上限为 1 MiB。普通 `ui.Text` 省略 `language` 时沿用单行输入。

### 用 Python 添加一种可编辑的源码图层

`ui.html` 和 `ui.svg` 都通过 `ui.source_layer` 接入。工程可以自己解释任意文本格式，只需写一个从当前源码生成图像的函数。选中、拖动、修剪、编辑、复制、预览和导出由框架处理。比如把下面这段加入工程的 `main.py`，选中色块后直接编辑颜色字符串。

```python
from PIL import Image
from cutrepo import ui

def swatch(doc: ui.Document) -> Image.Image:
    return Image.new("RGBA", doc.size, doc.text.strip())

ui.source_layer("accent", "色块", "#ff694b", size=(180, 80), render=swatch)
```

从仓库根目录执行 `cutrepo open examples/chart`，选中「镜头时长」并修改第二列帧数。这个[工程](../examples/chart/main.py)把 [CSV](../examples/chart/data/cuts.csv) 交给[工程自己的绘制函数](../examples/chart/chart.py)，最长的镜头会自动高亮。示例使用 Pillow 和 DejaVu 字体。

- **输入**　字符串表示内联源码，`Path` 表示工程内的 UTF-8 文件。也可以传 `{0: ("intro", "#ff694b"), 1: None, 2: ("end", "#167369")}`，键是图层局部秒数，从 0 开始，`None` 留空。每段使用唯一且稳定的 ID。单段默认 ID 是 `main`，可用 `key` 指定。
- **绘制**　读 `doc.text` 获取当前生效内容，包含实例覆盖或预览草稿。`doc.path` 是相对工程的原文件路径，内联时为 `None`。可用它解析相对资源，重新读取原文件会绕过草稿。`doc.key` 是当前段 ID。返回尺寸为 `doc.size` 的 Pillow 图像，透明通道会保留。
- **刷新**　源码文件和工程内能定位到的渲染函数文件自动监听。其他依赖用 `depends_on=[Path("data/theme.json")]` 声明。每段静态图像按源码和控件修订缓存，绘制函数应保持确定性。`cache=False` 可关闭绘制缓存。需要连续运动时配合图层动画，逐帧计算仍可放进 `build()`。
- **保存**　网页点「保存图层」或用 Python 设置 `p.objects["accent"].sources.main` 后调用 `p.save()`。两者修改同一份实例覆盖。用 `p.sources("accent", cue="main")` 查看可定位的内容、覆盖和渲染函数。旧 API `obj.texts` 仍指向同一组件，工程文件继续沿用第一版的 `texts` 字段，无需迁移。

### 点击文字，直接改 HTML 源码

用 `ui.html` 声明标题、花字、字幕等文字图层。选中文字后，右侧显示渲染时使用的 HTML 片段。把颜色、字号、描边等样式直接写在标签里，改 `color` 就能预览新颜色。位置、旋转、时间和动画仍由图层管理。

在引擎仓库根目录安装可选依赖并准备 Chromium。

```bash
python -m pip install -e '.[html]'
python -m playwright install chromium
```

也可将 `CUTREPO_CHROMIUM` 设为本机兼容的 Chromium 可执行文件路径。请在渲染机器上安装字体。在已有的 `main.py` 中添加一层花字和一条字幕轨。

```python
from cutrepo import ui

ui.html("reaction", "反应花字",
        '<span style="color:#ffdf4a;font-size:92px;font-weight:700">确实</span>',
        size=(400, 150), start=1, end=2.5, position=(260, 250), rotation=-10)
ui.html("dialogue", "对白字幕", {
    0: ("reason", '<span style="color:white;font-size:56px">出门前再收拾</span>'),
    1.4: None,
    1.8: ("reply", '<span style="color:pink;font-size:60px">确实啊！</span>'),
}, size=(1080, 160), padding=16, start=0, end=3, position=(640, 620), z=20)
```

单条文字直接传 HTML。多句按图层局部秒数排列，每项是稳定的句子 ID 和 HTML，`None` 表示空白。在画面或列表中选中图层，修改后点「保存图层」。保存只覆盖改过的源码。复制图层后各自保存文字。主轨重复剪入同一段原片时，跟随原片的同一句会同步变化。

```python
from cutrepo import Project
p = Project.open()
obj = p.objects["reaction"]
obj.sources.html = obj.sources.html.replace("#ffdf4a", "#00efff")
p.objects["dialogue"].sources.reply = '<span style="color:cyan;font-size:56px">确实啊！</span>'
p.save()
```

HTML 源码可分行书写。默认排版会保留文本节点中的空白和换行，也可显式用 `<br>`。支持 `span b i strong em mark u s sub sup small br ruby rt rp`、`class` 和 `style`。文字中的小于号可写成 `&lt;`。渲染器在独立的离线 Chromium 页面排版，按内容和样式缓存透明图片。脚本、外部资源和交互不可用。

已有自定义绘制函数的工程仍可用 `ui.Text`。素材本身的像素没有可供编辑的文字源码。

### 静态 HTML 面板与 SVG 图层

需要一张能独立移动的弹幕卡片和一支指示箭头时，可以直接写 [HTML](../examples/layout/scenes/comment.html) 和 [SVG](../examples/layout/scenes/arrow.svg)。按上节安装 Chromium 后，从仓库根目录执行 `cutrepo open examples/layout` 即可体验[完整示例](../examples/layout/main.py)。示例不需要录播素材。

```python
from pathlib import Path
from cutrepo import ui

ui.html("comment", "弹幕卡片", Path("scenes/comment.html"),
        size=(640, 238), position=(492, 214), rotation=-4)
ui.svg("arrow", "提示箭头", Path("scenes/arrow.svg"),
       size=(206, 152), position=(542, 393), z=1)
```

- **布局**　`size` 是透明画布的像素尺寸。传入 HTML 文件时，Chromium 按这个视口排版，支持样式表、Flex、Grid、伪元素和内嵌 SVG。可以用 `layout=False` 强制使用上节的字幕排版。传入 HTML 字符串时沿用字幕排版，需要完整布局时加 `layout=True`。
- **矢量图**　SVG 须有完整的 `<svg>` 根元素。建议写 `viewBox`，让 Chromium 按画布尺寸缩放。路径、渐变、裁剪和滤镜直接用 SVG 语法。图层在声明尺寸下栅格化后再合成，计划放大时可用更大的 `size` 配合较小的 `scale`。
- **文件和素材**　用 `Path` 指定工程内的 UTF-8 文件。相对资源地址以源码文件所在目录为基准，内联字符串以工程根目录为基准。图片、字体、外链样式表放在 `assets/`，例如从 `scenes/comment.html` 引用 `<img src="../assets/photo.png">`。静态渲染离线进行，禁止运行页面脚本。网页只接收透明图片。图层随时间变化可以用 Python 动画或按秒切换内容。
- **修改范围**　选中图层，点「内容」跳到源文件。保存文件后依赖它的实例会更新。在网页编辑并保存只给当前实例写入 `scene.json` 覆盖值，原文件保持不变。点「还原源码」再保存即可重新跟随原文件。复制后的图层可以各自改。Python 通过 `obj.sources.html` 或 `obj.sources.svg` 修改同一份实例数据。
- **分层**　一份文档在时间线上是一个对象。需要单独选中、旋转或修剪的内容应拆成独立图层。

也可以直接写短片段，或用和字幕相同的时间序列。下面的箭头在图层开始半秒后出现。

```python
ui.html("card", "标签",
        '<div style="display:grid;place-items:center;height:100%;background:#ffdf4a">高能</div>',
        layout=True, size=(180, 80))
ui.svg("pointer", "箭头", {
    0: None,
    .5: ("up", '<svg viewBox="0 0 40 40"><path fill="red" d="M0 40L20 0L40 40Z"/></svg>'),
}, size=(80, 80), start=0, end=2)
```

## 把第二条视频叠在主轨上

例如，成片第 5 至 8 秒需要一个闹钟。从一条绿幕视频的第 1 秒开始取 3 秒，在 `main.py` 声明图层后，可以直接在网页上拖动、旋转、缩放、修剪或复制它。

```python
from cutrepo import ui
from cutrepo.video import green_screen

ui.video("clock", "闹钟", "assets/clock.mp4",
         anchor="output", start=5, end=8, in_point=1,
         position=(240, 220), scale=.6, process=green_screen)
```

- **选片**　声明时用秒。换成 `anchor="source"` 可让叠加画面跟随原片的台词和跳切。省略 `process` 就是普通画中画。视频图层静音，需要原声时用 `ui.audio` 引用同一文件和区间。网页目前只支持直接添加静态 PNG。
- **处理**　`process(rgb)` 接收裁切及缩放后的 RGB uint8 数组，返回同尺寸的 RGB 或 RGBA 数组或 Pillow 图像。使用确定性的逐帧函数，允许随机跳转。可用 `lambda rgb: green_screen(rgb, threshold=12, softness=138, spill=1)` 调整绿色判定阈值、过渡宽度和去溢色强度。绿色主体也可能被抠除。
- **微调**　网页与 `Project` 都按工程帧率计帧。拖整条保持素材入帧不变，等价于同时更新 `start` 和 `end`。只移动左边缘时，`timing.in_point` 跟着增减。修短之后还可以单独改「素材入帧」，保持时间条位置和长度。调整范围包含脚本声明的素材区间和两端的 `handles`。
- **成本**　浏览器预览把声明范围逐帧处理，按每组最多 16 帧写成无损 WebP，单帧长边最多 512 像素。导出重新读取原视频。省略 `end` 会处理从素材入点到文件末尾的全部内容，长录播请明确指定所需短区间。

## 独立音频对象

用 `cutrepo open examples/sound` 打开[落点练习](../examples/sound/main.py)。橙色刻度标在第 1 和第 3 秒。选中「落地声」，拖动蓝色波形，点「从入点试听」核对声音与画面的相对位置。试听会一起播放主轨和其他未静音的对象。点「保存调整」将改动写进 `scene.json`，无需重新编码画面。

在工程的 `main.py` 中添加音效或配音。音频可以来自工程内的声音文件，也可以直接取视频的第一条音轨。

```python
from cutrepo import ui

ui.audio("hit", "落地声", "assets/impact.wav", start=1, volume=.85, fade_out=.18)
```

- 声明时用秒。`start` 和 `end` 指定时间线区间，`in_point` 指定从素材哪里开始读。省略 `end` 会读取到素材末尾，长文件建议只声明需要的范围，减少生成波形的时间。音频不延长成片。
- 默认 `anchor="output"`，主轨重新排序时音效仍在原来的成片位置。`anchor="source"` 按 `build()` 时间定位，主轨剪掉或重复一段时，相应的声音也会一起剪掉或重复。
- 可在网页中修剪、复制、锁定、静音和调整音量及淡入淡出。波形表示原始素材，独立于音量。`volume=1` 表示原音量，范围为 0 到 4，淡入淡出单位为秒。混合多条声音时需预留余量，避免削波。

Agent 可以读取和修改同一对象。以下代码在仓库根目录运行。

```python
from cutrepo import Project

p = Project.open("examples/sound")
hit = p.objects["hit"]
print(hit.timing.as_dict(), hit.audio.as_dict())
p.move("hit", 45)        # 整条移到第 45 帧，保持素材入点
hit.audio.volume = .6
hit.audio.fade_in = .02
p.save()
```

`timing` 的单位是工程帧。单改 `hit.timing.start` 会修剪左端并同步调整素材入帧。网页试听和导出共用 44.1 kHz 双声道混音逻辑。网页通过 Web Audio 把草稿叠加在底片原声上，单独打开缓存底片听不到独立音效。用 `cutrepo render` 导出的预览和成片都包含已保存的混音。
