"""Provision the official, immutable IndicTrans2 distilled checkpoints locally.

Use HF_TOKEN in the process environment, or first run `hf auth login` in the
same user account. The credential is never written to the repository or output.
"""

from __future__ import annotations

import json
import os
from pathlib import Path

from huggingface_hub import get_token, snapshot_download
from huggingface_hub.errors import GatedRepoError, HfHubHTTPError

CHECKPOINTS = {
    "en_indic": (
        "ai4bharat/indictrans2-en-indic-dist-200M",
        "2cfd0a20057756d756bf3e53528f492afc52f91a",
    ),
    "indic_en": (
        "ai4bharat/indictrans2-indic-en-dist-200M",
        "d66a2122ad6d28184f3dc3797b652bd80ae3f65f",
    ),
}

# The official snapshots publish the same parameters as both SafeTensors and
# PyTorch pickle files. Transformers prefers SafeTensors, so do not download the
# duplicate .bin files (they add nearly 2 GB across these two checkpoints).
MODEL_FILES = [
    "*.json",
    "*.py",
    "*.safetensors",
    "model.SRC",
    "model.TGT",
    "README.md",
    "LICENSE",
    ".gitattributes",
]


def tree_bytes(directory: Path) -> int:
    return sum(path.stat().st_size for path in directory.rglob("*") if path.is_file())


def main() -> None:
    token = os.environ.get("HF_TOKEN") or get_token()
    if not token:
        raise SystemExit(
            "Hugging Face authentication is required. Accept access to both official "
            "model repos, then set HF_TOKEN or run `hf auth login`."
        )

    cache_root = Path(
        os.environ.get(
            "BRIEFREADY_TRANSLATION_MODEL_DIR",
            Path.home() / ".cache/briefready/indictrans2",
        )
    ).expanduser()
    result: dict[str, dict[str, str | int]] = {}
    for name, (repo_id, revision) in CHECKPOINTS.items():
        destination = cache_root / f"{name}-{revision[:12]}"
        try:
            path = Path(
                snapshot_download(
                    repo_id=repo_id,
                    revision=revision,
                    token=token,
                    local_dir=destination,
                    allow_patterns=MODEL_FILES,
                )
            )
        except GatedRepoError as exc:
            raise SystemExit(
                f"Access to {repo_id} has not been granted to this Hugging Face account. "
                "Accept the model conditions, then rerun provisioning."
            ) from exc
        except HfHubHTTPError as exc:
            raise SystemExit(
                f"Could not provision {repo_id} at pinned revision {revision}; "
                f"Hugging Face returned HTTP {exc.response.status_code}."
            ) from exc
        result[name] = {
            "repo_id": repo_id,
            "revision": revision,
            "path": str(path.resolve()),
            "storage_bytes": tree_bytes(path),
        }

    print(json.dumps(result, indent=2))
    print(
        "Model version: "
        + ";".join(f"{name}={revision}" for name, (_, revision) in CHECKPOINTS.items())
    )


if __name__ == "__main__":
    main()
