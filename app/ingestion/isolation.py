import json
import shutil
import socket
import struct
import time
from pathlib import Path
from django.conf import settings
from .extract import ExtractionError


def scan_file(path):
    if not settings.ANTIVIRUS_HOST:
        raise ExtractionError('ANTIVIRUS_UNAVAILABLE')
    try:
        with socket.create_connection((settings.ANTIVIRUS_HOST, settings.ANTIVIRUS_PORT), timeout=30) as sock:
            sock.sendall(b'zINSTREAM\x00')
            with Path(path).open('rb') as source:
                while block := source.read(64 * 1024):
                    sock.sendall(struct.pack('!I', len(block)) + block)
            sock.sendall(struct.pack('!I', 0))
            reply = bytearray()
            while len(reply) < 4096:
                part = sock.recv(4096 - len(reply))
                if not part:
                    break
                reply.extend(part)
                if b'\x00' in part:
                    break
    except OSError:
        raise ExtractionError('ANTIVIRUS_UNAVAILABLE') from None
    if bytes(reply).rstrip(b'\x00\n') != b'stream: OK':
        raise ExtractionError('ANTIVIRUS_REJECTED')


def isolated_extract(path, job_id, fence):
    root = settings.CONVERTER_SPOOL_ROOT
    if not root:
        raise ExtractionError('ISOLATED_PROCESSOR_REQUIRED')
    directory = Path(root) / f'{job_id}-{fence}'
    directory.mkdir(parents=True, exist_ok=False)
    input_dir, output_dir = directory / 'input', directory / 'output'
    input_dir.mkdir()
    output_dir.mkdir()
    # Celery can use umask 077; the separate unprivileged converter must be able
    # to traverse its dedicated input mount and write its dedicated output mount.
    input_dir.chmod(0o755)
    output_dir.chmod(0o777)
    suffix = Path(path).suffix.lower()
    shutil.copyfile(path, input_dir / ('document' + suffix))
    (input_dir / ('document' + suffix)).chmod(0o644)
    manifest = {'filename': 'document' + suffix}
    temporary = directory / 'request.tmp'
    temporary.write_text(json.dumps(manifest), encoding='utf-8')
    temporary.replace(directory / 'request.json')
    deadline = time.monotonic() + settings.CONVERTER_TIMEOUT_SECONDS
    while time.monotonic() < deadline:
        result = output_dir / 'result.json'
        if result.is_file():
            if result.stat().st_size > 10 * 1024 * 1024:
                raise ExtractionError('CONVERTER_OUTPUT_LIMIT')
            try:
                payload = json.loads(result.read_text(encoding='utf-8'))
            finally:
                (directory / 'consumed').touch()
            if not isinstance(payload, dict):
                raise ExtractionError('CONVERTER_OUTPUT_INVALID')
            if payload.get('error'):
                raise ExtractionError('CONVERTER_FAILED')
            blocks = payload.get('blocks')
            if not isinstance(blocks, list) or len(blocks) > 10000:
                raise ExtractionError('CONVERTER_OUTPUT_INVALID')
            for block in blocks:
                if not isinstance(block, list) or len(block) not in {2, 3, 4} or not all(isinstance(x, str) for x in block[:3]) or len(block[0]) > 100:
                    raise ExtractionError('CONVERTER_OUTPUT_INVALID')
                if len(block) >= 3 and block[2] not in {'original', 'ocr'}:
                    raise ExtractionError('CONVERTER_OUTPUT_INVALID')
                if len(block)==4 and (not isinstance(block[3],dict) or
                        not set(block[3]) <= {'ocr_fallback','numeric_disagreement'} or
                        any(type(value) is not bool for value in block[3].values())):
                    raise ExtractionError('CONVERTER_OUTPUT_INVALID')
            if sum(len(b[1]) for b in blocks) > 5_000_000:
                raise ExtractionError('CONVERTER_OUTPUT_LIMIT')
            return blocks
        time.sleep(0.5)
    raise ExtractionError('CONVERTER_TIMEOUT')
