import ipaddress
import socket
from urllib.parse import urlsplit
from django.core.exceptions import ValidationError
from app.accounts.security import cipher


def validate_endpoint(value,local=False,resolve=False):
    try:
        url=urlsplit(value)
        if url.scheme not in {'https','http'} or not url.hostname or url.username or url.password or url.query or url.fragment:
            raise ValueError()
        if not local and url.scheme!='https':
            raise ValueError()
        port=url.port or (443 if url.scheme=='https' else 80)
        if any(c.isspace() for c in value) or '\\' in value:
            raise ValueError()
        addresses=[]
        try:addresses=[ipaddress.ip_address(url.hostname)]
        except ValueError:
            if url.hostname.lower() in {'localhost','host.docker.internal'} and not local:
                raise ValueError()
            if resolve:
                addresses=[ipaddress.ip_address(row[4][0]) for row in socket.getaddrinfo(url.hostname,port,type=socket.SOCK_STREAM)]
        for address in addresses:
            if address.is_link_local or address.is_multicast or address.is_unspecified or (not local and not address.is_global):
                raise ValueError()
    except (ValueError,OSError):
        raise ValidationError('آدرس سرویس معتبر یا مجاز نیست؛ HTTP و شبکهٔ خصوصی فقط با انتخاب اتصال محلی مجازند.') from None
    return value.rstrip('/')


def encrypt_key(value):return cipher().encrypt(value.encode()).decode()
def decrypt_key(value):return cipher().decrypt(value.encode()).decode()
