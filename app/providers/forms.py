from django import forms
from django.conf import settings
from django.core.exceptions import ValidationError
from .models import AIConnection
from .security import validate_endpoint

PRESETS={
 'gapgpt':('GapGPT','https://api.gapgpt.app/v1'),
 'avalai':('AvalAI','https://api.avalai.ir/v1'),
 'openai':('OpenAI','https://api.openai.com/v1'),
 'ollama':('Ollama','http://host.docker.internal:11434/v1'),
 'gemini':('Google Gemini','https://generativelanguage.googleapis.com/v1beta/openai'),
 'groq':('Groq','https://api.groq.com/openai/v1'),
 'deepseek':('DeepSeek','https://api.deepseek.com/v1'),
 'mistral':('Mistral','https://api.mistral.ai/v1'),
 'openrouter':('OpenRouter','https://openrouter.ai/api/v1'),
 'compatible':('سرویس سازگار با OpenAI',''),
}

class ConnectionForm(forms.ModelForm):
    rerank_mode=forms.ChoiceField(label='روش رتبه‌بندی',choices=AIConnection._meta.get_field('rerank_mode').choices,
        required=False,initial='native',help_text='برای سرویس فاقد /rerank، حالت مدل گفتگو و نام مدل متنی مانند claude-sonnet-5-5 را انتخاب کنید. تعرفهٔ این حالت بر اساس توکن است.')
    provider=forms.ChoiceField(label='ارائه‌دهنده',choices=[(key,value[0]) for key,value in PRESETS.items()])
    api_key=forms.CharField(label='API Key',widget=forms.PasswordInput(render_value=False),required=False,max_length=4096,
        help_text='برای اتصال جدید الزامی است. در ویرایش، خالی یعنی حفظ کلید قبلی. برای Ollama محلی مقدار ollama را وارد کنید.')
    timeout_seconds=forms.IntegerField(label='مهلت پاسخ (ثانیه)',min_value=5,max_value=60,initial=30)
    reason=forms.CharField(label='علت تغییر',min_length=3,max_length=300)
    class Meta:
        model=AIConnection
        fields=['name','provider','operation','logical_model','remote_model','base_url','priority','enabled','local_endpoint','timeout_seconds','tariff','rerank_mode']
        labels={'name':'نام اتصال','operation':'کاربرد','logical_model':'مدل مسیر برنامه','remote_model':'نام مدل در ارائه‌دهنده',
            'base_url':'Base URL','priority':'اولویت (عدد کمتر، زودتر)','enabled':'فعال','local_endpoint':'اتصال محلی / شبکهٔ خصوصی',
            'tariff':'تعرفهٔ این اتصال (JSON، اختیاری تا فعال‌سازی کنترل هزینه)'}
        help_texts={'logical_model':'یکی از مدل‌های مجاز فعلی برنامه؛ نام مدل مقصد می‌تواند برای گفتگو متفاوت باشد.',
            'local_endpoint':'فقط برای Ollama یا سرویس سازگار داخلی. آدرس از داخل کانتینر برنامه فراخوانی می‌شود.',
            'tariff':'تعرفهٔ واقعی با currency، reservation_minor و نرخ‌های ورودی/خروجی؛ مبلغ حدسی وارد نکنید.'}
    def clean(self):
        data=super().clean()
        operation=data.get('operation')
        data['rerank_mode']=(data.get('rerank_mode') or 'native') if operation=='rerank' else 'native'
        allowed={'chat':settings.MODEL_ALLOWLIST,'embedding':settings.EMBEDDING_MODEL_ALLOWLIST,'rerank':settings.RERANK_MODEL_ALLOWLIST}
        if data.get('logical_model') not in allowed.get(operation,[]):
            self.add_error('logical_model','مدل باید در فهرست مجاز همین کاربرد در تنظیمات برنامه باشد.')
        if operation=='embedding' and data.get('remote_model')!=data.get('logical_model'):
            self.add_error('remote_model','برای جلوگیری از مخلوط‌شدن فضای بردارها، مدل embedding مقصد باید دقیقاً همان مدل مسیر باشد.')
        key=data.get('api_key','').strip()
        if not key and (not self.instance.encrypted_key or data.get('base_url')!=self.instance.base_url or data.get('provider')!=self.instance.provider):
            self.add_error('api_key','کلید برای اتصال جدید یا تغییر آدرس/ارائه‌دهنده الزامی است.')
        if key and any(c.isspace() for c in key):self.add_error('api_key','کلید نباید فاصله یا خط جدید داشته باشد.')
        if data.get('base_url'):
            try:data['base_url']=validate_endpoint(data['base_url'],data.get('local_endpoint',False))
            except ValidationError as exc:self.add_error('base_url',exc)
        if data.get('tariff'):
            from app.billing.metering import tariff
            billing_operation='chat' if operation=='rerank' and data['rerank_mode']=='chat' else operation
            try:tariff(billing_operation,data.get('remote_model'),data['tariff'])
            except ValidationError as exc:self.add_error('tariff',exc)
        return data


