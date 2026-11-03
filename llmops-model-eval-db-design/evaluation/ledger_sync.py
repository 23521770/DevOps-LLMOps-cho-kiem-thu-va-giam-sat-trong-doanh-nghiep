"""Đồng bộ ledger worker về bản chính, giữ nguyên toàn bộ prefix lịch sử."""
import argparse
from pathlib import Path
from .budget import remaining
from .io import digest, read, save


def sync(incoming, canonical, anchor, cap):
    from rag_prototype.smoke_runtime import ledger_lock
    incoming, canonical = Path(incoming), Path(canonical)
    if incoming.resolve() == canonical.resolve():
        raise ValueError("Incoming và canonical phải khác file")
    with ledger_lock(canonical):
        available = remaining(incoming, anchor, cap)
        remaining(canonical, anchor, cap)
        old, new = read(canonical), read(incoming)
        history = old["reservations"]
        if new["reservations"][:len(history)] != history:
            raise ValueError("Ledger worker không giữ nguyên lịch sử canonical")
        before = digest(canonical)
        save(canonical, new)
        return {"canonical_before_sha256": before, "canonical_after_sha256": digest(canonical),
                "reservation_count": len(new["reservations"]), "anchor_usd": anchor,
                "cap_usd": cap, "remaining_reservation_usd": available}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--incoming", type=Path, required=True)
    parser.add_argument("--canonical", type=Path, required=True)
    parser.add_argument("--budget-start-total", type=float, required=True)
    parser.add_argument("--budget-usd", type=float, required=True)
    args = parser.parse_args()
    try:
        print(sync(args.incoming, args.canonical, args.budget_start_total, args.budget_usd))
        return 0
    except (OSError, ValueError) as error:
        print(f"Đồng bộ bị chặn ({type(error).__name__}); giữ ledger để đối soát")
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
