"""Chạy playbook 68 với kubectl giả để thử cả đường đạt và đường lỗi.

File này là bài kiểm thử Python, không phải script cài Metrics Server.
Nó không SSH tới EC2 và không gọi Kubernetes API thật.
"""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

import yaml


# Từ vị trí file test, đi lên ba cấp để tìm playbook thật trong repo.
# Nhờ vậy test luôn đọc đúng bản playbook đang được sửa, thay vì chép lại logic.
ROOT = Path(__file__).resolve().parents[3]
SOURCE = ROOT / 'infrastructure/kubernetes/ansible/playbooks/68-verify-metrics-server.yml'

# Chuỗi này là một CHƯƠNG TRÌNH PYTHON THỨ HAI. setUp() sẽ ghi nó ra file
# tạm tên kubectl; khi Ansible gọi kubectl, chương trình giả này chạy thay.
# Các nhánh mode tạo dữ liệu giả khác nhau để thử playbook có dừng đúng không.
FAKE_KUBECTL = r'''
import json, os, pathlib, sys
# File trạng thái nằm trong thư mục tạm, chỉ ghi các lệnh đã được gọi trong test.
path = pathlib.Path(os.environ['METRICS_VERIFY_STATE'])
state = json.loads(path.read_text())
args = sys.argv[1:]
state['calls'].append(args)
mode = state['mode']

def done(code=0, output=''):
    # Lưu lịch sử gọi lệnh, in đầu ra giả rồi trả exit code như kubectl thật.
    # code=0 là thành công; code khác 0 buộc task Ansible báo lỗi.
    path.write_text(json.dumps(state))
    if output:
        print(output if isinstance(output, str) else json.dumps(output))
    sys.exit(code)

# Verify phải chỉ đọc: nếu playbook vô tình thêm lệnh ghi cluster, test chặn ngay.
if any(verb in args for verb in ('apply', 'delete', 'patch', 'create', 'replace', 'approve')):
    done(98, 'mutating kubectl verb forbidden')
# Mỗi nhánh sau giả lập đúng một lệnh mà playbook 68 dự kiến sẽ gọi.
if 'rollout' in args:
    done(output='deployment "metrics-server" successfully rolled out')
if 'wait' in args:
    done(1 if mode == 'api_unavailable' else 0, 'apiservice condition')
if 'get' in args and 'apiservice' in args:
    # Kubernetes thường bỏ trường false khỏi JSON; thử cả vắng mặt, false và true.
    spec = {'service': {'name': 'metrics-server', 'namespace': 'kube-system'},
            'caBundle': 'public-ca'}
    if mode in ('explicit_false', 'bad_tls'):
        spec['insecureSkipTLSVerify'] = mode == 'bad_tls'
    done(output={'spec': spec,
                 'status': {'conditions': [{'type': 'Available', 'status': 'True'}]}})
if 'top' in args and 'nodes' in args:
    # Thiếu một dòng dù lệnh exit 0 vẫn không được coi là đủ ba node.
    rows = ['control-plane 100m 5% 500Mi 7%', 'worker-1 80m 4% 450Mi 6%',
            'worker-2 90m 4% 470Mi 6%']
    done(output='\n'.join(rows[:2] if mode == 'missing_top_node' else rows))
if 'get' in args and '--raw' in args:
    # Đây là JSON của Metrics API; test bỏ worker-2 để kiểm phép đối chiếu tên.
    names = ['control-plane', 'worker-1', 'worker-2']
    if mode == 'missing_api_node':
        names.pop()
    done(output={'items': [{'metadata': {'name': name}, 'usage': {'cpu': '100m', 'memory': '500Mi'}}
                           for name in names]})
if 'top' in args and 'pods' in args:
    done(1 if mode == 'pods_unavailable' else 0,
         '' if mode == 'pods_unavailable' else 'kube-system metrics-server-pod 20m 100Mi')
if 'get' in args and 'application' in args:
    done(output={'status': {'sync': {'status': 'OutOfSync' if mode == 'unsynced' else 'Synced'},
                            'health': {'status': 'Healthy'}}})
# Nếu playbook gọi lệnh mới mà fixture chưa hiểu, test phải fail thay vì PASS giả.
done(97, 'unexpected kubectl call')
'''