class MultiConnectionForm(forms.Form):
    """One credential, independently validated models and tariffs per operation."""
    operations=forms.MultipleChoiceField(label='کاربردها',choices=AIConnection._meta.get_field('operation').choices,
        widget=forms.CheckboxSelectMultiple, error_messages={'required':'حداقل یک کاربرد را انتخاب کنید.'})

    def __init__(self,data=None,*,rows=()):
        import copy,json
        self.rows={row.operation:row for row in rows}
        first=next(iter(rows),None)
        # Accept the previous single-operation POST format for existing clients.
        if data is not None and 'operations' not in data and data.get('operation'):
            data=data.copy();op=data['operation']
            data['operations']=op
            for field in ['logical_model','remote_model','tariff']:
                if field in data:data[f'{op}_{field}']=data[field]
        super().__init__(data=data)
        base=ConnectionForm()
        self.fields['rerank_mode']=copy.deepcopy(base.fields['rerank_mode'])
        self.initial['rerank_mode']=self.rows['rerank'].rerank_mode if 'rerank' in self.rows else 'native'
        self.shared=['name','provider','base_url','api_key','priority','enabled','local_endpoint','timeout_seconds','reason']
        for name in self.shared:
            self.fields[name]=copy.deepcopy(base.fields[name])
            if first and hasattr(first,name):self.initial[name]=getattr(first,name)
        self.initial['operations']=[row.operation for row in rows if row.selected] if rows else ['chat']
        defaults={'chat':settings.CHAT_MODEL,'embedding':settings.EMBEDDING_MODEL,'rerank':settings.RERANK_MODEL}
        for op,label in self.fields['operations'].choices:
            row=self.rows.get(op)
            for field in ['remote_model','logical_model','tariff']:
                name=f'{op}_{field}'
                self.fields[name]=copy.deepcopy(base.fields[field])
                self.fields[name].required=False
                self.fields[name].label={'remote_model':f'مدل {label}', 'logical_model':'مدل مسیر برنامه', 'tariff':'تعرفهٔ این کاربرد (اختیاری)'}[field]
                if row:self.initial[name]=getattr(row,field)
                elif field=='logical_model':self.initial[name]=defaults[op]
                if op=='rerank' and field=='logical_model':
                    self.fields[name].help_text='شناسهٔ مسیر داخلی برنامه است؛ حتی اگر نام Cohere دارد، مدل ارسالی به سرویس همان «مدل رتبه‌بندی» بالاست. برای حفظ مسیر فعلی این مقدار را تغییر ندهید.'
        self.order_fields(self.shared+['operations']+[f'{op}_{field}' for op,_ in self.fields['operations'].choices for field in ['remote_model','logical_model','tariff']])

    def clean(self):
        import json
        data=super().clean();self.validated=[]
        first=next(iter(self.rows.values()),None)
        for op in data.get('operations',[]):
            payload={key:data.get(key) for key in self.shared}
            payload['operation']=op
            payload['rerank_mode']=data.get('rerank_mode') if op=='rerank' else 'native'
            for field in ['remote_model','logical_model','tariff']:
                value=data.get(f'{op}_{field}')
                payload[field]=json.dumps(value or {}) if field=='tariff' else value
            instance=self.rows.get(op)
            if instance is None and first:
                instance=AIConnection(encrypted_key=first.encrypted_key,base_url=first.base_url,provider=first.provider)
            child=ConnectionForm(payload,instance=instance)
            if child.is_valid():self.validated.append(child)
            else:
                for field,errors in child.errors.items():
                    target=f'{op}_{field}' if field in {'remote_model','logical_model','tariff'} else field
                    self.add_error(target if target in self.fields else None,errors)
        return data

    def operation_sections(self):
        return [(op,label,([self['rerank_mode']] if op=='rerank' else [])+[self[f'{op}_{field}'] for field in ['remote_model','logical_model','tariff']])
                for op,label in self.fields['operations'].choices]

    def shared_fields(self):return [self[name] for name in self.shared]
