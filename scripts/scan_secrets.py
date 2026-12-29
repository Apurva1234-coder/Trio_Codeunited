"""Report credential-shaped values by location only. Run from the repository root."""
import argparse
import re
import subprocess
from pathlib import Path
from urllib.parse import urlsplit

PATTERNS = {
    "google-key": re.compile(r"AIza[0-9A-Za-z_-]{30,}|AQ\.[0-9A-Za-z_-]{30,}"),
    "github-token": re.compile(r"gh[pousr]_[A-Za-z0-9]{30,}|github_pat_[A-Za-z0-9_]{40,}"),
    "blob-token": re.compile(r"vercel_blob_rw_[A-Za-z0-9_=-]{20,}"),
    "database-url": re.compile(r"postgres(?:ql)?(?:\+psycopg)?://[^\s/:@]+:[^\s/@]+@[^/\s'\"\x60]+", re.IGNORECASE),
    "private-key": re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----"),
}


def matches(line):
    result = []
    for name, pattern in PATTERNS.items():
        for match in pattern.finditer(line):
            if name == "database-url":
                try:
                    url = urlsplit(match.group())
                    if url.hostname in {"localhost", "127.0.0.1"} and url.password in {
                        "briefready", "password", "postgres", "changeme"
                    }:
                        continue
                except ValueError:
                    pass
            result.append(name)
            break
    return result


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--history", action="store_true")
    args = parser.parse_args()
    found = set()
    files = subprocess.check_output(["git", "ls-files", "-z"]).decode().split("\0")
    for filename in files:
        path = Path(filename)
        if not filename or not path.is_file() or path.stat().st_size > 5_000_000:
            continue
        for line_no, line in enumerate(path.read_text(encoding="utf-8", errors="replace").splitlines(), 1):
            for kind in matches(line):
                found.add(f"working tree {filename}:{line_no} ({kind})")
    if args.history:
        process = subprocess.Popen(["git", "log", "--all", "--format=commit:%H", "-p", "--no-ext-diff",
                                    "--no-renames"], stdout=subprocess.PIPE, text=True, errors="replace")
        commit, filename = "", ""
        for line in process.stdout:
            if line.startswith("commit:"):
                commit = line.strip()[7:19]
            elif line.startswith("+++ b/"):
                filename = line.strip()[6:]
            elif line.startswith("+") and not line.startswith("+++"):
                for kind in matches(line[1:]):
                    found.add(f"history {commit} {filename} ({kind})")
        if process.wait():
            raise SystemExit("Git history scan failed.")
    for item in sorted(found):
        print(item)
    print(f"Credential candidates: {len(found)}")
    raise SystemExit(bool(found))


if __name__ == "__main__":
    main()
