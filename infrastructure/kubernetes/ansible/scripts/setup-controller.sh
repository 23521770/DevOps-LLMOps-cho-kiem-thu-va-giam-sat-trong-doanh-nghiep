#!/usr/bin/env bash
# Chạy trên Ubuntu WSL của laptop để chuẩn bị Ansible control node.
# Controller là máy chạy Ansible, khác với VM Azure làm Kubernetes control plane.
# Script tạo venv, cài Ansible, tạo inventory mẫu và tùy chọn sao chép SSH key.
# Không SSH tới VM Azure, gọi Azure API, cài Kubernetes hoặc tạo SSH key mới.
# Dòng đầu nhờ env tìm chương trình bash trong PATH khi chạy file trực tiếp.

# Các tùy chọn giúp phát hiện lỗi sớm:
# -e: dừng khi một lệnh lỗi ở vị trí áp dụng; điều kiện if/|| có cách xử lý riêng.
# -u: dùng biến chưa khai báo thì báo lỗi, tránh tiếp tục với đường dẫn rỗng.
# -o pipefail: pipeline báo lỗi nếu một lệnh bên trong lỗi, không chỉ lệnh cuối.
# -E: cho phép ERR trap được kế thừa nếu sau này có khai báo; hiện chưa có trap.
set -Eeuo pipefail
# File mới thông thường có quyền 600, thư mục mới 700: chỉ chủ sở hữu truy cập.
# umask không sửa quyền của file/thư mục đã tồn tại.
umask 077

# 1. Xác định vị trí source, không phụ thuộc thư mục bạn đang đứng khi gọi script.
# ${BASH_SOURCE[0]} là đường dẫn file này; dirname lấy thư mục chứa file.
# $(...) lấy output của lệnh; pwd trả đường dẫn thư mục sau khi cd thành công.
# cd nằm trong $(...), nên không đổi thư mục terminal của người gọi.
# Dấu nháy kép giữ nguyên đường dẫn có khoảng trắng; -- kết thúc phần tùy chọn.
script_dir=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
# Từ ansible/scripts đi lên ansible, rồi đi lên ba cấp để tới gốc repo.
ansible_dir=$(cd -- "$script_dir/.." && pwd)
repo_root=$(cd -- "$ansible_dir/../../.." && pwd)

# $HOME là thư mục cá nhân của user Linux, ví dụ /home/phandinhphuc.
# Venv chứa Python/Ansible riêng, tránh cài package vào Python của hệ điều hành.
venv_path="$HOME/.local/share/nt548/ansible-venv"
# Chuỗi rỗng nghĩa là mặc định không sao chép key; chỉ làm khi có --key-source.
key_source=''
# Đây chỉ là nơi lưu bản key trên Linux, không phải lệnh sinh key mới.
key_target="$HOME/.ssh/nt548-azure"

# Hàm báo lỗi dùng chung: "$*" gộp nội dung truyền vào thành thông báo.
# >&2 ghi sang stderr (luồng lỗi); exit 1 kết thúc script với trạng thái thất bại.
fail() {
  printf '[FAIL] %s\n' "$*" >&2
  exit 1
}

