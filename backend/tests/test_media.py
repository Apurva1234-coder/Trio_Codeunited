import av
import pytest
from PIL import Image
from pypdf import PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject

from app.services import media


@pytest.fixture(autouse=True)
def mock_provider(monkeypatch):
    def extract(payload, mime, instruction, schema):
        if mime == "audio/wav":
            assert payload.startswith(b"RIFF")
            return schema(segments=[{"start": 0, "end": 0.5, "text": "We need account access."}])
        assert payload.startswith((b"%PDF", b"\xff\xd8"))
        return schema(ocr="Log in", interpretation="An account screen.")

    monkeypatch.setattr(media.provider, "extract_media", extract)


@pytest.mark.parametrize("extension", ["png", "jpg", "jpeg", "webp"])
def test_image(tmp_path, extension):
    path = tmp_path / f"sample.{extension}"
    Image.new("RGB", (64, 64)).save(path)
    result = media.extract(path, extension, str)
    assert [part["kind"] for part in result] == ["ocr", "interpretation"]


def test_long_audio_timestamps(tmp_path, monkeypatch):
    import wave

    path = tmp_path / "clip.wav"
    with wave.open(str(path), "wb") as output:
        output.setparams((1, 2, 16000, 0, "NONE", "NONE"))
        output.writeframes(bytes(62 * 32000))
    parts = media.extract(path, "wav", str)
    assert parts[0]["start_s"] == 0
    assert 60 <= parts[1]["start_s"] < 61


def test_pdf(tmp_path):
    path = tmp_path / "sample.pdf"
    writer = PdfWriter()
    page = writer.add_blank_page(200, 200)
    content = DecodedStreamObject()
    font = DictionaryObject({
        NameObject("/Type"): NameObject("/Font"),
        NameObject("/Subtype"): NameObject("/Type1"),
        NameObject("/BaseFont"): NameObject("/Helvetica"),
    })
    page[NameObject("/Resources")] = DictionaryObject({
        NameObject("/Font"): DictionaryObject({NameObject("/F1"): font}),
    })
    content.set_data(b"BT /F1 12 Tf 10 100 Td (We need account access.) Tj ET")
    page[NameObject("/Contents")] = writer._add_object(content)
    scan = tmp_path / "scan.pdf"
    Image.new("RGB", (64, 64)).save(scan)
    writer.append(scan)
    writer.write(path)
    parts = media.extract(path, "pdf", str)
    assert [(part["kind"], part["page"]) for part in parts] == [
        ("pdf", 1), ("ocr", 2), ("interpretation", 2)
    ]


@pytest.mark.parametrize(("extension", "codec"), [
    ("wav", "pcm_s16le"), ("mp3", "libmp3lame"), ("m4a", "aac"),
    ("mp4", "mpeg4"), ("mov", "mpeg4"), ("webm", "libvpx"),
])
def test_recordings(tmp_path, extension, codec):
    path = tmp_path / f"sample.{extension}"
    video = extension in {"mp4", "mov", "webm"}
    audio = not video or extension == "mp4"
    with av.open(str(path), "w", format="ipod" if extension == "m4a" else None) as output:
        if video:
            pictures = output.add_stream(codec, rate=1)
            pictures.width = pictures.height = 64
        if audio:
            sound = output.add_stream("aac" if video else codec, rate=16000)
            sound.layout = "mono"
            frame = av.AudioFrame(format="s16", layout="mono", samples=16000)
            frame.sample_rate = 16000
            frame.planes[0].update(bytes(32000))
            output.mux(sound.encode(frame))
            output.mux(sound.encode())
        if video:
            for color in ("white", "white", "black"):
                image = Image.new("RGB", (64, 64), color)
                output.mux(pictures.encode(av.VideoFrame.from_image(image)))
            output.mux(pictures.encode())
    result = media.extract(path, extension, str)
    if audio:
        assert next(part for part in result if part["kind"] == "speech")["end_s"] == 0.5
    if video:
        assert [part["start_s"] for part in result if part["kind"] == "ocr"] == [0]
        assert any(part["kind"] == "speech" for part in result) == audio
