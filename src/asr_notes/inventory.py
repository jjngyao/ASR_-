from __future__ import annotations

import json
import subprocess
from pathlib import Path

from asr_notes.audio import AudioAsset
from asr_notes.storage import sha256_file

EXTENSIONS = {".wav", ".mp3", ".m4a", ".mp4", ".mpeg", ".mpga", ".ogg", ".webm", ".flac"}


def supported_audio_files(audio_dir: Path) -> list[Path]:
    if not audio_dir.exists():
        return []
    paths = (
        path
        for path in audio_dir.iterdir()
        if path.is_file() and path.suffix.lower() in EXTENSIONS
    )
    return sorted(paths, key=lambda path: path.name.casefold())


def probe_audio(path: Path) -> int:
    result = subprocess.run(
        [
            "ffprobe",
            "-v",
            "error",
            "-show_entries",
            "format=duration",
            "-of",
            "json",
            str(path),
        ],
        check=True,
        capture_output=True,
        text=True,
    )
    data = json.loads(result.stdout)
    return round(float(data["format"]["duration"]) * 1000)


def build_inventory(audio_dir: Path) -> list[AudioAsset]:
    assets: list[AudioAsset] = []
    seen_hashes: set[str] = set()
    for path in supported_audio_files(audio_dir):
        digest = sha256_file(path)
        if digest in seen_hashes:
            continue
        seen_hashes.add(digest)
        assets.append(
            AudioAsset(
                id=f"r{len(assets) + 1:04d}",
                path=path,
                sha256=digest,
                duration_ms=probe_audio(path),
            )
        )
    return assets
