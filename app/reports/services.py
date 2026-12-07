import csv
import io
from datetime import timedelta
from django.conf import settings
from django.core.exceptions import ValidationError
from django.utils import timezone
from app.authorization.services import can, visible_documents
from app.core.models import Report
from app.documents.services import storage_path
from app.tenancy.services import require_capability

COLUMNS = {'title': 'عنوان', 'processing': 'وضعیت', 'publication': 'انتشار', 'created_at': 'زمان دریافت'}


def safe_cell(value):
    text = str(value)
    return "'" + text if text.lstrip().startswith(('=', '+', '-', '@', '\t', '\r', '\n')) else text


def export_bytes(rows, columns, format):
    table = [[COLUMNS[c] for c in columns]] + [[safe_cell(row.get(c, '')) for c in columns] for row in rows]
    if format == 'csv':
        stream = io.StringIO(newline='')
        csv.writer(stream).writerows(table)
        return stream.getvalue().encode('utf-8-sig')
    stream = io.BytesIO()
    if format == 'xlsx':
        from openpyxl import Workbook
        book = Workbook()
        sheet = book.active
        sheet.sheet_view.rightToLeft = True
        for row in table:
            sheet.append(row)
        book.save(stream)
    elif format == 'docx':
        from docx import Document
        from docx.oxml import OxmlElement
        from docx.oxml.ns import qn
        document = Document()
        document.add_heading('گزارش اسناد داناسند', level=1)
        doc_table = document.add_table(rows=0, cols=len(columns))
        for row in table:
            cells = doc_table.add_row().cells
            for cell, text in zip(cells, row):
                cell.text = text
                for paragraph in cell.paragraphs:
                    paragraph.paragraph_format.alignment = 2
                    bidi = OxmlElement('w:bidi')
                    paragraph._p.get_or_add_pPr().append(bidi)
                    for run in paragraph.runs:
                        run.font.name = 'Vazirmatn'
        document.save(stream)
    elif format == 'pdf':
        from reportlab.pdfgen import canvas
        from reportlab.pdfbase import pdfmetrics
        from reportlab.pdfbase.ttfonts import TTFont
        import arabic_reshaper
        from bidi.algorithm import get_display
        font = settings.BASE_DIR / 'app/static/fonts/Vazirmatn-Regular.ttf'
        if not font.is_file():
            raise ValidationError('فونت فارسی گزارش نصب نشده است.')
        pdfmetrics.registerFont(TTFont('Vazirmatn', str(font)))
        pdf = canvas.Canvas(stream)
        pdf.setFont('Vazirmatn', 10)
        y = 790
        for row in table:
            line = ' | '.join(row)
            # Wrap bounded lines; full complex tables still require visual review.
            for start in range(0, len(line), 80):
                pdf.drawRightString(555, y, get_display(arabic_reshaper.reshape(line[start:start+80])))
                y -= 20
                if y < 50:
                    pdf.showPage()
                    pdf.setFont('Vazirmatn', 10)
                    y = 790
        pdf.save()
    else:
        raise ValidationError('قالب خروجی مجاز نیست.')
    return stream.getvalue()


def create_report(user, organization_id, name, format, columns, queued=False):
    require_capability(user, organization_id, 'report.create')
    if not name.strip() or len(name) > 150 or format not in {'csv', 'xlsx', 'docx', 'pdf'} or not columns or not set(columns) <= set(COLUMNS):
        raise ValidationError('نام، قالب یا ستون گزارش نامعتبر است.')
    docs = visible_documents(user, organization_id, 'document.view_metadata')
    report = Report.objects.create(organization_id=organization_id, owner=user, name=name, format=format,
        columns=columns, async_requested=queued, expires_at=timezone.now() + timedelta(hours=24))
    report.dependencies.set([d.current_version_id for d in docs if d.current_version_id])
    if queued:
        return report
    try:
        rows = [{c: getattr(d, c) for c in columns} for d in docs]
        content = export_bytes(rows, columns, format)
        if not report_accessible(user, report):
            raise ValidationError('دسترسی گزارش در زمان تولید تغییر کرد.')
        report.storage_key = f'{organization_id}/reports/{report.id}.{format}'
        path = storage_path(report.storage_key)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content)
        from app.documents.storage import publish
        publish(report.storage_key,path)
        report.status = 'READY'
        report.save(update_fields=['storage_key', 'status'])
    except Exception:
        report.status = 'FAILED'
        report.save(update_fields=['status'])
        raise
    return report


def report_accessible(user, report):
    try:
        require_capability(user, report.organization_id, 'report.export')
    except Exception:
        return False
    from app.authorization.dependencies import complete_dependencies
    versions=complete_dependencies(user,report.organization_id,'report',report)
    if versions is None:
        return False
    return (report.owner_id == user.pk and report.expires_at > timezone.now()
            and all(can(user, v.document, 'document.view_metadata') and v.document.current_version_id == v.id
                    for v in versions))
