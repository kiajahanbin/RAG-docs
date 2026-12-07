"""Private object storage; local staging is not an authorization mechanism."""
import hashlib
import tempfile
from contextlib import contextmanager
from pathlib import Path,PurePosixPath
from django.conf import settings
from django.core.exceptions import ValidationError


def validate_key(key):
    path=PurePosixPath(key)
    if not key or path.is_absolute() or '..' in path.parts or '\\' in key or ':' in key:
        raise ValidationError('کلید فایل معتبر نیست.')
    return key


def client():
    import boto3
    from botocore.config import Config
    return boto3.client('s3',endpoint_url=settings.S3_ENDPOINT_URL or None,
        region_name=settings.S3_REGION,aws_access_key_id=settings.S3_ACCESS_KEY or None,
        aws_secret_access_key=settings.S3_SECRET_KEY or None,
        config=Config(signature_version='s3v4',connect_timeout=5,read_timeout=60,retries={'max_attempts':2},s3={'addressing_style':'path'}))


def remote_key(key):
    return settings.S3_PREFIX.strip('/')+'/'+validate_key(key)


def publish(key,path):
    validate_key(key)
    if settings.PRIVATE_STORAGE_BACKEND=='s3':
        options={'ContentType':'application/octet-stream','Metadata':{'sha256':hashlib.sha256(Path(path).read_bytes()).hexdigest()}}
        if settings.S3_ENCRYPTION:
            options['ServerSideEncryption']=settings.S3_ENCRYPTION
            if settings.S3_KMS_KEY_ID:
                options['SSEKMSKeyId']=settings.S3_KMS_KEY_ID
        client().upload_file(str(path),settings.S3_BUCKET,remote_key(key),ExtraArgs=options)
        from django.db import transaction
        transaction.on_commit(lambda:Path(path).unlink(missing_ok=True))


def exists(key):
    validate_key(key)
    if settings.PRIVATE_STORAGE_BACKEND=='local':
        from .services import storage_path
        return storage_path(key).is_file()
    from botocore.exceptions import ClientError
    try:
        client().head_object(Bucket=settings.S3_BUCKET,Key=remote_key(key))
        return True
    except ClientError as exc:
        if exc.response['Error']['Code'] in {'404','NoSuchKey','NotFound'}:
            return False
        raise


@contextmanager
def local_file(key):
    validate_key(key)
    if settings.PRIVATE_STORAGE_BACKEND=='local':
        from .services import storage_path
        yield storage_path(key)
        return
    with tempfile.TemporaryDirectory(prefix='danasand-object-') as folder:
        path=Path(folder)/('document'+PurePosixPath(key).suffix)
        client().download_file(settings.S3_BUCKET,remote_key(key),str(path))
        yield path


def open_file(key):
    validate_key(key)
    if settings.PRIVATE_STORAGE_BACKEND=='local':
        from .services import storage_path
        return storage_path(key).open('rb')
    stream=tempfile.SpooledTemporaryFile(max_size=8*1024*1024,mode='w+b')
    try:
        client().download_fileobj(settings.S3_BUCKET,remote_key(key),stream)
        stream.seek(0)
        return stream
    except Exception:
        stream.close()
        raise


def delete(key):
    validate_key(key)
    if settings.PRIVATE_STORAGE_BACKEND=='s3':
        api=client()
        # Delete version history as well; a delete marker alone is not erasure.
        paginator=api.get_paginator('list_object_versions')
        for page in paginator.paginate(Bucket=settings.S3_BUCKET,Prefix=remote_key(key)):
            versions=[{'Key':v['Key'],'VersionId':v['VersionId']} for v in page.get('Versions',[])+page.get('DeleteMarkers',[]) if v['Key']==remote_key(key)]
            if versions:
                result=api.delete_objects(Bucket=settings.S3_BUCKET,Delete={'Objects':versions,'Quiet':True})
                if result.get('Errors'):
                    raise ValidationError('حذف نسخه‌های فایل در S3 کامل نشد.')
        # Unversioned objects are listed with VersionId='null' as well.
        # A final unqualified DELETE would recreate a delete marker in a versioned bucket.
    from .services import storage_path
    storage_path(key).unlink(missing_ok=True)
