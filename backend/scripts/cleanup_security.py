"""Maintenance for expired security records and abandoned uploads. Dry run by default."""
import argparse
import json
import re
from datetime import UTC, datetime, timedelta
from pathlib import Path

from sqlalchemy import delete, select
from vercel import blob

from app.config import get_settings
from app.database import SessionLocal
from app.models import ProcessingLease, SecurityCounter, UploadArtifact


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    now = datetime.now(UTC)
    cutoff = now - timedelta(hours=24)
    with SessionLocal.begin() as db:
        expired = sum(len(db.scalars(select(model).where(model.expires_at < now)).all())
                      for model in (SecurityCounter, ProcessingLease))
        print(f"Expired counters and leases: {expired}")
        if args.apply:
            for model in (SecurityCounter, ProcessingLease):
                db.execute(delete(model).where(model.expires_at < now))
        uploads = db.scalars(select(UploadArtifact).where(UploadArtifact.created_at < cutoff)).all()
        for item in uploads:
            details = item.details or {}
            if details.get("status") not in {"Uploading", "failed"}:
                continue
            extension = details.get("format", "")
            path = f"briefready/{item.project_id}/{item.id}/original.{extension}"
            if (not re.fullmatch(r"[a-z0-9]+", extension) or details.get("blob_path") != path
                    or not re.fullmatch(r"[a-f0-9-]+", item.project_id)
                    or not re.fullmatch(r"[a-f0-9]{32}", item.id)):
                continue
            print(f"Abandoned upload: {item.id}")
            if args.apply:
                try:
                    blob.delete_blob(path)
                except blob.BlobNotFoundError:
                    pass
                db.delete(item)
    root = Path(get_settings().upload_root).resolve()
    if root.exists():
        for status in root.glob("*/*/status.json"):
            if status.is_symlink() or not status.resolve().is_relative_to(root):
                continue
            if datetime.fromtimestamp(status.stat().st_mtime, UTC) >= cutoff:
                continue
            try:
                data = json.loads(status.read_text(encoding="utf-8"))
            except (ValueError, OSError):
                continue
            if data.get("status") != "failed":
                continue
            print(f"Failed local upload: {status.parent.name}")
            if args.apply:
                for name in ("original", "preview.wav", "status.json", "status.tmp"):
                    (status.parent / name).unlink(missing_ok=True)
                if not any(status.parent.iterdir()):
                    status.parent.rmdir()


if __name__ == "__main__":
    main()
