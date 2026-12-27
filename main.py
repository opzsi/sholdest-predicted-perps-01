"""Sandbox entrypoint: copy PREDICTED.json to /output. Live bot: python/main.py."""
import os, shutil
from pathlib import Path

def main():
    src = Path(os.environ.get("MAKEFUN_BOT_DIR", "/bot")) / "PREDICTED.json"
    dst_dir = Path(os.environ.get("MAKEFUN_OUTPUT_DIR", "/output"))
    dst_dir.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(src, dst_dir / "PREDICTED.json")
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
