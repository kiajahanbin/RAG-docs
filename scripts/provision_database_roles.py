"""Provision only explicitly enumerated app privileges on the local Docker database."""
import secrets
from pathlib import Path
import psycopg
from psycopg import sql
from dotenv import dotenv_values
from database_grants import RUNTIME_READ,RUNTIME_AUTH_WRITE,TENANT_TABLES,WORKER_WRITE
root=Path(__file__).resolve().parents[1]
values=dotenv_values(root/'.env')
additions={}
for key in ['RUNTIME_DB_PASSWORD','WORKER_DB_PASSWORD']:
    if not values.get(key):
        additions[key]=secrets.token_hex(32);values[key]=additions[key]
def grant(conn,role,table,permissions):
    if not conn.execute('SELECT to_regclass(%s)',(table,)).fetchone()[0]:
        return
    conn.execute(sql.SQL('GRANT '+permissions+' ON {} TO {}').format(sql.Identifier(table),sql.Identifier(role)))
    if 'INSERT' in permissions:
        seq=conn.execute("SELECT pg_get_serial_sequence(%s,'id')",(table,)).fetchone()[0] if conn.execute("SELECT 1 FROM information_schema.columns WHERE table_schema='public' AND table_name=%s AND column_name='id'",(table,)).fetchone() else None
        if seq:
            conn.execute(sql.SQL('GRANT USAGE ON SEQUENCE {} TO {}').format(sql.Identifier(*seq.split('.')),sql.Identifier(role)))
with psycopg.connect(host='127.0.0.1',port=55432,dbname=values.get('POSTGRES_DB','danasand'),
    user=values.get('POSTGRES_USER','danasand_dev'),password=values['POSTGRES_PASSWORD'],connect_timeout=10) as conn:
    for role,key in [('danasand_runtime','RUNTIME_DB_PASSWORD'),('danasand_worker','WORKER_DB_PASSWORD')]:
        if not conn.execute('SELECT 1 FROM pg_roles WHERE rolname=%s',(role,)).fetchone():
            conn.execute(sql.SQL('CREATE ROLE {}').format(sql.Identifier(role)))
        conn.execute(sql.SQL('ALTER ROLE {} LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT NOBYPASSRLS PASSWORD {}').format(sql.Identifier(role),sql.Literal(values[key])))
        conn.execute(sql.SQL('GRANT CONNECT ON DATABASE {} TO {}').format(sql.Identifier(values.get('POSTGRES_DB','danasand')),sql.Identifier(role)))
        conn.execute(sql.SQL('GRANT USAGE ON SCHEMA public TO {}').format(sql.Identifier(role)))
    for table in RUNTIME_READ:
        grant(conn,'danasand_runtime',table,'SELECT')
    for table,permissions in RUNTIME_AUTH_WRITE.items():
        grant(conn,'danasand_runtime',table,permissions)
    for name in TENANT_TABLES:
        grant(conn,'danasand_runtime','core_'+name,'SELECT,INSERT,UPDATE,DELETE')
        grant(conn,'danasand_worker','core_'+name,'SELECT')
    grant(conn,'danasand_runtime','core_auditevent','SELECT,INSERT')
    for table in ['auth_user','core_providercapability']:
        grant(conn,'danasand_worker',table,'SELECT')
    for name in WORKER_WRITE:
        grant(conn,'danasand_worker','core_'+name,'SELECT,INSERT,UPDATE,DELETE')
    grant(conn,'danasand_worker','core_auditevent','SELECT,INSERT')
    grant(conn,'danasand_worker','core_airequestattempt','UPDATE')
    grant(conn,'danasand_worker','core_budget','SELECT,UPDATE')
    grant(conn,'danasand_worker','core_aiconnection','SELECT')
    grant(conn,'danasand_worker','core_aiconnectionstate','SELECT,UPDATE')
    grant(conn,'danasand_worker','core_providercooldownstate','SELECT,INSERT,UPDATE')
    grant(conn,'danasand_worker','core_budgetperiod','SELECT,INSERT')
    grant(conn,'danasand_worker','core_reservation','SELECT,INSERT,UPDATE')
    grant(conn,'danasand_worker','core_ledgerentry','SELECT,INSERT')
if additions:
    with (root/'.env').open('a',encoding='utf-8') as target:
        target.write('\n'+'\n'.join(k+'='+v for k,v in additions.items())+'\n')
print('Explicit application privileges provisioned, including AI cost accounting. No schema, migration, supervisor-role, invoice or payment write permissions were granted.')
