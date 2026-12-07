"""Trusted host launcher. The application never receives Docker socket access."""
import argparse
import hashlib
import json
import subprocess
import time
from pathlib import Path


def command(directory, filename, image):
    if Path(filename).name != filename or not filename.startswith('document.'):
        raise ValueError('Invalid conversion input')
    source = (directory / 'input').resolve()
    output = (directory / 'output').resolve()
    if not source.is_relative_to(directory.resolve()) or not output.is_relative_to(directory.resolve()):
        raise ValueError('Conversion paths escape job directory')
    name = 'danasand-convert-' + hashlib.sha256(str(directory.resolve()).encode()).hexdigest()[:24]
    return ['docker', 'run', '--name', name, '--rm', '--network', 'none', '--read-only', '--user', '65534:65534',
        '--cap-drop', 'ALL', '--security-opt', 'no-new-privileges', '--memory', '768m', '--cpus', '1',
        '--pids-limit', '96', '--tmpfs', '/tmp:rw,noexec,nosuid,size=512m,mode=1777',
        '--mount', f'type=bind,source={source},target=/input,readonly',
        '--mount', f'type=bind,source={output},target=/output', image, filename]


def run_once(spool, image):
    spool.mkdir(parents=True, exist_ok=True)
    (spool / 'launcher-heartbeat').touch()
    for request in spool.glob('*/request.json'):
        directory = request.parent.resolve()
        if not directory.is_relative_to(spool.resolve()):
            continue
        if (directory / 'finished').exists():
            if ((directory / 'consumed').exists() or (directory / 'cancelled').exists()
                    or time.time() - (directory / 'finished').stat().st_mtime > 3600):
                # Delete only bounded converter artifacts, never recurse through mounts.
                for folder in ('input', 'output'):
                    target = (directory / folder).resolve()
                    if target.is_relative_to(directory):
                        for artifact in target.iterdir():
                            if artifact.is_file() and not artifact.is_symlink():
                                artifact.unlink(missing_ok=True)
            continue
        # Atomic marker: one launcher owns this job. A crashed launcher is inspected
        # by an operator; the application's lease creates a fresh fenced directory.
        try:
            if (directory / 'cancelled').exists():
                raise ValueError('Cancelled conversion')
            with (directory / 'claimed').open('x'):
                pass
        except FileExistsError:
            continue
        try:
            manifest = json.loads(request.read_text(encoding='utf-8'))
            output = directory / 'output'
            output.chmod(0o777)
            invocation = command(directory, manifest['filename'], image)
            try:
                subprocess.run(invocation, check=True, timeout=300,
                    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            finally:
                subprocess.run(['docker', 'rm', '-f', invocation[3]], timeout=30,
                    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except Exception as exc:
            print(f'Converter failed: {type(exc).__name__}', flush=True)
            target = directory / 'output/result.json'
            target.write_text('{"error":"CONVERTER_FAILED"}', encoding='utf-8')
        (directory / 'finished').touch()


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--spool', type=Path, required=True)
    parser.add_argument('--image', default='danasand-converter:local')
    parser.add_argument('--watch', action='store_true')
    args = parser.parse_args()
    while True:
        run_once(args.spool, args.image)
        if not args.watch:
            break
        time.sleep(1)
