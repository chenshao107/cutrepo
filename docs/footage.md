[CutRepo](../README.md) / [文档目录](../README.md#使用手册)

# 素材管理和选材

[让 Agent 找素材](#让-agent-找素材) · [给 Agent 指定语音识别和时间对齐偏好](#给-agent-指定语音识别和时间对齐偏好) · [本地选材工具](#本地选材工具) · [离线采集画面文字](#离线采集画面文字)

## 让 Agent 找素材

可以直接给出素材链接，或描述需要的画面，例如「找一段闹钟摇晃的绿幕视频，放到第二句话旁边」。按 [素材获取指引](../AGENTS.md#获取剪辑素材)，Agent 会先检查本机可用的浏览器和下载工具，尝试获取并核验素材。遇到需要你操作的验证或登录时，Agent 会说明卡在哪一步，提供页面或扫码入口，再接着处理。无需提前手动下载，也请勿在聊天里发送登录凭据。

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

编辑 [PREFERENCES.md](../PREFERENCES.md) 即可为整部作品指定 ASR。跨工程的个人偏好可写在 `~/.config/cutrepo/PREFERENCES.md`。本次对话优先，其次是项目偏好，最后是个人默认。只想使用个人默认时，移除项目中对应的偏好。

这些文字供遵循 [AGENTS.md](../AGENTS.md) 的 Agent 按需读取。网页和渲染器不会自动上传素材或执行转录。硅基流动密钥从环境变量 `SILICONFLOW_KEY` 读取。如果已在 `~/.bashrc` 中导出该变量，从新的交互式 Bash 启动 Agent 即可。也可以临时设置后再启动。

```bash
read -rsp 'SiliconFlow API Key: ' SILICONFLOW_KEY
echo
export SILICONFLOW_KEY
```

模型 ID 和上传限制见[语音转文本接口](https://docs.siliconflow.cn/docs/api/audio-transcriptions-post)，使用前核对[价格](https://www.siliconflow.cn/pricing)。密钥不要写进偏好文件。

## 本地选材工具

可以直接通读转写、用 `rg` 找原话，或从下面任选工具。它们在仓库根目录运行，彼此独立，结果以 TSV 写到标准输出。不会启动编辑器、执行 ASR、下载模型或写入工程。选题和回查经验见 [选材 Skill](../.agents/skills/cutrepo-select-footage/SKILL.md)。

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

需要时在单独环境中安装 [检索依赖](../tools/requirements-scout.txt)。把本地 `Xenova/bge-small-zh-v1.5` 的 `tokenizer.json` 和 `onnx/model_quantized.onnx` 放在同一个目录下，保留文件名。工具只读本机模型文件。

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

用 [tools/ocr.py](../tools/ocr.py) 在本地按时间采样，用 RapidOCR 识别画面里的弹幕、字幕、比分或菜单。只写一个可搜索的 UTF-8 TSV 文件。视频帧在内存中处理，剪辑、预览和导出都不依赖 OCR。Linux 下可以在仓库根目录单独安装一次。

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
