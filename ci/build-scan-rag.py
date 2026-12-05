#!/usr/bin/env python3
"""Build/quét RAG từ Git objects bằng BuildKit rootless; không publish hoặc gọi model."""
import argparse
import fcntl
import hashlib
import importlib.util
import json
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import subprocess
import tarfile
import tempfile
import time

SPEC = importlib.util.spec_from_file_location('rag_build_common', Path(__file__).with_name('build-scan-frontend.py'))
COMMON = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(COMMON)
require = COMMON.require
PREFIX = 'llmops-model-eval-db-design'
REQUIRED = {'.dockerignore', 'rag_prototype/Dockerfile', 'rag_prototype/requirements.cpu.lock',
            'rag_prototype/service.py', 'rag_prototype/tests/test_prototype.py',
            'datasets_raw/bidding_knowledge_corpus.jsonl'}
CMD = ['python', '-m', 'uvicorn', 'rag_prototype.service:app', '--host', '0.0.0.0', '--port', '8000', '--workers', '1']
LABEL = 'org.opencontainers.image.revision'


def source_files(repo, expected):
    require(re.fullmatch('[a-f0-9]{40}', expected or ''), 'Cần commit SHA đầy đủ.')
    require(COMMON.git(repo, 'rev-parse', 'HEAD^{commit}').decode().strip() == expected, 'HEAD khác commit cần build.')
    require(Path(COMMON.git(repo, 'rev-parse', '--show-toplevel').decode().strip()).resolve() == repo.resolve(), 'Cần root checkout.')
    entries = COMMON.git(repo, 'ls-tree', '-rz', expected, '--', PREFIX + '/rag_prototype/',
                         PREFIX + '/.dockerignore', PREFIX + '/datasets_raw/bidding_knowledge_corpus.jsonl')
    files = {}
    for entry in filter(None, entries.split(b'\0')):
        metadata, raw = entry.split(b'\t', 1)
        mode, kind, oid = metadata.split()
        path = PurePosixPath(os.fsdecode(raw))
        require(not path.is_absolute() and '..' not in path.parts and '\\' not in str(path) and ':' not in str(path), 'Đường dẫn Git không an toàn.')
        require(kind == b'blob' and mode in (b'100644', b'100755'), 'Không nhận symlink/submodule.')
        relative = path.relative_to(PREFIX)
        # Template không cần trong image; không đưa bất kỳ .env thực nào vào context.
        if str(relative) == 'rag_prototype/.env.example':
            continue
        require(not any(part.startswith('.env') or part in ('artifacts', '.venv', '__pycache__', '.hf-cache', 'qdrant_storage', '.git') for part in relative.parts), 'Context có file nhạy cảm/cache được track.')
        require(relative.suffix not in ('.pem', '.key', '.p12'), 'Không đưa key/certificate vào context.')
        data = COMMON.git(repo, 'cat-file', 'blob', oid.decode())
        require(len(data) <= 32 * 1024**2, 'File context quá lớn.')
        files[str(relative)] = (data, int(mode, 8) & 0o777)
    require(REQUIRED <= files.keys() and len(files) <= 512 and sum(len(v[0]) for v in files.values()) <= 64 * 1024**2, 'Context RAG thiếu hoặc vượt giới hạn.')
    aliases = set()
    external = 0
    for image, alias in re.findall(r'^FROM\s+(\S+)(?:\s+AS\s+(\S+))?\s*$', files['rag_prototype/Dockerfile'][0].decode(), re.I | re.M):
        if image != 'scratch' and image not in aliases:
            require(re.fullmatch(r'[^\s@]+@sha256:[a-f0-9]{64}', image), 'Base image phải pin SHA-256.')
            external += 1
        if alias:
            aliases.add(alias)
    require(external > 0, 'Thiếu base image đã pin.')
    return files


