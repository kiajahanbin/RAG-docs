"""Runs inside one disposable networkless converter container, never the web process."""
import json
import subprocess
from pathlib import Path
import sys
import math
import statistics
from PIL import Image, ImageOps

Image.MAX_IMAGE_PIXELS = 25_000_000


def table_rows(image):
    """Detect a small, unruled two-column table with aligned row boundaries.

    Return image boxes only; recognition and benchmark text play no role.
    Dense, ruled, staggered and more complex column layouts use normal OCR.
    """
    mask = image.convert('L').point(lambda pixel: 255 if pixel < 180 else 0)
    try:
        with mask.resize((1, image.height), Image.Resampling.BOX) as projection:
            bands = []
            for y, value in enumerate(projection.getdata()):
                if value >= 1:
                    if not bands or y - bands[-1][1] > 20:
                        bands.append([y, y])
                    else:
                        bands[-1][1] = y
        if not 3 <= len(bands) <= 12 or any(not 30 <= b-a+1 <= 160 for a,b in bands):
            return []
        rows, gaps = [], []
        for start, end in bands:
            top, bottom = max(0, start-15), min(image.height, end+16)
            with mask.crop((0, top, image.width, bottom)) as row:
                with row.resize((image.width, 1), Image.Resampling.BOX) as projection:
                    cells = []
                    for x, value in enumerate(projection.getdata()):
                        if value >= 1:
                            if not cells or x-cells[-1][1] > 2*(bottom-top):
                                cells.append([x, x])
                            else:
                                cells[-1][1] = x
            if not 1 <= len(cells) <= 2:
                return []
            if len(cells) == 2:
                gaps.append((cells[0][1], cells[1][0]))
            rows.append([(max(0,a-10),top,min(image.width,b+11),bottom) for a,b in cells])
        # All two-cell rows must share an empty vertical gutter.
        if len(gaps) < 3 or max(a for a,b in gaps) >= min(b for a,b in gaps):
            return []
        return rows
    finally:
        mask.close()


def select_table_reading(readings):
    """Prefer agreement across renderings, never manufacture or splice digits.

    Confidence alone is unsafe: Tesseract can be confident about a wrong digit.
    A tie retains the first complete reading and still signals disagreement.
    """
    from collections import Counter
    from app.retrieval.numeric_quality import numeric_tokens
    nonempty=[text.strip() for text in readings if text.strip()]
    if not nonempty:
        return '', False
    sequences=[tuple(numeric_tokens(text)) for text in nonempty]
    counts=Counter(sequences)
    winner,count=counts.most_common(1)[0]
    disagreement=len(counts)>1
    if count>=2 and list(counts.values()).count(count)==1:
        return nonempty[sequences.index(winner)],disagreement
    return nonempty[0],disagreement


def read_table_rows(image, rows, quality=None):
    import pytesseract
    lines = []
    for boxes in rows:
        height = boxes[0][3]-boxes[0][1]
        compact = Image.new('RGB', (sum(b[2]-b[0] for b in boxes)+30*(len(boxes)+1), height+30), 'white')
        try:
            x = 30
            for box in boxes:
                with image.crop(box) as crop:
                    compact.paste(crop, (x, 15))
                    x += crop.width+30
            readings=[]
            for scale,mode in ((.35,7),(.45,7),(.6,13)):
                with compact.resize((round(compact.width*scale), round(compact.height*scale)), Image.Resampling.LANCZOS) as resized:
                    readings.append(pytesseract.image_to_string(resized,lang='fas',config=f'--psm {mode}',timeout=5).strip())
            text,disagreement=select_table_reading(readings)
            if quality is not None and disagreement:
                quality['numeric_disagreement']=True
            if not text:
                return ''
            lines.append(text)
        finally:
            compact.close()
    return '\n'.join(lines)


def single_column_lines(image):
    """Return only clearly separated, bounded single-column printed rows.

    Reject column gaps and dense/ruled layouts rather than merging unrelated
    cells. No recognition text or expected benchmark answer influences this.
    """
    mask = image.convert('L').point(lambda pixel: 255 if pixel < 180 else 0)
    projection = mask.resize((1, image.height), Image.Resampling.BOX)
    bands = []
    for y, value in enumerate(projection.getdata()):
        if value >= 1:
            if not bands or y - bands[-1][1] > 20:
                bands.append([y, y])
            else:
                bands[-1][1] = y
    projection.close()
    try:
        if not 3 <= len(bands) <= 12 or any(not 30 <= end-start+1 <= 160 for start,end in bands):
            return []
        regions=[]
        for start,end in bands:
            top,bottom=max(0,start-15),min(image.height,end+16)
            row=mask.crop((0,top,image.width,bottom))
            bbox=row.getbbox()
            horizontal=row.resize((image.width,1),Image.Resampling.BOX)
            previous=None
            for x,value in enumerate(horizontal.getdata()):
                if value >= 1:
                    if previous is not None and x-previous>max(2*(end-start+1),image.width*.08):
                        horizontal.close();row.close()
                        return []
                    previous=x
            horizontal.close();row.close()
            if bbox:
                regions.append((max(0,bbox[0]-20),top,min(image.width,bbox[2]+20),bottom))
        return regions
    finally:
        mask.close()


def ocr_scale(image):
    """Reduce oversized printed lines, leaving ordinary/small print untouched.

    Estimate separated ink bands rather than using page dimensions: a large
    page can contain tiny print. This is deliberately conservative for layouts
    whose text lines cannot be separated (tables with rules, photographs).
    """
    mask = image.convert('L').point(lambda pixel: 255 if pixel < 180 else 0)
    projection = mask.resize((1, image.height), Image.Resampling.BOX)
    bands = []
    for y, value in enumerate(projection.getdata()):
        if value < 1:
            continue
        if not bands or y - bands[-1][1] > 8:
            bands.append([y, y])
        else:
            bands[-1][1] = y
    projection.close()
    mask.close()
    heights = [end - start + 1 for start, end in bands if end - start >= 15]
    if len(heights) < 3:
        return 1.0
    height = statistics.median(heights)
    return max(.4, 48 / height) if 64 <= height <= 160 else 1.0


