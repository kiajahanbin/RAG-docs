import os
import json
import secrets
from pathlib import Path

import dj_database_url
from django.core.exceptions import ImproperlyConfigured
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parents[2]
load_dotenv(BASE_DIR / '.env')


def flag(name, default=False):
    return os.getenv(name, str(default)).lower() == 'true'


APP_ENV = os.getenv('APP_ENV', 'development')
PRODUCTION = APP_ENV == 'production'
DEBUG = flag('DEBUG', False)
SECRET_KEY = os.getenv('DJANGO_SECRET_KEY', '')
if PRODUCTION and (len(SECRET_KEY) < 50 or 'replace' in SECRET_KEY.lower()):
    raise ImproperlyConfigured('Set a random DJANGO_SECRET_KEY of at least 50 characters.')
if not SECRET_KEY:
    # Development only. A restart intentionally invalidates sessions.
    SECRET_KEY = secrets.token_urlsafe(64)
ALLOWED_HOSTS = os.getenv('ALLOWED_HOSTS', 'localhost,127.0.0.1,[::1]').split(',')
CSRF_TRUSTED_ORIGINS = list(filter(None, os.getenv('CSRF_TRUSTED_ORIGINS', '').split(',')))
INSTALLED_APPS = [
    'django.contrib.auth', 'django.contrib.contenttypes', 'django.contrib.sessions',
    'django.contrib.messages', 'django.contrib.staticfiles', 'rest_framework',
    'app.core',
]
MIDDLEWARE = [
    'app.core.request_tracking.RequestTrackingMiddleware',
    'django.middleware.security.SecurityMiddleware',
    'whitenoise.middleware.WhiteNoiseMiddleware',
    'django.contrib.sessions.middleware.SessionMiddleware',
    'django.middleware.common.CommonMiddleware',
    'django.middleware.csrf.CsrfViewMiddleware',
    'django.contrib.auth.middleware.AuthenticationMiddleware',
    'app.tenancy.middleware.TenantDatabaseContextMiddleware',
    'app.accounts.middleware.SessionBoundsMiddleware',
    'django.contrib.messages.middleware.MessageMiddleware',
    'django.middleware.clickjacking.XFrameOptionsMiddleware',
    'app.accounts.middleware.HeadersMiddleware',
]
ROOT_URLCONF = 'app.config.urls'
TEMPLATES = [{'BACKEND': 'django.template.backends.django.DjangoTemplates',
              'DIRS': [BASE_DIR / 'app/templates'], 'APP_DIRS': True,
              'OPTIONS': {'context_processors': [
                  'django.template.context_processors.request',
                  'django.contrib.auth.context_processors.auth',
                  'django.contrib.messages.context_processors.messages',
                  'app.core.supervisor.platform_context']}}]
WSGI_APPLICATION = 'app.config.wsgi.application'
ASGI_APPLICATION = 'app.config.asgi.application'
DATABASES = {'default': dj_database_url.config(default=f'sqlite:///{BASE_DIR / "var/db.sqlite3"}', conn_max_age=0)}
if PRODUCTION and DATABASES['default']['ENGINE'] != 'django.db.backends.postgresql':
    raise ImproperlyConfigured('Production requires PostgreSQL.')
PASSWORD_HASHERS = ['django.contrib.auth.hashers.Argon2PasswordHasher',
                    'django.contrib.auth.hashers.PBKDF2PasswordHasher']
AUTH_PASSWORD_VALIDATORS = [
    {'NAME': 'django.contrib.auth.password_validation.UserAttributeSimilarityValidator'},
    {'NAME': 'django.contrib.auth.password_validation.MinimumLengthValidator', 'OPTIONS': {'min_length': 12}},
    {'NAME': 'django.contrib.auth.password_validation.CommonPasswordValidator'},
    {'NAME': 'django.contrib.auth.password_validation.NumericPasswordValidator'},
]
LANGUAGE_CODE = 'fa'
TIME_ZONE = 'Asia/Tehran'
USE_I18N = True
USE_TZ = True
STATIC_URL = '/static/'
STATICFILES_DIRS = [BASE_DIR / 'app/static']
STATIC_ROOT = BASE_DIR / 'staticfiles'
PRIVATE_ROOT = BASE_DIR / 'var/private'
DEFAULT_AUTO_FIELD = 'django.db.models.BigAutoField'
LOGIN_URL = '/accounts/login/'
LOGIN_REDIRECT_URL = '/'
SESSION_COOKIE_HTTPONLY = True
SESSION_COOKIE_SECURE = PRODUCTION
CSRF_COOKIE_SECURE = PRODUCTION
SESSION_COOKIE_SAMESITE = 'Lax'
SESSION_COOKIE_AGE = 12 * 3600
SESSION_IDLE_SECONDS = 30 * 60
SESSION_SAVE_EVERY_REQUEST = True
MAX_CONCURRENT_SESSIONS = 5
ADMIN_MFA_REQUIRED = flag('ADMIN_MFA_REQUIRED', True)
SECURITY_ENCRYPTION_KEY = os.getenv('SECURITY_ENCRYPTION_KEY', '')
if PRODUCTION and not SECURITY_ENCRYPTION_KEY:
    raise ImproperlyConfigured('Production requires SECURITY_ENCRYPTION_KEY for MFA secrets.')
