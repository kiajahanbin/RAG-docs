"""Quiesced encrypted backup and isolated restore drill; never overwrites live data."""
import hashlib,io,json,os,subprocess,sys,tarfile,tempfile,time,uuid
from pathlib import Path
from urllib.parse import quote
from cryptography.fernet import Fernet
from dotenv import dotenv_values
import psycopg
from psycopg import sql
root=Path(__file__).resolve().parents[1]
values=dotenv_values(root/'.env')
compose=['docker','compose','--env-file','.env','-f','compose.yaml','-f','compose.test.yaml']
options=dict(host='127.0.0.1',port=55432,user=values.get('POSTGRES_USER','danasand_dev'),password=values['POSTGRES_PASSWORD'],dbname=values.get('POSTGRES_DB','danasand'),connect_timeout=10)
def run(args,**kwargs):
    return subprocess.run(args,cwd=root,check=True,capture_output=True,timeout=300,**kwargs)
def add(archive,name,content):
    info=tarfile.TarInfo(name);info.size=len(content);archive.addfile(info,io.BytesIO(content))
# Fail before pausing services if local dependencies/configuration are incomplete.
os.environ.setdefault('DJANGO_SETTINGS_MODULE','app.config.settings')
sys.path.insert(0,str(root))
import django
django.setup()
from app.documents.storage import open_file,validate_key
catalog_queries={
    'policies': "SELECT tablename,policyname,permissive,roles::text,cmd,qual,with_check FROM pg_policies WHERE schemaname='public' ORDER BY tablename,policyname",
    'rls_flags': "SELECT relname,relrowsecurity,relforcerowsecurity FROM pg_class JOIN pg_namespace n ON n.oid=relnamespace WHERE n.nspname='public' AND relkind='r' ORDER BY relname",
    'definer_functions': "SELECT proname,pg_get_function_identity_arguments(p.oid),proowner::regrole::text,proacl::text,proconfig::text FROM pg_proc p JOIN pg_namespace n ON n.oid=pronamespace WHERE n.nspname='public' AND prosecdef ORDER BY proname,pg_get_function_identity_arguments(p.oid)",
}
started=time.monotonic()
active=run(compose+['ps','--services','--status','running']).stdout.decode().split()
writers=[s for s in ['web','worker','scheduler'] if s in active]
cipher=Fernet(values['SECURITY_ENCRYPTION_KEY'].encode())
backup_root=(root/'var/backups').resolve();backup_root.mkdir(parents=True,exist_ok=True)
name='danasand_restore_'+uuid.uuid4().hex
snapshot_time=time.time()
try:
    if writers:
        run(compose+['stop','--timeout','60']+writers)
    with psycopg.connect(**options,autocommit=True) as conn:
        tables=[r[0] for r in conn.execute("SELECT tablename FROM pg_tables WHERE schemaname='public' ")]
        security={name:[list(row) for row in conn.execute(query)] for name,query in catalog_queries.items()}
        counts={table:conn.execute(sql.SQL('SELECT count(*) FROM {}').format(sql.Identifier(table))).fetchone()[0] for table in tables}
        keys=[r[0] for r in conn.execute("SELECT storage_key FROM core_version UNION SELECT storage_key FROM core_report WHERE storage_key<>''")]
        # Keep ACLs: SECURITY DEFINER functions must not regain PUBLIC EXECUTE after restore.
        dump=run(compose+['exec','-T','postgres','sh','-c','pg_dump --no-owner -U "$POSTGRES_USER" "$POSTGRES_DB"']).stdout
        stream=io.BytesIO();hashes={}
        # Use the configured private-store adapter, without connecting Django to production.
        os.environ.setdefault('DJANGO_SETTINGS_MODULE','app.config.settings')
        sys.path.insert(0,str(root));import django;django.setup()
        from app.documents.storage import open_file,validate_key
        with tarfile.open(fileobj=stream,mode='w:gz') as archive:
            add(archive,'database.sql',dump)
            for key in keys:
                validate_key(key)
                with open_file(key) as source:
                    content=source.read()
                hashes[key]=hashlib.sha256(content).hexdigest()
                add(archive,'private/'+key,content)
            manifest={'security':security,'tables':counts,'files':hashes,'captured_at':snapshot_time,'quiesced_services':writers}
            add(archive,'manifest.json',json.dumps(manifest).encode())
        archive_path=backup_root/(name+'.tar.gz.fernet')
        archive_path.write_bytes(cipher.encrypt(stream.getvalue()))
