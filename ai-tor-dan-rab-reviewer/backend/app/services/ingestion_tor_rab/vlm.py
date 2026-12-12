"""Klien deskripsi gambar TOR untuk server chat completions kompatibel OpenAI."""

from __future__ import annotations

import base64
import io

import httpx
from PIL import Image

from app.services.llm.client import strip_thinking

MAX_IMAGE_PIXELS = 1_000_000
MAX_DESCRIPTION_TOKENS = 400


class RemoteFigureVLM:
    """Adapter ``describe(image)`` yang dipakai ekstraktor Tim A."""

    def __init__(self, client: httpx.Client, endpoint_url: str, model_id: str, prompt: str):
        self._client = client
        self._endpoint_url = endpoint_url
        self._prompt = prompt
        self.model_id = model_id
        self._unavailable: str | None = None

    def describe(self, image: Image.Image) -> str:
        if self._unavailable:
            raise RuntimeError(self._unavailable)

        image = image.convert("RGB")
        pixels = image.width * image.height
        if pixels > MAX_IMAGE_PIXELS:
            scale = (MAX_IMAGE_PIXELS / pixels) ** 0.5
            image = image.resize((max(1, int(image.width * scale)), max(1, int(image.height * scale))))
        with io.BytesIO() as output:
            image.save(output, format="PNG")
            encoded = base64.b64encode(output.getvalue()).decode("ascii")

        payload = {
            "model": self.model_id,
            "temperature": 0,
            "max_tokens": MAX_DESCRIPTION_TOKENS,
            "messages": [{"role": "user", "content": [
                {"type": "image_url", "image_url": {"url": f"data:image/png;base64,{encoded}"}},
                {"type": "text", "text": self._prompt},
            ]}],
        }
        try:
            response = self._client.post(self._endpoint_url, json=payload)
            response.raise_for_status()
        except httpx.RequestError as exc:
            # Satu gangguan jaringan cukup untuk run ini. Gambar lain tidak perlu menunggu timeout yang sama.
            self._unavailable = f"Endpoint VLM tidak dapat dihubungi ({type(exc).__name__})"
            raise RuntimeError(self._unavailable) from exc
        except httpx.HTTPStatusError as exc:
            message = f"Endpoint VLM mengembalikan HTTP {exc.response.status_code}"
            if exc.response.status_code >= 500:
                # Server VLM sedang bermasalah: gambar lain tidak perlu menunggu jawaban gagal yang sama.
                self._unavailable = message
            raise RuntimeError(message) from exc

        try:
            answer = response.json()["choices"][0]["message"]["content"]
        except (ValueError, KeyError, IndexError, TypeError) as exc:
            raise RuntimeError("Format jawaban VLM tidak valid") from exc
        description = strip_thinking(answer).strip() if isinstance(answer, str) else ""
        if not description:
            raise RuntimeError("VLM tidak mengembalikan deskripsi")
        return description
