"""Local development parser. Production must use an isolated converter."""
import zipfile
from pathlib import Path


class ExtractionError(Exception):
    pass


def extract(path):
    suffix = Path(path).suffix.lower()
    if suffix == '.pdf':
        from pypdf import PdfReader
        reader = PdfReader(path)
        if reader.is_encrypted:
            raise ExtractionError('PASSWORD_REQUIRED')
        if len(reader.pages) > 500:
            raise ExtractionError('PAGE_LIMIT')
        return [(f'صفحه {index + 1}', page.extract_text() or '') for index, page in enumerate(reader.pages)]
    if suffix == '.docx':
        with zipfile.ZipFile(path) as archive:
            entries = archive.infolist()
            if len(entries) > 10000 or sum(e.file_size for e in entries) > 100 * 1024 * 1024:
                raise ExtractionError('ARCHIVE_LIMIT')
            if '[Content_Types].xml' not in archive.namelist() or 'word/document.xml' not in archive.namelist():
                raise ExtractionError('INVALID_DOCX')
            if any('vbaProject' in e.filename or e.filename.startswith('/') or '..' in Path(e.filename).parts for e in entries):
                raise ExtractionError('UNSAFE_ARCHIVE')
        from docx import Document
        document = Document(path)
        blocks = [(f'بند {i + 1}', p.text) for i, p in enumerate(document.paragraphs) if p.text.strip()]
        for i, table in enumerate(document.tables):
            blocks.append((f'جدول {i + 1}', '\n'.join(' | '.join(c.text for c in row.cells) for row in table.rows)))
        return blocks
    if suffix == '.doc':
        raise ExtractionError('ISOLATED_DOC_CONVERTER_REQUIRED')
    # Images remain reviewable pending the isolated OCR service; do not invent text.
    from PIL import Image
    Image.MAX_IMAGE_PIXELS = 25_000_000
    with Image.open(path) as image:
        if image.width * image.height > Image.MAX_IMAGE_PIXELS:
            raise ExtractionError('PIXEL_LIMIT')
        image.verify()
    raise ExtractionError('OCR_REQUIRED')