# 2. Đọc tham số, ví dụ: --venv /home/user/ansible-venv.
# $# là số đối số còn lại; vòng while tiếp tục khi con số đó khác 0.
# case chọn nhánh theo $1 (đối số hiện tại); $2 là giá trị đứng ngay sau nó.
while (($#)); do
  case "$1" in
  --venv | --key-source)
    # Cần ít nhất hai đối số: tên tùy chọn và giá trị; || nghĩa là "nếu lỗi thì".
    (($# >= 2)) || fail "Thiếu giá trị cho $1."
    # Người gọi có thể đổi venv hoặc chỉ định file private key cần sao chép.
    if [[ "$1" == '--venv' ]]; then venv_path=$2; else key_source=$2; fi
    # Bỏ hai đối số vừa xử lý; lần lặp sau đọc tùy chọn kế tiếp.
    shift 2
    ;;
  --help)
    # Chỉ in cách dùng rồi thoát thành công; chưa kiểm tool hoặc cài gì.
    printf 'Dùng: bash setup-controller.sh [--venv PATH_NGOAI_REPO] [--key-source PRIVATE_KEY_NGOAI_REPO]\n'
    exit 0
    ;;
  # * là nhánh còn lại: báo lỗi nếu tên tùy chọn không được hỗ trợ.
  *) fail "Tham số không hỗ trợ: $1" ;;
  esac
done

# 3. Kiểm công cụ local trước khi tạo file hoặc cài package.
# command -v tìm lệnh trong PATH, không chạy lệnh đó; SSH ở đây chỉ được tìm.
# >/dev/null 2>&1 bỏ output của phép tìm; thiếu tool thì gọi fail để báo rõ.
for tool in python3 ssh realpath mkdir cp; do
  command -v "$tool" >/dev/null 2>&1 || fail "Thiếu $tool trên controller Linux/WSL."
done
# python3 -c chạy đoạn Python ngắn: chỉ nhận major/minor từ 3.12 tới 3.14.
# sys.exit(0) là đạt; sys.exit(1) kích hoạt thông báo fail ở sau ||.
python3 -c 'import sys; sys.exit(0 if (3, 12) <= sys.version_info[:2] <= (3, 14) else 1)' || fail 'Cần Python 3.12–3.14 cho ansible-core đã pin.'

# 4. Kiểm nơi đặt venv để tránh ghi nhầm vào repo hoặc thư mục không phù hợp.
# [[ ... ]] là phép kiểm của Bash; -L nhận diện symlink (liên kết tới đường khác).
# ! đảo điều kiện: ở đây yêu cầu đích venv không phải symlink.
[[ ! -L "$venv_path" ]] || fail 'Không dùng symlink làm đích venv.'
# realpath chuẩn hóa đường tuyệt đối và ..; -m cho phép đích chưa tồn tại.
venv_path=$(realpath -m -- "$venv_path")
# && yêu cầu mọi điều kiện cùng đúng; "$repo_root/"* khớp các đường bên trong repo.
# Chặn / và repo; chặn /mnt, nơi WSL thường gắn ổ Windows và quyền file khác Linux.
[[ "$venv_path" != '/' && "$venv_path" != "$repo_root" && "$venv_path" != "$repo_root/"* && "$venv_path" != /mnt/* ]] || fail 'Venv phải nằm ngoài repo trên filesystem Linux.'
# -e: đường dẫn đã tồn tại; -f: là file thường. pyvenv.cfg là dấu hiệu của venv.
# Nếu người dùng trỏ nhầm tới một thư mục có sẵn, dừng thay vì ghi vào đó.
if [[ -e "$venv_path" && ! -f "$venv_path/pyvenv.cfg" ]]; then
  fail 'Đích venv đã tồn tại nhưng không phải virtualenv; không ghi đè thư mục.'
fi

# 5. Kiểm key trước khi cài Ansible; -n nghĩa là chuỗi key_source không rỗng.
# Toàn bộ nhánh này được bỏ qua nếu không truyền --key-source.
if [[ -n "$key_source" ]]; then
  # install: sao chép kèm quyền file; cmp: so sánh; stat: đọc metadata/quyền.
  for tool in install cmp stat; do
    command -v "$tool" >/dev/null 2>&1 || fail "Thiếu $tool để chuẩn bị key."
  done
  # Nguồn phải là file; đích không được là symlink dẫn tới file ngoài ý muốn.
  [[ -f "$key_source" ]] || fail 'Không tìm thấy file key nguồn.'
  [[ ! -L "$key_target" ]] || fail 'Không dùng symlink làm key đích.'
  # Chuẩn hóa đường trước khi so với repo; nguồn phải có thật, đích có thể chưa có.
  key_source=$(realpath -- "$key_source")
  key_target=$(realpath -m -- "$key_target")
  # Key có thể lấy từ .ssh trên Windows, nhưng không nhận key nằm trong source Git.
  # Bản đích đặt ở Linux để dùng quyền 600/400 phù hợp với OpenSSH.
  [[ "$key_source" != "$repo_root/"* ]] || fail 'Không dùng key nằm trong repo, kể cả key cũ đã bị lộ.'
  [[ "$key_target" != "$repo_root/"* && "$key_target" != /mnt/* ]] || fail 'Key đích phải ở Linux và ngoài repo.'
  # Nếu đã có key đích, kiểm trước để lần chạy lại không ghi đè key khác.
  if [[ -e "$key_target" || -L "$key_target" ]]; then
    [[ -f "$key_target" && ! -L "$key_target" ]] || fail 'Key đích không phải file thường.'
    # cmp -s so sánh nội dung bằng exit code, không in nội dung private key.
    cmp -s -- "$key_source" "$key_target" || fail 'Key đích đã có nội dung khác; không ghi đè.'
    # stat -c %a trả quyền dạng số; =~ kiểm regex, ^...$ buộc khớp toàn giá trị.
    # 400: chủ sở hữu được đọc; 600: chủ sở hữu được đọc/ghi; người khác không có quyền.
    [[ "$(stat -c '%a' -- "$key_target")" =~ ^(400|600)$ ]] || fail 'Key đích có quyền không phù hợp; cần 400 hoặc 600.'
  fi
fi

# 6. Tạo hoặc hoàn thiện venv bằng module venv có sẵn của Python.
# Không dùng --clear nên không xóa sạch môi trường cũ khi chạy lại.
# if ! ... bắt trường hợp lệnh lỗi để giải thích cách xử lý python3-venv trên Ubuntu.
if ! python3 -m venv "$venv_path"; then
  fail 'Không tạo/hoàn thiện được venv. Trên Ubuntu kiểm python3-venv; không dùng sudo pip hoặc --clear.'
fi
# Gọi đúng Python trong venv, không cần activate bên trong script.
# -m pip chạy trình quản lý package; --requirement đọc danh sách/version từ file.
# File requirements pin ansible-core; pip có thể tải dependencies từ Internet.
# --disable-pip-version-check chỉ tắt lời nhắc nâng pip, không tắt xác minh TLS.
"$venv_path/bin/python" -m pip install --disable-pip-version-check --requirement "$ansible_dir/requirements-controller.txt"
# Kiểm dependencies đã cài có tương thích theo metadata package; chưa kiểm SSH/K8s.
"$venv_path/bin/python" -m pip check
# Cài bộ lọc đọc CSR trên WSL controller; không thay đổi VM Azure hoặc cluster.
"$venv_path/bin/ansible-galaxy" collection install \
  --requirements-file "$ansible_dir/requirements-collections.yml"
# 7. Sau khi môi trường Python đạt, sao chép key nếu được yêu cầu và đích còn thiếu.
if [[ -n "$key_source" ]]; then
  # dirname lấy thư mục chứa key; mkdir -p tạo các cấp còn thiếu, giữ thư mục đã có.
  mkdir -p -- "$(dirname -- "$key_target")"
  if [[ ! -e "$key_target" ]]; then
    # install sao chép file với quyền 0600 ngay lúc tạo, không xóa file nguồn.
    install -m 0600 -- "$key_source" "$key_target"
    printf '[OK] Đã sao chép key vào filesystem Linux; không thay file nguồn.\n'
  else
    # Key tồn tại đã được so sánh nội dung/quyền ở bước 5; giữ nguyên bản đó.
    printf '[KEEP] Giữ key Linux hiện có, nội dung khớp nguồn.\n'
  fi
fi

# 8. Chuẩn bị inventory: danh sách máy mà Ansible sẽ quản lý ở bước chạy sau.
# hosts.yml là inputs local bị Git ignore; file .example chỉ chứa mẫu REPLACE_*.
inventory_path="$ansible_dir/inventories/azure/hosts.yml"
if [[ -e "$inventory_path" || -L "$inventory_path" ]]; then
  # Không ghi lại inventory đã điền; báo lỗi nếu đường đích không phải file thường.
  [[ -f "$inventory_path" && ! -L "$inventory_path" ]] || fail 'hosts.yml không phải file thường.'
  printf '[KEEP] Giữ inventory local hiện có; vẫn cần đối soát IP live.\n'
else
  # cp sao chép template; -n không ghi đè file đích nếu đã tồn tại.
  cp -n -- "$ansible_dir/inventories/azure/hosts.yml.example" "$inventory_path"
  printf '[OK] Đã tạo hosts.yml mẫu; điền IP/ID live trước khi chạy preflight.\n'
fi

# 9. Kiểm CLI local bằng đúng config và Ansible trong venv vừa chuẩn bị.
# VAR=giá_trị đứng trước lệnh chỉ đặt biến môi trường cho riêng lệnh đó.
# --version in phiên bản/config/Python đang dùng, không kết nối các máy inventory.
ANSIBLE_CONFIG="$ansible_dir/ansible.cfg" "$venv_path/bin/ansible" --version
printf '\n[OK] Controller đã chuẩn bị; chưa SSH hoặc cài Kubernetes.\n'

# In hai lệnh để BẠN chạy trong terminal hiện tại, không tự thực thi hai lệnh này.
# source activate đổi PATH của terminal để dùng venv; export chỉ config cho Ansible.
# Script chạy qua bash có process riêng, nên không thể activate hộ terminal cha.
# printf %q xuất đường dẫn đã escape theo cú pháp Bash, kể cả khi có khoảng trắng.
printf 'Chạy trong terminal hiện tại:\nsource %q\nexport ANSIBLE_CONFIG=%q\n' "$venv_path/bin/activate" "$ansible_dir/ansible.cfg"
