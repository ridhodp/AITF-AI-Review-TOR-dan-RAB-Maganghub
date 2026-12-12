"""Klien VLM untuk deskripsi gambar TOR: gangguan server tidak membuat setiap gambar menunggu."""
import httpx
import pytest
from PIL import Image

from app.services.ingestion_tor_rab.vlm import RemoteFigureVLM

URL = "https://vlm.example.test/v1/chat/completions"


def vlm(respond):
    requests = []

    def handler(request):
        requests.append(request)
        return respond(request)

    client = httpx.Client(transport=httpx.MockTransport(handler))
    return RemoteFigureVLM(client, URL, "Qwen3VL", "Deskripsikan."), requests


def image():
    return Image.new("RGB", (40, 20), "white")


def test_a_server_error_stops_the_remaining_figures_without_asking_again():
    client, requests = vlm(lambda request: httpx.Response(503))

    with pytest.raises(RuntimeError, match="HTTP 503"):
        client.describe(image())
    with pytest.raises(RuntimeError, match="HTTP 503"):
        client.describe(image())

    assert len(requests) == 1


def test_a_rejected_figure_does_not_stop_the_others():
    answers = iter([httpx.Response(400), httpx.Response(200, json={"choices": [{"message": {"content": "DESKRIPSI: Bagan alur."}}]})])
    client, requests = vlm(lambda request: next(answers))

    with pytest.raises(RuntimeError, match="HTTP 400"):
        client.describe(image())

    assert client.describe(image()) == "DESKRIPSI: Bagan alur."
    assert len(requests) == 2