SECURE_SSL_REDIRECT = PRODUCTION
SECURE_HSTS_SECONDS = 31536000 if PRODUCTION else 0
SECURE_CONTENT_TYPE_NOSNIFF = True
SECURE_REFERRER_POLICY = 'same-origin'
X_FRAME_OPTIONS = 'DENY'
DATA_UPLOAD_MAX_MEMORY_SIZE = 1024 * 1024
FILE_UPLOAD_MAX_MEMORY_SIZE = 1024 * 1024
UPLOAD_MAX_BYTES = 50 * 1024 * 1024
CELERY_BROKER_URL = os.getenv('CELERY_BROKER_URL', 'redis://localhost:6379/1')
CELERY_TASK_SERIALIZER = 'json'
CELERY_ACCEPT_CONTENT = ['json']
CELERY_TASK_IGNORE_RESULT = True
CELERY_TASK_ACKS_LATE = True
LOCAL_PROCESSING_ENABLED = flag('LOCAL_PROCESSING_ENABLED')
if PRODUCTION and LOCAL_PROCESSING_ENABLED:
    raise ImproperlyConfigured('In-process development parsers are forbidden in production.')
AI_FEATURES_ENABLED = flag('AI_FEATURES_ENABLED')
CHAT_STRUCTURED_OUTPUT = flag('CHAT_STRUCTURED_OUTPUT')
AI_BUDGET_ENFORCEMENT = flag('AI_BUDGET_ENFORCEMENT')
try:
    AI_TARIFFS = json.loads(os.getenv('AI_TARIFFS_JSON') or '{}')
    if not isinstance(AI_TARIFFS, dict):
        raise ValueError()
except (ValueError, TypeError):
    raise ImproperlyConfigured('AI_TARIFFS_JSON must be a JSON object.') from None
AVALAI_BASE_URL = 'https://api.avalai.ir/v1'
AVALAI_API_KEY = os.getenv('AVALAI_API_KEY', '')
CHAT_MODEL = os.getenv('CHAT_MODEL', '')
MODEL_ALLOWLIST = list(filter(None, os.getenv('MODEL_ALLOWLIST', '').split(',')))
AI_TIMEOUT_SECONDS = 60
MAX_OUTPUT_TOKENS = max(1024, min(16384, int(os.getenv('MAX_OUTPUT_TOKENS', '4096'))))
ANALYSIS_OUTPUT_TOKENS = max(MAX_OUTPUT_TOKENS, min(16384, int(os.getenv('ANALYSIS_OUTPUT_TOKENS', '8192'))))
if AI_FEATURES_ENABLED and (not CHAT_MODEL or CHAT_MODEL not in MODEL_ALLOWLIST):
    raise ImproperlyConfigured('AI requires an explicitly allowed CHAT_MODEL; credentials can be managed in the supervisor panel.')
REST_FRAMEWORK = {'DEFAULT_AUTHENTICATION_CLASSES': ['rest_framework.authentication.SessionAuthentication'],
                  'DEFAULT_PERMISSION_CLASSES': ['rest_framework.permissions.IsAuthenticated']}
