# <img src="src/cutrepo/web/logo.svg" width="36" height="36" align="absmiddle" alt=""> CutRepo

[![CI](https://github.com/chenshao107/cutrepo/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/chenshao107/cutrepo/actions/workflows/ci.yml)

[中文](README.md) · [Examples](#examples) · [Architecture (中文)](ARCHITECTURE.md) · [Development](docs/development.md) · [MIT License](LICENSE)

**Write video edits in Python with a coding agent. Fine-tune them in a local browser.**

Ask your agent to make a landing feel heavier. It can link the camera shake, flash and sound level to one **Impact** slider. Select the effect to reveal its controls. Select a different object to see the controls defined for that object.

![The Moon Landing example with the impact effect selected, its controls on the right and the timeline below](docs/images/moon.png)

CutRepo runs locally on Linux and WSL2. The editor UI is currently in Chinese. You can try the included projects without an API key, Node.js or a GPU. Bring your own coding agent when you want to work together.

## Quick start

Use Python 3.10+ and Git for Linux. In a Linux or WSL2 terminal, run the following commands.

```bash
git clone https://github.com/chenshao107/cutrepo.git
cd cutrepo
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -e .
./start.sh
```

Open [localhost:8787](http://localhost:8787/) and choose **月球迫降** (Moon Landing).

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

The agent writes Python in `main.py`. Saved cuts and overrides live in `scene.json`. Trim a clip by dragging its edge. Select an object or range, press **M** to leave a note and **Ctrl + Enter** to save it. After review, ask your agent to read `cutrepo notes list` and address the notes together.

The editor runs independently of the agent. Your agent handles transcription, search and external services according to your instructions.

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
