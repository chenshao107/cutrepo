# CutRepo

**用 Python 定义视频，选中对象再调效果。**

CutRepo 是一个独立运行的 Python 视频创作环境。人和 Coding Agent 在同一个工程里工作。你可以让 Agent 编写特效，决定哪些参数值得手调，然后在浏览器里试到满意。一个有意义的控件可以同时改变画面、动作和声音。

例如，示例工程《月球迫降》只用一个「冲击力」滑块联动闪光亮度、震动幅度和撞击音量。新增这类联动只需要改 Python。网页按脚本声明列出工程对象。选中哪个对象，右侧属性面板就只显示它的控件。

目前只面向 Linux（含 WSL2）。优先优化本地预览和反馈。远程 GPU 渲染仍在规划中。

试用[从候选选题到多版本交付](#从候选选题到多版本交付)，在仓库根目录执行 `cutrepo open examples/cuts`。

## 选择协作模式

直接告诉 Agent「把这场录播剪成几个有趣的切片」就能开始。默认采用**协作剪辑**，无需先选模式。下表的模型用量是同一任务下的相对预期，实际用量取决于素材、模型和工具。

| 模式 | 模型用量倾向 | 可以这样说 |
| --- | --- | --- |
| 快速粗剪 | 较低 | 先出几个可编辑工程，贴图放个大概，我自己调。 |
| 协作剪辑 | 适中 | 做好节奏、字幕和贴图，给我看预览，我集中提反馈。 |
| 自动精剪 | 较高 | 帮我挑素材、精调构图、检查转场，做好封面并导出成片。 |

也可以分阶段说「选题仔细些，先快速粗剪五条，我选两条再精剪」。把长期习惯写进 `~/.config/cutrepo/PREFERENCES.md`，单个作品的偏好写进工程根目录的 [PREFERENCES.md](PREFERENCES.md)。这些自然语言约定由 Agent 执行，不会限制 Token 数或改变导出画质。

## 设计原则

**当一种成熟的源码格式已经足够直观、可读、可编辑时，优先让用户直接编辑源码。** 复用现成的描述语言和渲染器。用户选中对象后应能看到真正参与渲染的内容，Agent 通过 Python 读写同一份数据。

画面上的位置、大小和时间区间保留直接拖拽。需要同时调整多个效果时，可以提供「冲击力」这样的语义控件。普通样式写在源码里即可。每个属性只保留一个生效值，避免表单和源码互相覆盖。

## 画布、预览与交付

新工程默认 **1920×1080、30 fps**，网页预览最高 540p，正式导出使用高质量 MP4。旧工程没有声明画布时沿用 `build()` 的尺寸和帧率。预览清晰度只影响编辑，所有成片都从工程原件合成。

点击网页顶部「设置与导出」，在弹窗中设置构图、自定义尺寸、帧率、留白颜色、预览高度和导出预设。点击「应用」保存到 `scene.json`。单改导出参数不会重建预览。「恢复脚本值」需再点「应用」。网页导出写入工程的 `output/`，重名会自动另存，可点击结果下载。导出期间保持工程服务运行。

| 预设 | 视频 | 有声音时的音频 |
| --- | --- | --- |
| delivery 发布 | MP4，画布尺寸，H.264 medium，CRF 18，BT.709，yuv420p | AAC 48 kHz，256 kbps |
| review 审片 | MP4，高度最高 540，H.264 veryfast，CRF 23 | AAC 48 kHz，128 kbps |
| lossless 无损母版 | MKV，FFV1，保留合成后的 8 位 RGB | PCM float32，沿用混音采样率 |

MP4 会将奇数宽高补到偶数。无损针对最终合成结果，文件通常很大。以下命令在作品目录运行，命令行参数仅覆盖本次导出。

```bash
cutrepo render output/final.mp4
cutrepo render output/high.mp4 --preset delivery --crf 16
cutrepo render output/review.mp4 --preset review
cutrepo render output/master.mkv --preset lossless
```

第一条沿用工程预设，选了无损时请用 .mkv。编辑代理使用独立的 `--preview`。详细要求见[交付准则](AGENTS.md#正式交付)。

在 main.py 顶层声明画布，脚本在布局前就能读到用户调整。支持 `Canvas.landscape()`、`Canvas.portrait()`、`Canvas.square()` 和任意自定义尺寸。

```python
from cutrepo import Canvas, ui
canvas = ui.canvas(Canvas(1920, 1080, fps=30, background="#101418"))
x, y = canvas.point(0.5, 0.85)
PREVIEW_HEIGHT = 540
EXPORT_PRESET = "delivery"
EXPORT_CRF = 18
```

若底片比例不同，会等比居中补边，保留完整画面。绝对坐标图层仍按工程像素定位，改构图后需复查。已有切点、导入贴图或按帧保存的时间调整会锁定帧率。

Agent 在工程外部使用同一份设置，改完画布后重新打开工程再编辑图层或时间线。

```python
from cutrepo import Project
p = Project.open("作品目录")
print(p.canvas, p.settings)
p.configure(preview_height=720, preset="delivery", crf=17)
p.save()
```

点击「设为新工程默认」将当前已应用的设置保存到 `~/.config/cutrepo/defaults.json`，遵循 XDG_CONFIG_HOME。也可用 `cutrepo.settings.save_defaults(p.settings)`。创建时将偏好写入新工程脚本，此后换机器或修改个人偏好均不影响已有工程。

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

### 引擎和作品的边界

引擎和编辑器位于 `src/cutrepo/`。一个作品只需要提供 `main.py` 中的 `build()`。通过 `from cutrepo import Project, ui` 使用 API。在同一个 Python 进程中可分别调用 `Project.open(path)` 打开多个作品。工程检查、预览构建和试调在独立的 Python 子进程里执行，脚本的相对路径以对应工程目录为基准。当前共用启动服务的 Python 环境。

每个工程自己保存 `scene.json`、素材和 `.review/`。最近路径写在 `~/.local/share/cutrepo/recent.json`，设置 `XDG_DATA_HOME` 可更换数据目录。服务重启后按需加载工程。工程移动后，从新路径重新打开，再移除旧记录。旧版脚本将 `import ui` 改为 `from cutrepo import ui`，将 `Project` 和 `Timeline` 从 `cutrepo` 导入。旧工程目录里的引擎副本可以在确认迁移成功后归档。

## 让 Agent 找素材

可以直接给出素材链接，或描述需要的画面，例如「找一段闹钟摇晃的绿幕视频，放到第二句话旁边」。按 [素材获取指引](AGENTS.md#获取剪辑素材)，Agent 会先检查本机可用的浏览器和下载工具，尝试获取并核验素材。遇到需要你操作的验证或登录时，Agent 会说明卡在哪一步，提供页面或扫码入口，再接着处理。无需提前手动下载，也请勿在聊天里发送登录凭据。

浏览器、Playwright、yt-dlp 和 BBDown 都是可选工具，具体可用性取决于 Agent 所在环境。使用 WSL 或远程服务器时，请在 Agent 能继续操作的会话里完成登录。

### 长期保存和复用素材

可以在个人或工程的 `PREFERENCES.md` 里写一句「先查 ~/Videos/素材库，优先用自制的反应图」。目录可放在引擎和作品之外。Agent 可以直接读文件，人可以用浏览器查看。在引擎仓库根目录运行以下命令，传入已有的素材目录。

```bash
python3 tools/materials.py ~/Videos/素材库
```

打开目录下生成的 `cutrepo-materials.html`，按用途、台词或文件名搜索，多个词用空格隔开。可以预览、查看出处、复制相对路径发给 Agent。预览格式取决于浏览器。增删素材、修改说明后重跑命令刷新索引。索引可重建，备份时保留媒体和说明，迁移时整个目录一起移动。

- **待选**　用 `候选.md` 记合集链接、分 P 和可能适合的场景。它供人和 Agent 翻阅，网页只索引本地媒体。
- **常用**　用简短文件名记录检索线索，例如 `开车猫-炫富-绿幕-有声.mp4`。无需另写逐条描述。出处与授权可放在子目录的 `README.md`，网址单独占一行。说明应用于同目录的每个文件。
- **入片**　可复制原件到作品的 `assets/`，也可直接引用共享库。记录来源、取段、处理和字体等依赖。计划整理文件名时，先为作品登记会复用的原件。

### 素材改名后自动找回

在含 `main.py` 的工程目录登记稳定的名字。登记只读取原件，工程的 `assets.lock` 保存名字、相对路径、字节数和 SHA-256。把清单随脚本一起提交，媒体仍需单独备份。

```bash
cutrepo assets add 开车猫 ~/Videos/素材库/开车猫.mp4
cutrepo assets add 问号 assets/问号.png
cutrepo assets add 提示音 assets/提示.wav
cutrepo assets list
```

在脚本里引用登记名。原文件改名时不用改 Python。

```python
from cutrepo import asset, ui

ui.video("driver", "开路虎", asset("开车猫"), start=3, end=5)
ui.layer("question", "反应", asset("问号"), start=5, end=6)
ui.audio("ding", "提示音", asset("提示音"), start=5)
```

`asset("开车猫")` 返回 `MediaSource`，可直接调用 `.clip(fps=30)`，也可取 `.path` 交给其他库。登记应放在创作准备阶段。长录播可以在 Bash 后台跑 `cutrepo assets add 录播 原片.mp4 &`，同时做其他工作，等登记成功再引用。首次登记会读完整文件，随后复用本机文件状态对应的哈希缓存。

| 情况 | 行为 |
| --- | --- |
| 原路径仍在 | 文件状态变化时重新核对内容。若内容不同则报错，有意换版时用 `cutrepo assets add 开车猫 新版.mp4 --replace`。 |
| 原路径丢失 | 先递归查工程的 `assets/`，再查原目录同级文件。按大小筛选，完整哈希匹配后自动修复清单中的相对路径。 |
| 移到其他目录 | 运行 `cutrepo assets relink --search ~/Videos/素材库` 检查全部，也可以在 `relink` 后加指定名字。多次传入 `--search` 可查多个目录。成功项独立保存，未找到的保留原记录并返回非零退出码。 |
| 仅本机路径不同 | 启动服务前设置 `export CUTREPO_ASSET_ROOTS="/mnt/media:/srv/shared"`。仅从这些目录找回的路径缓存到 `.review/assets/`，不写入共享清单。已启动的服务沿用启动时的环境。 |

CLI 支持在子命令后加 `--project 工程目录`，文件和搜索目录相对终端当前目录。Python 可用 `Assets(工程目录).add(名字, 路径)`、`.entries()` 和 `.resolve(名字, search=[目录])`，相对路径以工程为准。可从 `cutrepo` 导入 `Assets`，也可用已打开的 `project.assets`。

已有路径和 `glob()` 仍可使用。旧工程要在原件可读时登记并把对应引用换成 `asset(...)`，框架不会改写任意 Python，也无法凭空恢复未登记原件的哈希。

## 给 Agent 指定语音识别和时间对齐偏好

默认推荐 **SenseVoiceSmall 转录全文 + 本地 Whisper Base 按需对齐**。录播在接口限制内优先一次转完。需要定位台词时，给本地模型提供候选音频和对应原文，得到词级时间估计。我们只验证过手动分块的短样本，剪辑点仍需核对。

编辑 [PREFERENCES.md](PREFERENCES.md) 即可为整部作品指定 ASR。跨工程的个人偏好可写在 `~/.config/cutrepo/PREFERENCES.md`。本次对话优先，其次是项目偏好，最后是个人默认。只想使用个人默认时，移除项目中对应的偏好。

这些文字供遵循 [AGENTS.md](AGENTS.md) 的 Agent 按需读取。网页和渲染器不会自动上传素材或执行转录。硅基流动密钥从环境变量 `SILICONFLOW_KEY` 读取。如果已在 `~/.bashrc` 中导出该变量，从新的交互式 Bash 启动 Agent 即可。也可以临时设置后再启动。

```bash
read -rsp 'SiliconFlow API Key: ' SILICONFLOW_KEY
echo
export SILICONFLOW_KEY
```

模型 ID 和上传限制见[语音转文本接口](https://docs.siliconflow.cn/docs/api/audio-transcriptions-post)，使用前核对[价格](https://www.siliconflow.cn/pricing)。密钥不要写进偏好文件。

## 本地选材工具

可以直接通读转写、用 `rg` 找原话，或从下面任选工具。它们在仓库根目录运行，彼此独立，结果以 TSV 写到标准输出。不会启动编辑器、执行 ASR、下载模型或写入工程。选题和回查经验见 [选材 Skill](.agents/skills/cutrepo-select-footage/SKILL.md)。

| 想找什么 | 入口 | 所需环境 |
| --- | --- | --- |
| 整场聊到了什么 | `keywords` 按输入顺序提取有区分度的短语 | Python 标准库 |
| 哪段话最像某种情景 | `search` 对每个问题分别列出相似片段 | 本地 BGE 模型及可选依赖 |
| 哪里突然变响 | `levels` 在原片时间轴上分段统计音量 | NumPy 和 FFmpeg，工程环境已包含可用的 FFmpeg 后备程序 |

### 从文字开始

以下示例假定已有分段文本。也可以传单个长文件或用 `-` 读取管道。工具不要求更改 ASR 的输出格式。处理 JSON、字幕等结构化数据时，按需提取正文并保留原有时间或 ID。

```bash
python3 -m tools.scout keywords workspace/asr/*.txt --chars 0
python3 -m tools.scout keywords workspace/全文.txt --chars 500 -n 5
```

关键词按段内词频和跨段稀有程度选取，中文使用连续 2 到 5 字，可能出现半截词。默认每 600 字一段，`--chars 0` 让每个文件独立成段。输出的 `start_char` 和 `end_char` 是 UTF-8 文本经 Python 读取后的字符下标，左闭右开。用 `Path(file).read_text(encoding="utf-8")[start_char:end_char]` 回看，不能直接换算秒数。

索引很长时可只读行号和关键词，再凭行号查原文件。下面适用于常规文件名，每次重建后使用新行号。

```bash
python3 -m tools.scout keywords workspace/asr/*.txt --chars 0 > workspace/index.tsv
awk -F '\t' 'NR > 1 {print NR "\t" $4}' workspace/index.tsv
sed -n '42p' workspace/index.tsv
```

### 可选的本地语义检索

需要时在单独环境中安装 [检索依赖](tools/requirements-scout.txt)。把本地 `Xenova/bge-small-zh-v1.5` 的 `tokenizer.json` 和 `onnx/model_quantized.onnx` 放在同一个目录下，保留文件名。工具只读本机模型文件。

```bash
python3 -m venv workspace/.search
workspace/.search/bin/python -m pip install -r tools/requirements-scout.txt
workspace/.search/bin/python -m tools.scout search workspace/asr/*.txt \
  --model workspace/models/bge --chars 0 -n 4 \
  -q '朋友互相拆台' -q '观众提出意外条件'
```

一次传入多个问题只编码一遍正文。每段按 100 字小窗、60 字步长取最高余弦相似度，每个问题最多返回 `-n` 段。按字符分段时向后多读 40 字减少断句。输出定位到命中的小窗，摘录会折叠空白。即使语料无关也可能排在第一，仍需核对上下文。

### 只看音频

```bash
python -m tools.scout levels workspace/录播.mp4 --window 120
python -m tools.scout levels workspace/录播.mp4 --start 240 --end 300 --window 5
```

按第一条音轨的单声道信号，每 0.25 秒计算 RMS。每个窗口给出起止秒数、电平第 95 百分位（dBFS）、它与中位数的差（dB），以及最响小块的起始秒。末尾不足一窗也保留。时间相对输入文件起点，分段文件应另加它在原录播中的实际偏移。

### 直接用 Python 组合

可把已有程序的任意键映射到原文。下面用片段 ID 举例，时间信息可以继续留在已有工程中。

```python
from tools.scout.keywords import keywords
from tools.scout.search import local_bge, search

texts = {"a": "她说自己什么都会", "b": "上辈子可能会弹吉他"}
tags = keywords(texts)
encode_queries, encode = local_bge("workspace/models/bge")
hits = search(texts, ["回答出人意料"], encode, encode_queries=encode_queries)
```

也可以传入自己的批量向量函数 `encode(list_of_strings)`，每条文本对应一行向量。每个问题返回按相似度排序的 `(原键, 分数, 段内字符起点, 原文摘录)`。取音量数据用 `from tools.scout.levels import levels` 后调用 `levels(path, window=5)`。

## 离线采集画面文字

用 [tools/ocr.py](tools/ocr.py) 在本地按时间采样，用 RapidOCR 识别画面里的弹幕、字幕、比分或菜单。只写一个可搜索的 UTF-8 TSV 文件。视频帧在内存中处理，剪辑、预览和导出都不依赖 OCR。Linux 下可以在仓库根目录单独安装一次。

```bash
python3 -m venv workspace/.ocr
workspace/.ocr/bin/python -m pip install -r tools/requirements-ocr.txt
```

例如只看原片第 120 到 150 秒，识别左上角为 (80, 620)、宽 600 高 200 像素的区域，每半秒采一次。

```bash
workspace/.ocr/bin/python tools/ocr.py 录播.mp4 workspace/analysis/弹幕.tsv \
  --start 120 --end 150 --every 0.5 --crop 80 620 600 200
cut -f1,2 workspace/analysis/弹幕.tsv | grep -E '琪琪|保险|销售'
```

默认识别整帧，时间范围为整段视频，采样间隔为 2 秒。默认合并同帧和相邻采样中完全相同的文字，消失后再出现会重新记录。加 `--all` 保留每次命中。输出路径须为新文件。

每行含原片秒数、文字、识别分数和原片像素坐标 `x y width height`。采样区间为 `[start, end)`。每次取不早于目标时刻的第一帧，记录该帧的实际时间。它只能证明该次采样识别出了文字，无法精确推断文字何时出现或消失。短弹幕可能漏掉，先跑一小段，按需求调整间隔和区域。不同画幅建议分段选区。需要引用原话时回看命中的原帧。只想浏览高分结果时，可以用 `awk -F '\t' 'NR>1 && $3>=0.95 {print $1,$2}' workspace/analysis/弹幕.tsv`。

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

在模块加载或构建时声明一次，每个控件使用唯一 ID。`at` 是可选的成片定位秒数。可用控件为 `slider`、`number`、`color`、`toggle`、`select` 和 `source`，完整示例见 [示例脚本](examples/moon/main.py)。

- 在逐帧函数中读取 `.value` 可以立即看到画面变化。常驻进程复用已构建的工程，拖动时浏览器优先请求最新参数下的当前帧。
- 构建阶段读取的值（如音量、片段顺序）需应用后重建才生效。音频不做单帧试听。应用参数或保存源码会重新编码整段预览。
- 新进程会再次运行工程。避免在模块加载和 `build()` 里执行下载、付费调用或耗时分析，先把结果存到本地。

## 看片时记反馈，最后一次交给 Agent

1. 播放时按 **M** 或点「反馈 M」暂停，输入意见。例如「闪光只保留前 4 帧，撞击声不变」。按 **Ctrl + Enter** 保存，或按 **Esc** 取消。原先在播放的会继续播放。
2. 默认记录当前帧。拖动时间尺或用 I、O 设好选区，播放头在选区内时会引用选段。选中贴图、字幕、音频或效果后，还会附上当前有效的对象和可用的源码 ID。输入框上方可以核对引用、移除对象或改成只记此帧。开始输入后移动播放头不会改变引用。
3. 点时间尺上方的菱形或右侧待处理列表中的时间码，回到原来的位置并选中对象。挨得太近的标记合并显示数量，重复点击可轮换。列表里可以编辑意见或手动删除。旧版时间码不会随剪辑自动移动，需核对内容。
4. 看完整片后点「复制批量指令」，粘贴到 Codex。指令带上工程路径。页面不会主动调用模型，单条意见也可以直接「复制引用」。

在创作工程目录运行以下命令。也可以在命令末尾加 `--project 工程目录`。这两个命令只访问本地反馈文件，无需启动预览服务或执行工程脚本。

```bash
cutrepo notes list
cutrepo notes resolve ID1 ID2
```

`list` 输出待处理反馈的 JSON 数组。`scope` 为 `point` 时，`[start, end)` 对应一帧，`range` 对应选区。旧记录缺省按选区读取。`time` 保留播放头秒数，`object` 和 `cue` 可用来定位对象与具体字幕句，例如 `p.sources(note["object"], cue=note.get("cue"))`。

`resolve` 只归档明确指定的已完成 ID。将示例中的 ID1、ID2 换成实际值。修改意见会产生新 ID，原位置保留。若任一 ID 已失效，整批归档取消，重新读取列表后再核对。新增的意见继续留在待办中。

只要 main.py 提供 build() 并返回带时长和帧率的 MoviePy 视频对象即可。TITLE、CHAPTERS 可选，章节用 build() 输出的秒数升序排列。示例复用本工作区自制的像素游戏片段和撞击音效。素材路径按脚本位置解析。依赖和素材随项目管理，私有素材请自行加入 .gitignore。

## 在网页上粗剪

点击「撞击」定位到第 4 秒，点剪刀按播放头切开，再点剪辑轨上的左箭头，将后半段移到开头。每次剪辑直接保存。也可以在尺上拖出选区，删除它或只保留它。片段支持复制、删除、前后移动和输入源帧号修剪。

- 松手或点击剪辑命令后，网页立即把切点写入 `scene.json`。自动模式等最后一次操作结束 1.2 秒再更新完整预览。手动模式保留保存和即时播放，点「更新预览」才重建底片。Agent 暂停期间网页剪辑锁定。
- 「即时播放」在浏览器按切点读取可直接解码的 H.264 MP4，或者复用已有底片覆盖的画面。主轨声音按需从对应区间读取，独立音轨和图层按新时间线播放。快速跳转和跨素材时浏览器解码可能暂时落后，以完整预览核验精确画面。新切点需要底片之外的 Python 合成时，网页标明「正在看旧版」，仍可继续调整片段边界。
- 「撤销剪辑」会保存回退的结果，包含随片段复制的效果。服务为每个打开的工程保留最近 60 步连续主轨操作，刷新网页或完成渲染后仍能撤销。关闭工程或其他改动使版本不匹配时不能继续回退。需要长期保留的版本用检查点。「恢复原片」会立即清除主轨剪辑记录，保留 Python 代码和调参值。
- 主剪辑轨作用于整个 `build()` 结果，画面、声音和已经合成的效果一起走。复制片段共用同一组控件。需要独立移动的字幕和音效可分别声明为 `ui.html` 和 `ui.audio`，用 `anchor="output"` 固定在成片时间上。

主轨每一段有独立 ID。分割时左边保留原 ID，右边获得新 ID。移动、修剪会保留 ID。片段的入出帧沿用 `build()` 帧坐标，含入帧、不含出帧。扩展取材时可出现负值或超过原镜头尾部的值，由 `timeline.owners` 标明它们属于哪个镜头。成片起点由排列位置决定。反馈中的 `clip` 标识播放头所在片段，`time` 是成片秒数，`build_time` 是原工程秒数。补入的帧超出原镜头窗口时它为 `null`，此时用 `origin` 查原片时间。

改动脚本后若帧率或总帧数变化，已有剪辑需要重新核对。先备份工程，再迁移 `scene.json` 的 `timeline`。要主动丢弃主轨剪辑，可只将该项设为 `null`。同长度的内容替换无法自动识别，请自行复查切点。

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

## 在时间线上剪辑

- 播放器下方的时间尺、主轨和叠加轨共用同一刻度。用右侧的 ＋ 和 − 围绕播放头缩放，点倍数回到全片。放大后可横向滚动，播放时自动跟随播放头。
- 点主轨片段，右侧显示片段来源、时长和出入帧。点图层或脚本对象，右侧切换到它的属性。工程画布、导出和版本历史在顶部「设置与导出」中。
- 主轨缩略图和原声峰值取自本地预览编码时已经读取的画面和音频。它们只保存在预览缓存中。即时修剪后，新露出的画面可能暂时没有采样，更新预览后补齐。独立音轨仍在下方单独显示。

### 用细轨查看和调整叠加素材

- 默认每个图层或音频对象占一行细线。图文、图片、视频、音频用不同颜色区分，字幕中明确标记的空档留白。悬停查看名称、时间和缩略图或波形。主剪辑轨仍单独显示。
- 单击细线定位到点击的帧并展开该轨，第一次点击不会移动素材。拖动展开的色块移动素材，拖两端修剪。按 Esc 取消选择并收起。点「展开全部轨道」可同时编辑多条轨道。选择和展开不修改工程数据。
- 点时间尺、细轨空白处或「当前帧」查看播放头处的对象，拖动时间尺仍然选段。计数包括时间上存在但已隐藏或静音的图层和音频，方便恢复。左侧「全部」可找回其他时段的对象。
- 「当前画面」里按遮挡顺序列出图层，靠上的图层显示在前面。左侧上下箭头和右侧层级按钮都跳过当前帧以外的图层。调整的是对象在整个工程中的层级，其他重叠时段也会受影响。音频不参与画面排序。想在某一小段单独改变遮挡顺序时，需要独立的图层实例。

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

从仓库根目录执行 `cutrepo open examples/chart`，选中「镜头时长」并修改第二列帧数。这个[工程](examples/chart/main.py)把 [CSV](examples/chart/data/cuts.csv) 交给[工程自己的绘制函数](examples/chart/chart.py)，最长的镜头会自动高亮。示例使用 Pillow 和 DejaVu 字体。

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

需要一张能独立移动的弹幕卡片和一支指示箭头时，可以直接写 [HTML](examples/layout/scenes/comment.html) 和 [SVG](examples/layout/scenes/arrow.svg)。按上节安装 Chromium 后，从仓库根目录执行 `cutrepo open examples/layout` 即可体验[完整示例](examples/layout/main.py)。示例不需要录播素材。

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

### 非破坏性编辑

**原文件只读。** 剪辑决定留在 Python 和 `scene.json`。迁移时带齐脚本、原件、运行环境和已有的 `assets.lock`。登记过的素材可按上文重新定位。直接引用的路径仍需保持有效。删除预览缓存后可从原件重建。

例如从一段 1920×1080 的录播取 20 秒，第 5 到 8 秒同步放大右下角。主画面和特写独立读取同一份原片，只有主画面播放原声。

```python
from cutrepo import MediaSource, ui

live = MediaSource("assets/live.mp4")

ui.video("gift", "送礼特写", live, start=5, end=8, in_point=225,
         crop=(1400, 820, 400, 120), size=(600, 180),
         position=(640, 560), handles=(1, 2))

def build():
    return live.clip(220, 240, fps=30, size=(1280, 720))
```

- `clip` 以秒指定原片的左闭右开区间，按工程帧率对齐，返回 MoviePy 视频对象。剪辑、复制和重排继续用主轨或 Python 完成。此例的主轨第 0 帧对应原片第 220 秒。修改区间起点会改变时间映射，需核对已有切点。
- `crop=(左, 上, 宽, 高)` 使用原始像素，随后 `size=(宽, 高)` 指定处理尺寸，最后才叠加位置、缩放和旋转。省略 `size` 保持裁切后的尺寸。传入的宽高按指定值缩放，需保持比例时请自行计算。需要直接操作帧，可用 `with live.reader(30) as reader:` 和 `reader.frame(6750)` 取得原片第 225 秒的 RGB 数组。
- `ui.video` 和 `ui.audio` 的 `handles=(前, 后)` 指定可向外修剪的余量，单位秒，默认为零。此例初始显示 3 秒，最多可向前拉 1 秒、向后拉 2 秒，遇到文件边界会截断。预览会额外处理这段余量。改源码中的范围可以重新取用原片其他部分。
- 有原声时 `clip` 按需读取立体声音频。想单独微调时可给 `clip` 传 `audio=False`，再声明 `ui.audio("voice", "原声", live, in_point=220, start=0, end=20, anchor="source")`，避免声音重复。直接传给 `ui.audio` 的普通路径仍限制在工程内。
- 原片按需解码，顺播复用读取进程，跳切时重新定位。预览生成的底片、波形和 WebP 图块可重建。清理缓存请保留审片反馈和选区记录，勿直接清空整个 `.review/`。

### 增量构建网页预览

保存源码后，CutRepo 仍会执行工程的 `build()` 来获取当前对象和元数据。浏览器使用的底片（含主轨声音）、视频图层、HTML/SVG 各句和独立音轨波形分别检查依赖。修改字幕时，命中缓存的底片可以直接复用。画面位置、旋转和层级由合成阶段处理，移动贴图无需重新抠像。正式导出和命令行 `cutrepo render --preview` 都从工程和原件计算完整画面。

直接返回未经变换的 `MediaSource.clip()`、未加处理函数的 `ui.video`、内置 `green_screen`、`ui.html` 和 `ui.svg` 自动参与复用。任意 Python 函数默认重新计算。对输入明确、结果确定的函数，可用 `@preview_cache` 声明依赖。例如下面的主画面从录播取 10 秒并镜像，绿幕猫单独抠像。

```python
from cutrepo import MediaSource, preview_cache, ui
from cutrepo.video import green_screen

live = MediaSource("assets/live.mp4")
threshold = 22

@preview_cache(params=threshold)
def cat(rgb):
    return green_screen(rgb, threshold=threshold)

ui.video("cat", "疑惑猫", "assets/cat.mp4", start=2, end=4,
         in_point=3, size=(480, 270), process=cat)

def mirror(rgb):
    return rgb[:, ::-1].copy()

@preview_cache(depends_on=[live.path, mirror])
def build():
    return live.clip(220, 230, fps=30).image_transform(mirror)
```

- 装饰器只为预览生成器提供依赖声明。可标注 `build`、视频 `process`、源码图层的 `render` 和图像序列中的帧工厂。完整的一组帧工厂须全部声明，`functools.partial` 绑定的参数参与判断。自定义源码图层用 `cache=False` 可禁用复用。
- 框架记录函数源码、控件值及该阶段已知的输入。把额外读取的文件和调用的辅助函数列入 `depends_on`，把闭包值和全局配置放进可 JSON 编码的 `params`。文件按路径、文件标识、大小和时间戳识别。替换外部库或改变未显式记录的环境后，可调高 `version=2`。无法列全依赖、依赖随机数或当前时间的函数请保留默认行为。装饰器不会分析任意 Python 的间接依赖。
- 主轨切点或原片改变会重建整段底片。视频叠层按声明的区间及两端余量生成缓存。改动一个叠层的裁切会重做该层。图片序列在检查尺寸时仍可能调用首帧函数。网页播放头定位的合成帧、动画参数及图层元数据始终按本次工程重新生成。
- 在工程目录运行 `cutrepo status .`，查看 `meta.build` 中的耗时、缓存字节数和分项统计。各项 `hit`、`miss`、`skipped` 分别统计复用、重算和未参加缓存的次数。统计时间包含读写，整体还包括执行工程代码等开销。
- 复用文件单独放在 `.review/build/`，每工程默认上限 512 MiB，成功构建后按最近使用时间淘汰。启动服务前设置 `CUTREPO_PREVIEW_CACHE_MB=0` 可禁用。更换字体、浏览器或解码环境后可在服务空闲时只清理该子目录。保留 `.review/` 下的反馈和选区。

### 把第二条视频叠在主轨上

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

### 独立音频对象

用 `cutrepo open examples/sound` 打开[落点练习](examples/sound/main.py)。橙色刻度标在第 1 和第 3 秒。选中「落地声」，拖动蓝色波形，点「从入点试听」核对声音与画面的相对位置。试听会一起播放主轨和其他未静音的对象。点「保存调整」将改动写进 `scene.json`，无需重新编码画面。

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

## 脚本与数据

```bash
cutrepo render output/final.mp4
cutrepo render output/preview.mp4 --preview
cutrepo render output/cut.mp4 --start 3.5 --end 5
cutrepo render output/frame.png --frame 4.1
```

`cutrepo render` 在输出目录内隔离临时文件，成功后发布完整成片并打印实际路径。已有 `final.mp4` 时会自动保存为 `final (2).mp4`，后续依次递增。单帧和预览也遵守此规则。预览的同名 JSON 已存在时两者一起改名。脚本需要使用命令输出的路径。输出文件系统需支持硬链接。

当前选区写入 `.review/state.json`，待办写入 `.review/notes.json`，已处理的意见保存在 `.review/notes-archive.json`。单位为秒，起点包含、终点不包含。该目录不提交 Git。不同工程的选区相互独立。同一工程开多个页面会覆盖该工程的当前选区。最后两个预览版本保留在本机。

服务检查 `main.py`、实际导入的工程 Python 模块、影响画面的工程设置和登记过的输入。素材、贴图和源码图层通过框架接口读取时自动登记。往 `analysis/` 写临时截图、OCR 日志，或往 `assets/` 放未引用的文件，都不会单独触发构建。

自定义 Python 直接读取的文件请显式声明，例如 `from cutrepo import watch` 后用 `text = watch("analysis/subtitles.txt").read_text()`。`watch` 返回绝对路径。若这段逻辑还使用了 `@preview_cache`，将输入同时列入 `depends_on`，让缓存跟着文件变化失效。动态扫描目录或未知依赖变化时可以点击「立即更新」。

每次重建单独执行 Python，播放头已同步且页面暂停时，先合成当前帧，再编码整段按工程预览高度限制的 H.264/MP3 预览。保持选中对象和时间位置，超出新时长的位置会被截断。正式导出按所选预设编码。请只运行信任的工程。长回放用原片时间区间定位，按需解码。语法错误时保留上版预览。浏览器的逐帧操作按秒数寻址，精确检查用 cutrepo render 抽帧。

运行 `.venv/bin/python -m unittest discover` 检查时间映射、跨切点音频和对象范围，同时检查参数校验和导出后的亮度、音量联动。可选浏览器回归测试需要 Playwright 和 Chromium。在根目录用装有 Playwright 的 Python 执行 `python3 tests/test_review.py`、`python3 tests/test_switch.py`、`python3 tests/test_source_editor.py`、`python3 tests/test_audio.py` 、`python3 tests/test_feedback.py` 和 `python3 tests/test_settings.py`。六组测试使用临时工程，前两组分别监听 18787 和 18789，可用 `CHROMIUM` 指定浏览器路径。后四组使用临时端口，可用 `CUTREPO_CHROMIUM` 指定浏览器路径。

## 开发网页前端

使用 CutRepo、编写 Python 工程和导出视频都无需安装 Node.js。修改前端脚本时，在 [tools/editor/src](tools/editor/src) 编辑 TypeScript。工程列表入口是 `home.ts` 和 `home.html`，审片页入口是 `review.ts`。审片页的 HTML 与样式在 `src/cutrepo/web/`。

[model.ts](tools/editor/src/model.ts) 描述前端使用的工程状态、控件和图层数据。变更 Python 返回的字段时同步检查这里的类型。时间线片段和图层起止位置使用帧号，播放头和选区使用秒。

```bash
cd tools/editor
npm ci
npm run build
npm test
```

`npm run typecheck` 可单独执行严格类型检查。`npm run build` 先检查再打包，完成后刷新网页即可。生成的 `src/cutrepo/web/editor.js` 和 `src/cutrepo/web/home.html` 随 Python 包分发，与源码一同提交。`npm test` 在内存中重新打包并与工作区的两个生成文件逐字节比对，能发现遗漏的构建步骤。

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

### Git 版本与批量改稿

可以直接告诉 Agent「留着这版，再试一版快节奏的」「对比两版第 12 秒」「只把字幕换回上一版，保留我调好的位置」。新作品自带一份可编辑的 [AGENTS.md](src/cutrepo/templates/project.agents.md)。遵循该指引的 Agent 会在尝试新方案前保留现状，完成一个阶段或收到认可后主动保存具名版本。连续微调可以合并保存。仅在网页里操作时，想保留某一版请点「创建」。

指引默认随初始提交保存。若个人 Git 规则忽略了 `AGENTS.md`，指引仅保存在本机。恢复剪辑检查点时保留你对指引的修改。打开旧作品不会自动增改指引，Agent 可直接参考上面的模板。版本保存在本机，原始素材仍需独立保管。

新建作品需要 Linux Git，建议 2.34 以上。`cutrepo init` 和网页新建会初始化独立仓库，生成 .gitignore 并提交初始模板。所有提交只保存在本地。已有作品在第一次创建检查点或点击「VS Code Git」时启用 Git，已有独立仓库直接复用。上层仓库管理的子目录使用作品内的 `.cutrepo/history.git`，避免修改上层仓库。上层已忽略的目录和独立旧工程会初始化本地仓库，默认忽略规则放在 .git/info/exclude，保留原 .gitignore。

在网页「设置与导出 → 版本历史与检查点」创建版本、对比画面或恢复。点击「VS Code Git ↗」在绑定的工作区查看代码差异、暂存和提交。自动切换到源代码管理需要在目标环境安装 [CutRepo · Git 工作区扩展](tools/vscode-scm/README.md)，未安装时可按 Ctrl+Shift+G。多个仓库共用窗口时，请核对选中的仓库。该按钮不切换到所选历史版本。私有检查点在 CutRepo 中选择，VS Code 默认展示常规 Git 分支。

也可在作品目录执行下列命令，支持 `--project 目录`，无需启动预览或加载作品脚本。

```bash
cutrepo checkpoint create "修改弹幕放大镜前"
cutrepo checkpoint list
cutrepo checkpoint migrate
cutrepo checkpoint diff <检查点ID>
cutrepo checkpoint restore <检查点ID> --against <上一步返回的against>
```

创建时默认关联当前待处理反馈，可重复传 `--note ID` 精确指定。差异以检查点为基准，显示当前新增、删除和修改的文件，并列出 scene.json 中能识别的对象和设置变化。任意脚本的影响范围仍需人工核对。满意就保留当前文件。恢复会先为当前文件自动创建备份，再整批恢复，包括移除检查点之后新增的受管文件。版本有变化时需重新核对。恢复期间请暂停其他写入，命令行恢复前请等导出完成。修改前先保存 VS Code 和网页草稿。

- 正式版本取当前分支可达提交。检查点是保存在 `refs/cutrepo/checkpoints` 下的本地 Git 提交，使用独立暂存区。创建和恢复均不切换分支或改写人工暂存。恢复后受管文件的变化留在工作区。普通 push 和 clone 不保证带上检查点，迁移时保留完整仓库或显式同步此引用。
- 原 `.cutrepo/checkpoints/` 仍能读。运行 `cutrepo checkpoint migrate` 将旧版导入 Git，保留反馈、时间、原 ID 和原始存档，重复执行会跳过已迁移版本。
- 受管范围包含工程内 Python、HTML、CSS、SVG、JS、TypeScript、GLSL、ASS、SRT、VTT 文件，scene.json、assets.lock、旧版工程状态和 stickers 下的导入 PNG。跳过 Git 忽略的未跟踪文件、嵌套仓库、隐藏目录、虚拟环境、依赖、analysis、output、build、dist、xdg、config。请将每个作品放在独立目录中。
- 检查点会按文件头区分同名后缀的 TypeScript 和 MPEG-TS 录播。请把原片存到独立素材库，工程内的录播目录应加入 .gitignore。检查点不复制视频、音频、其他原件和工程外引用，不回滚反馈队列。请独立保管素材和环境。检查点只恢复文件内容，无法撤销脚本在外部产生的操作。

### 对比单帧与对象属性

选历史版本 A，播放头停在要看的位置，点「对比画面」。B 默认使用已落盘的工程，也可以选择第二个历史版本。可左右并排、滑动分割或交替查看，修改秒数后点「重新取帧」。两个版本分别按各自帧率定位同一成片时间，较短的版本会提示已经结束。对象按稳定 ID 关联，列出新增、删除、时间、位置、显隐、音量等实际属性变化。文字源码只标记内容变化。任意 Python 的内部逻辑不保证能反映在属性中。

仅显式对比会执行两个版本的 Python，请只使用可信工程与提交。对比将受管文件从 Git 和磁盘取到作品同级的临时目录，使用当前环境和共享的原始媒体，独立进程渲染各一帧后清理。无需切换分支或写入 Git 工作树登记。临时目录不提供安全隔离。工程外相对引用仍需存在，未登记的素材按当前文件读取。未纳入检查点范围的自定义数据依赖可能导致历史版本无法重现。对比图最高 1600 × 900。

```bash
cutrepo checkpoint compare <版本ID> --time 12.5 --output output/比较
cutrepo checkpoint compare <版本A> --other <版本B> --time 12.5 --output output/两版
```

命令输出属性变化和两张 PNG 的路径。请选择尚不存在的输出目录。

## 从候选选题到多版本交付

在仓库根目录运行 `cutrepo open examples/cuts` 体验[迫降回放示例](examples/cuts/main.py)。候选镜头、主轨和交付版本都由同一份 Python 工程声明。可以单独使用其中任意能力。

### 先选题，再决定剪哪条

```python
from cutrepo import Candidate, shot

context = shot("背景", "day1.mp4", 321.6, 329)
reply = shot("反应", "day2.mp4", 135, 142.8)
CANDIDATES = {
    "story": Candidate("完整来龙去脉", [context, reply], "确认回话之前有没有停顿。"),
    "short": Candidate("只留反应", [reply]),
}
```

声明放在 main.py 中。工程仍需提供 `build()`，仅选题阶段可以保留新工程的占位画面。明确起止秒数的候选只记录区间。打开「候选选题」可播放单段或按顺序连看，按原片秒数改入出点、换序、移除或选用。「还原脚本区间」找回被移除的镜头和脚本原始顺序，保存后生效。点播放才生成轻量代理，每次最多读取 30 秒，长段分块接播，段间可能有加载停顿。素材缺失、实际长度及裁切范围需在采用前核对。

「保存选题」只把决定写进 scene.json，主轨和原始脚本保持原样。脚本中镜头列表、路径或默认区间改变后，旧选择会标为需核对。下次保存采用当前列表。外部 Agent 脚本可在作品目录执行以下代码。

```python
from cutrepo import Project

p = Project.open()
for key, idea in p.candidates.items():
    if idea["selected"]:
        print(key, idea["shots"])
        sequence = p.candidate_sequence(key)
        # sequence.shots 是可以直接复用的 Shot 对象。
```

用 `p.set_candidate("story", selected=True, shots=rows)` 和 `p.save()` 做同样的调整。rows 取自该选题的 shots，仅修改顺序、取舍、start 和 end。要采用一条方案，让 Agent 把确认后的镜头写入主轨的 `Sequence`，已有切点时先核对镜头映射。避免在 main.py 加载自身时调用 `Project.open()`。

### 听切点、微调、回看两版

一句话少了开头，向左拖片段左端，或点「入帧」旁的减号。少了尾音，向右拖片段右端，或点「出帧」旁的加号。每次点击增减一帧。拖动时预览主轨首帧或最后保留的一帧，不含独立图层和声音。松手自动保存后可用「循环切点」听接缝。后续片段和绑定它们的字幕、音效随之顺移，固定在成片时间上的对象保持原位。

「剪辑轨」选中片段后，偏移值以帧为单位，可为负。下列剪辑操作会自动保存，均可撤销。循环使用当前可播放的时间线。

| 操作 | Python | 结果 |
| --- | --- | --- |
| 波纹修剪 | `p.objects["impact"].timing.out_point += 3` | 片尾补 3 帧，后续片段顺延 3 帧 |
| 滑移 | `p.edit("slip", id="impact", delta=3)` | 取材向后移 3 帧，成片位置和时长不变 |
| 滚动右切点 | `p.edit("roll", id="impact", delta=-2)` | 左片段缩短 2 帧，右片段提前 2 帧，总时长不变 |
| 循环切点 | 在网页选择切点左侧的片段 | 反复播放切点前后各一秒，点「循环选段」退出 |

Python 修改后调用 `p.save()`。直接返回 `MediaSource.clip()` 或 `Sequence.compose()` 且音画映射完整时，修剪、滑移和滚动均以各自原片为限。无须提前预留帧，也不会读到相邻镜头的画面和声音。自由 Python 合成、变速或替换音轨后，只能在可确认的窗口内修剪。用 `p.timeline.bounds(p.timeline.owners[i])` 查询第 i 段的合法范围。补入的内容不会继承相邻镜头的 `source` 图层或音效。

在「版本历史与检查点」选一版，点击「对比画面」，B 选当前磁盘或另一历史版。选择 2、5、10 秒后点「生成对比片段」，支持同步播放、分割、切换画面和单独试听 A 或 B。按成片时间对齐，调整镜头顺序后同一秒可能是不同内容。任一版播放结束时两边一起暂停。比较会执行两版受信任脚本，短视频仅用于预览。命令行示例为 `cutrepo checkpoint compare 版本ID --time 2.7 --seconds 2 --output output/试听`，省略时长仍生成两张 PNG。

### 分组混音和响度

对含独立音频的编组，网页可输入组音量百分比或「仅静音」。用 `with ui.group_object("effects", "音效", volume=.85):` 声明初始值。用 `p.objects["effects"].audio.volume = .6` 或 `p.mix_group("effects", muted=True)` 修改后保存。组音量乘以成员原音量，独立静音保留同组画面。主画面内置的声音不受组音量控制。需要分轨处理时用 `ui.audio` 声明。

「设置与导出」的「检查混音响度」按已保存的时间线和独立音轨分析整条成片的编码前混音。命令行用 `cutrepo loudness`，检查实际编码文件用 `cutrepo loudness --file output/成片.mp4`。报告综合响度（LUFS）、真峰值（dBTP）和响度范围（LU）。真峰值达到 0 dBTP 时提示风险。无声或过短时部分读数可能为空。检查不会调音、改稿或生成成片。

### 一份工程交付多个版本

```python
from cutrepo import Delivery, ui

DELIVERIES = {
    "发布版": Delivery(crf=18, cover=3.2),
    "短版": Delivery(start=2, end=6, size=(1080, 1080), cover=3),
    "审片版": Delivery("review"),
}

if ui.edition == "审片版":
    # 在这里声明只在审片版出现的图层或改变脚本逻辑。
    pass
```

键名用不带路径和扩展名的文件名。时间按成片绝对秒数，封面帧须落在该版本区间内。size 将完整合成等比放进目标画布，空白使用工程背景色。review 预设仍限制最高 540p。精确布局用 `ui.edition` 编程调整，普通预览和单次导出时值为 None。各版本应保持时间基准和已保存对象引用有效。未声明 DELIVERIES 时提供发布版和审片版。

在「设置与导出 → 多版本交付」勾选条目，结果可单独下载，失败项可重试。命令行在作品目录执行 `cutrepo deliver --list` 查看方案，`cutrepo deliver 短版 发布版` 只交付指定版本，`cutrepo deliver` 导出全部。按顺序独立构建，各自输出到 output/，遇重名另存，单条失败保留其他成功结果。导出期间请保持脚本和素材稳定。
