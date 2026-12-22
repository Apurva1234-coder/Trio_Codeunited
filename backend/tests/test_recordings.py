import io
import math
import wave
from array import array

import av
import pytest

from app.services import media, recordings

CASES = [
    ("mp3", "mp3", "libmp3lame"),
    ("wav", "wav", "pcm_s16le"),
    ("wave", "wav", "pcm_s24le"),
    ("m4a", "ipod", "aac"),
    ("m4b", "ipod", "alac"),
    ("aac", "adts", "aac"),
    ("adts", "adts", "aac"),
    ("ogg", "ogg", "libopus"),
    ("oga", "ogg", "vorbis"),
    ("opus", "ogg", "libopus"),
    ("amr", "amr", "amrnb"),
    ("awb", "amr", "amrwb"),
    ("flac", "flac", "flac"),
    ("wma", "asf", "wmav2"),
    ("aiff", "aiff", "pcm_s16be"),
    ("aif", "aiff", "pcm_s16be"),
    ("aifc", "aiff", "pcm_s16le"),
    ("3gp", "3gp", "aac"),
    ("3g2", "3g2", "aac"),
    ("3ga", "3gp", "aac"),
    ("webm", "webm", "libopus"),
    ("weba", "webm", "libopus"),
    ("mp4", "mp4", "aac"),
    ("mov", "mov", "aac"),
    ("caf", "caf", "pcm_s16le"),
    ("mka", "matroska", "libopus"),
    ("mkv", "matroska", "aac"),
    ("au", "au", "pcm_s16be"),
    ("snd", "au", "pcm_mulaw"),
    ("wv", "wv", "wavpack"),
    ("ac3", "ac3", "ac3"),
    ("eac3", "eac3", "eac3"),
    ("mp2", "mp2", "mp2"),
    ("tta", "tta", "tta"),
    ("wma", "asf", "wmav1"),
    ("mp4", "mp4", "alac"),
    ("wav", "wav", "pcm_f32le"),
]


def recording(mux, codec, rate=48000, channels=1):
    if mux == "amr":
        if codec == "amrnb":
            return b"#!AMR\n" + (b"\x3c" + bytes(31)) * 50
        return b"#!AMR-WB\n" + (b"\x04" + bytes(17)) * 50
    buffer = io.BytesIO()
    with av.open(buffer, "w", format=mux) as output:
        stream = output.add_stream(codec, rate=rate)
        stream.layout = "stereo" if channels == 2 else "mono"
        if codec.startswith("wma"):
            stream.bit_rate = 64000
        if codec == "vorbis":
            stream.codec_context.options = {"strict": "experimental"}
        frame = av.AudioFrame(format="s16", layout=stream.layout.name, samples=rate)
        frame.sample_rate = rate
        samples = array("h", (int(16000 * math.sin(2 * math.pi * 440 * (index // channels) / rate))
                              for index in range(rate * channels)))
        frame.planes[0].update(samples.tobytes())
        output.mux(stream.encode(frame))
        output.mux(stream.encode())
    return buffer.getvalue()


def test_all_extensions_covered():
    assert {row[0] for row in CASES} == recordings.EXTENSIONS


@pytest.mark.parametrize(("extension", "mux", "codec"), CASES)
def test_encoded_audio(tmp_path, monkeypatch, extension, mux, codec):
    def transcribe(payload, mime, instruction, schema):
        assert mime == "audio/wav"
        with wave.open(io.BytesIO(payload)) as decoded:
            assert decoded.getframerate() == 16000
            assert decoded.getnchannels() == 1
            assert decoded.getsampwidth() == 2
            assert 14000 < decoded.getnframes() < 19000
        return schema(segments=[{"start": 0.1, "end": 0.9, "speaker": "Speaker 1",
                                 "text": "कल ₹500 देणे आहे", "uncertain": True}])

    monkeypatch.setattr(media.provider, "extract_media", transcribe)
    path = tmp_path / "original"
    rate = 44100 if extension in {"wma", "wav", "m4a"} else 48000
    data = recording(mux, codec, rate, 2 if codec in {"vorbis", "wmav1", "wmav2", "aac"} else 1)
    if extension == "ogg":
        with av.open(io.BytesIO(data)) as encoded:
            assert len({packet.size for packet in encoded.demux(audio=0) if packet.size}) > 1
    path.write_bytes(data)
    details = {}
    result = media.extract(path, extension, str, details)
    assert path.read_bytes() == data
    assert details["media_type"] == "audio" and details["codec"]
    assert details["preview"] and (tmp_path / "preview.wav").read_bytes().startswith(b"RIFF")
    assert result[0]["speaker"] == "Speaker 1" and result[0]["uncertain"]
    assert result[0]["text"] == "कल ₹500 देणे आहे"
    assert result[0]["end_s"] > result[0]["start_s"]


@pytest.mark.parametrize(("extension", "data"), [
    ("ogg", b"OggS\x00broken"), ("mp3", b"garbage"), ("wav", b"MZ" + bytes(200)),
    ("ogg", b"#EXTM3U\nhttps://example.invalid/file.wav"),
    ("mp3", recording("wav", "pcm_s16le")),
], ids=["truncated", "garbage", "executable", "playlist", "mislabeled"])
def test_invalid_recording(tmp_path, monkeypatch, extension, data):
    monkeypatch.setattr(media.provider, "extract_media", lambda *_args: pytest.fail("Unexpected AI"))
    path = tmp_path / "original"
    path.write_bytes(data)
    with pytest.raises(media.MediaError):
        media.extract(path, extension, str)


def test_empty_recording_and_transcription_failure(monkeypatch):
    def malformed(*_args):
        raise ValueError("private")

    monkeypatch.setattr(media.provider, "extract_media", malformed)
    with pytest.raises(media.MediaError, match="transcription failed"):
        media.transcribe(bytes(32000), 0)
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as output:
        output.setparams((1, 2, 16000, 0, "NONE", "NONE"))
    with (
        av.open(io.BytesIO(buffer.getvalue())) as audio,
        pytest.raises(media.MediaError, match="Empty recording"),
    ):
        recordings.normalize(audio, audio.streams.audio[0], io.BytesIO(), {})


def test_no_audio_stream(tmp_path):
    path = tmp_path / "original"
    with av.open(str(path), mode="w", format="mp4") as output:
        stream = output.add_stream("mpeg4", rate=1)
        stream.width = stream.height = 64
        output.mux(stream.encode(av.VideoFrame(64, 64)))
        output.mux(stream.encode())
    with pytest.raises(media.MediaError, match="no audio stream"):
        media.extract(path, "m4a", str)


def test_duration_before_provider(tmp_path, monkeypatch):
    monkeypatch.setattr(media.provider, "extract_media", lambda *_args: pytest.fail("Unexpected AI"))
    monkeypatch.setattr(recordings.get_settings(), "recording_max_seconds", 1)
    path = tmp_path / "original"
    with wave.open(str(path), "wb") as output:
        output.setparams((1, 2, 8000, 0, "NONE", "NONE"))
        output.writeframes(bytes(32000))
    with pytest.raises(media.MediaError, match="duration"):
        media.extract(path, "wav", str)


def test_audio_errors(monkeypatch):
    def unavailable(*_args):
        raise media.APIError(503, {"error": {"message": "private"}})

    monkeypatch.setattr(media.provider, "extract_media", unavailable)
    with pytest.raises(media.MediaError, match="temporarily unavailable"):
        media.transcribe(bytes(32000), 0)
    with pytest.raises(media.MediaError, match="Unsupported audio codec"):
        recordings.normalize(None, type("Stream", (), {"codec_context": None})(), None, {})
