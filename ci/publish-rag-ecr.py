#!/usr/bin/env python3
"""Publish candidate RAG bằng OCI đã kiểm; Plan/Apply/Verify riêng, chưa deploy/quality approval."""
import argparse
import importlib.util
import json
import os
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
SPEC = importlib.util.spec_from_file_location('rag_publish_engine', HERE / 'publish-frontend-ecr.py')
ENGINE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(ENGINE)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--action', choices=('plan', 'apply', 'verify'), required=True)
    parser.add_argument('--receipt', required=True)
    parser.add_argument('--plan-sha')
    for flag in ('repo', 'run-dir', 'oci-dir', 'candidate-commit', 'main-commit'):
        parser.add_argument('--' + flag)
    args = parser.parse_args()
    old = os.umask(0o077)
    try:
        session = ENGINE.PLAN.session_from_instance_role()
        if args.action == 'plan':
            ENGINE.require(all((args.repo, args.run_dir, args.oci_dir, args.candidate_commit, args.main_commit)),
                           'Plan cần checkout, artifact, OCI và hai commit SHA.')
            inputs = {'repo': args.repo, 'run_dir': args.run_dir, 'oci_dir': args.oci_dir,
                      'candidate': args.candidate_commit, 'main': args.main_commit, 'image_kind': 'rag'}
            result = ENGINE.prepare(session, inputs, Path(args.receipt), image_kind='rag')
        else:
            result = ENGINE.execute(session, Path(args.receipt), args.plan_sha, args.action, image_kind='rag')
        print(json.dumps(result, ensure_ascii=False, sort_keys=True))
        return 0
    except Exception as error:
        # Không đưa stderr Skopeo, token hoặc lỗi SDK vào output.
        message = str(error) if isinstance(error, ValueError) else type(error).__name__
        print(json.dumps({'status': 'RAG_PUBLISH_ERROR', 'error': message}), file=sys.stderr)
        return 1
    finally:
        os.umask(old)


if __name__ == '__main__':
    sys.exit(main())
