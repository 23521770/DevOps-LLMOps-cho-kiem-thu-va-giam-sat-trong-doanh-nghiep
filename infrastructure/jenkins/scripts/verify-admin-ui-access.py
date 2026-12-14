#!/usr/bin/env python3
"""Kiểm các URL quản trị khi chưa có phiên Cloudflare Access."""
import argparse
import json
import re
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

ADMIN_PATHS = {
    "jenkins.flashsale123.tech": ("/", "/login"),
    "argocd.flashsale123.tech": ("/", "/applications"),
}
WEBHOOK_HOST = "ci-hook.flashsale123.tech"
WEBHOOK_BASELINE = {"/": 404, "/login": 404, "/github-webhook/": 405}


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def get_headers(opener, host, path, method):
    request = Request(f"https://{host}{path}", headers={"Accept": "text/html"}, method=method)
    try:
        with opener.open(request, timeout=8) as response:
            return response.status, response.headers.get("Location", "")
    except HTTPError as response:
        with response:
            return response.code, response.headers.get("Location", "")


def redirects_to_access(status, location, login_host):
    target = urlsplit(location)
    return (
        status in (302, 303, 307, 308)
        and target.scheme == "https"
        and target.netloc == login_host
        and target.path.startswith("/cdn-cgi/access/login/")
    )


def verify(opener, login_host):
    checks = []
    for host, paths in ADMIN_PATHS.items():
        for path in paths:
            status, location = get_headers(opener, host, path, "GET")
            checks.append({
                "host": host, "path": path, "http": status,
                "ok": redirects_to_access(status, location, login_host),
            })
    for path, expected in WEBHOOK_BASELINE.items():
        status, _ = get_headers(opener, WEBHOOK_HOST, path, "HEAD")
        checks.append({"host": WEBHOOK_HOST, "path": path, "http": status, "ok": status == expected})
    return checks


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--team", required=True, help="Team name trong Cloudflare One Settings")
    args = parser.parse_args()
    if not re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?", args.team):
        parser.error("Team name phải là một tên DNS, ví dụ nt548-team.")
    try:
        checks = verify(build_opener(NoRedirect()), f"{args.team}.cloudflareaccess.com")
    except (OSError, URLError, ValueError) as error:
        print(json.dumps({"status": "ACCESS_CHECK_ERROR", "error_type": type(error).__name__}))
        return 1
    ok = all(check["ok"] for check in checks)
    print(json.dumps({"status": "EDGE_ACCESS_VERIFIED" if ok else "EDGE_ACCESS_MISMATCH",
                      "checks": checks, "authenticated_ui_verified": False}))
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
