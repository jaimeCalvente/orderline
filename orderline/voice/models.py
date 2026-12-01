"""The speech models the self-hosted engine needs, and an explicit command to fetch them.

Nothing downloads during a call: if a model is missing, the test-call page says so and names this command.

    python -m orderline.voice.models              # show what is present
    python -m orderline.voice.models --download   # fetch what is missing (about 890 MB with Whisper small)
    python -m orderline.voice.models --piper-server  # print the command that starts the German voice server

Whisper and Kokoro are loaded in-process. The German voice is Piper, which is GPL-licensed, so it runs as its own
program (its HTTP server, started with uvx) and is never a dependency of this MIT project.
"""

from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
from pathlib import Path

KOKORO_DIR = Path.home() / ".cache" / "pipecat" / "kokoro-onnx"
KOKORO_FILES = {
    "kokoro-v1.0.onnx": ("https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0/"
                         "kokoro-v1.0.onnx", "about 310 MB"),
    "voices-v1.0.bin": ("https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0/"
                        "voices-v1.0.bin", "about 27 MB"),
}
PIPER_DIR = Path.home() / ".cache" / "orderline" / "piper"
PIPER_PACKAGE = "piper-tts[http]==1.8.0"
WHISPER_SIZES = {"tiny": "75 MB", "base": "145 MB", "small": "485 MB", "medium": "1.5 GB"}


def whisper_repo(size: str) -> str:
    return size if "/" in size else f"Systran/faster-whisper-{size}"


def whisper_present(size: str) -> bool:
    from huggingface_hub import try_to_load_from_cache

    found = try_to_load_from_cache(whisper_repo(size), "model.bin")
    return isinstance(found, str) and Path(found).is_file()


def piper_present(voice: str) -> bool:
    return (PIPER_DIR / f"{voice}.onnx").is_file() and (PIPER_DIR / f"{voice}.onnx.json").is_file()


def piper_server_command(voice: str) -> list[str]:
    return ["uvx", "--from", PIPER_PACKAGE, "python", "-m", "piper.http_server", "-m", voice,
            "--data-dir", str(PIPER_DIR), "--host", "127.0.0.1", "--port", "5000"]


def missing(whisper_size: str, piper_voice: str | None = None) -> list[str]:
    out = []
    if not whisper_present(whisper_size):
        out.append(f"Whisper {whisper_size} ({WHISPER_SIZES.get(whisper_size, 'size varies')}, Hugging Face)")
    for name, (_, size) in KOKORO_FILES.items():
        if not (KOKORO_DIR / name).is_file():
            out.append(f"Kokoro {name} ({size}, GitHub)")
    if piper_voice and not piper_present(piper_voice):
        out.append(f"Piper voice {piper_voice} (about 63 MB, Hugging Face)")
    return out


def download(whisper_size: str, piper_voice: str | None) -> None:
    import urllib.request

    from huggingface_hub import snapshot_download

    if not whisper_present(whisper_size):
        print(f"Downloading {whisper_repo(whisper_size)} ...", flush=True)
        snapshot_download(whisper_repo(whisper_size))
    KOKORO_DIR.mkdir(parents=True, exist_ok=True)
    for name, (url, _) in KOKORO_FILES.items():
        target = KOKORO_DIR / name
        if not target.is_file():
            print(f"Downloading {url} ...", flush=True)
            partial = target.with_suffix(target.suffix + ".part")
            urllib.request.urlretrieve(url, partial)
            partial.replace(target)
    if piper_voice and not piper_present(piper_voice):
        if not shutil.which("uvx"):
            raise SystemExit("The German voice needs uv's uvx on PATH to run Piper's downloader.")
        PIPER_DIR.mkdir(parents=True, exist_ok=True)
        print(f"Downloading the Piper voice {piper_voice} ...", flush=True)
        subprocess.run(["uvx", "--from", PIPER_PACKAGE, "python", "-m", "piper.download_voices", piper_voice,
                        "--data-dir", str(PIPER_DIR)], check=True)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--whisper", default="small", help="Whisper size: tiny, base, small, medium (default small)")
    parser.add_argument("--piper-voice", default="de_DE-thorsten-medium", help="German Piper voice ('' to skip)")
    parser.add_argument("--download", action="store_true", help="download the missing models")
    parser.add_argument("--piper-server", action="store_true", help="print the command that starts the Piper server")
    args = parser.parse_args(argv)
    if args.piper_server:
        print(" ".join(piper_server_command(args.piper_voice)))
        return 0
    if args.download:
        download(args.whisper, args.piper_voice or None)
    gaps = missing(args.whisper, args.piper_voice or None)
    print("All speech models are present." if not gaps else "Missing:\n- " + "\n- ".join(gaps))
    return 0 if not gaps else 1


if __name__ == "__main__":
    sys.exit(main())
