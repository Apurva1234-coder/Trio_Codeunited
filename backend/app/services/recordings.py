import wave
from contextlib import contextmanager
from io import BytesIO
from pathlib import Path
from typing import BinaryIO

import av

from app.config import get_settings


class MediaError(ValueError):
    pass


RATE = 16000
CHUNK_BYTES = 60 * RATE * 2
FAMILIES = {
    "ogg": {"ogg", "oga", "opus"},
    "mov": {"m4a", "m4b", "mp4", "mov", "3gp", "3g2", "3ga"},
    "matroska": {"webm", "mka", "weba", "mkv"},
    "wav": {"wav", "wave"},
    "mp3": {"mp3", "mp2"},
    "aac": {"aac", "adts"},
    "amr": {"amr", "awb"},
    "flac": {"flac"},
    "asf": {"wma"},
    "aiff": {"aiff", "aif", "aifc"},
    "caf": {"caf"},
    "au": {"au", "snd"},
    "wv": {"wv"},
    "ac3": {"ac3"},
    "eac3": {"eac3"},
    "tta": {"tta"},
}
EXTENSIONS = set().union(*FAMILIES.values())
MIME_CONTAINERS = {
    "audio/ogg": "ogg", "application/ogg": "ogg", "audio/opus": "ogg",
    "audio/mpeg": "mp3", "audio/mp3": "mp3", "audio/mp4": "mov", "audio/x-m4a": "mov",
    "audio/wav": "wav", "audio/x-wav": "wav", "audio/flac": "flac", "audio/aac": "aac",
    "audio/webm": "matroska", "audio/x-matroska": "matroska", "audio/3gpp": "mov",
    "audio/amr": "amr", "audio/amr-wb": "amr", "audio/x-ms-wma": "asf",
    "audio/aiff": "aiff", "audio/x-aiff": "aiff", "audio/basic": "au",
}
VIDEO = {"mp4", "mov", "3gp", "3g2", "webm", "mkv"}
OPTIONS = {
    "format_whitelist": ",".join([*FAMILIES, "webm", "mp4", "m4a", "3gp", "3g2", "mj2"]),
    "protocol_whitelist": "none",
    "enable_drefs": "0",
    "use_absolute_path": "0",
    "err_detect": "explode",
}


def mime_mismatch(mime: str, media_type: str, family: str) -> bool:
    if mime in {"", "application/octet-stream", "binary/octet-stream"}:
        return False
    expected = MIME_CONTAINERS.get(mime)
    if expected:
        return expected != family or media_type != "audio"
    return not mime.startswith(media_type + "/")


@contextmanager
def open_recording(path: Path, extension: str):
    try:
        with path.open("rb") as source, av.open(source, options=OPTIONS) as container:
            formats = container.format.name.split(",")
            family = next((name for name in formats if name in FAMILIES), None)
            if not family or extension not in FAMILIES[family]:
                raise MediaError("Recording container does not match its file extension.")
            if extension in {"amr", "awb"}:
                with path.open("rb") as header:
                    signature = header.read(9)
                if not signature.startswith((b"#!AMR\n", b"#!AMR-WB\n")):
                    raise MediaError("Corrupted AMR recording header.")
            validate_duration((container.duration or 0) / av.time_base)
            yield container, family
    except av.error.DecoderNotFoundError:
        raise MediaError("Unsupported recording codec. Export as PCM WAV or MP3.") from None
    except av.error.InvalidDataError:
        raise MediaError("Corrupted or unsupported recording. Check the original file.") from None
    except av.error.FFmpegError:
        raise MediaError("Media decoding failed. Check the recording format and codec.") from None


def validate_duration(seconds: float):
    limit = get_settings().recording_max_seconds
    if seconds > limit:
        raise MediaError(f"Recording duration exceeds {limit} seconds. Split the recording.")


def video_track(container):
    return next((stream for stream in container.streams.video
                 if not stream.disposition & av.stream.Disposition.attached_pic), None)


def normalize(container, stream, output: BinaryIO, metadata: dict) -> float:
    context = stream.codec_context
    if not context or not context.codec or not context.codec.is_decoder:
        raise MediaError("Unsupported audio codec. Export as PCM WAV or MP3.")
    if stream.duration is not None and stream.time_base:
        validate_duration(float(stream.duration * stream.time_base))
    converter = av.AudioResampler(format="s16", layout="mono", rate=RATE)
    offset = None
    origin = (container.start_time or 0) / av.time_base

    def write_samples(frame):
        for converted in converter.resample(frame):
            validate_duration((output.tell() / 2 + converted.samples) / RATE)
            output.write(bytes(converted.planes[0])[:converted.samples * 2])

    for frame in container.decode(stream):
        if frame.is_corrupt:
            raise MediaError("Corrupted audio frame. Check the original recording.")
        if not 0 < frame.sample_rate <= 192000 or not 1 <= len(frame.layout.channels) <= 8:
            raise MediaError("Unsupported audio sample rate or channel count.")
        if offset is None:
            offset = max(0, (frame.time or 0) - origin)
            metadata.update(codec=context.codec.name, sample_rate=frame.sample_rate,
                            channels=len(frame.layout.channels))
        try:
            write_samples(frame)
        except MediaError:
            raise
        except ValueError:
            raise MediaError("Audio decoding failed during sample conversion.") from None
    if offset is None:
        raise MediaError("Empty recording. No audio samples were decoded.")
    write_samples(None)
    metadata["duration_s"] = round(output.tell() / (RATE * 2), 3)
    output.seek(0)
    return offset


def wav_bytes(samples: bytes) -> bytes:
    output = BytesIO()
    with wave.open(output, "wb") as audio:
        audio.setparams((1, 2, RATE, 0, "NONE", "NONE"))
        audio.writeframes(samples)
    return output.getvalue()
