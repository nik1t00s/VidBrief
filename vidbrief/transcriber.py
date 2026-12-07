"""Транскрипция аудио в текст через faster-whisper (офлайн)."""
from __future__ import annotations

import os
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, List, Optional

if sys.platform == "win32":
    # ctranslate2 — скомпилированный модуль, он грузит cublas*.dll/cudnn*.dll через
    # классический LoadLibrary, который не учитывает os.add_dll_directory — нужно
    # добавить директории пакетов nvidia-cublas-cu12/nvidia-cudnn-cu12 прямо в PATH.
    import importlib.util

    _bin_dirs = []
    for _pkg in ("nvidia.cublas", "nvidia.cudnn"):
        try:
            _spec = importlib.util.find_spec(_pkg)
        except ModuleNotFoundError:
            _spec = None
        if _spec and _spec.submodule_search_locations:
            _bin_dir = Path(list(_spec.submodule_search_locations)[0]) / "bin"
            if _bin_dir.is_dir():
                _bin_dirs.append(str(_bin_dir))

    if _bin_dirs:
        os.environ["PATH"] = os.pathsep.join(_bin_dirs) + os.pathsep + os.environ.get("PATH", "")




@dataclass
class Segment:
    start: float
    end: float
    text: str


@dataclass
class Transcript:
    language: str
    segments: List[Segment]

    @property
    def text(self) -> str:
        return " ".join(s.text.strip() for s in self.segments)

    def as_timestamped_text(self) -> str:
        def fmt(t: float) -> str:
            m, s = divmod(int(t), 60)
            h, m = divmod(m, 60)
            return f"{h:02d}:{m:02d}:{s:02d}"

        return "\n".join(f"[{fmt(s.start)}] {s.text.strip()}" for s in self.segments)


_model_cache: dict[tuple[str, str], WhisperModel] = {}


def _get_model(model_size: str, device: str) -> WhisperModel:
    key = (model_size, device)
    if key not in _model_cache:
        from faster_whisper import WhisperModel
        compute_type = "float16" if device == "cuda" else "int8"
        _model_cache[key] = WhisperModel(model_size, device=device, compute_type=compute_type, download_root=os.environ.get("VIDBRIEF_MODEL_CACHE"))
    return _model_cache[key]


def transcribe(
    audio_path: Path,
    model_size: str = "medium",
    device: str = "cpu",
    language: Optional[str] = None,
    progress_cb: Optional[Callable[[str], None]] = None,
) -> Transcript:
    if progress_cb:
        progress_cb(f"Загрузка модели Whisper ({model_size}, {device})...")
    model = _get_model(model_size, device)

    if progress_cb:
        progress_cb("Распознавание речи...")
    segments_iter, info = model.transcribe(
        str(audio_path),
        language=language,
        vad_filter=True,
    )

    segments: List[Segment] = []
    for seg in segments_iter:
        segments.append(Segment(start=seg.start, end=seg.end, text=seg.text))
        if progress_cb and len(segments) % 20 == 0:
            progress_cb(f"Распознано сегментов: {len(segments)} (~{seg.end:.0f} сек)")

    if progress_cb:
        progress_cb(f"Транскрипция завершена: {len(segments)} сегментов, язык: {info.language}")

    return Transcript(language=info.language, segments=segments)
