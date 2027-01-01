"""Parse uploads inside a bounded, isolated child process; never save raw bytes."""
import json
import os
import subprocess
import sys
from pathlib import Path

MAX_UPLOAD = 2 * 1024 * 1024
MAX_TEXT = 40_000
MAX_JOB_TEXT = 20_000
SUPPORTED = {".txt": "txt", ".pdf": "pdf", ".docx": "docx"}
EXTRACTOR = Path(__file__).with_name("extract_cli.py")


class DocumentError(ValueError):
    pass


def extract_upload(upload):
    suffix = Path(upload.name).suffix.lower()
    kind = SUPPORTED.get(suffix)
    if not kind:
        raise DocumentError("Only TXT, PDF, and DOCX files are supported.")
    if not 0 < upload.size <= MAX_UPLOAD:
        raise DocumentError("Upload must be between 1 byte and 2 MiB.")
    data = upload.read(MAX_UPLOAD + 1)
    if len(data) > MAX_UPLOAD:
        raise DocumentError("Upload exceeds 2 MiB.")
    try:
        # Do not inherit application credentials or broker/database secrets.
        env = {key: os.environ[key] for key in ("PATH", "SYSTEMROOT", "WINDIR", "LD_LIBRARY_PATH") if key in os.environ}
        env["PYTHONIOENCODING"] = "utf-8"
        process = subprocess.run(
            [sys.executable, "-I", str(EXTRACTOR), kind], input=data,
            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=8, env=env, check=False,
        )
        if process.returncode != 0 or len(process.stdout) > MAX_TEXT * 12 + 512:
            raise DocumentError("Document could not be processed safely.")
        payload = json.loads(process.stdout)
        text = payload.get("text")
        if not isinstance(text, str) or not text.strip() or len(text) > MAX_TEXT:
            raise DocumentError("Document has no usable text or exceeds the text limit.")
        return text
    except (OSError, subprocess.TimeoutExpired, ValueError) as exc:
        if isinstance(exc, DocumentError):
            raise
        raise DocumentError("Document could not be processed safely.") from None