class MetricsVerifyTests(unittest.TestCase):
    """Mỗi test dùng thư mục riêng để các ca lỗi không ảnh hưởng lẫn nhau."""

    def setUp(self):
        # addCleanup xóa thư mục tạm kể cả khi một assertion thất bại.
        temp = tempfile.TemporaryDirectory(prefix='nt548-metrics-verify-')
        self.addCleanup(temp.cleanup)
        base = Path(temp.name)
        fake = base / 'kubectl'
        # Shebang dùng chính Python của venv; chmod cho phép Ansible thực thi file.
        fake.write_text('#!' + sys.executable + '\n' + FAKE_KUBECTL)
        fake.chmod(0o700)
        # Chỉ lấy play Verify. Preflight SSH thật thuộc play đầu tiên và không
        # được chạy trong fixture local này. Logic Verify vẫn là file thật.
        play = yaml.safe_load(SOURCE.read_text())[1]
        play['become'] = False
        # Thay kubectl thật bằng file giả và rút retry/delay để test lỗi chạy nhanh.
        play['vars']['kubectl_argv'] = [str(fake), '--kubeconfig', '/fixture/admin.conf']
        play['vars']['metrics_verify_retries'] = 1
        play['vars']['metrics_verify_delay'] = 0
        self.playbook = base / '68.yml'
        self.playbook.write_text(yaml.safe_dump([play], sort_keys=False, allow_unicode=True))
        # Inventory local chỉ có control-plane giả; không có IP, key hay SSH.
        self.inventory = base / 'hosts.yml'
        self.inventory.write_text(yaml.safe_dump({'all': {'children': {'control_plane': {'hosts': {
            'control-plane': {'ansible_connection': 'local', 'ansible_python_interpreter': sys.executable}
        }}}}}))
        config = base / 'ansible.cfg'
        config.write_text('[defaults]\nhost_key_checking=True\nretry_files_enabled=False\n')
        self.statefile = base / 'state.json'
        # Bỏ cấu hình Ansible/AWS/Terraform của máy người chạy để fixture ổn định.
        self.env = {k: v for k, v in os.environ.items() if not k.startswith(('ANSIBLE_', 'AWS_', 'TF_'))}
        self.env.update(ANSIBLE_CONFIG=str(config), ANSIBLE_NOCOLOR='1', METRICS_VERIFY_STATE=str(self.statefile))

    def run_play(self, mode='normal'):
        """Chạy Ansible thật với đầu ra kubectl giả theo mode, rồi đọc lịch sử."""
        self.statefile.write_text(json.dumps({'mode': mode, 'calls': []}))
        command = [sys.executable, '-m', 'ansible.cli.playbook', '-i', str(self.inventory), str(self.playbook)]
        result = subprocess.run(command, env=self.env, capture_output=True, text=True, timeout=70)
        return result, json.loads(self.statefile.read_text())

    def test_healthy_metrics_are_read_only(self):
        # Đường tốt với trường false bị lược bỏ vẫn phải PASS.
        result, state = self.run_play()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn('changed=0', result.stdout)
        self.assertIn('ĐẠT:', result.stdout)
        self.assertEqual(len(state['calls']), 7)

    def test_explicit_false_is_also_accepted(self):
        # Nếu API trả trường false rõ ràng thì ý nghĩa vẫn giống trường bị lược bỏ.
        result, _ = self.run_play('explicit_false')
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_blocks_unavailable_api_or_bad_tls(self):
        # APIService chưa sẵn sàng hoặc tắt kiểm TLS đều phải dừng.
        for mode in ('api_unavailable', 'bad_tls'):
            with self.subTest(mode=mode):
                result, state = self.run_play(mode)
                self.assertNotEqual(result.returncode, 0, result.stdout)
                self.assertFalse(any('apply' in call for call in state['calls']))

    def test_blocks_missing_node_or_pod_metrics(self):
        # Sync/rollout có thể xanh nhưng thiếu số đo: không được nghiệm thu.
        for mode in ('missing_top_node', 'missing_api_node', 'pods_unavailable'):
            with self.subTest(mode=mode):
                result, _ = self.run_play(mode)
                self.assertNotEqual(result.returncode, 0, result.stdout)

    def test_blocks_unsynced_application(self):
        # Có metrics nhưng Argo bị lệch Git vẫn chưa đạt tiêu chí GitOps.
        result, _ = self.run_play('unsynced')
        self.assertNotEqual(result.returncode, 0, result.stdout)


if __name__ == '__main__':
    unittest.main()
