"""Kiểm và xuất tài liệu OIDC công khai; không đọc private key hay thay API server."""

import argparse
import base64
import hashlib
import json
import os
from pathlib import Path
import re
import sys


ACCOUNT = "682849160611"
DEFAULT_ISSUER = "https://kubernetes.default.svc.cluster.local"
ROOT = Path(__file__).resolve().parents[4]


def require(condition, message):
    if not condition:
        raise ValueError(message)


def public_keys(value):
    require(isinstance(value, dict) and set(value) == {"keys"}, "JWKS chỉ được có trường keys.")
    keys = value["keys"]
    require(isinstance(keys, list) and 1 <= len(keys) <= 5, "JWKS cần 1–5 public key.")
    seen = set()
    for key in keys:
        require(isinstance(key, dict) and set(key) == {"alg", "e", "kid", "kty", "n", "use"}, "Key thiếu trường hoặc chứa private/unknown fields.")
        require(key["kty"] == "RSA" and key["alg"] == "RS256" and key["use"] == "sig" and key["e"] == "AQAB", "Chỉ chấp nhận public RSA/RS256, exponent 65537.")
        require(isinstance(key["kid"], str) and re.fullmatch(r"[A-Za-z0-9_-]+", key["kid"]) and key["kid"] not in seen, "kid sai hoặc bị trùng.")
        require(isinstance(key["n"], str) and re.fullmatch(r"[A-Za-z0-9_-]+", key["n"]), "Modulus phải là base64url không padding.")
        raw = base64.urlsafe_b64decode(key["n"] + "=" * (-len(key["n"]) % 4))
        modulus = int.from_bytes(raw, "big")
        require(modulus.bit_length() >= 2048 and modulus % 2 == 1, "RSA modulus không đạt tối thiểu 2048 bit/số lẻ.")
        seen.add(key["kid"])
    return {"keys": sorted(keys, key=lambda key: key["kid"])}


def prepare(payload, bucket):
    require(bool(re.fullmatch(rf"nt548-g5-oidc-public-{ACCOUNT}-[a-z0-9]{{4,10}}", bucket)), "Cần bucket OIDC riêng đúng account; không dùng bucket state.")
    require(isinstance(payload, dict) and set(payload) == {"discovery", "jwks", "api_server_args"}, "Đầu vào public metadata không đúng schema.")
    keys = public_keys(payload["jwks"])
    discovery = payload["discovery"]
    target = f"https://{bucket}.s3.ap-southeast-1.amazonaws.com"
    require(isinstance(discovery, dict) and discovery.get("issuer") in (DEFAULT_ISSUER, target), "Issuer hiện tại khác baseline/đích đã review.")
    args = payload["api_server_args"]
    require(isinstance(args, list) and all(isinstance(arg, str) for arg in args), "Cần argv API server đã đọc chỉ metadata.")
    issuers = [arg.partition("=")[2] for arg in args if arg.startswith("--service-account-issuer=")]
    audiences = [arg.partition("=")[2] for arg in args if arg.startswith("--api-audiences=")]
    require(issuers in ([DEFAULT_ISSUER], [target, DEFAULT_ISSUER]) and len(audiences) <= 1, "API server issuer/audience ngoài baseline; dừng để review.")
    api_audiences = audiences[0].split(",") if audiences else [DEFAULT_ISSUER]
    require(DEFAULT_ISSUER in api_audiences and "sts.amazonaws.com" not in api_audiences, "Không đổi audience API thành audience STS.")
    migrated = issuers == [target, DEFAULT_ISSUER]
    require(discovery["issuer"] == (target if migrated else DEFAULT_ISSUER), "Issuer runtime và manifest không khớp.")
    if migrated:
        require(bool(audiences) and discovery.get("jwks_uri") == target + "/openid/v1/jwks", "Migration phải giữ audience API rõ ràng và JWKS public.")
    documents = {
        "public-jwks.json": keys,
        "discovery.json": {
            "issuer": target,
            "jwks_uri": f"{target}/openid/v1/jwks",
            "response_types_supported": ["id_token"],
            "subject_types_supported": ["public"],
            "id_token_signing_alg_values_supported": ["RS256"],
        },
    }
    report = {
        "schema": "nt548-rag-oidc-public/v1",
        "current_issuer": discovery["issuer"],
        "proposed_issuer": target,
        "preserve_api_audiences": api_audiences,
        "proposed_service_account_issuers": [target, DEFAULT_ISSUER],
        "sts_audience": "sts.amazonaws.com",
        "trusted_subject": "system:serviceaccount:rag-dev:eso-aws-reader",
        "public_key_count": len(keys["keys"]),
        "public_jwks_sha256": hashlib.sha256(json.dumps(keys, sort_keys=True).encode()).hexdigest(),
        "requires_control_plane_change": not migrated,
        "requires_public_discovery": True,
        "private_key_read": False,
        "aws_resource_created": False,
        "provider_key_read": False,
    }
    return documents, report


def export_documents(documents, folder, action):
    require(folder.is_absolute() and not folder.is_symlink(), "Đường xuất phải tuyệt đối, không symlink.")
    folder = folder.resolve()
    require(not folder.is_relative_to(ROOT) and not str(folder).startswith("/mnt/"), "Giữ artifact ngoài repo và /mnt trong Linux home.")
    if action == "plan":
        return "WOULD_EXPORT_PUBLIC_DOCUMENTS"
    require(os.name == "posix", "Export/Verify chạy bằng Python trong Ubuntu WSL.")
    content = {name: json.dumps(data, sort_keys=True, indent=2) + "\n" for name, data in documents.items()}
    for name, expected in content.items():
        path = folder / name
        require(not path.is_symlink(), "Không nhận file đích symlink.")
        if path.exists():
            require(path.is_file() and path.read_text() == expected, "Artifact đã đổi; xuất sang thư mục mới để review, không ghi đè.")
        elif action == "verify":
            raise ValueError("Thiếu tài liệu public đã export.")
    if action == "verify":
        return "PUBLIC_DOCUMENTS_MATCH"
    folder.mkdir(parents=True, exist_ok=True, mode=0o700)
    changed = False
    for name, expected in content.items():
        path = folder / name
        if not path.exists():
            fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            with os.fdopen(fd, "w") as handle:
                handle.write(expected)
            changed = True
    return "EXPORTED_PUBLIC_DOCUMENTS" if changed else "NO_CHANGE"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--action", choices=("plan", "export", "verify"), default="plan")
    parser.add_argument("--bucket", required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    args = parser.parse_args()
    documents, report = prepare(json.load(sys.stdin), args.bucket)
    report["status"] = export_documents(documents, args.output_dir, args.action)
    print(json.dumps(report, ensure_ascii=False))


if __name__ == "__main__":
    try:
        main()
    except (ValueError, OSError, KeyError, TypeError) as error:
        print(json.dumps({"status": "ERROR", "message": str(error)}, ensure_ascii=False))
        sys.exit(1)
