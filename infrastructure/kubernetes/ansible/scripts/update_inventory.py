"""Helper nội bộ: sửa chín scalar IP/ID, giữ comment và cấu hình khác của inventory."""

import ipaddress
import json
import os
from pathlib import Path
import re
import sys
import tempfile

import yaml


NAMES = ("control-plane", "worker-1", "worker-2")
FIELDS = {"ansible_host": "PublicIp", "node_private_ip": "PrivateIp", "ec2_instance_id": "InstanceId"}


def mapping(node):
    """Đọc YAML node kèm vị trí ký tự; không serialize lại cả file để giữ comment."""
    if not isinstance(node, yaml.MappingNode):
        raise ValueError("Inventory cần mapping đúng cấu trúc template.")
    result = {}
    for key, value in node.value:
        if not isinstance(key, yaml.ScalarNode) or key.value in result or key.value == "<<":
            raise ValueError("Không nhận key trùng hoặc YAML merge trong inventory.")
        result[key.value] = value
    return result


def render(source, rows):
    """Kiểm dữ liệu toàn bộ trước khi tạo nội dung mới; chưa ghi file ở bước này."""
    if len(rows) != 3 or {row["Node"] for row in rows} != set(NAMES):
        raise ValueError("Cần đúng ba node với alias chuẩn.")
    for field in ("InstanceId", "PublicIp", "PrivateIp"):
        if len({row[field] for row in rows}) != 3:
            raise ValueError("IP hoặc instance ID bị trùng.")
    for row in rows:
        public = ipaddress.IPv4Address(row["PublicIp"])
        private = ipaddress.IPv4Address(row["PrivateIp"])
        if private not in ipaddress.IPv4Network("10.50.0.0/24") or not 4 <= int(str(private).split(".")[-1]) <= 254:
            raise ValueError("Private IP ngoài subnet lab hoặc thuộc địa chỉ dành riêng của AWS.")
        if public == private or not re.fullmatch(r"i-[0-9a-f]{17}", row["InstanceId"]):
            raise ValueError("Public/private IP hoặc instance ID không hợp lệ.")
    # Alias/anchor có thể dùng chung vị trí scalar; dừng thay vì sửa lan sang trường khác.
    for event in yaml.parse(source):
        if isinstance(event, yaml.AliasEvent) or getattr(event, "anchor", None):
            raise ValueError("Inventory có YAML anchor/alias; giữ nguyên để người vận hành review.")
    document = mapping(yaml.compose(source))
    if set(document) != {"all"}:
        raise ValueError("Inventory cần một nhóm gốc all theo template.")
    all_group = mapping(document["all"])
    children = mapping(all_group["children"])
    if set(children) != {"kubernetes"} or "hosts" in all_group:
        raise ValueError("Inventory cần một nhóm kubernetes theo template, không thêm máy ngoài.")
    cluster = mapping(children["kubernetes"])
    groups = mapping(cluster["children"])
    if set(groups) != {"control_plane", "workers"} or "hosts" in cluster:
        raise ValueError("Inventory cần đúng hai nhóm control_plane/workers.")
    hosts = {}
    for group, expected in (("control_plane", {"control-plane"}), ("workers", {"worker-1", "worker-2"})):
        group_node = mapping(groups[group])
        group_hosts = mapping(group_node["hosts"])
        if set(group_hosts) != expected or "children" in group_node:
            raise ValueError("Alias/vai trò inventory không đúng template.")
        hosts.update(group_hosts)
    edits = []
    for row in rows:
        fields = mapping(hosts[row["Node"]])
        for name, data_field in FIELDS.items():
            node = fields[name]
            if not isinstance(node, yaml.ScalarNode):
                raise ValueError("IP/ID trong inventory phải là scalar.")
            edits.append((node.start_mark.index, node.end_mark.index, json.dumps(row[data_field])))
    for start, end, value in sorted(edits, reverse=True):
        source = source[:start] + value + source[end:]
    return source


def update(ansible_dir, rows):
    destination = ansible_dir / "inventories/shared/hosts.yml"
    if destination.is_symlink() or (destination.exists() and not destination.is_file()):
        raise ValueError("hosts.yml phải là file thường, không phải symlink.")
    existed = destination.exists()
    source = destination.read_text(encoding="utf-8-sig") if existed else destination.with_suffix(".yml.example").read_text(encoding="utf-8-sig")
    content = render(source, rows)
    if existed and content == source:
        return "KEEP"
    # File tạm trong cùng thư mục để replace nguyên tử; chưa hoàn tất thì không sửa file cũ.
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", newline="\n", dir=destination.parent, prefix=".inventory-", delete=False) as stream:
            temporary = Path(stream.name)
            stream.write(content)
        if destination.is_symlink() or destination.exists() != existed or (existed and destination.read_text(encoding="utf-8-sig") != source):
            raise ValueError("Inventory đã đổi trong lúc chạy; dừng để tránh ghi đè.")
        os.replace(temporary, destination)
    finally:
        if temporary is not None and temporary.exists():
            temporary.unlink()
    return "UPDATED"


if __name__ == "__main__":
    try:
        payload = json.load(sys.stdin)
        status = update(Path(__file__).resolve().parents[1], payload["nodes"])
        print(f"[{status}] hosts.yml: đã đối soát IP/ID; không đọc private key hoặc SSH.")
    except (ValueError, KeyError, TypeError, OSError, yaml.YAMLError) as error:
        print(f"[FAIL] Inventory chưa cập nhật ({type(error).__name__}); kiểm cấu trúc/inputs theo template.", file=sys.stderr)
        sys.exit(1)