APP_BASE_URL = os.getenv('APP_BASE_URL', 'http://127.0.0.1:8000').rstrip('/')
MAIL_ENABLED = flag('MAIL_ENABLED')
EMAIL_BACKEND = 'django.core.mail.backends.smtp.EmailBackend' if MAIL_ENABLED else 'django.core.mail.backends.locmem.EmailBackend'
EMAIL_HOST = os.getenv('SMTP_HOST', '')
EMAIL_PORT = int(os.getenv('SMTP_PORT', '587'))
EMAIL_HOST_USER = os.getenv('SMTP_USERNAME', '')
EMAIL_HOST_PASSWORD = os.getenv('SMTP_PASSWORD', '')
EMAIL_USE_TLS = flag('SMTP_USE_TLS', True)
EMAIL_TIMEOUT = 15
DEFAULT_FROM_EMAIL = os.getenv('DEFAULT_FROM_EMAIL', 'no-reply@localhost')
PASSWORD_RESET_TIMEOUT = 1800
OIDC_ENABLED = flag('OIDC_ENABLED')
OIDC_ISSUER_URL = os.getenv('OIDC_ISSUER_URL', '')
OIDC_CLIENT_ID = os.getenv('OIDC_CLIENT_ID', '')
OIDC_CLIENT_SECRET = os.getenv('OIDC_CLIENT_SECRET', '')
ANTIVIRUS_HOST = os.getenv('ANTIVIRUS_HOST', '')
ANTIVIRUS_PORT = int(os.getenv('ANTIVIRUS_PORT', '3310'))
CONVERTER_SPOOL_ROOT = os.getenv('CONVERTER_SPOOL_ROOT', '')
CONVERTER_TIMEOUT_SECONDS = int(os.getenv('CONVERTER_TIMEOUT_SECONDS', '330'))
if OIDC_ENABLED and (not OIDC_ISSUER_URL.startswith('https://') or not OIDC_CLIENT_ID or not OIDC_CLIENT_SECRET):
    raise ImproperlyConfigured('OIDC requires a configured HTTPS issuer and client credentials.')

BILLING_ENABLED = flag('BILLING_ENABLED', False)

PRIVATE_STORAGE_BACKEND = os.getenv('PRIVATE_STORAGE_BACKEND','local')
S3_ENDPOINT_URL = os.getenv('S3_ENDPOINT_URL','')
S3_REGION = os.getenv('S3_REGION','us-east-1')
S3_BUCKET = os.getenv('S3_BUCKET','')
S3_PREFIX = os.getenv('S3_PREFIX','private')
S3_ACCESS_KEY = os.getenv('S3_ACCESS_KEY','')
S3_SECRET_KEY = os.getenv('S3_SECRET_KEY','')
S3_ENCRYPTION = os.getenv('S3_ENCRYPTION','AES256')
S3_KMS_KEY_ID = os.getenv('S3_KMS_KEY_ID','')
if PRIVATE_STORAGE_BACKEND not in {'local','s3'} or (PRIVATE_STORAGE_BACKEND=='s3' and not S3_BUCKET):
    raise ImproperlyConfigured('Configure a private storage backend and S3 bucket.')
if PRODUCTION and S3_ENDPOINT_URL and not S3_ENDPOINT_URL.startswith('https://'):
    raise ImproperlyConfigured('Production S3 requires HTTPS.')
PRIVATE_ROOT = Path(os.getenv('PRIVATE_ROOT_PATH',str(PRIVATE_ROOT)))

CHAT_QUEUE_ENABLED = flag('CHAT_QUEUE_ENABLED',False)
REFERENCE_RETRIEVAL_ENABLED = flag('REFERENCE_RETRIEVAL_ENABLED',False)
SEMANTIC_SEARCH_ENABLED = flag('SEMANTIC_SEARCH_ENABLED',False)
EMBEDDING_MODEL = os.getenv('EMBEDDING_MODEL','')
EMBEDDING_MODEL_ALLOWLIST = list(filter(None,os.getenv('EMBEDDING_MODEL_ALLOWLIST','').split(',')))
EMBEDDING_BASE_URL = os.getenv('EMBEDDING_BASE_URL',AVALAI_BASE_URL)
EMBEDDING_API_KEY = os.getenv('EMBEDDING_API_KEY',AVALAI_API_KEY)
SEMANTIC_MAX_CANDIDATES = int(os.getenv('SEMANTIC_MAX_CANDIDATES','20000'))
if SEMANTIC_SEARCH_ENABLED and (not EMBEDDING_MODEL or EMBEDDING_MODEL not in EMBEDDING_MODEL_ALLOWLIST):
    raise ImproperlyConfigured('Semantic search requires an explicitly allowed embedding model.')
if PRODUCTION and not EMBEDDING_BASE_URL.startswith('https://'):
    raise ImproperlyConfigured('Production embedding transport requires HTTPS.')

# Bounded optional reranker; organization external-data policy still applies.
RERANK_ENABLED = flag('RERANK_ENABLED',False)
RERANK_MODEL = os.getenv('RERANK_MODEL','cohere-rerank-v4.0-pro')
RERANK_MODEL_ALLOWLIST = list(filter(None,os.getenv('RERANK_MODEL_ALLOWLIST','').split(',')))
RERANK_BASE_URL = os.getenv('RERANK_BASE_URL',AVALAI_BASE_URL)
RERANK_API_KEY = os.getenv('RERANK_API_KEY',AVALAI_API_KEY)

# Experimental claim validation: enable only after provider acceptance testing.
AI_CLAIM_CONTRACT_ENABLED = os.getenv("AI_CLAIM_CONTRACT_ENABLED", "false").lower() == "true"