def ocr_reading(image):
    import pytesseract
    if image.width * image.height > Image.MAX_IMAGE_PIXELS:
        raise ValueError('pixel limit')
    original = pytesseract.image_to_string(image, lang='fas+eng', timeout=45)
    rows = table_rows(image)
    if rows:
        table_quality={}
        recognized = read_table_rows(image, rows, table_quality)
        if recognized:
            from app.ingestion.quality import select_pdf_reading
            text, _, quality = select_pdf_reading(original, recognized)
            quality['numeric_disagreement']=quality.get('numeric_disagreement',False) or table_quality.get('numeric_disagreement',False)
            return text, quality
    regions = single_column_lines(image)
    if regions:
        lines=[]
        for box in regions:
            cropped=image.crop(box)
            contrasted=ImageOps.autocontrast(cropped.convert('L'))
            resized=contrasted.resize((max(1,round(cropped.width*.5)),max(1,round(cropped.height*.5))),Image.Resampling.LANCZOS)
            try:
                lines.append(pytesseract.image_to_string(resized,lang='fas+eng',config='--psm 7',timeout=5).strip())
            finally:
                resized.close();contrasted.close();cropped.close()
        # A detected ink row with no recognized text is an incomplete reading.
        # Fall through to whole-page scaling instead of dropping that row.
        if all(lines):
            from app.ingestion.quality import select_pdf_reading
            text, _, quality = select_pdf_reading(original, '\n'.join(lines))
            return text, quality
    scale = ocr_scale(image)
    if scale == 1:
        return original, {}
    resized = image.resize((max(1, round(image.width * scale)),
                            max(1, round(image.height * scale))), Image.Resampling.LANCZOS)
    try:
        recognized = pytesseract.image_to_string(resized, lang='fas+eng', timeout=45)
    finally:
        resized.close()
    from app.ingestion.quality import select_pdf_reading
    text, _, quality = select_pdf_reading(original, recognized)
    return text, quality


def ocr(image):
    return ocr_reading(image)[0]


def convert(path):
    suffix = path.suffix.lower()
    if suffix == '.doc':
        profile = Path('/tmp/lo-profile/user')
        profile.mkdir(parents=True, exist_ok=True)
        (profile / 'registrymodifications.xcu').write_text('''<?xml version="1.0" encoding="UTF-8"?>
<oor:items xmlns:oor="http://openoffice.org/2001/registry"><item oor:path="/org.openoffice.Office.Common/Security/Scripting"><prop oor:name="MacroSecurityLevel" oor:op="fuse"><value>3</value></prop></item></oor:items>''')
        subprocess.run(['libreoffice', '-env:UserInstallation=file:///tmp/lo-profile', '--headless',
            '--convert-to', 'docx', '--outdir', '/tmp', str(path)], check=True, timeout=90,
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        path = Path('/tmp') / (path.stem + '.docx')
        suffix = '.docx'
    if suffix == '.docx':
        from app.ingestion.extract import extract
        return [(locator, text, 'original') for locator, text in extract(path)]
    if suffix == '.pdf':
        import pypdfium2 as pdfium
        from pypdf import PdfReader
        reader = PdfReader(path)
        if reader.is_encrypted or len(reader.pages) > 500:
            raise ValueError('password or page limit')
        rendered = None
        result = []
        for i, page in enumerate(reader.pages):
            text = page.extract_text() or ''
            kind = 'original'
            reading_quality = {}
            from app.ingestion.quality import needs_ocr
            if needs_ocr(text) or (len(text.strip())<250 and len(page.images)>0):
                rendered = rendered or pdfium.PdfDocument(str(path))
                pdf_page=rendered[i]
                width,height=pdf_page.get_size()
                scale=min(300/72,math.sqrt(24_000_000/(width*height)))
                bitmap = pdf_page.render(scale=scale)
                image=bitmap.to_pil()
                try:
                    from app.ingestion.quality import select_pdf_reading
                    recognized, ocr_quality = ocr_reading(image)
                    text,kind,reading_quality=select_pdf_reading(text,recognized)
                    for key, value in ocr_quality.items():
                        reading_quality[key] = reading_quality.get(key, False) or value
                finally:
                    image.close();bitmap.close();pdf_page.close()
            result.append((f'صفحه {i+1}', text, kind, reading_quality))
        if rendered is not None:
            rendered.close()
        return result
    with Image.open(path) as image:
        frames = getattr(image, 'n_frames', 1)
        if frames > 500:
            raise ValueError('page limit')
        blocks = []
        for index in range(frames):
            image.seek(index)
            converted = image.convert('RGB')
            try:
                text, quality = ocr_reading(converted)
            finally:
                converted.close()
            blocks.append((f'تصویر {index+1}', text, 'ocr', quality))
        return blocks


if __name__ == '__main__':
    output = Path('/output')
    try:
        filename = sys.argv[1]
        if Path(filename).name != filename:
            raise ValueError('invalid filename')
        blocks = convert(Path('/input') / filename)
        if sum(len(block[1]) for block in blocks) > 5_000_000:
            raise ValueError('text limit')
        payload = {'blocks': blocks}
    except Exception:
        payload = {'error': 'CONVERSION_FAILED'}
    (output / 'result.tmp').write_text(json.dumps(payload, ensure_ascii=False), encoding='utf-8')
    (output / 'result.tmp').replace(output / 'result.json')
