from django.urls import path
handler500 = 'app.core.request_tracking.server_error'
from app.core import views
from app.accounts import views as accounts
from app.core import product_views as product
from app.accounts import oidc, captcha_views
from django.contrib.auth import views as auth_views
from django.urls import reverse_lazy
from app.documents import views as documents

from app.core.supervisor import dashboard
from app.core import management_views, api_v1
from app.core.platform_memberships import manage as platform_memberships
from app.core.platform_roles import manage as platform_roles
from app.core.support import desk
from app.documents.status import status as document_status
from app.tenancy.resource_views import resources
from app.billing.reconciliation_views import review as ai_cost_review
from app.providers import views as provider_views

urlpatterns = [
    path('supervisor/ai-connections/',provider_views.manage,name='ai-connections'),
    path('supervisor/ai-connections/<uuid:identifier>/edit/',provider_views.manage,name='ai-connection-edit'),
    path('supervisor/ai-connections/<uuid:identifier>/probe/',provider_views.probe,name='ai-connection-probe'),
    path('supervisor/ai-costs/', ai_cost_review, name='ai-cost-review'),
    path('supervisor/ai-costs/<uuid:reservation_id>/', ai_cost_review, name='ai-cost-reconcile'),
    path('accounts/profile/', accounts.profile, name='profile'),
    path('supervisor/roles/', platform_roles, name='platform-roles'),
    path('supervisor/users/<int:user_id>/memberships/', platform_memberships, name='platform-memberships'),
    path('accounts/captcha/<uuid:challenge_id>.wav', captcha_views.image, {'audio':True}, name='captcha-audio'),
    path('api/v1/schema/', api_v1.schema, name='api-schema'),
    path('api/v1/o/<uuid:organization_id>/documents/', api_v1.documents, name='v1-documents'),
    path('api/v1/o/<uuid:organization_id>/documents/bulk-trash/', api_v1.bulk_trash, name='v1-bulk-trash'),
    path('api/v1/o/<uuid:organization_id>/documents/<uuid:document_id>/', api_v1.document, name='v1-document'),
    path('o/<uuid:organization_id>/support/', desk, name='support-desk'),
    path('o/<uuid:organization_id>/documents/<uuid:document_id>/status/', document_status, name='document-status'),
    path('o/<uuid:organization_id>/resources/<str:kind>/', resources, name='tenant-resources'),
    path('supervisor/<str:kind>/new/', management_views.edit, name='platform-create'),
    path('supervisor/<str:kind>/<str:identifier>/edit/', management_views.edit, name='platform-edit'),
    path('supervisor/<str:kind>/<str:identifier>/remove/', management_views.remove, name='platform-remove'),
    path('accounts/captcha/refresh/', captcha_views.refresh, name='captcha-refresh'),
    path('accounts/captcha/<uuid:challenge_id>.png', captcha_views.image, name='captcha-image'),
    path('supervisor/', dashboard, name='supervisor'),
    path('o/<uuid:organization_id>/graph/data/', product.graph_data, name='graph-data'),
    path('o/<uuid:organization_id>/documents/<uuid:document_id>/action/', documents.document_action, name='document-action'),
    path('o/<uuid:organization_id>/documents/<uuid:document_id>/purge/', documents.purge, name='purge'),
    path('accounts/invitation/<str:token>/', accounts.invitation, name='invitation'),
    path('accounts/oidc/', oidc.start, name='oidc-start'),
    path('accounts/oidc/callback/', oidc.callback, name='oidc-callback'),
    path('accounts/reset/', accounts.ResetRequest.as_view(), name='password_reset'),
    path('accounts/reset/sent/', auth_views.PasswordResetDoneView.as_view(template_name='accounts/reset_done.html'), name='password_reset_done'),
    path('accounts/reset/<uidb64>/<token>/', auth_views.PasswordResetConfirmView.as_view(template_name='accounts/reset_confirm.html', success_url=reverse_lazy('login')), name='password_reset_confirm'),
    path('o/<uuid:organization_id>/manage/', product.organization_admin, name='organization-admin'),
    path('o/<uuid:organization_id>/workflows/', product.workflows, name='workflows'),
    path('o/<uuid:organization_id>/billing/', product.billing, name='billing'),
    path('o/<uuid:organization_id>/reports/', product.reports, name='reports'),
    path('o/<uuid:organization_id>/reports/<uuid:report_id>/', product.report_download, name='report-download'),
    path('o/<uuid:organization_id>/collaboration/', product.collaboration, name='collaboration'),
    path('', views.home, name='home'),
    path('health/', views.health, name='health'),
    path('accounts/login/', views.login_view, name='login'),
    path('accounts/mfa/', accounts.mfa_login, name='mfa-login'),
    path('accounts/security/', accounts.security, name='security'),
    path('accounts/logout/', views.logout_view, name='logout'),
    path('accounts/logout-all/', views.logout_all, name='logout-all'),
    path('o/<uuid:organization_id>/', views.library, name='library'),
    path('o/<uuid:organization_id>/upload/', views.upload_view, name='upload'),
    path('o/<uuid:organization_id>/documents/<uuid:document_id>/', views.document_view, name='document'),
    path('o/<uuid:organization_id>/documents/<uuid:document_id>/download/', views.download, name='download'),
    path('o/<uuid:organization_id>/documents/<uuid:document_id>/share/', views.share, name='share'),
    path('o/<uuid:organization_id>/documents/<uuid:document_id>/trash/', views.trash_view, name='trash'),
    path('o/<uuid:organization_id>/documents/<uuid:document_id>/restore/', views.restore_view, name='restore'),
    path('o/<uuid:organization_id>/trash/', views.trash_list, name='trash-list'),
    path('o/<uuid:organization_id>/chat/', views.chat_view, name='chat'),
    path('o/<uuid:organization_id>/evidence/<uuid:chunk_id>/original/', views.evidence_original, name='evidence-original'),
    path('o/<uuid:organization_id>/evidence/<uuid:chunk_id>/', views.evidence, name='evidence'),
    path('o/<uuid:organization_id>/graph/', views.graph, name='graph'),
    path('o/<uuid:organization_id>/audit/', views.audit_view, name='audit'),
    path('api/o/<uuid:organization_id>/documents/', views.documents_api, name='api-documents'),
    path('api/o/<uuid:organization_id>/search/', views.search_api, name='api-search'),
]
