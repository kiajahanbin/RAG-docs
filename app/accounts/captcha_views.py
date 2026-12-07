import hashlib
from django.core.exceptions import ValidationError
from django.http import Http404, HttpResponse, JsonResponse
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_GET, require_POST
from app.core.models import Challenge
from .security import issue_challenge


@require_GET
def image(request, challenge_id, audio=False):
    if not request.session.session_key:
        raise Http404
    challenge = Challenge.objects.filter(pk=challenge_id, action='login',
        session_digest=hashlib.sha256(request.session.session_key.encode()).hexdigest(),
        consumed_at__isnull=True, expires_at__gt=timezone.now()).first()
    if not challenge:
        raise Http404
    content=challenge.audio if audio else challenge.image
    if not content:
        raise Http404
    response = HttpResponse(bytes(content), content_type='audio/wav' if audio else 'image/png')
    response['Cache-Control'] = 'no-store, private'
    return response


@require_POST
def refresh(request):
    try:
        identifier, url = issue_challenge(request, 'login')
    except ValidationError:
        return JsonResponse({'error':'تعداد درخواست زیاد است؛ چند دقیقه بعد تلاش کنید.'},status=429)
    response = JsonResponse({'id':str(identifier),'image_url':url,'audio_url':reverse('captcha-audio',args=[identifier])})
    response['Cache-Control'] = 'no-store, private'
    return response
