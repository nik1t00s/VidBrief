"""Получение аудио для транскрипции: скачивание по ссылке (yt-dlp) или локальный файл."""
from __future__ import annotations

import tempfile
import shutil
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Optional

import yt_dlp


@dataclass
class VideoInfo:
    title: str
    duration_sec: float
    audio_path: Path
    is_temp: bool = True  # True — файл скачан во временную папку и его можно удалить после обработки


def is_local_file(source: str) -> bool:
    try:
        return Path(source).expanduser().is_file()
    except OSError:
        return False


def load_local(path: Path) -> VideoInfo:
    """Готовит локальный видео/аудио файл к транскрипции (без скачивания)."""
    duration = 0.0
    try:
        import av
        with av.open(str(path)) as container:
            if container.duration:
                duration = container.duration / 1_000_000
    except Exception:
        pass

    return VideoInfo(
        title=path.stem,
        duration_sec=duration,
        audio_path=path,
        is_temp=False,
    )


def download_audio(url: str, progress_cb: Optional[Callable[[str], None]] = None) -> VideoInfo:
    """Скачивает лучшую аудиодорожку видео по ссылке и возвращает путь к WAV-файлу."""
    out_dir = Path(tempfile.mkdtemp(prefix="vidbrief_"))
    out_template = str(out_dir / "audio.%(ext)s")

    def hook(d):
        if progress_cb is None:
            return
        if d["status"] == "downloading":
            pct = d.get("_percent_str", "").strip()
            progress_cb(f"Скачивание аудио: {pct}")
        elif d["status"] == "finished":
            progress_cb("Скачивание завершено, конвертация...")

    ydl_opts = {
        "format": "bestaudio/best",
        "outtmpl": out_template,
        "noplaylist": True,
        "quiet": True,
        "no_warnings": True,
        "progress_hooks": [hook],
        "postprocessors": [{
            "key": "FFmpegExtractAudio",
            "preferredcodec": "wav",
            "preferredquality": "192",
        }],
    }

    class QuietLogger:
        def debug(self, message): pass
        def warning(self, message): pass
        def error(self, message): pass
    ydl_opts.update(logger=QuietLogger(), cachedir=False, retries=2, fragment_retries=2)
    try:
        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            info = ydl.extract_info(url, download=True)
        if not (out_dir / "audio.wav").is_file():
            raise FileNotFoundError("Не удалось получить WAV для распознавания.")
    except BaseException:
        shutil.rmtree(out_dir)
        raise

    audio_path = out_dir / "audio.wav"
    if not audio_path.exists():
        candidates = list(out_dir.glob("audio.*"))
        if not candidates:
            raise FileNotFoundError("Не удалось найти скачанный аудиофайл")
        audio_path = candidates[0]

    return VideoInfo(
        title=info.get("title", "video"),
        duration_sec=float(info.get("duration") or 0),
        audio_path=audio_path,
    )
