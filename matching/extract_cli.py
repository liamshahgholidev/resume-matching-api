"""Standalone parsing process. No application settings or database access."""
import io
import json
import sys
import zipfile

MAX_UPLOAD = 2 * 1024 * 1024
MAX_TEXT = 40_000
MAX_DOCX_EXPANDED = 12 * 1024 * 1024
MAX_DOCX_XML = 4 * 1024 * 1024
MAX_PAGES = 20


def limits():
    try:
        import resource
    except ImportError:  # Non-POSIX platforms still have the subprocess timeout.
        return
    resource.setrlimit(resource.RLIMIT_AS, (384 * 1024 * 1024, 384 * 1024 * 1024))
    resource.setrlimit(resource.RLIMIT_CPU, (5, 6))
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))


def txt(data):
    text = data.decode("utf-8-sig", errors="strict")
    if "\x00" in text or sum(ord(c) < 32 and c not in "\n\r\t" for c in text) > 0:
        raise ValueError("Invalid text file.")
    return text


def pdf(data):
    from pypdf import PdfReader

    if not data.startswith(b"%PDF-"):
        raise ValueError("Not a PDF.")
    reader = PdfReader(io.BytesIO(data), strict=True)
    if reader.is_encrypted or len(reader.pages) > MAX_PAGES:
        raise ValueError("Encrypted or oversized PDF.")
    parts = []
    length = 0
    for page in reader.pages:
        part = page.extract_text() or ""
        length += len(part)
        if length > MAX_TEXT:
            raise ValueError("Too much text.")
        parts.append(part)
    return "\n".join(parts)


def docx(data):
    from defusedxml.ElementTree import fromstring

    if not data.startswith(b"PK\x03\x04"):
        raise ValueError("Not a ZIP-based DOCX.")
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        entries = archive.infolist()
        names = [item.filename for item in entries]
        if len(entries) > 150 or len(names) != len(set(names)):
            raise ValueError("Too many or duplicate archive entries.")
        if sum(item.file_size for item in entries) > MAX_DOCX_EXPANDED:
            raise ValueError("Expanded archive exceeds limit.")
        if any(item.flag_bits & 1 or item.filename.lower().endswith("vbaproject.bin") for item in entries):
            raise ValueError("Encrypted or macro-enabled archive.")
        if "[Content_Types].xml" not in names:
            raise ValueError("Not a DOCX package.")
        info = archive.getinfo("word/document.xml")
        if info.file_size > MAX_DOCX_XML:
            raise ValueError("Document XML exceeds limit.")
        with archive.open(info) as fd:
            xml = fd.read(MAX_DOCX_XML + 1)
        if len(xml) > MAX_DOCX_XML:
            raise ValueError("Document XML exceeds limit.")
    node = fromstring(xml)
    ns = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
    if node.tag != ns + "document":
        raise ValueError("Invalid DOCX document.")
    parts = ["".join(t.text or "" for t in p.iter(ns + "t")) for p in node.iter(ns + "p")]
    return "\n".join(parts)


if __name__ == "__main__":
    try:
        limits()
        data = sys.stdin.buffer.read(MAX_UPLOAD + 1)
        if not 0 < len(data) <= MAX_UPLOAD:
            raise ValueError("Invalid upload size.")
        text = {"txt": txt, "pdf": pdf, "docx": docx}[sys.argv[1]](data)
        if not text.strip() or len(text) > MAX_TEXT:
            raise ValueError("Invalid text length.")
        print(json.dumps({"text": text}, ensure_ascii=True))
    except Exception:
        # Never print original document data, filenames, or parser exceptions.
        sys.exit(1)
