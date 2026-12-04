"""Stockfish for a host that does not have it installed (Vercel): the official Linux build, fetched once per
server start into /tmp and unpacked there. Set STOCKFISH_URL to use another build, or STOCKFISH_PATH to skip this."""
import os
import stat
import tarfile
import threading
import urllib.request

URL = os.environ.get("STOCKFISH_URL") or \
    "https://github.com/official-stockfish/Stockfish/releases/download/sf_19/stockfish-linux-x86-64-universal.tar.gz"
DEST = os.path.join(os.environ.get("TMPDIR") or "/tmp", "stockfish-bin", "stockfish")
LOCK = threading.Lock()


def ensure():
    with LOCK:
        if os.path.exists(DEST):
            return DEST
        os.makedirs(os.path.dirname(DEST), exist_ok=True)
        req = urllib.request.Request(URL, headers={"User-Agent": "double-exclam-trainer"})
        part = DEST + ".part"
        with urllib.request.urlopen(req, timeout=60) as r, tarfile.open(fileobj=r, mode="r|*") as tar:
            for m in tar:   # the engine is the one big file in the archive
                if m.isfile() and m.size > 5_000_000 and "stockfish" in os.path.basename(m.name).lower():
                    src = tar.extractfile(m)
                    with open(part, "wb") as f:
                        while True:
                            chunk = src.read(1 << 20)
                            if not chunk:
                                break
                            f.write(chunk)
                    break
            else:
                raise RuntimeError("no Stockfish binary found in " + URL)
        os.chmod(part, os.stat(part).st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
        os.replace(part, DEST)
        return DEST