def resources(workspace):
    memory = {line.split(':')[0]: int(line.split()[1]) for line in Path('/proc/meminfo').read_text().splitlines() if line.startswith(('MemTotal:', 'MemAvailable:'))}
    result = {'cpu': os.cpu_count(), 'memory_total_mib': memory['MemTotal'] // 1024,
              'memory_available_mib': memory['MemAvailable'] // 1024,
              'disk_available_mib': shutil.disk_usage(workspace).free // 1024**2}
    require(result['memory_available_mib'] >= 2048, 'Cần ít nhất 2 GiB RAM khả dụng trước build RAG.')
    require(result['disk_available_mib'] >= 20 * 1024, 'Cần ít nhất 20 GiB disk trống trước build RAG.')
    return result


def image_identity(path, expected):
    with tarfile.open(path, 'r:') as archive:
        def read(name):
            member = archive.getmember(name)
            require(member.isfile() and 0 < member.size <= 1024**2, 'Metadata archive sai loại/kích thước.')
            return archive.extractfile(member).read()
        manifest = json.loads(read('manifest.json'))
        require(isinstance(manifest, list) and len(manifest) == 1, 'Cần đúng một image RAG.')
        content = read(manifest[0]['Config'])
        config = json.loads(content)
    require(config.get('os') == 'linux' and config.get('architecture') == 'amd64', 'Sai platform RAG.')
    runtime = config.get('config', {})
    require(runtime.get('Cmd') == CMD and runtime.get('Labels', {}).get(LABEL) == expected, 'Sai command/revision RAG.')
    require(not any(item.split('=', 1)[0].startswith(('AWS_', 'OPENAI_')) for item in runtime.get('Env', [])), 'Image có biến credential/provider.')
    return 'sha256:' + hashlib.sha256(content).hexdigest()


def execute(args):
    require(os.geteuid() != 0, 'Chạy bằng user Jenkins thường.')
    repo, workspace = Path(args.repo), Path(args.workspace)
    require(repo.is_absolute() and repo.is_dir() and not repo.is_symlink(), 'Repo không hợp lệ.')
    require(workspace.is_absolute() and workspace.is_dir() and not workspace.is_symlink() and workspace.stat().st_uid == os.geteuid(), 'Workspace sai owner.')
    require(not workspace.resolve().is_relative_to(repo.resolve()), 'Artifact workspace phải ngoài checkout.')
    require(all(Path(p).is_absolute() and os.access(p, os.X_OK) for p in (args.buildctl, args.trivy)), 'Thiếu tool executable.')
    files = source_files(repo, args.expected_commit)
    summary = {'scope': 'rag_build_scan_only', 'source_commit': args.expected_commit,
               'context_files': len(files), 'context_bytes': sum(len(v[0]) for v in files.values()),
               'resources_before': resources(workspace), 'model_called': False, 'published': False,
               'runtime_smoke_verified': False, 'quality_verified': False}
    root = workspace / 'rag-image-reviews'
    require(not root.is_symlink(), 'Artifact root không được là symlink.')
    if args.action == 'plan':
        return 0, dict(summary, status='PLAN', output_root=str(root))
    root.mkdir(mode=0o700, exist_ok=True)
    require(root.stat().st_uid == os.geteuid(), 'Artifact root sai owner.')
    # Dùng chung lock với frontend để không chạy hai build lớn song song.
    shared = workspace / 'frontend-image-reviews'
    require(not shared.is_symlink(), 'Lock root không được là symlink.')
    shared.mkdir(mode=0o700, exist_ok=True)
    require(shared.stat().st_uid == os.geteuid(), 'Lock root sai owner.')
    lock = shared / '.build.lock'
    require(not lock.is_symlink(), 'Lock không được là symlink.')
    with lock.open('a') as stream:
        try:
            fcntl.flock(stream.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise ValueError('Đang có build frontend/RAG khác.')
        output = Path(tempfile.mkdtemp(prefix='run-', dir=root))
        summary['artifacts'] = str(output)
        started = time.monotonic()
        environment = COMMON.safe_env()
        (output / 'empty-docker-config').mkdir(mode=0o700)
        environment['DOCKER_CONFIG'] = str(output / 'empty-docker-config')
        (output / 'source-manifest.json').write_text(json.dumps({'source_commit': args.expected_commit, 'files': {name: {'sha256': hashlib.sha256(data).hexdigest(), 'bytes': len(data)} for name, (data, _) in files.items()}}, sort_keys=True) + '\n')
        try:
            image = output / 'image.tar'
            with tempfile.TemporaryDirectory(prefix='context-', dir=output) as temporary:
                context = Path(temporary)
                for name, (data, mode) in files.items():
                    target = context / name
                    target.parent.mkdir(parents=True, exist_ok=True)
                    for parent in target.parents:
                        if parent == context:
                            break
                        parent.chmod(0o755)
                    target.write_bytes(data)
                    target.chmod(mode)
                command = [args.buildctl, '--addr', COMMON.ADDRESS, 'build', '--frontend', 'dockerfile.v0',
                           '--local', 'context=' + str(context), '--local', 'dockerfile=' + str(context),
                           '--opt', 'filename=rag_prototype/Dockerfile', '--opt', 'platform=linux/amd64',
                           '--opt', 'label:' + LABEL + '=' + args.expected_commit, '--progress', 'plain',
                           '--output', 'type=docker,name=nt548-rag:review-' + args.expected_commit[:12] + ',dest=' + str(image),
                           '--metadata-file', str(output / 'build-metadata.json')]
                require(COMMON.command(command, output / 'build.log', output, environment, 1800) == 0, 'Build RAG lỗi; chưa scan hoặc publish.')
            identity = image_identity(image, args.expected_commit)
            before = COMMON.checksum(image)
            report = output / 'trivy.json'
            command = [args.trivy, 'image', '--config', '', '--input', str(image), '--scanners', 'vuln',
                       '--severity', 'HIGH,CRITICAL', '--exit-code', '1', '--format', 'json', '--list-all-pkgs',
                       '--output', str(report), '--ignorefile', '/dev/null', '--cache-dir', str(workspace / '.cache/trivy'), '--timeout', '10m', '--no-progress']
            code = COMMON.command(command, output / 'scan.log', output, environment, 660)
            require(code in (0, 1), 'Trivy lỗi vận hành.')
            database = output / 'trivy-db-version.json'
            require(COMMON.command([args.trivy, '--config', '', '--cache-dir', str(workspace / '.cache/trivy'), '--version', '--format', 'json'], database, output, environment, 30) == 0, 'Thiếu metadata Trivy DB.')
            findings = COMMON.scan_summary(report, identity, database, os_family='wolfi', package_type='wolfi', require_python=True)
            require(COMMON.checksum(image) == before and (code == 0) == (findings['high_critical'] == 0), 'Archive/exit code scan không khớp.')
            summary.update(status='PASS' if code == 0 else 'FAIL', config_digest=identity, archive_sha256=before, **findings)
        except (OSError, ValueError, KeyError, TypeError, AttributeError, tarfile.TarError, subprocess.TimeoutExpired) as error:
            code = 2
            summary.update(status='ERROR', error=str(error) if isinstance(error, ValueError) else type(error).__name__)
        summary['elapsed_seconds'] = round(time.monotonic() - started, 3)
        (output / 'summary.json').write_text(json.dumps(summary, sort_keys=True) + '\n')
        return code, summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--action', choices=('plan', 'run'), default='plan')
    for name in ('repo', 'expected-commit', 'buildctl', 'trivy'):
        parser.add_argument('--' + name, required=True)
    parser.add_argument('--workspace', default='/var/lib/jenkins-agent')
    parser.add_argument('--summary-output')
    args = parser.parse_args()
    previous = os.umask(0o077)
    try:
        if args.summary_output:
            candidate = Path(args.summary_output)
            if not candidate.is_absolute():
                candidate = Path(args.repo) / candidate
            base = Path(args.repo) / '.ci-rag-review'
            require(args.action == 'run' and candidate.parent == base and re.fullmatch(r'build-[1-9][0-9]{0,8}-image.json', candidate.name), 'Sai đường dẫn metadata Jenkins.')
            require(not base.is_symlink() and not candidate.exists() and not candidate.is_symlink(), 'Metadata đã có hoặc là symlink; dừng trước build.')
            if base.exists():
                require(base.is_dir() and base.stat().st_uid == os.geteuid() and base.stat().st_mode & 0o077 == 0, 'Metadata root sai owner/quyền; dừng trước build.')
        code, result = execute(args)
        if args.summary_output:
            base = Path(args.repo) / '.ci-rag-review'
            path = Path(args.summary_output)
            if not path.is_absolute():
                path = Path(args.repo) / path
            require(path.parent == base and re.fullmatch(r'build-[1-9][0-9]{0,8}-image.json', path.name), 'Sai đường dẫn metadata Jenkins.')
            require(not base.is_symlink(), 'Metadata root không được là symlink.')
            base.mkdir(mode=0o700, exist_ok=True)
            require(base.stat().st_uid == os.geteuid() and base.stat().st_mode & 0o077 == 0, 'Metadata root sai owner/quyền.')
            with path.open('x', encoding='utf-8') as stream:
                json.dump(result, stream, ensure_ascii=False, allow_nan=False)
                stream.write('\n')
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        code, result = 2, {'status': 'ERROR', 'error': str(error) if isinstance(error, ValueError) else type(error).__name__}
    finally:
        os.umask(previous)
    print(json.dumps(result, ensure_ascii=False))
    return code


if __name__ == '__main__':
    raise SystemExit(main())
