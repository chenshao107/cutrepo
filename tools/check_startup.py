"""Check the default example's runtime before starting its local server."""
from importlib.metadata import version
import subprocess
import sys

INSTALL = 'Run .venv/bin/python -m pip install -e . from the repository root.'
FFMPEG_HELP = (
    'Check FFMPEG_BINARY and IMAGEIO_FFMPEG_EXE. To use a system build on Ubuntu/Debian, '
    'run sudo apt install ffmpeg, then FFMPEG_BINARY=/usr/bin/ffmpeg ./start.sh --check.\n'
    'Keep the same override when starting the server.'
)


def check_ffmpeg(binary):
    result = subprocess.run([binary, '-hide_banner', '-encoders'], capture_output=True,
                            text=True, errors='replace', timeout=10, check=True)
    encoders = {fields[1] for fields in map(str.split, result.stdout.splitlines())
                if len(fields) >= 2}
    missing = {'libx264', 'libmp3lame', 'aac'} - encoders
    if missing:
        raise ValueError('missing encoders in ' + binary + ' (' + ', '.join(sorted(missing)) + ')')


def main():
    if sys.version_info < (3, 10):
        sys.exit('Recreate .venv with Python 3.10 or newer. ' + INSTALL)
    try:
        moviepy = version('moviepy')
        from moviepy.config import FFMPEG_BINARY
    except ImportError as exc:
        sys.exit(f'Python dependency missing or incompatible ({exc}). {INSTALL}')
    except (OSError, RuntimeError) as exc:
        sys.exit(f'Cannot load MoviePy FFmpeg ({exc}). {FFMPEG_HELP}')
    try:
        import cutrepo.cli
        cutrepo_version = version("cutrepo")
        import numpy
        from PIL import Image
    except (ImportError, OSError) as exc:
        sys.exit(f'Cannot load CutRepo ({exc}). {INSTALL}')
    print(f'Python {sys.version.split()[0]} · MoviePy {moviepy} · '
          f'NumPy {numpy.__version__} · Pillow {Image.__version__} · CutRepo {cutrepo_version}')
    try:
        check_ffmpeg(FFMPEG_BINARY)
    except (OSError, subprocess.SubprocessError, ValueError) as exc:
        sys.exit(f'FFmpeg check failed ({exc}). {FFMPEG_HELP}')
    print(f'FFmpeg (MoviePy) · {FFMPEG_BINARY}')
    try:
        git = subprocess.run(['git', '--version'], capture_output=True, text=True,
                             timeout=5, check=True)
        print(git.stdout.strip())
    except (OSError, subprocess.SubprocessError):
        print('Warning: install Linux Git for new projects and version history '
              '(Ubuntu/Debian: sudo apt install git).', file=sys.stderr)


if __name__ == '__main__':
    main()
