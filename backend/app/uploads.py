import hashlib
import json
import os
import re
import tempfile
from pathlib import Path
from urllib.parse import quote
from uuid import uuid4

import anyio
import anyio.to_thread
import httpx
from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Request
from fastapi.responses import FileResponse, StreamingResponse
from PIL import Image
from pydantic import BaseModel, Field
from pypdf.errors import PyPdfError
from sqlalchemy import select
from sqlalchemy.orm import Session
from vercel import blob

from app.authentication import get_current_user, require_project_membership
from app.config import get_settings
from app.database import SessionLocal, get_db
from app.models import UploadArtifact, User
from app.schemas import AnalysisRequest
from app.security import acquire_upload_slot, release_lease, reserve_upload_bytes
from app.services.media import MediaError, extract
from app.services.recordings import EXTENSIONS, mime_mismatch

router = APIRouter(prefix="/api/v1/projects/{project_id}/uploads")
slots = anyio.CapacityLimiter(4)
LIMIT = get_settings().upload_max_mib * 1024 * 1024
FORMATS = {"pdf", "png", "jpg", "jpeg", "webp"} | EXTENSIONS


class BlobUploadRequest(BaseModel):
    id: str = Field(pattern=r"^[a-f0-9]{32}$")
    filename: str = Field(min_length=1, max_length=255)
    size: int = Field(gt=0, le=LIMIT)
    content_type: str = Field(default="", max_length=100)


class BlobUploadComplete(BaseModel):
    pathname: str = Field(min_length=1, max_length=500)


def durable_uploads_enabled() -> bool:
    return bool(os.environ.get("BLOB_STORE_ID"))


def validate_filename(filename: str) -> str:
    extension = Path(filename).suffix.lower()[1:]
    if extension not in FORMATS or len(filename) > 255 or re.search(r"[\\/\x00-\x1f]", filename):
        raise HTTPException(415, "Unsupported file format or invalid filename. Check the extension.")
    return extension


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


def persist_upload_state(project_id: str, upload_id: str, data: dict) -> None:
    with SessionLocal() as db:
        record = db.scalar(select(UploadArtifact).where(
            UploadArtifact.id == upload_id, UploadArtifact.project_id == project_id
        ))
        if record:
            record.details = dict(data)
            db.commit()


async def process_blob(project_id: str, upload_id: str) -> None:
    with SessionLocal() as db:
        record = db.scalar(select(UploadArtifact).where(
            UploadArtifact.id == upload_id, UploadArtifact.project_id == project_id
        ))
        if not record:
            return
        data = dict(record.details)
        if data.get("status") == "ready":
            return
        data["status"] = "Downloading"
        record.details = dict(data)
        db.commit()

    try:
        with tempfile.TemporaryDirectory(prefix="briefready-upload-") as temporary:
            original = Path(temporary) / "original"
            digest = hashlib.sha256()
            actual_size = 0
            async with blob.stream_blob(data["blob_path"], access="private") as download, \
                    await anyio.open_file(original, "wb") as output:
                async for chunk in download:
                    actual_size += len(chunk)
                    if actual_size > LIMIT:
                        raise MediaError("Maximum upload size exceeded.")
                    digest.update(chunk)
                    await output.write(chunk)
            if actual_size != data["size"]:
                raise MediaError("Uploaded file size did not match the authorized size.")
            data["sha256"] = digest.hexdigest()
            data["status"] = "Decoding"

            def run() -> list[dict]:
                parts = extract(original, data["format"], lambda _status: None, data)
                if "media_type" in data and data.get("mime"):
                    data["mime_mismatch"] = mime_mismatch(
                        data["mime"], data["media_type"], data["container"]
                    )
                if not parts:
                    raise MediaError("No readable text, speech or visual content found.")
                if sum(len(part["text"]) for part in parts) > 500000:
                    raise MediaError("Split this file into smaller sections for review.")
                return parts

            parts = await anyio.to_thread.run_sync(run, limiter=slots)
            preview = original.with_name("preview.wav")
            if preview.exists():
                preview_path = f"briefready/{project_id}/{upload_id}/preview.wav"
                await blob.put_blob(
                    preview_path,
                    preview.read_bytes(),
                    access="private",
                    content_type="audio/wav",
                )
                data["preview_path"] = preview_path
                data["preview"] = True
            data.update(status="ready", parts=parts)
    except (ValueError, OSError, RuntimeError, TypeError, KeyError, IndexError,
            ArithmeticError, PyPdfError, Image.DecompressionBombError) as error:
        data.update(status="failed", error=(str(error) if isinstance(error, MediaError)
                                             else "Invalid or unsupported media. Check the file and retry."))
    except (blob.BlobError, httpx.HTTPError):
        data.update(status="failed", error="Media processing could not finish. Retry the upload.")

    persist_upload_state(project_id, upload_id, data)


async def process_with_slot(function, lease, *args):
    try:
        await function(*args)
    finally:
        await anyio.to_thread.run_sync(release_lease, lease)


def stored_metadata(db: Session, project_id: str, upload_id: str) -> dict | None:
    record = db.scalar(select(UploadArtifact).where(
        UploadArtifact.id == upload_id, UploadArtifact.project_id == project_id
    ))
    return dict(record.details) if record else None


