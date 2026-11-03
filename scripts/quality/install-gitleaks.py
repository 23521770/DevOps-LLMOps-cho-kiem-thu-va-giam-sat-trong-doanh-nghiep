"""Cài Gitleaks đã pin checksum vào thư mục mới ngoài Git; không cần quyền admin."""

import argparse
import hashlib
import io
from pathlib import Path
import platform
import subprocess
import sys
import tarfile
import urllib.request
import zipfile


VERSION = "8.24.2"
ASSETS = {
    "Linux": ("linux_x64.tar.gz", "fa0500f6b7e41d28791ebc680f5dd9899cd42b58629218a5f041efa899151a8e"),
    "Windows": ("windows_x64.zip", "cc47fdc0364964e2d346fbbcbe4cc87f34d490b2647508fb05930d0ec2fbff07"),
}


def main():
    sys.stdout.reconfigure(encoding="utf-8", errors="backslashreplace")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--destination", required=True, type=Path, help="Thư mục mới ngoài mọi Git repo")
    args = parser.parse_args()
    try:
        destination = args.destination.resolve()
        parent = destination
        while not parent.exists():
            parent = parent.parent
        check = subprocess.run(["git", "-C", str(parent), "rev-parse", "--show-toplevel"],
                               capture_output=True, timeout=30)
        if check.returncode == 0 or destination.exists():
            raise ValueError("Chọn thư mục mới ngoài Git; không ghi đè bộ cài cũ.")
        system = platform.system()
        if system not in ASSETS or platform.machine().lower() not in ("amd64", "x86_64"):
            raise ValueError("Chỉ hỗ trợ Linux/Windows x64; không tự chọn binary khác.")
        asset, digest = ASSETS[system]
        url = f"https://github.com/gitleaks/gitleaks/releases/download/v{VERSION}/gitleaks_{VERSION}_{asset}"
        with urllib.request.urlopen(url, timeout=60) as response:
            archive = response.read()
        if hashlib.sha256(archive).hexdigest() != digest:
            raise ValueError("SHA-256 không khớp release đã pin; dừng cài đặt.")
        executable = "gitleaks.exe" if system == "Windows" else "gitleaks"
        # Chỉ lấy đúng binary; không extract đường dẫn tùy ý từ archive.
        if system == "Windows":
            with zipfile.ZipFile(io.BytesIO(archive)) as bundle:
                binary = bundle.read(executable)
        else:
            with tarfile.open(fileobj=io.BytesIO(archive), mode="r:gz") as bundle:
                member = bundle.getmember(executable)
                if not member.isfile():
                    raise ValueError("Archive không chứa binary hợp lệ.")
                binary = bundle.extractfile(member).read()
        destination.mkdir(parents=True)
        target = destination / executable
        target.write_bytes(binary)
        target.chmod(0o755)
        print(f"Đã kiểm SHA-256 và cài Gitleaks {VERSION}: {target}")
        return 0
    except Exception:
        print("ERROR: Không cài được Gitleaks; kiểm nền tảng, mạng/TLS, checksum và thư mục mới ngoài Git.")
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
