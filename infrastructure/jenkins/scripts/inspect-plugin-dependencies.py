#!/usr/bin/env python3
"""Đọc dependency và tham chiếu formatter trong bundle plugin đã pin."""

import argparse
import importlib.util
import io
import json
import pathlib
import tarfile
import zipfile

spec = importlib.util.spec_from_file_location('build_plugin_image', pathlib.Path(__file__).resolve().parent / 'build-plugin-image.py')
builder = importlib.util.module_from_spec(spec)
spec.loader.exec_module(builder)


def parse_manifest(content):
    # Manifest Java dùng một khoảng trắng đầu dòng để tiếp tục giá trị dài.
    text = content.decode('utf-8').replace('\r\n ', '').replace('\n ', '')
    return dict(line.split(': ', 1) for line in text.splitlines() if ': ' in line)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--archive', required=True, type=pathlib.Path)
    args = parser.parse_args()
    lock = json.loads((builder.SOURCE / 'plugins.lock.json').read_text(encoding='utf-8'))
    archive = args.archive.expanduser()
    builder.validate(archive, lock)
    dependencies = []
    raw_formatter = []
    with tarfile.open(archive, 'r:') as tar:
        for member in tar.getmembers():
            with zipfile.ZipFile(io.BytesIO(tar.extractfile(member).read())) as jpi:
                manifest = parse_manifest(jpi.read('META-INF/MANIFEST.MF'))
                name = manifest['Short-Name']
                for dep in manifest.get('Plugin-Dependencies', '').split(','):
                    if dep.strip().startswith(('antisamy-markup-formatter:', 'prism-api:')):
                        dependencies.append({'plugin': name, 'dependency': dep.strip().split(':', 1)[0],
                                             'optional': 'resolution:=optional' in dep})
                if name != 'prism-api':
                    continue
                data = jpi.read('WEB-INF/lib/prism-api.jar')
                with zipfile.ZipFile(io.BytesIO(data)) as jar:
                    for entry in jar.infolist():
                        if entry.filename.endswith('.class') and entry.file_size <= 5_000_000:
                            if b'hudson/markup/RawHtmlMarkupFormatter' in jar.read(entry):
                                raw_formatter.append(entry.filename)
    print(json.dumps({'status': 'PLUGIN_DEPENDENCIES_INSPECTED', 'archive_sha256': lock['archive_sha256'],
                      'dependencies': dependencies, 'prism_raw_formatter_references': raw_formatter,
                      'reachability_proven': False, 'vulnerability_waived': False}))


if __name__ == '__main__':
    try:
        main()
    except (OSError, KeyError, ValueError, tarfile.TarError, zipfile.BadZipFile) as exc:
        raise SystemExit('[FAIL] ' + str(exc)) from exc
