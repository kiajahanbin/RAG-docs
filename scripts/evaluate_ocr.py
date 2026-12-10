"""Offline real OCR benchmark. Run in the networkless converter image.

Synthetic raster PDF fixtures have no text layer. The ground truth is generated
before OCR and retained with checksums; this is not customer OCR acceptance.
"""
import hashlib
import json
from pathlib import Path
import sys
import unicodedata
from collections import Counter
import re

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from PIL import Image, ImageDraw, ImageFont, ImageFilter
from scripts.converter_entry import convert
from app.ingestion.quality import extraction_report


def normalized(text):
    text = unicodedata.normalize('NFKC', text).translate(str.maketrans('۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩يك', '01234567890123456789یک'))
    return ' '.join(text.replace('\u200c', ' ').split())


def distance(a, b):
    previous = list(range(len(b) + 1))
    for i, left in enumerate(a, 1):
        current = [i]
        for j, right in enumerate(b, 1):
            current.append(min(current[-1] + 1, previous[j] + 1, previous[j-1] + (left != right)))
        previous = current
    return previous[-1]


def metrics(expected, actual):
    left, right = normalized(expected), normalized(actual)
    from app.retrieval.numeric_quality import numeric_tokens
    expected_sequence = numeric_tokens(left)
    actual_sequence = numeric_tokens(right)
    required = Counter(expected_sequence)
    observed = Counter(actual_sequence)
    critical = ['نیست', 'ندارد', 'نباید', 'ممنوع', 'نمی شود', 'مستثنا']
    critical_exact = all(left.count(term) == right.count(term) for term in critical)
    cer = distance(left, right) / max(1, len(left))
    wer = distance(left.split(), right.split()) / max(1, len(left.split()))
    return {'character_error_rate': round(cer, 4), 'word_error_rate': round(wer, 4),
            'expected_numbers': dict(required), 'observed_numbers': dict(observed),
            'numbers_exact': expected_sequence == actual_sequence,
            'critical_terms_exact': critical_exact,
            'automatic_pass': cer <= .15 and expected_sequence == actual_sequence and critical_exact}


