"""Run inside the isolated converter image. Never changes the PDF or extracted text."""
import argparse
import json
import sys
from pathlib import Path
import pypdfium2 as pdfium
from pypdf import PdfReader
import pytesseract
sys.path.insert(0, '/workspace')
from app.retrieval.numeric_quality import compare_numbers

parser=argparse.ArgumentParser()
parser.add_argument('pdf')
parser.add_argument('--pages',required=True)
parser.add_argument('--output',required=True)
parser.add_argument('--review-artifacts',action='store_true',help='Save private page images and both readings beside the report for manual review.')
args=parser.parse_args()
pages=sorted(set(int(value) for value in args.pages.split(',')))
if not pages or len(pages)>20 or min(pages)<1:
    raise ValueError('Select 1 to 20 positive page numbers')
reader=PdfReader(args.pdf)
document=pdfium.PdfDocument(args.pdf)
results=[]
try:
    for number in pages:
        if number>len(reader.pages):
            raise ValueError('Page outside document')
        page=document[number-1]
        width,height=page.get_size()
        scale=min(300/72,(24000000/(width*height))**.5)
        bitmap=page.render(scale=scale)
        image=bitmap.to_pil()
        try:
            text=pytesseract.image_to_string(image,lang='fas+eng',timeout=45)
            embedded=reader.pages[number-1].extract_text() or ''
            results.append({'page':number,**compare_numbers(embedded,text)})
            if args.review_artifacts:
                folder=Path(args.output).parent
                image.save(folder/f'page-{number}.png')
                (folder/f'page-{number}-embedded.txt').write_text(embedded,encoding='utf-8')
                (folder/f'page-{number}-ocr.txt').write_text(text,encoding='utf-8')
        finally:
            image.close();bitmap.close();page.close()
finally:
    document.close()
Path(args.output).write_text(json.dumps({'pages':results,'note':'Independent OCR may also be wrong. Review the source image; do not auto-replace numbers.'},ensure_ascii=False,indent=2),encoding='utf-8')
print(json.dumps({'checked':len(results),'requires_review':[r['page'] for r in results if r['requires_review']]}))
