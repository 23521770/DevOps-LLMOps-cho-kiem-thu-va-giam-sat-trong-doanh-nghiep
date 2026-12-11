#!/usr/bin/env python3
"""Đối chiếu một payload advisory với policy plugin; không sửa Jenkins."""

import argparse
import importlib.util
import io
import json
import os
import pathlib
import subprocess
import tarfile
import tempfile
import zipfile

spec = importlib.util.spec_from_file_location('build_plugin_image', pathlib.Path(__file__).resolve().parent / 'build-plugin-image.py')
builder = importlib.util.module_from_spec(spec)
spec.loader.exec_module(builder)
CORE = 'jenkins/jenkins@sha256:f4f65e6cd1405cd889b7f5ac33f9d5cdc2a099de6b87fe8a3933b9c5d53d1d02'
WAR_SHA = '58f24f3965fbef7708629fbe158d51bf138ffd577cadbc86b46367e8ad0beb83'
JAVA = '''import hudson.markup.BasicPolicy;
import org.owasp.html.HtmlPolicyBuilder;
public class TestSanitizer {
 public static void main(String[] args) {
  String payload="<noscript><style></noscript><script>alert(1)</script>";
  String actual=BasicPolicy.POLICY_DEFINITION.sanitize(payload);
  String control=new HtmlPolicyBuilder().allowElements("p","noscript","style").allowTextIn("style").toFactory().sanitize(payload);
  System.out.println("BASIC_POLICY_OUTPUT_CONTAINS_SCRIPT="+actual.contains("<script"));
  System.out.println("ADVISORY_CONTROL_OUTPUT_CONTAINS_SCRIPT="+control.contains("<script"));
 }
}
'''


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--archive', required=True, type=pathlib.Path)
    parser.add_argument('--war', required=True, type=pathlib.Path)
    args = parser.parse_args()
    archive, war = args.archive.expanduser(), args.war.expanduser()
    lock = json.loads((builder.SOURCE / 'plugins.lock.json').read_text(encoding='utf-8'))
    builder.validate(archive, lock)
    if not war.is_file() or war.is_symlink() or builder.ROOT in war.resolve().parents or builder.digest(war) != WAR_SHA:
        raise ValueError('WAR phải ở ngoài Git và khớp SHA controller đã kiểm')
    base = pathlib.Path.home() / '.local/share/nt548/jenkins-plugin-review'
    with tempfile.TemporaryDirectory(prefix='sanitizer-poc-', dir=base) as temp:
        root = pathlib.Path(temp)
        deps = root / 'deps'
        deps.mkdir()
        with tarfile.open(archive, 'r:') as tar:
            source = tar.extractfile('antisamy-markup-formatter.jpi')
            with zipfile.ZipFile(io.BytesIO(source.read())) as plugin:
                for name, target in [('antisamy-markup-formatter.jar', 'formatter.jar'),
                                     ('owasp-java-html-sanitizer-20220608.1.jar', 'sanitizer.jar')]:
                    (deps / target).write_bytes(plugin.read('WEB-INF/lib/' + name))
        with zipfile.ZipFile(war) as core:
            names = [n for n in core.namelist() if n.startswith('WEB-INF/lib/') and n.endswith('.jar')
                     and ('guava-' in n or 'failureaccess-' in n)]
            if len(names) != 2 or len({pathlib.PurePosixPath(n).name for n in names}) != 2:
                raise ValueError('WAR không có đúng hai dependency Java dự kiến')
            for name in names:
                (deps / pathlib.PurePosixPath(name).name).write_bytes(core.read(name))
        (root / 'TestSanitizer.java').write_text(JAVA, encoding='utf-8')
        command = ['docker', 'run', '--rm', '--network', 'none', '--memory', '256m',
                   '--user', f'{os.getuid()}:{os.getgid()}', '--mount', f'type=bind,src={root},dst=/test',
                   '--workdir', '/test', '--entrypoint', 'bash', CORE, '-c',
                   "set -e; javac -cp 'deps/*' TestSanitizer.java; java -cp '.:deps/*' TestSanitizer"]
        result = subprocess.check_output(command, text=True, timeout=60).splitlines()
        expected = ['BASIC_POLICY_OUTPUT_CONTAINS_SCRIPT=false', 'ADVISORY_CONTROL_OUTPUT_CONTAINS_SCRIPT=true']
        if result != expected:
            raise ValueError('Kết quả khác đối chứng; cần phân tích, không miễn finding')
        print(json.dumps({'status': 'SANITIZER_POLICY_POC_OBSERVED',
                          'basic_policy_contains_script': False, 'control_contains_script': True,
                          'tested_payloads': 1, 'vulnerability_waived': False, 'jenkins_changed': False}))


if __name__ == '__main__':
    try:
        main()
    except (OSError, KeyError, ValueError, tarfile.TarError, zipfile.BadZipFile,
            subprocess.CalledProcessError, subprocess.TimeoutExpired) as exc:
        raise SystemExit('[FAIL] ' + str(exc)) from exc
