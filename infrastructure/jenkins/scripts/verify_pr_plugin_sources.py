#!/usr/bin/env python3
"""Đối chiếu bundle plugin thử với metadata chính thức Jenkins, chỉ đọc."""
import argparse
import base64
import hashlib
import json
import re
import ssl
import sys
import tarfile
import urllib.request
import urllib.parse
from pathlib import Path

URL = "https://updates.jenkins.io/plugin-versions.json"


class JenkinsRedirectHandler(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        newurl = urllib.parse.urljoin(req.full_url, newurl)
        parsed = urllib.parse.urlsplit(newurl)
        if (parsed.scheme != "https" or parsed.hostname not in
                {"updates.jenkins.io", "mirrors.updates.jenkins.io", "westeurope.cloudflare.jenkins.io"} or
                parsed.username or parsed.password or parsed.port not in (None, 443)):
            raise ValueError("Metadata chuyển hướng ngoài host Jenkins cho phép")
        return super().redirect_request(req, fp, code, msg, headers, newurl)

def verify(lock, archive, metadata):
    entries = lock.get("plugins")
    if not isinstance(entries, list) or not 1 <= len(entries) <= 300:
        raise ValueError("Lock plugin không hợp lệ")
    archive_hash = hashlib.sha256()
    with archive.open("rb") as file:
        for chunk in iter(lambda: file.read(1024 * 1024), b""):
            archive_hash.update(chunk)
    if archive_hash.hexdigest() != lock.get("archive_sha256"):
        raise ValueError("SHA-256 bundle sai")
    wanted = {}
    for item in entries:
        name, version, sha = (item.get(k) for k in ("name", "version", "sha256"))
        if (not isinstance(name, str) or not re.fullmatch(r"[a-z0-9][a-z0-9-]*", name)
                or not isinstance(version, str) or not isinstance(sha, str)
                or not re.fullmatch(r"[0-9a-f]{64}", sha) or name in wanted):
            raise ValueError("Entry lock sai")
        wanted[name] = (version, sha)
    seen = set()
    with tarfile.open(archive, "r:") as tar:
        for member in tar:
            if not member.isfile() or not re.fullmatch(r"[a-z0-9][a-z0-9-]*\.jpi", member.name):
                raise ValueError("Entry bundle không hợp lệ")
            name = member.name[:-4]
            if name in seen or name not in wanted:
                raise ValueError("Plugin lạ hoặc trùng")
            seen.add(name)
            sha = hashlib.sha256()
            source = tar.extractfile(member)
            for chunk in iter(lambda: source.read(1024 * 1024), b""):
                sha.update(chunk)
            if sha.hexdigest() != wanted[name][1]:
                raise ValueError("SHA plugin khác lock: " + name)
    if seen != set(wanted):
        raise ValueError("Bundle thiếu plugin")
    missing, mismatch = [], []
    for name, (version, sha) in sorted(wanted.items()):
        item = metadata.get("plugins", {}).get(name, {}).get(version)
        if not item or not isinstance(item.get("sha256"), str):
            missing.append(name + ":" + version)
            continue
        try:
            official = base64.b64decode(item["sha256"], validate=True).hex()
        except (ValueError, TypeError):
            raise ValueError("Checksum metadata sai định dạng")
        if official != sha:
            mismatch.append(name + ":" + version)
    return {"status": "PLUGIN_CHECKSUMS_MATCH" if not missing and not mismatch else "PLUGIN_SOURCE_REVIEW_REQUIRED",
            "plugin_count": len(wanted), "archive_sha256": archive_hash.hexdigest(),
            "missing_metadata": missing, "checksum_mismatch": mismatch,
            "signature_verified": False, "security_scan_verified": False, "runtime_verified": False}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--lock", required=True, type=Path)
    p.add_argument("--archive", required=True, type=Path)
    p.add_argument("--ca-file", type=Path)
    args = p.parse_args()
    ctx = ssl.create_default_context(cafile=str(args.ca_file) if args.ca_file else None)
    request = urllib.request.Request(URL, headers={"User-Agent": "nt548-plugin-source-review/1"})
    opener = urllib.request.build_opener(JenkinsRedirectHandler(), urllib.request.HTTPSHandler(context=ctx))
    with opener.open(request, timeout=45) as response:
        data = response.read(80_000_001)
    if len(data) > 80_000_000:
        raise ValueError("Metadata quá lớn")
    report = verify(json.loads(args.lock.read_text(encoding="utf-8-sig")),
                    args.archive, json.loads(data))
    report["metadata_sha256"] = hashlib.sha256(data).hexdigest()
    print(json.dumps(report))
    return 0 if report["status"] == "PLUGIN_CHECKSUMS_MATCH" else 1


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (OSError, ValueError, KeyError, tarfile.TarError) as exc:
        print(f"[ERROR] Không xác minh được nguồn: {exc}", file=sys.stderr)
        sys.exit(2)