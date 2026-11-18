"""Kiểm HTTP ẩn danh của OIDC và bucket state; không dùng AWS credential."""

import argparse
import importlib.util
import json
from pathlib import Path
import ssl
import sys
from urllib.error import HTTPError, URLError
from urllib.request import HTTPRedirectHandler, HTTPSHandler, Request, build_opener


ROOT = Path(__file__).resolve().parents[5]
ISSUER = "https://nt548-g5-oidc-public-682849160611-a7c9.s3.ap-southeast-1.amazonaws.com"
STATE = "https://uit-nt548-g5-llmops-tfstate-2026-a7c9.s3.ap-southeast-1.amazonaws.com"
JWKS = "/openid/v1/jwks"
DISCOVERY = "/.well-known/openid-configuration"


class NoRedirect(HTTPRedirectHandler):
    # Không theo redirect sang host khác hoặc biến HTTP thành HTTPS khi kiểm deny.
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def require(condition, message):
    if not condition:
        raise ValueError(message)


def reader(ca_bundle=None):
    context = ssl.create_default_context(cafile=str(ca_bundle) if ca_bundle else None)
    opener = build_opener(NoRedirect(), HTTPSHandler(context=context))

    def read(url, want_json=False):
        request = Request(url, headers={"User-Agent": "nt548-oidc-readonly-check/1"})
        try:
            with opener.open(request, timeout=20) as response:
                code = response.status
                require(response.geturl() == url, "Endpoint đã redirect; cần review URL/TLS.")
                # Với phép kiểm deny, chỉ đọc status; không tải nội dung state nếu bị public nhầm.
                if not want_json:
                    return code, None
                require(code == 200, "Public document không trả HTTP 200.")
                body = response.read(65537)
                require(len(body) <= 65536, "Public document lớn bất thường.")
                return code, json.loads(body)
        except HTTPError as error:
            error.close()
            return error.code, None

    return read


def check(read, expected_jwks):
    results = []
    code, discovery = read(ISSUER + DISCOVERY, True)
    require(code == 200 and isinstance(discovery, dict), "Discovery chưa public HTTP 200 JSON.")
    require(discovery.get("issuer") == ISSUER and discovery.get("jwks_uri") == ISSUER + JWKS,
            "Discovery issuer/JWKS URL không đúng contract.")
    require(discovery.get("id_token_signing_alg_values_supported") == ["RS256"], "Thuật toán discovery không đúng RS256.")
    results.append({"check": "public_discovery", "http": code})

    code, public = read(ISSUER + JWKS, True)
    require(code == 200 and public == expected_jwks, "Public JWKS không khớp bộ khóa đã export từ cluster.")
    results.append({"check": "public_jwks_matches_cluster_export", "http": code})

    failures = []
    for name, url in (
        ("oidc_list_denied", ISSUER + "/?list-type=2"),
        ("other_object_denied", ISSUER + "/nt548-public-access-probe.json"),
        ("plain_http_denied", ISSUER.replace("https://", "http://", 1) + DISCOVERY),
        ("state_list_denied", STATE + "/?list-type=2"),
        ("identity_state_object_denied", STATE + "/nt548/secrets/infrastructure.tfstate"),
    ):
        code, _ = read(url, False)
        results.append({"check": name, "http": code})
        if code != 403:
            failures.append(name)
    require(not failures, "Endpoint chưa đạt: " + ", ".join(failures) + "; kết quả=" + json.dumps(results))
    return {"status": "PUBLIC_ENDPOINTS_VERIFIED", "checks": results, "sts_federation_verified": False}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--jwks-file", type=Path, default=Path.home() / ".local/share/nt548/rag-oidc-dev/public-jwks.json")
    parser.add_argument("--ca-bundle", type=Path)
    args = parser.parse_args()
    require(args.jwks_file.is_file() and not args.jwks_file.is_symlink(), "Thiếu public JWKS đã export hoặc file là symlink.")
    helper = ROOT / "infrastructure/kubernetes/ansible/scripts/rag_oidc_public.py"
    spec = importlib.util.spec_from_file_location("rag_oidc_public", helper)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    expected = json.loads(args.jwks_file.read_text())
    module.public_keys(expected)
    print(json.dumps(check(reader(args.ca_bundle), expected), ensure_ascii=False))


if __name__ == "__main__":
    try:
        main()
    except (ValueError, OSError, URLError) as error:
        print(json.dumps({"status": "ERROR", "message": str(error)}, ensure_ascii=False))
        sys.exit(1)
