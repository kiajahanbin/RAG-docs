"""Local image CAPTCHA. Answers are never returned to the browser as text."""
import io
import secrets
from django.conf import settings
from PIL import Image, ImageDraw, ImageFont

LETTERS = 'ABCDEFGHJKMNPQRSTUVWXYZ'
DIGITS = '23456789'


def new_answer():
    characters = [secrets.choice(LETTERS), secrets.choice(DIGITS)]
    characters += [secrets.choice(LETTERS + DIGITS) for _ in range(4)]
    secrets.SystemRandom().shuffle(characters)
    return ''.join(characters)


def render_image(answer):
    image = Image.new('RGB', (260, 96), '#f2f6fa')
    draw = ImageDraw.Draw(image)
    for _ in range(90):
        x,y = secrets.randbelow(260), secrets.randbelow(96)
        draw.ellipse((x,y,x+2,y+2), fill='#b7c7d2')
    font = ImageFont.truetype(str(settings.BASE_DIR / 'app/static/fonts/Vazirmatn-Regular.ttf'), 46)
    for index, char in enumerate(answer):
        tile = Image.new('RGBA', (60,80), (0,0,0,0))
        ImageDraw.Draw(tile).text((7,0),char,font=font,fill=(20,secrets.randbelow(65)+30,85,255))
        tile = tile.rotate(secrets.randbelow(29)-14,resample=Image.Resampling.BICUBIC)
        image.paste(tile,(index*39+4,secrets.randbelow(13)+4),tile)
    draw = ImageDraw.Draw(image)
    for _ in range(3):
        draw.line([(0,secrets.randbelow(76)+10),(130,secrets.randbelow(76)+10),(260,secrets.randbelow(76)+10)],
                  fill='#8ba6b5',width=1)
    output = io.BytesIO()
    image.save(output,format='PNG')
    return output.getvalue()


def render_audio(answer):
    import wave
    parts=[]
    parameters=None
    for character in answer:
        path=settings.BASE_DIR / 'app/assets/captcha_audio' / (character+'.wav')
        with wave.open(str(path),'rb') as clip:
            current=(clip.getnchannels(),clip.getsampwidth(),clip.getframerate())
            if parameters is not None and current!=parameters:
                raise ValueError('Inconsistent CAPTCHA voice assets')
            parameters=current
            parts.append(clip.readframes(clip.getnframes()))
            parts.append(b'\0' * int(current[0]*current[1]*current[2]*0.25))
    output=io.BytesIO()
    with wave.open(output,'wb') as result:
        result.setnchannels(parameters[0]);result.setsampwidth(parameters[1]);result.setframerate(parameters[2])
        result.writeframes(b''.join(parts))
    return output.getvalue()
