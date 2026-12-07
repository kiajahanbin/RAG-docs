"""Create missing local secrets without displaying or replacing existing values."""
import secrets
from pathlib import Path
from cryptography.fernet import Fernet
from dotenv import dotenv_values

root = Path(__file__).resolve().parents[1]
path = root / '.env'
if not path.exists():
    path.write_text((root / '.env.example').read_text(encoding='utf-8'), encoding='utf-8')
values = dotenv_values(path)
updates = {
    'DJANGO_SECRET_KEY': secrets.token_urlsafe(48),
    'POSTGRES_PASSWORD': secrets.token_hex(32),
    'SECURITY_ENCRYPTION_KEY': Fernet.generate_key().decode(),
}
lines = path.read_text(encoding='utf-8').splitlines()
for key, value in updates.items():
    if values.get(key):
        continue
    lines = [line for line in lines if not line.startswith(key + '=')]
    lines.append(key + '=' + value)
path.write_text('\n'.join(lines) + '\n', encoding='utf-8')
print('Local environment ready; existing secrets preserved.')
