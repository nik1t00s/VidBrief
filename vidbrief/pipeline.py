"""Обработка длинных транскриптов: перевод и качественная выжимка (map-reduce)."""
from __future__ import annotations

from typing import Callable, List, Optional

from .llm_client import LMStudioClient

ProgressCb = Optional[Callable[[str], None]]


def _log(cb: ProgressCb, msg: str) -> None:
    if cb:
        cb(msg)


def _chunk_reporter(progress_cb: ProgressCb, label: str, step_chars: int = 300):
    """Троттлит колбэк стриминга: логирует не каждый токен, а раз в ~step_chars символов."""
    last = [0]

    def on_chunk(total_chars: int) -> None:
        if total_chars - last[0] >= step_chars:
            last[0] = total_chars
            _log(progress_cb, f"{label}: получено {total_chars} симв. ответа...")

    return on_chunk


def split_into_chunks(text: str, max_chars: int = 6000, overlap_chars: int = 400) -> List[str]:
    """Режет текст на куски по границам предложений, не превышая max_chars.

    overlap_chars — сколько символов с конца предыдущего куска повторить в начале
    следующего, чтобы фраза, попавшая точно на границу разбиения, не обрезалась
    и была видна модели целиком хотя бы в одном из кусков.
    """
    words = text.split()
    chunks: List[str] = []
    current: List[str] = []
    current_len = 0
    for w in words:
        current.append(w)
        current_len += len(w) + 1
        if current_len >= max_chars and w.endswith((".", "!", "?")):
            chunks.append(" ".join(current))
            current, current_len = [], 0
    if current:
        chunks.append(" ".join(current))
    chunks = chunks or [text]

    if overlap_chars <= 0 or len(chunks) <= 1:
        return chunks

    overlapped = [chunks[0]]
    for prev, curr in zip(chunks, chunks[1:]):
        tail = prev[-overlap_chars:]
        # не обрезаем слово посередине — откатываемся к первому пробелу
        space_idx = tail.find(" ")
        if space_idx != -1:
            tail = tail[space_idx + 1:]
        overlapped.append(f"{tail} {curr}" if tail else curr)
    return overlapped


def translate_text(
    client: LMStudioClient,
    model: str,
    text: str,
    target_lang: str = "русский",
    chunk_chars: int = 6000,
    overlap_chars: int = 400,
    progress_cb: ProgressCb = None,
) -> str:
    chunks = split_into_chunks(text, chunk_chars, overlap_chars)
    system = (
        f"Ты профессиональный переводчик. Переведи текст на {target_lang}, "
        "сохраняя смысл, стиль и разбиение на абзацы. Не добавляй ничего от себя, "
        "не пиши комментариев — только перевод."
    )
    results = []
    for i, chunk in enumerate(chunks, 1):
        _log(progress_cb, f"Перевод части {i}/{len(chunks)}...")
        on_chunk = _chunk_reporter(progress_cb, f"Перевод части {i}/{len(chunks)}")
        results.append(client.chat(model, system, chunk, temperature=0.2, on_chunk=on_chunk))
    return "\n\n".join(results)


def summarize_text(
    client: LMStudioClient,
    model: str,
    text: str,
    style: str = "подробная выжимка с ключевыми тезисами",
    chunk_chars: int = 6000,
    overlap_chars: int = 400,
    output_lang: str = "русский",
    progress_cb: ProgressCb = None,
) -> str:
    """Map-reduce суммаризация: сначала выжимка каждого куска, затем сведение в единый текст."""
    chunks = split_into_chunks(text, chunk_chars, overlap_chars)

    if len(chunks) == 1:
        _log(progress_cb, "Делаю выжимку (текст помещается за один проход)...")
        system = (
            f"Ты помощник, который делает {style} по расшифровке видео на {output_lang} языке. "
            "Структурируй ответ: краткое резюме (2-3 предложения), затем маркированный список "
            "ключевых тезисов, при необходимости — выводы. Не выдумывай факты, которых нет в тексте."
        )
        on_chunk = _chunk_reporter(progress_cb, "Выжимка")
        return client.chat(model, system, text, temperature=0.3, on_chunk=on_chunk)

    # Map: выжимка каждого куска
    partials = []
    map_system = (
        f"Это фрагмент расшифровки видео (часть {{i}} из {{n}}). Сделай сжатую выжимку ключевых "
        f"мыслей и фактов из этого фрагмента на {output_lang} языке, маркированным списком. "
        "Не добавляй вступлений вроде 'в этом фрагменте'."
    )
    for i, chunk in enumerate(chunks, 1):
        _log(progress_cb, f"Выжимка фрагмента {i}/{len(chunks)}...")
        sys_prompt = map_system.format(i=i, n=len(chunks))
        on_chunk = _chunk_reporter(progress_cb, f"Фрагмент {i}/{len(chunks)}")
        partials.append(client.chat(model, sys_prompt, chunk, temperature=0.3, on_chunk=on_chunk))

    # Reduce: сведение частичных выжимок в цельный текст
    _log(progress_cb, "Свожу фрагменты в единую выжимку...")
    combined = "\n\n".join(f"Часть {i+1}:\n{p}" for i, p in enumerate(partials))
    reduce_system = (
        f"Ниже — выжимки последовательных частей одного длинного видео. Составь из них единую "
        f"{style} на {output_lang} языке: краткое общее резюме (3-5 предложений), затем связный "
        "маркированный список ключевых тезисов по всему видео (убери повторы и противоречия, "
        "сохрани хронологию, если это важно), и при наличии — итоговые выводы/рекомендации."
    )
    on_chunk = _chunk_reporter(progress_cb, "Сведение в единую выжимку")
    return client.chat(
        model, reduce_system, combined, temperature=0.3, max_tokens=4000, on_chunk=on_chunk
    )