finally:
    if writers:
        run(compose+['start']+writers)
downtime=time.monotonic()-started
# Read the latest deletion journal AFTER the snapshot; do not trust the old archive alone.
with psycopg.connect(**options,autocommit=True) as conn:
    rows=[{'document_id':str(r[0]),'keys':r[1],'completed':r[2]} for r in conn.execute('SELECT document_id,keys,completed FROM core_deletionrecord')]
    journal=backup_root/(name+'.deletions.fernet')
    journal.write_bytes(cipher.encrypt(json.dumps(rows).encode()))
    conn.execute(sql.SQL('CREATE DATABASE {}').format(sql.Identifier(name)))
    try:
        with tempfile.TemporaryDirectory(prefix='drill-',dir=backup_root) as temp:
            target=Path(temp).resolve()
            assert target.is_relative_to(backup_root)
            with tarfile.open(fileobj=io.BytesIO(cipher.decrypt(archive_path.read_bytes())),mode='r:gz') as archive:
                manifest=json.load(archive.extractfile('manifest.json'))
                dump=archive.extractfile('database.sql').read()
                for key,digest in manifest['files'].items():
                    path=(target/'private'/key).resolve()
                    if not path.is_relative_to(target/'private'):
                        raise ValueError('Unsafe archive path')
                    content=archive.extractfile('private/'+key).read()
                    if hashlib.sha256(content).hexdigest()!=digest:
                        raise ValueError('Backup checksum mismatch')
                    path.parent.mkdir(parents=True,exist_ok=True);path.write_bytes(content)
            run(compose+['exec','-T','postgres','sh','-c','exec psql -X -v ON_ERROR_STOP=1 --single-transaction -U "$POSTGRES_USER" -d "$1"','restore',name],input=dump)
            with psycopg.connect(**dict(options,dbname=name)) as restored:
                for table,count in manifest['tables'].items():
                    assert restored.execute(sql.SQL('SELECT count(*) FROM {}').format(sql.Identifier(table))).fetchone()[0]==count,table
                for label,query in catalog_queries.items():
                    assert [list(row) for row in restored.execute(query)]==manifest['security'][label],label
                policies=restored.execute("SELECT count(*) FROM pg_policies WHERE schemaname='public'").fetchone()[0]
            env=os.environ.copy()
            env['DATABASE_URL']='postgresql://'+quote(options['user'],safe='')+':'+quote(options['password'],safe='')+'@127.0.0.1:55432/'+name
            env['PRIVATE_ROOT_PATH']=str(target/'private');env['PRIVATE_STORAGE_BACKEND']='local'
            run([sys.executable,'manage.py','replay_deletion_journal',str(journal)],env=env)
            with psycopg.connect(**dict(options,dbname=name)) as restored:
                for row in rows:
                    found=restored.execute('SELECT lifecycle FROM core_document WHERE id=%s',(row['document_id'],)).fetchone()
                    assert not found or found[0] in {'PURGED','PURGE_PENDING'}
    finally:
        conn.execute(sql.SQL('DROP DATABASE {} WITH (FORCE)').format(sql.Identifier(name)))
result={'security_catalogs_verified':list(catalog_queries),'tables_verified':len(counts),'files_verified':len(hashes),'rls_policies':policies,'deletions_replayed':len(rows),'writer_pause_seconds':round(downtime,2),'drill_seconds':round(time.monotonic()-started,2),'archive':archive_path.name}
(backup_root/'latest-drill.json').write_text(json.dumps(result,indent=2))
print(json.dumps(result))