@router.post("/blob-authorize")
def authorize_blob_upload(project_id: str, body: BlobUploadRequest,
                          user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    require_project_membership(db, project_id, user, write=True)
    extension = validate_filename(body.filename)
    expected_path = f"briefready/{project_id}/{body.id}/original.{extension}"
    existing = db.get(UploadArtifact, body.id)
    if existing:
        if existing.project_id != project_id or existing.details.get("blob_path") != expected_path:
            raise HTTPException(409, "Upload identity is already in use.")
        if (existing.details.get("status") != "Uploading" or existing.details.get("size") != body.size
                or existing.details.get("filename") != body.filename):
            raise HTTPException(409, "This upload identity cannot be reused.")
        return {"pathname": expected_path, "max_bytes": body.size}
    reserve_upload_bytes(user.id, body.size)
    details = {
        "id": body.id,
        "filename": body.filename,
        "format": extension,
        "size": body.size,
        "mime": body.content_type if re.fullmatch(r"[a-z0-9.+-]+/[a-z0-9.+-]+", body.content_type) else "",
        "status": "Uploading",
        "blob_path": expected_path,
    }
    db.add(UploadArtifact(id=body.id, project_id=project_id, details=details))
    db.commit()
    return {"pathname": expected_path, "max_bytes": body.size}


@router.post("/{upload_id}/complete", status_code=202)
async def complete_blob_upload(project_id: str, upload_id: str, body: BlobUploadComplete,
                               background: BackgroundTasks,
                               user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    require_project_membership(db, project_id, user, write=True)
    data = stored_metadata(db, project_id, upload_id)
    if not data or body.pathname != data.get("blob_path"):
        raise HTTPException(404, "Unknown upload.")
    if data.get("status") in {"ready", "Queued", "Downloading", "Decoding"}:
        return data
    try:
        head = await blob.head_blob(body.pathname)
    except blob.BlobNotFoundError:
        raise HTTPException(404, "The uploaded file is not available in storage yet.") from None
    if head.pathname != body.pathname or head.size != data["size"]:
        raise HTTPException(422, "Stored upload does not match the authorized file.")
    lease = acquire_upload_slot(user.id)
    data["status"] = "Queued"
    record = db.get(UploadArtifact, upload_id)
    record.details = data
    try:
        db.commit()
    except Exception:
        release_lease(lease)
        raise
    background.add_task(process_with_slot, process_blob, lease, project_id, upload_id)
    return data


@router.post("", status_code=202)
async def upload(project_id: str, filename: str, request: Request, background: BackgroundTasks,
                 user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    require_project_membership(db, project_id, user, write=True)
    db.commit()
    extension = validate_filename(filename)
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
    try:
        reserve_upload_bytes(user.id, size)
        lease = acquire_upload_slot(user.id)
    except BaseException:
        original.unlink(missing_ok=True)
        folder.rmdir()
        raise
    mime = request.headers.get("content-type", "").split(";")[0].strip().lower()
    data = {"id": identifier, "filename": filename, "format": extension, "size": size,
            "mime": mime[:100] if re.fullmatch(r"[a-z0-9.+-]+/[a-z0-9.+-]+", mime) else "",
            "sha256": digest.hexdigest(), "status": "Queued"}
    save(folder, data)
    background.add_task(process_with_slot, process, lease, folder, data)
    return data


@router.get("/{upload_id}")
def status(project_id: str, upload_id: str, user: User = Depends(get_current_user),
           db: Session = Depends(get_db)):
    require_project_membership(db, project_id, user, write=True)
    if stored := stored_metadata(db, project_id, upload_id):
        return stored
    return metadata(directory(project_id, upload_id))


@router.get("/{upload_id}/preview")
def preview(project_id: str, upload_id: str, user: User = Depends(get_current_user),
            db: Session = Depends(get_db)):
    require_project_membership(db, project_id, user, write=True)
    if stored := stored_metadata(db, project_id, upload_id):
        path = stored.get("preview_path")
        if not stored.get("preview") or not path:
            raise HTTPException(404, "Audio preview unavailable.")
        return _blob_response(path, "audio/wav", "preview.wav", inline=True)
    folder = directory(project_id, upload_id)
    if not metadata(folder).get("preview"):
        raise HTTPException(404, "Audio preview unavailable.")
    return FileResponse(folder / "preview.wav", media_type="audio/wav",
                        headers={"Cache-Control": "no-store"})


@router.get("/{upload_id}/original")
def download(project_id: str, upload_id: str, user: User = Depends(get_current_user),
             db: Session = Depends(get_db)):
    require_project_membership(db, project_id, user, write=True)
    if stored := stored_metadata(db, project_id, upload_id):
        return _blob_response(stored["blob_path"], "application/octet-stream", stored["filename"])
    folder = directory(project_id, upload_id)
    return FileResponse(folder / "original", filename=metadata(folder)["filename"],
                        media_type="application/octet-stream", headers={"Cache-Control": "no-store"})


def _blob_response(pathname: str, media_type: str, filename: str, inline: bool = False):
    async def chunks():
        async with blob.stream_blob(pathname, access="private") as download:
            async for chunk in download:
                yield chunk
    return StreamingResponse(chunks(), media_type=media_type, headers={
        "Cache-Control": "private, no-store",
        "Content-Disposition": f"{'inline' if inline else 'attachment'}; filename*=UTF-8''{quote(filename, safe='')}",
        "X-Content-Type-Options": "nosniff",
    })


def normalize_input(project_id: str, body: AnalysisRequest, db: Session | None = None):
    text = body.source_text
    refs = []
    uploads = {}
    positions = {text.strip(): text.find(text.strip())}
    for excerpt in body.excerpts:
        identifier = excerpt.upload_id
        if identifier not in uploads:
            if len(uploads) >= 10:
                raise HTTPException(422, "Select at most 10 files per analysis.")
            uploads[identifier] = (stored_metadata(db, project_id, identifier)
                                   if db else None) or metadata(directory(project_id, identifier))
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
