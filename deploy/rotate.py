"""Run under release.lock after publishing a verified backup."""
import hashlib
import re
import shutil
from pathlib import Path

FILES = ("db.dump", "media.tar.gz")
NAME = re.compile(r"[0-9]{8}T[0-9]{6}Z-[0-9a-f]{40}")


def verified(folder):
    entries = list(folder.iterdir())
    if {p.name for p in entries} != {*FILES, "SHA256SUMS"}:
        return False
    if any(p.is_symlink() or not p.is_file() or not p.stat().st_size for p in entries):
        return False
    manifest = b""
    for name in FILES:
        digest = hashlib.sha256()
        with (folder / name).open("rb") as stream:
            for chunk in iter(lambda: stream.read(1024 * 1024), b""):
                digest.update(chunk)
        manifest += f"{digest.hexdigest()}  {name}\n".encode()
    return manifest == (folder / "SHA256SUMS").read_bytes()


def rotate(new):
    if new.is_symlink() or not NAME.fullmatch(new.name) or not verified(new):
        raise ValueError("New backup failed verification")
    valid = []
    for folder in sorted(new.parent.iterdir(), reverse=True):
        if folder.is_symlink() or not NAME.fullmatch(folder.name) or not folder.is_dir():
            continue
        if folder == new or verified(folder):
            valid.append(folder)
        else:
            print(f"Skipped unverified backup {folder.name}")
    keep = set(valid[:3]) | {new}
    days = set()
    for folder in valid:
        day = folder.name[:8]
        if day not in days and len(days) < 7:
            keep.add(folder)
            days.add(day)
    for folder in valid:
        if folder not in keep:
            shutil.rmtree(folder)
            print(f"Expired backup {folder.name}")


if __name__ == "__main__":
    import sys

    rotate(Path(sys.argv[1]))
