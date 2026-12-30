<h1 align="center"><img src="src/cutrepo/web/logo.svg" width="44" height="44" align="absmiddle" alt=""> CutRepo</h1>
<p align="center"><strong>Video Editing as Code</strong></p>
<p align="center">
  <a href="https://github.com/chenshao107/cutrepo/actions/workflows/ci.yml"><img src="https://github.com/chenshao107/cutrepo/actions/workflows/ci.yml/badge.svg?branch=main" alt="CI"></a>
  <br>
  <a href="README.md">中文</a> · <a href="#quick-start">Quick start</a> · <a href="#work-with-an-agent">Agent workflow</a> · <a href="#examples">Examples</a> · <a href="ARCHITECTURE.md">Architecture (中文)</a> · <a href="docs/development.md">Development</a> · <a href="LICENSE">MIT</a>
</p>

**CutRepo is a local video editor where you and your coding agent work on the same Python project.** Ask for a rough cut, trim it in the browser, then let the agent pick up from your saved edits.

> “Keep the timing I set. Show the score on the first landing, then replay the same shot with a quieter impact sound.”

![Three clips, a score graphic on the first landing and separate audio for the landing and replay](docs/images/timeline.png)

[Replay](examples/cuts/main.py) uses the same footage twice. The score graphic follows `clip("impact")` and the quieter sound follows `clip("replay")`. Trim either shot without touching the original recording. Python can read the new boundaries as soon as you save.

## Bring your existing tools into the edit

**Your agent can run command-line tools and import Python libraries directly.** Suppose you want to find a viewer’s comment in a long stream and magnify it just as the host reads it aloud.

| Task | Tools you can combine |
| --- | --- |
| Find the moment | Ask a language model to search the transcript. Check the on-screen comment with [local OCR](tools/ocr.py). If captions are missing, your agent can run Whisper locally or use a speech API you authorize. |
| Make the zoom adjustable | Crop the original frames with MoviePy and NumPy. Expose magnification as a slider. Add an [HTML/CSS card and an SVG arrow](examples/layout/main.py) and position each independently in the browser. |
| Compare and deliver | Open the effect in [VS Code](docs/start.md), compare the same frame across [Git checkpoints](docs/agents.md) and [export with FFmpeg](docs/rendering.md). |

Your agent can adapt a tool’s output in the project itself, turning time ranges into cuts and text into editable caption layers. Models and OCR are optional. HTML and SVG layout requires [Chromium](docs/effects.md#静态-html-面板与-svg-图层). The editor UI and detailed guides are currently in Chinese.

## Let the effect define its own controls

In [Moon Landing](examples/moon/main.py), one **Impact** slider drives the flash, camera shake and sound level. Select the effect to see its controls. Select another object and the panel changes.

<table>
<tr><th>Python declaration · abridged</th><th>Browser controls</th></tr>
<tr><td>

```python
from cutrepo import ui

with ui.object("hit", "撞击效果", start=4, end=5.5):
    impact = ui.slider(
        "hit.power", "冲击力",
        default=60, min=0, max=100
    )
```

The script reads <code>impact.value</code> when drawing frames and setting audio gain. You can also declare colors, toggles and groups in Python without writing frontend code.

</td><td><img src="docs/images/controls.png" width="245" alt="Impact slider, flash color and duration, decay curve and camera shake toggle"></td></tr>
</table>

The browser saves your choices in `scene.json`. From the repository root, an agent can check the saved strength and turn off just the camera shake.

```python
from cutrepo import Project

project = Project.open("examples/moon")
hit = project.objects["hit"].parameters
print(hit.power)
hit.shake = False
project.save()
```

## Quick start

Use Python 3.10+ and Git on Linux or WSL2. The first example runs locally without a model key, Node.js or a GPU.

```bash
git clone https://github.com/chenshao107/cutrepo.git
cd cutrepo
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -e .
./start.sh
```

Open [localhost:8787](http://localhost:8787/) and choose **月球迫降** (Moon Landing).

![The Moon Landing example with the impact effect selected, its controls on the right and the timeline below](docs/images/moon.png)

1. Select **撞击效果** on the left. Drag **冲击力** on the right to preview the impact on the current frame.
2. Click **应用全部改动** to apply. Once the preview updates, select the **撞击** chapter and press Space to hear the change.
3. Open **设置与导出** and click **导出成片**. Look in `examples/moon/output/` for the MP4.

Run `./start.sh --check` to check the environment without starting the server. The script reports the actual FFmpeg binary used by MoviePy and checks for libx264, libmp3lame and AAC. The bundled binary usually suffices. On Debian or Ubuntu, install a system build with `sudo apt install ffmpeg` if needed, then run `FFMPEG_BINARY=/usr/bin/ffmpeg ./start.sh`.

**Only open trusted projects.** Preview, export and version comparisons execute project Python code with your account's permissions.

## Work with an agent

In another terminal at the repository root, create a project and open it in the editor.

```bash
source .venv/bin/activate
cutrepo init ~/Videos/my-cut
cd ~/Videos/my-cut
cutrepo open .
```

Put your footage and captions in the project directory. Start your agent there and try a request like this one.

> Find three moments with a surprise ending in replay.mp4 using replay.srt. Show me the time ranges first. Once I pick one, make a 40-second rough cut. Keep the full stream visible and give me a magnification slider for the chat reaction.

Review the whole cut before asking for revisions. Select an object or range, press **M**, write a note and save it with **Ctrl + Enter**. Each note keeps the selected time and any object reference. Click **复制批量指令** to copy the batch request and paste it into your agent.

> Read the pending notes with `cutrepo notes list`. Save a Git checkpoint first. Keep my trims, address the notes together and resolve only the IDs you finished.

Bring your own coding agent. The editor never calls a model on its own. Your agent handles transcription, search and third-party services according to your [preferences](PREFERENCES.md) and permissions.

## Examples

Run `cutrepo open examples/cuts` from the repository root, or substitute another example directory.

| Project | Try it |
| --- | --- |
| [Moon Landing](examples/moon/main.py) | Control light, camera motion and audio together |
| [Replay](examples/cuts/main.py) | Compare two openings, trim a shot and export multiple editions |
| [Sound](examples/sound/main.py) | Move independent audio clips on the timeline |
| [Chart](examples/chart/main.py) | Edit a CSV file and see a Python chart update |
| [Layout](examples/layout/main.py) | Position an HTML card and SVG arrow independently |

For Layout, install the optional dependencies in the activated environment with `python -m pip install -e '.[html]'` and `python -m playwright install chromium`. The [full manual](README.md#使用手册) is currently in Chinese.

## License

CutRepo code and documentation are available under the [MIT License](LICENSE). Commercial use, modification and distribution are permitted. Include the copyright and permission notices in copies or substantial portions of the software.

Third-party dependencies retain their own licenses. The [editor bundle](src/cutrepo/web/editor.js) includes attribution in its header. Editing with CutRepo does not change your rights to footage, music or other assets.
