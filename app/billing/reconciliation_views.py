from django import forms
from django.contrib import messages
from django.core.exceptions import ValidationError
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_http_methods

from app.core.management_views import supervisor_required
from app.core.models import Reservation, BudgetPeriod
from .reconciliation import reconcile
from .exchange import current_quote, convert, QuoteUnavailable


class ConversionForm(forms.Form):
    amount = forms.DecimalField(label='مبلغ برای برآورد', min_value=0, max_digits=18, decimal_places=8)
    currency = forms.ChoiceField(label='واحد مبلغ', choices=[('USDT', 'تتر'), ('USD', 'دلار'), ('IRT', 'تومان')])


class ReconciliationForm(forms.Form):
    amount = forms.IntegerField(label='مصرف قطعی به کوچک‌ترین واحد پول (ریال یا سنت)', min_value=0, max_value=9999999999999999)
    currency = forms.ChoiceField(label='واحد پول', choices=[('IRR', 'ریال'), ('USD', 'دلار'), ('EUR', 'یورو')])
    reference = forms.CharField(label='شناسهٔ گزارش یا تراکنش ارائه‌دهنده', min_length=3, max_length=160)
    reason = forms.CharField(label='علت و مدرک تطبیق', min_length=3, max_length=300, widget=forms.Textarea)
    confirmed = forms.BooleanField(label='مصرف قطعی و واحد پول را با گزارش ارائه‌دهنده تطبیق داده‌ام؛ ثبت اضافه‌هزینه ممکن است مصرف بعدی را متوقف کند.')


@supervisor_required
@require_http_methods(['GET', 'POST'])
def review(request, reservation_id=None):
    item = get_object_or_404(Reservation, pk=reservation_id) if reservation_id else None
    form = ReconciliationForm(request.POST or None)
    conversion_form = ConversionForm(request.POST if request.POST.get('action') == 'convert' else None)
    conversion = quote = None
    if request.method == 'POST' and request.POST.get('action') == 'convert' and conversion_form.is_valid():
        try:
            quote = current_quote()
            conversion = convert(conversion_form.cleaned_data['amount'], conversion_form.cleaned_data['currency'], quote)
        except QuoteUnavailable as exc:
            conversion_form.add_error(None, str(exc))
    elif request.method == 'POST' and request.POST.get('action') != 'convert' and item and form.is_valid():
        try:
            data = form.cleaned_data
            reconcile(request.user, item.pk, data['amount'], data['currency'], data['reference'], data['reason'])
            messages.success(request, 'مصرف قطعی ثبت و رزرو تسویه شد.')
            return redirect('ai-cost-review')
        except ValidationError as exc:
            form.add_error(None, exc)
    rows = Reservation.objects.filter(status='UNKNOWN').select_related('organization').order_by('created_at')[:100]
    periods = BudgetPeriod.objects.select_related('organization').order_by('-period_start', '-pk')[:100]
    return render(request, 'management/ai_cost_review.html', {'item': item, 'form': form, 'rows': rows, 'periods': periods,
        'conversion_form': conversion_form, 'conversion': conversion, 'quote': quote})
