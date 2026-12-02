"""Small sample files, made on the fly."""
import io
import zipfile
from xml.sax.saxutils import escape

from pypdf import PdfWriter
from reportlab.pdfgen.canvas import Canvas


def pdf(*pages):
    """A PDF with one page per text. A page with empty text is like a scan."""
    out = io.BytesIO()
    canvas = Canvas(out)
    for text in pages:
        for number, line in enumerate(text.splitlines()):
            canvas.drawString(50, 800 - 16 * number, line)
        canvas.showPage()
    canvas.save()
    return out.getvalue()


HANDBOOK = pdf(
    "The library closes at nine in the evening.",
    "The roses are watered every Tuesday.",
    "Membership costs two hundred rupees a year.",
)


def protected(data, password):
    """The same PDF, encrypted. With an empty password it opens freely but restricts printing and copying."""
    writer = PdfWriter(clone_from=io.BytesIO(data))
    writer.encrypt(user_password=password, owner_password="owner", algorithm="AES-256")
    out = io.BytesIO()
    writer.write(out)
    return out.getvalue()


def docx(text):
    """The smallest Word file that can hold some text."""
    body = f"<w:body><w:p><w:r><w:t>{escape(text)}</w:t></w:r></w:p></w:body>"
    namespace = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as archive:
        archive.writestr("word/document.xml", f'<w:document xmlns:w="{namespace}">{body}</w:document>')
    return out.getvalue()
