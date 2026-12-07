"""Run synthetic raster/PDF OCR through the real restricted Docker converter."""
import json
import subprocess
import uuid
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont
import arabic_reshaper
from bidi.algorithm import get_display
from converter_host import command

root = Path(__file__).resolve().parents[1]
directory = root / 'var/converter-checks' / uuid.uuid4().hex
(directory / 'input').mkdir(parents=True)
(directory / 'output').mkdir()
font = ImageFont.truetype(str(root / 'app/static/fonts/Vazirmatn-Regular.ttf'), 48)
image = Image.new('RGB', (1600, 500), 'white')
draw = ImageDraw.Draw(image)
draw.text((80, 70), 'Project budget is 123 units.', font=font, fill='black')
draw.text((80, 180), get_display(arabic_reshaper.reshape('بودجه پروژه برابر با ۱۲۳ واحد است')), font=font, fill='black')
for suffix in ('png', 'pdf'):
    filename = 'document.' + suffix
    image.save(directory / 'input' / filename)
    subprocess.run(command(directory, filename, 'danasand-converter:local'), check=True, timeout=180,
                   stdout=subprocess.DEVNULL)
    payload = json.loads((directory / 'output/result.json').read_text(encoding='utf-8'))
    assert not payload.get('error'), payload
    text = '\n'.join(block[1] for block in payload['blocks'])
    assert 'budget' in text.lower(), 'English OCR text absent'
    assert 'بودجه' in text, 'Persian OCR text absent'
    print(f'{suffix}: English and Persian OCR passed in isolated container.')
# A separate process with the same isolation flags checks actual runtime restrictions.
invocation = command(directory, 'document.png', 'danasand-converter:local')
invocation[-2:] = ['--entrypoint', 'python', 'danasand-converter:local', '-c',
    "import os,socket; assert os.getuid()==65534; "
    "assert set(os.listdir('/sys/class/net')) == {'lo'}; "
    "assert 'CapEff:\\t0000000000000000' in open('/proc/self/status').read(); "
    "print('Runtime isolation: unprivileged user, loopback only, zero effective capabilities.')"]
subprocess.run(invocation, check=True, timeout=30)
for folder in ('input', 'output'):
    for artifact in (directory / folder).iterdir():
        artifact.unlink()
    (directory / folder).rmdir()
directory.rmdir()
