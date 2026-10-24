"""Read and validate ci/delivery-config.json, the non-secret AWS wiring used by workflows.

The file holds identifiers only (account, region, role ARNs, bucket, repository); credentials
come from GitHub OIDC at run time. Values are filled from `terraform output github_delivery_config`.
"""

import argparse
import json
import re
import sys
from pathlib import Path

CONFIG_PATH = Path(__file__).with_name("delivery-config.json")
FIELDS = (
    "aws_region",
    "aws_account_id",
    "ecr_repository",
    "publish_role_arn",
    "evaluate_role_arn",
    "evidence_bucket",
)
REGION = re.compile(r"[a-z]{2}(-[a-z]+)+-[0-9]+")
ACCOUNT = re.compile(r"[0-9]{12}")
REPOSITORY = re.compile(r"[a-z0-9]+(?:[._-][a-z0-9]+)*(?:/[a-z0-9]+(?:[._-][a-z0-9]+)*)*")
BUCKET = re.compile(r"[a-z0-9][a-z0-9-]{1,61}[a-z0-9]")


def load(path=CONFIG_PATH):
    """Return (enabled, values). Raise ValueError when an enabled config is unusable."""
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(data, dict) or not isinstance(data.get("enabled"), bool):
        raise ValueError("delivery config must be an object with boolean 'enabled'")
    if not data["enabled"]:
        return False, {}
    values = {}
    for field in FIELDS:
        value = data.get(field)
        if not isinstance(value, str) or not value.strip():
            raise ValueError(f"delivery config: missing {field}")
        values[field] = value.strip()
    account, region = values["aws_account_id"], values["aws_region"]
    if not ACCOUNT.fullmatch(account) or account == "000000000000":
        raise ValueError("delivery config: aws_account_id must be the verified 12-digit account")
    if not REGION.fullmatch(region):
        raise ValueError("delivery config: invalid aws_region")
    if not REPOSITORY.fullmatch(values["ecr_repository"]):
        raise ValueError("delivery config: invalid ecr_repository")
    if not BUCKET.fullmatch(values["evidence_bucket"]):
        raise ValueError("delivery config: invalid evidence_bucket")
    for field in ("publish_role_arn", "evaluate_role_arn"):
        if not re.fullmatch(rf"arn:aws:iam::{account}:role/[\w+=,.@/-]+", values[field]):
            raise ValueError(f"delivery config: {field} must be an IAM role in account {account}")
    values["registry"] = f"{account}.dkr.ecr.{region}.amazonaws.com"
    values["image_repository"] = f"{values['registry']}/{values['ecr_repository']}"
    return True, values


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=CONFIG_PATH)
    args = parser.parse_args(argv)
    try:
        enabled, values = load(args.config)
    except (OSError, ValueError) as error:
        print(f"::error::{error}", file=sys.stderr)
        return 2
    # Output format matches $GITHUB_OUTPUT so a workflow step can append it directly.
    print(f"enabled={'true' if enabled else 'false'}")
    for key, value in values.items():
        print(f"{key}={value}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
