import hashlib
import json
import re
from pathlib import Path
from uuid import uuid4

import anyio
import anyio.to_thread
from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Request
from fastapi.responses import FileResponse
from PIL import Image
from pypdf.errors import PyPdfError
from sqlalchemy.orm import Session

from app.authentication import get_current_user, require_project_membership
from app.config import get_settings
from app.database import get_db
from app.models import User
from app.schemas import AnalysisRequest
from app.services.media import MediaError, extract
from app.services.recordings import EXTENSIONS, mime_mismatch

router = APIRouter(prefix="/api/v1/projects/{project_id}/uploads")
slots = anyio.CapacityLimiter(4)
LIMIT = get_settings().upload_max_mib * 1024 * 1024
FORMATS = {"pdf", "png", "jpg", "jpeg", "webp"} | EXTENSIONS


def directory(project_id: str, upload_id: str) -> Path:
    if not re.fullmatch("[a-f0-9]{32}", upload_id):
        raise HTTPException(404, "Unknown upload.")
    return Path(get_settings().upload_root) / hashlib.sha256(project_id.encode()).hexdigest() / upload_id


def metadata(folder: Path) -> dict:
    try:
        return json.loads((folder / "status.json").read_text(encoding="utf8"))
    except FileNotFoundError:
        raise HTTPException(404, "Unknown upload.") from None


def save(folder: Path, data: dict):
    temp = folder / "status.tmp"
    temp.write_text(json.dumps(data), encoding="utf8")
    temp.replace(folder / "status.json")


async def process(folder: Path, data: dict):
    def progress(status: str):
        save(folder, {**data, "status": status})

    def run():
        progress("Decoding")
        parts = extract(folder / "original", data["format"], progress, data)
        if "media_type" in data and data.get("mime"):
            data["mime_mismatch"] = mime_mismatch(data["mime"], data["media_type"], data["container"])
        if not parts:
            raise MediaError("No readable text, speech or visual content found.")
        if sum(len(part["text"]) for part in parts) > 500000:
            raise MediaError("Split this file into smaller sections for review.")
        save(folder, {**data, "status": "ready", "parts": parts})

    try:
        await anyio.to_thread.run_sync(run, limiter=slots)
    except (ValueError, OSError, RuntimeError, TypeError, KeyError, IndexError,
            ArithmeticError, PyPdfError, Image.DecompressionBombError) as error:
        message = "Invalid or unsupported media. Check the file and retry."
        if isinstance(error, MediaError):
            message = str(error)
        save(folder, {**data, "status": "failed", "error": message})


@router.post("", status_code=202)
async def upload(project_id: str, filename: str, request: Request, background: BackgroundTasks,
                 user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    require_project_membership(db, project_id, user, write=True)
    db.commit()
    extension = Path(filename).suffix.lower()[1:]
    if extension not in FORMATS or len(filename) > 255 or re.search(r"[\\/\x00-\x1f]", filename):
        raise HTTPException(415, "Unsupported file format or invalid filename. Check the extension.")
    identifier = uuid4().hex
    folder = directory(project_id, identifier)
    await anyio.to_thread.run_sync(lambda: folder.mkdir(parents=True, mode=0o700))
    original = folder / "original"
    digest = hashlib.sha256()
    size = 0
    try:
        async with await anyio.open_file(original, "xb") as output:
            async for chunk in request.stream():
                size += len(chunk)
                if size > LIMIT:
                    raise HTTPException(413, f"Maximum upload size is {LIMIT // 1048576} MiB.")
                digest.update(chunk)
                await output.write(chunk)
        if not size:
            raise HTTPException(422, "Empty recording or file. Choose a non-empty file.")
    except BaseException:
        original.unlink(missing_ok=True)
        folder.rmdir()
        raise
    mime = request.headers.get("content-type", "").split(";")[0].strip().lower()
    data = {"id": identifier, "filename": filename, "format": extension, "size": size,
            "mime": mime[:100] if re.fullmatch(r"[a-z0-9.+-]+/[a-z0-9.+-]+", mime) else "",
            "sha256": digest.hexdigest(), "status": "Queued"}
    save(folder, data)
    background.add_task(process, folder, data)
    return data


@router.get("/{upload_id}")
def status(project_id: str, upload_id: str, user: User = Depends(get_current_user),
           db: Session = Depends(get_db)):
    require_project_membership(db, project_id, user, write=True)
    return metadata(directory(project_id, upload_id))


@router.get("/{upload_id}/preview")
def preview(project_id: str, upload_id: str, user: User = Depends(get_current_user),
            db: Session = Depends(get_db)):
    require_project_membership(db, project_id, user, write=True)
    folder = directory(project_id, upload_id)
    if not metadata(folder).get("preview"):
        raise HTTPException(404, "Audio preview unavailable.")
    return FileResponse(folder / "preview.wav", media_type="audio/wav",
                        headers={"Cache-Control": "no-store"})


@router.get("/{upload_id}/original")
def download(project_id: str, upload_id: str, user: User = Depends(get_current_user),
             db: Session = Depends(get_db)):
    require_project_membership(db, project_id, user, write=True)
    folder = directory(project_id, upload_id)
    return FileResponse(folder / "original", filename=metadata(folder)["filename"],
                        media_type="application/octet-stream", headers={"Cache-Control": "no-store"})


def normalize_input(project_id: str, body: AnalysisRequest):
    text = body.source_text
    refs = []
    uploads = {}
    positions = {text.strip(): text.find(text.strip())}
    for excerpt in body.excerpts:
        identifier = excerpt.upload_id
        if identifier not in uploads:
            if len(uploads) >= 10:
                raise HTTPException(422, "Select at most 10 files per analysis.")
            uploads[identifier] = metadata(directory(project_id, identifier))
        data = uploads[identifier]
        if excerpt.index >= len(data.get("parts", [])):
            raise HTTPException(422, "Excerpt unavailable.")
        part = data["parts"][excerpt.index]
        if part["kind"] == "interpretation":
            raise HTTPException(422, "AI observations cannot be used as direct evidence.")
        if part.get("uncertain") and not excerpt.verified:
            raise HTTPException(422, "Verify uncertain speech before submitting it.")
        value = excerpt.text.strip()
        if not value or "\x00" in value:
            raise HTTPException(422, "Invalid excerpt.")
        if value not in positions:
            if text:
                text += "\n\n"
            positions[value] = len(text)
            text += value
            if len(text) > 30000:
                raise HTTPException(422, "Select fewer excerpts. Analysis accepts 30,000 characters.")
        start = positions[value]
        keys = ("filename", "format", "sha256", "codec", "container", "sample_rate",
                "channels", "mime", "duration_s", "media_type")
        refs.append({**{key: data[key] for key in keys if key in data},
                     "verified": excerpt.verified,
                     **{key: item for key, item in part.items() if key != "text"},
                     "upload_id": identifier, "index": excerpt.index, "edited": value != part["text"],
                     "start": start, "end": start + len(value)})
    if len(text.strip()) < 20:
        raise HTTPException(422, "Review at least 20 characters before analysis.")
    return text, refs
