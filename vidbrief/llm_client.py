"""Клиент для локального LM Studio сервера (OpenAI-совместимый API)."""
from __future__ import annotations

import json
from typing import Callable, List, Optional

import requests


class LMStudioClient:
    def __init__(self, base_url: str = "http://localhost:1234/v1", timeout: int = 600):
        self.base_url = base_url.rstrip("/")
        # timeout — таймаут ПАУЗЫ между токенами в стриме (сек), а не общей
        # длительности ответа: пока модель генерирует хоть что-то, соединение живо
        # сколько угодно долго, даже на медленных/тяжёлых моделях и длинных reduce-этапах.
        self.timeout = timeout

    def list_models(self) -> List[str]:
        resp = requests.get(f"{self.base_url}/models", timeout=10)
        resp.raise_for_status()
        data = resp.json()
        return [m["id"] for m in data.get("data", [])]

    def chat(
        self,
        model: str,
        system: str,
        user: str,
        temperature: float = 0.3,
        max_tokens: Optional[int] = None,
        on_chunk: Optional[Callable[[int], None]] = None,
    ) -> str:
        payload = {
            "model": model,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
            "temperature": temperature,
            "stream": True,
        }
        if max_tokens is not None:
            payload["max_tokens"] = max_tokens

        with requests.post(
            f"{self.base_url}/chat/completions",
            json=payload,
            timeout=self.timeout,
            stream=True,
        ) as resp:
            resp.raise_for_status()
            pieces: List[str] = []
            total_chars = 0
            # Важно: НЕ decode_unicode=True — requests декодирует каждый чанк
            # независимо, а граница HTTP-чанка может прийтись на середину
            # многобайтового UTF-8 символа (кириллица), что ломает JSON.
            # Поэтому читаем сырые байты и декодируем только целые строки.
            for raw_line in resp.iter_lines(decode_unicode=False):
                if not raw_line:
                    continue
                line = raw_line.decode("utf-8")
                if not line.startswith("data: "):
                    continue
                data = line[len("data: "):]
                if data.strip() == "[DONE]":
                    break
                choices = json.loads(data).get("choices", [])
                if not choices:
                    continue
                delta = choices[0].get("delta", {})
                content = delta.get("content")
                if content:
                    pieces.append(content)
                    total_chars += len(content)
                    if on_chunk:
                        on_chunk(total_chars)

        return "".join(pieces).strip()
