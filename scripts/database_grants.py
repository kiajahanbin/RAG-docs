"""Explicit grants for local application roles. No ALL TABLES or default privileges."""
RUNTIME_READ = [
'core_aiconnection','core_aiconnectionstate',
'core_providercooldownstate',
'core_budgetperiod',
'auth_user','django_session','core_accountsession','core_mfadevice','core_recoverycode',
'core_externalidentity','core_challenge','core_loginthrottle','core_platformsupervisor',
'core_budget','core_reservation','core_ledgerentry','core_platformauditevent','core_usertombstone','core_providercapability','core_serviceheartbeat']
RUNTIME_AUTH_WRITE = {
'core_aiconnection':'INSERT,UPDATE','core_aiconnectionstate':'INSERT,UPDATE',
'core_providercooldownstate':'INSERT,UPDATE',
'core_budgetperiod':'INSERT',
'core_budget':'INSERT,UPDATE',
'core_reservation':'INSERT,UPDATE','core_ledgerentry':'INSERT',
'auth_user':'INSERT,UPDATE','django_session':'INSERT,UPDATE,DELETE',
'core_accountsession':'INSERT,UPDATE,DELETE','core_mfadevice':'INSERT,UPDATE,DELETE',
'core_recoverycode':'INSERT,UPDATE,DELETE','core_externalidentity':'DELETE',
'core_challenge':'INSERT,UPDATE,DELETE','core_loginthrottle':'INSERT,UPDATE',
'core_platformauditevent':'INSERT','core_usertombstone':'INSERT'}
TENANT_TABLES = [
'chunkembedding','organization','role','membership','document','version','grant','chunk','documentlabel','job',
'conversation','message','message_dependencies','airequestattempt','invitation','team','team_users',
'folder','scopedgrant','workflowdefinition','workflowinstance','workflowtransition','graphentity',
'entityfact','graphedge','graphedge_evidence','report','report_dependencies','reportschedule',
'comment','favorite','notification','ticket','ticketreply','outbox','deletionrecord','extractionrevision']
# Invoice/payment writes remain absent; supervisor budget configuration is separate.
WORKER_WRITE = ['airequestattempt','chunkembedding','document','version','chunk','job','outbox','deletionrecord','organization',
'message','report','report_dependencies','graphedge','graphedge_evidence','entityfact',
'documentlabel','grant','comment','favorite','notification','scopedgrant','extractionrevision',
'serviceheartbeat','challenge']
