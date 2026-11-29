"""Kiểm archive và scan frontend đã publish; chỉ đọc artifact local."""
import argparse
import json
from pathlib import Path
import sys

import frontend_image_proof as proof

REVISION = '336e19d5cccf13483cb5ff0cf7082a76319fe471'
DIGEST = 'sha256:06c546a4a2e1cb9f4cb1d0f3e92d33f7691d3bf68ad2cc3c21325aad8c15a1f8'


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--evidence-dir', type=Path, required=True)
    args = p.parse_args()
    directory = args.evidence_dir.expanduser().resolve()
    image = proof.image_proof(directory / 'frontend-image.tar', REVISION)
    proof.require(image['manifest_digest'] == DIGEST, 'Archive không khớp digest frontend trong manifest.')
    scan = proof.scan_proof(directory / 'trivy-report.json', directory / 'trivy-db-metadata.json', DIGEST)
    print(json.dumps({'status': 'FRONTEND_CANDIDATE_VERIFIED', 'image': image, 'scan': scan,
                      'cluster_changed': False, 'bedrock_called': False}))


if __name__ == '__main__':
    try:
        main()
    except (ValueError, OSError, KeyError) as exc:
        print(json.dumps({'status': 'FRONTEND_CANDIDATE_NOT_VERIFIED', 'message': str(exc)}), file=sys.stderr)
        sys.exit(1)
