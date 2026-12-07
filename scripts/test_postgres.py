"""Run the full test suite against the local Compose PostgreSQL instance."""
import os
import subprocess
import sys
from pathlib import Path
from urllib.parse import quote
from dotenv import dotenv_values

root = Path(__file__).resolve().parents[1]
values = dotenv_values(root / '.env')
environment = os.environ.copy()
user = quote(values.get('POSTGRES_USER', 'danasand_dev'), safe='')
password = quote(values['POSTGRES_PASSWORD'], safe='')
database = values.get('POSTGRES_DB', 'danasand')
environment['DATABASE_URL'] = f'postgresql://{user}:{password}@127.0.0.1:55432/{database}'
result = subprocess.run([sys.executable, 'manage.py', 'test', *(sys.argv[1:] or ['tests']), '--verbosity', '1', '--noinput'],
                        cwd=root, env=environment)
raise SystemExit(result.returncode)
