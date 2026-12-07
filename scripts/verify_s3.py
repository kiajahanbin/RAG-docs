"""Exercise the S3 adapter against a real local S3-compatible service."""
import os,sys,uuid
from pathlib import Path
from dotenv import dotenv_values
root=Path(__file__).resolve().parents[1];sys.path.insert(0,str(root))
values=dotenv_values(root/'.env')
os.environ.setdefault('DJANGO_SETTINGS_MODULE','app.config.settings')
import django;django.setup()
from django.test import override_settings
from app.documents.storage import client,publish,open_file,exists,delete,local_file
import tempfile
bucket='danasand-verification-'+uuid.uuid4().hex[:12]
with override_settings(PRIVATE_STORAGE_BACKEND='s3',S3_ENDPOINT_URL='http://127.0.0.1:59000',
    S3_BUCKET=bucket,S3_ACCESS_KEY=values['S3_TEST_ACCESS_KEY'],S3_SECRET_KEY=values['S3_TEST_SECRET_KEY'],
    S3_ENCRYPTION='',S3_PREFIX='private'):
    api=client();api.create_bucket(Bucket=bucket)
    try:
        api.put_bucket_versioning(Bucket=bucket,VersioningConfiguration={'Status':'Enabled'})
        with tempfile.TemporaryDirectory() as directory:
            source=Path(directory)/'source.txt'
            for content in [b'first version',b'second private version']:
                source.write_bytes(content);publish('org/test.txt',source)
            assert exists('org/test.txt')
            with open_file('org/test.txt') as content:
                assert content.read()==b'second private version'
            with local_file('org/test.txt') as path:
                assert path.read_bytes()==b'second private version'
            assert not path.exists()
            delete('org/test.txt')
            assert not exists('org/test.txt')
            assert not api.list_object_versions(Bucket=bucket).get('Versions')
            assert not api.list_object_versions(Bucket=bucket).get('DeleteMarkers')
        print('S3 real-service roundtrip, temporary extraction and all-version erasure passed. Local test uses no KMS; production SSE is separate.')
    finally:
        api.delete_bucket(Bucket=bucket)
