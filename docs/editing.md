[CutRepo](../README.md) / [文档目录](../README.md#使用手册)

# 剪辑、时间线与对象

[在网页上粗剪](#在网页上粗剪) · [在时间线上剪辑](#在时间线上剪辑) · [人和 Agent 编辑同一个对象](#人和-agent-编辑同一个对象)

## 在网页上粗剪

点击「撞击」定位到第 4 秒，点剪刀按播放头切开，再点剪辑轨上的左箭头，将后半段移到开头。每次剪辑直接保存。也可以在尺上拖出选区，删除它或只保留它。片段支持复制、删除、前后移动和输入源帧号修剪。

- 松手或点击剪辑命令后，网页立即把切点写入 `scene.json`。自动模式等最后一次操作结束 1.2 秒再更新完整预览。手动模式保留保存和即时播放，点「更新预览」才重建底片。Agent 暂停期间网页剪辑锁定。
- 「即时播放」在浏览器按切点读取可直接解码的 H.264 MP4，或者复用已有底片覆盖的画面。主轨声音按需从对应区间读取，独立音轨和图层按新时间线播放。快速跳转和跨素材时浏览器解码可能暂时落后，以完整预览核验精确画面。新切点需要底片之外的 Python 合成时，网页标明「正在看旧版」，仍可继续调整片段边界。
- 「撤销剪辑」会保存回退的结果，包含随片段复制的效果。服务为每个打开的工程保留最近 60 步连续主轨操作，刷新网页或完成渲染后仍能撤销。关闭工程或其他改动使版本不匹配时不能继续回退。需要长期保留的版本用检查点。「恢复原片」会立即清除主轨剪辑记录，保留 Python 代码和调参值。
- 主剪辑轨作用于整个 `build()` 结果，画面、声音和已经合成的效果一起走。复制片段共用同一组控件。需要独立移动的字幕和音效可分别声明为 `ui.html` 和 `ui.audio`，用 `anchor="output"` 固定在成片时间上。

主轨每一段有独立 ID。分割时左边保留原 ID，右边获得新 ID。移动、修剪会保留 ID。片段的入出帧沿用 `build()` 帧坐标，含入帧、不含出帧。扩展取材时可出现负值或超过原镜头尾部的值，由 `timeline.owners` 标明它们属于哪个镜头。成片起点由排列位置决定。反馈中的 `clip` 标识播放头所在片段，`time` 是成片秒数，`build_time` 是原工程秒数。补入的帧超出原镜头窗口时它为 `null`，此时用 `origin` 查原片时间。

改动脚本后若帧率或总帧数变化，已有剪辑需要重新核对。先备份工程，再迁移 `scene.json` 的 `timeline`。要主动丢弃主轨剪辑，可只将该项设为 `null`。同长度的内容替换无法自动识别，请自行复查切点。

## 在时间线上剪辑

- 播放器下方的时间尺、主轨和叠加轨共用同一刻度。用右侧的 ＋ 和 − 围绕播放头缩放，点倍数回到全片。放大后可横向滚动，播放时自动跟随播放头。
- 点主轨片段，右侧显示片段来源、时长和出入帧。点图层或脚本对象，右侧切换到它的属性。工程画布、导出和版本历史在顶部「设置与导出」中。
- 主轨缩略图和原声峰值取自本地预览编码时已经读取的画面和音频。它们只保存在预览缓存中。即时修剪后，新露出的画面可能暂时没有采样，更新预览后补齐。独立音轨仍在下方单独显示。

### 用细轨查看和调整叠加素材

- 默认每个图层或音频对象占一行细线。图文、图片、视频、音频用不同颜色区分，字幕中明确标记的空档留白。悬停查看名称、时间和缩略图或波形。主剪辑轨仍单独显示。
- 单击细线定位到点击的帧并展开该轨，第一次点击不会移动素材。拖动展开的色块移动素材，拖两端修剪。按 Esc 取消选择并收起。点「展开全部轨道」可同时编辑多条轨道。选择和展开不修改工程数据。
- 点时间尺、细轨空白处或「当前帧」查看播放头处的对象，拖动时间尺仍然选段。计数包括时间上存在但已隐藏或静音的图层和音频，方便恢复。左侧「全部」可找回其他时段的对象。
- 「当前画面」里按遮挡顺序列出图层，靠上的图层显示在前面。左侧上下箭头和右侧层级按钮都跳过当前帧以外的图层。调整的是对象在整个工程中的层级，其他重叠时段也会受影响。音频不参与画面排序。想在某一小段单独改变遮挡顺序时，需要独立的图层实例。

## 人和 Agent 编辑同一个对象

打开《月球迫降》，选中「奖励星光」，点属性面板里的两个重叠的方框复制图层。把副本拖到另一侧，调整「跳动强度」，保存图层。复制会立即创建新实例。两个实例共用素材和 Python 定义，各自保存属性。删除原件后，副本依旧能运行，需在脚本里保留它引用的图层定义。

在示例工程目录 `examples/moon` 用安装了 CutRepo 的 Python 运行以下代码。先列出对象，确认副本 ID。项目中有多个副本时，请用选段引用提供的 ID 指定目标。

```python
from cutrepo import Project

p = Project.open()
for obj in p.objects.values():
    print(obj.describe())

# 假定刚好复制了一次
copy, = [o for o in p.objects.values()
         if o.prototype == "sparks" and o.id != "sparks"]
copy.motion.strength = 25
copy.transform.rotation += 10
p.save()
```

- **图层**支持 `transform` 的 x、y、scale、rotation，`appearance` 的 opacity、visible、locked、z 和 `timing` 的 start、end。用 `p.update(id, start=40, end=75)` 同时改两个边界。锁定用于防止网页误拖。吸附是编辑时的辅助操作，最终位置通过帧号读取。
- **脚本效果**通过 `p.objects["hit"].parameters.power = 80` 等方式修改。控件名会去掉对应的对象 ID 前缀。含点号的名字可用下标访问。脚本已合成进 `build()` 的效果会在所有出现位置共享，复制主轨片段不会复制整段 Python 程序。
- **主轨**可调用 `right = p.edit("split", start=96)`、`right.timing.in_point = 100` 和 `p.edit("move", id=right.id, index=0)`。split、keep、remove 使用成片帧，trim 使用源帧。另有 `p.edit("reset")`。图层和主轨片段都支持 `obj.duplicate()` 和 `obj.delete()`。
- **保存**统一调用 `p.save()`。另一个编辑者先保存时会抛出 `scene.Conflict`，重新打开核对后再操作。网页中尚未应用的草稿仅存在于该页面。更改 Python 定义后，在新进程里打开工程，避免使用旧模块。
- **迁移**首次读取旧工程会合并 `parameters.json`、`timeline.json`、`layers.json` 和 `stickers/index.json`。首次保存后以 `scene.json` 为准，旧文件原样保留。迁移作品时连同 Python 脚本、`scene.json`、素材和 `stickers/` 一起带走。

### 从成片回查原片

一倍速拼接可以直接给取材区间命名。镜头按需读原件，不预切小文件。不同分辨率可在 compose 指定统一的 size，先按需给每个 shot 指定 crop。

```python
from cutrepo import Sequence, shot

def build():
    return Sequence([
        shot("intro", "live-a.mp4", 120, 126),
        shot("sales", "live-b.mp4", 30, 40),
    ]).compose(fps=30)
```

网页主轨悬停查看文件和时间。用 `p.timeline.origin(成片帧)` 查询原片、镜头和当前实例，用 `list(p.timeline.occurrences("live-b.mp4", 960))` 反查全部使用位置。帧号均按工程帧率计算，路径以工程为基准。反馈和播放头自动带上已知的 origin。直接返回 MediaSource.clip 也能回查。自由合成、时间变换或画布重新采样后无法确认映射时返回 None。原片映射完整时，网页可沿同一录播补回初始切点外的内容。已保存切点后，变更命名镜头的顺序或取材范围需迁移切点。

### 绑定片段的一次出现

用 `from cutrepo import clip`，在 `ui.layer`、`ui.html`、`ui.svg`、`ui.video`、`ui.audio` 里传 `anchor=clip("sales")`。此时 start 和 end 是该片段初始入点后的秒数，网页和对象 timing 显示局部帧。向内修剪会裁去相应内容，切开后动画和淡入淡出继续原来的进度。没有保留的区间不播放，对象和手调值仍在。

网页添加 PNG 时选「仅当前片段」即可绑定播放头所在的实例。普通主轨副本不携带这类对象。网页选「连同效果复制」后立即保存，撤销时副本及绑定对象一起回退。Python 中用 `p.duplicate("sales", with_attached=True)` 复制独立的绑定对象。用 `p.save()` 保存。需要每次出现都重复的效果继续用 `anchor="source"`，固定成片位置用 `anchor="output"`。

### 编组调整图层和声音

```python
from cutrepo import ui, clip

with ui.group_object("sales_fx", "弹幕放大镜"):
    ui.layer("arrow", "箭头", "arrow.png", anchor=clip("sales"), start=2, end=4)
    ui.audio("ding", "提示音", "ding.wav", anchor=clip("sales"), start=2)
```

在网页「图层与音频」里可新建、折叠或复制组，应用组变换和整组隐藏。组内仍按全局 z 合成，成员可以独立编辑。Python 对应 `p.group("fx", "提示", ["arrow", "ding"])`（仅未编组成员）、`p.transform_group("sales_fx", dx=-10, scale=1.1, frames=2)`、`p.duplicate("sales_fx")` 和 `p.save()`。缩放以可视成员中心点的平均位置为中心，一次性写回成员变换。整组隐藏同时关闭声音，重新显示时保留原有单项状态。组内有锁定对象时不能整体变换，时间依据不同只能调空间和显隐。当前为单层编组，脚本定义的组在脚本中解除，网页或 Python 新建的组可用 `p.ungroup(id)`。用 `p.objects[id].parent` 读取父组，`p.objects[id].clip_id` 读取片段绑定，`p.groups` 列出成员。参数分栏仍用 ui.group。
