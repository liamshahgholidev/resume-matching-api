import io
import zipfile

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import SimpleTestCase
from pypdf import PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject

from matching.extraction import DocumentError, MAX_UPLOAD, extract_upload

NS = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"


def docx_bytes(text="Python Redis", xml=None, extra=None):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("[Content_Types].xml", "<Types/>")
        zf.writestr("word/document.xml", xml or f'<w:document xmlns:w="{NS}"><w:body><w:p><w:r><w:t>{text}</w:t></w:r></w:p></w:body></w:document>')
        if extra:
            for name, data in extra.items():
                zf.writestr(name, data)
    return buf.getvalue()


def pdf_bytes(text="Python Docker", encrypted=False, pages=1):
    writer = PdfWriter()
    for _ in range(pages):
        page = writer.add_blank_page(width=200, height=200)
        font = DictionaryObject({
            NameObject("/Type"): NameObject("/Font"),
            NameObject("/Subtype"): NameObject("/Type1"),
            NameObject("/BaseFont"): NameObject("/Helvetica"),
        })
        page[NameObject("/Resources")] = DictionaryObject({
            NameObject("/Font"): DictionaryObject({NameObject("/F1"): font}),
        })
        stream = DecodedStreamObject()
        stream.set_data(f"BT /F1 12 Tf 20 100 Td ({text}) Tj ET".encode())
        page[NameObject("/Contents")] = writer._add_object(stream)
    if encrypted:
        writer.encrypt("fixture-only")
    out = io.BytesIO()
    writer.write(out)
    return out.getvalue()


class ExtractionTests(SimpleTestCase):
    def test_txt_utf8(self):
        self.assertIn("Python", extract_upload(SimpleUploadedFile("resume.txt", "Python فارسی".encode())))

    def test_docx_uses_real_content(self):
        self.assertEqual(extract_upload(SimpleUploadedFile("resume.docx", docx_bytes())), "Python Redis")

    def test_pdf_uses_real_content(self):
        self.assertIn("Python Docker", extract_upload(SimpleUploadedFile("resume.pdf", pdf_bytes())))

    def test_invalid_extension_and_signature(self):
        for filename, data in [("resume.exe", b"Python"), ("resume.pdf", b"Python"), ("resume.docx", b"Python"), ("resume.txt", b"\x00\x01")]:
            with self.subTest(filename=filename), self.assertRaises(DocumentError):
                extract_upload(SimpleUploadedFile(filename, data))

    def test_encrypted_pdf_and_page_limit(self):
        for data in (pdf_bytes(encrypted=True), pdf_bytes(pages=21)):
            with self.assertRaises(DocumentError):
                extract_upload(SimpleUploadedFile("resume.pdf", data))

    def test_oversized_upload(self):
        with self.assertRaises(DocumentError):
            extract_upload(SimpleUploadedFile("resume.txt", b"x" * (MAX_UPLOAD + 1)))

    def test_empty_and_large_text(self):
        for data in (b" ", b"x" * 40001):
            with self.assertRaises(DocumentError):
                extract_upload(SimpleUploadedFile("resume.txt", data))

    def test_docx_xml_entities_rejected(self):
        xml = f'<!DOCTYPE x [<!ENTITY e SYSTEM "file:///etc/passwd">]><w:document xmlns:w="{NS}"><w:body><w:p><w:r><w:t>&e;</w:t></w:r></w:p></w:body></w:document>'
        with self.assertRaises(DocumentError):
            extract_upload(SimpleUploadedFile("resume.docx", docx_bytes(xml=xml)))

    def test_docx_expansion_and_macro_rejected(self):
        for extra in ({"word/huge.bin": b"A" * (12 * 1024 * 1024 + 1)}, {"word/vbaProject.bin": b"x"}):
            with self.assertRaises(DocumentError):
                extract_upload(SimpleUploadedFile("resume.docx", docx_bytes(extra=extra)))