def main():
    folder = Path(sys.argv[1])
    folder.mkdir(parents=True, exist_ok=True)
    report = folder / 'report.json'
    if report.exists():
        raise SystemExit('Report exists; choose a new folder.')
    lines = ['قرارداد نمونه برای آزمون خواندن سند',
             'مبلغ قرارداد ۸۰ میلیون تومان است.',
             'مهلت پرداخت ۱۵ روز پس از تأیید ناظر است.',
             'تأخیر ناشی از سیل با گواهی رسمی جریمه ندارد.',
             'تاریخ تحویل ۱۴۰۵/۰۸/۲۵ است.']
    table = ['جدول تعهدات قرارداد نمونه', 'عنوان                         مقدار',
             'مبلغ قرارداد                 ۸۰ میلیون تومان',
             'مهلت پرداخت                 ۱۵ روز', 'مدت ضمانت                  ۱۲ ماه']
    cases = []
    variants = [('clean', lines, 46, 0, 0, 'black'),
                ('degraded', lines, 46, .6, .5, 'black'),
                ('table', table, 46, 0, 0, 'black'),
                ('blank', [], 46, 0, 0, 'black'),
                ('small_print', lines, 28, 0, 0, 'black'),
                ('large_print', lines, 56, 0, 0, 'black'),
                ('skewed', lines, 46, 2, .5, 'black'),
                ('low_contrast', lines, 46, 0, .5, '#888888'),
                ('table_degraded', table, 46, .6, .5, 'black')]
    if '--extended' in sys.argv[2:]:
        unseen = [row.replace('۸۰','۴۷').replace('۱۵','۲۳').replace('۱۲','۳۶') for row in table]
        variants.extend([('table_other_numbers',unseen,40,0,0,'black'),
                         ('table_other_numbers_degraded',unseen,52,.6,.5,'black')])
    if '--holdout' in sys.argv[2:]:
        unseen=[row.replace('۸۰','۷۲').replace('۱۵','۴۸').replace('۱۲','۱۹') for row in table]
        variants.extend([('table_holdout',unseen,44,0,0,'black'),
                         ('table_holdout_degraded',unseen,50,.4,.4,'black')])
    if '--independent-only' in sys.argv[2:]:
        # Freeze new truth before OCR; do not tune thresholds after seeing output.
        fresh = ['شرایط سفارش دستگاه آزمایشی',
                 'مبلغ سفارش ۲۷۵۰۰۰۰ تومان است.',
                 'مهلت تحویل ۲۷ روز پس از سفارش است.',
                 'بدون تأیید کتبی خریدار تمدید مجاز نیست.',
                 'نرخ خدمات ۲٫۵ درصد و تاریخ تحویل ۱۴۰۶/۰۳/۱۹ است.']
        fresh_table = ['جدول سفارش قطعات آزمایشی', 'عنوان                         مقدار',
                       'تعداد قطعه                 ۶۴ عدد',
                       'مهلت تحویل                 ۲۷ روز', 'مدت ضمانت                  ۳۱ ماه']
        variants = [('independent_clean',fresh,44,0,0,'black'),
                    ('independent_skewed',fresh,44,1.3,.5,'black'),
                    ('independent_faint',fresh,32,0,.7,'#999999'),
                    ('independent_table',fresh_table,42,0,0,'black'),
                    ('independent_table_degraded',fresh_table,50,.7,.5,'black')]
    for name, rows, font_size, rotation, blur, ink in variants:
        font = ImageFont.truetype(str(ROOT / 'app/static/fonts/Vazirmatn-Variable.ttf'), font_size)
        img = Image.new('RGB', (1800, 1400), 'white')
        draw = ImageDraw.Draw(img)
        for index, line in enumerate(rows):
            draw.text((1660, 150 + index * 110), line, font=font, fill=ink, anchor='ra', direction='rtl', language='fa')
        if rotation or blur:
            img = img.rotate(rotation, fillcolor='white').filter(ImageFilter.GaussianBlur(blur))
        path = folder / f'{name}.pdf'
        img.save(path, 'PDF', resolution=150)
        img.close()
        truth = '\n'.join(rows)
        (folder / f'{name}.truth.txt').write_text(truth, encoding='utf-8')
        from pypdf import PdfReader
        document = PdfReader(path)
        image_only = all(not (page.extract_text() or '').strip() and len(page.images)>0 for page in document.pages)
        if not image_only:
            raise RuntimeError('Raster OCR fixtures must have images and no text layer.')
        blocks = convert(path)
        actual = '\n'.join(block[1] for block in blocks)
        (folder / f'{name}.ocr.txt').write_text(actual, encoding='utf-8')
        cases.append({'case': name, 'font_size':font_size,'rotation':rotation,'blur':blur,'ink':ink,
                      'sha256': hashlib.sha256(path.read_bytes()).hexdigest(), 'image_only_pdf':bool(image_only),
                      'source_kinds': [b[2] for b in blocks], 'extraction': extraction_report(blocks),
                      **metrics(truth, actual)})
    import pytesseract
    report.write_text(json.dumps({'version':'ocr-raster-2', 'engine':str(pytesseract.get_tesseract_version()),
        'converter_sha256':hashlib.sha256((ROOT/'scripts/converter_entry.py').read_bytes()).hexdigest(),
        'languages':pytesseract.get_languages(), 'cases':cases,
        'automatic_passes':sum(c['automatic_pass'] for c in cases),
        'production_quality_verified':False,
        'limits':'Synthetic fixed-font scans; no real-world handwriting, complex tables or human certification.'}, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps({'report':str(report), 'cases':[(c['case'], c['automatic_pass'], c['character_error_rate']) for c in cases]}))


if __name__ == '__main__':
    main()
