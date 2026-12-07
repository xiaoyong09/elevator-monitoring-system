"""CLI helper to generate offline signed commercial license keys for ElevatorMonitor."""

from __future__ import annotations

import argparse
from pathlib import Path
import sys


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend.services.license_service import ALL_COMMERCIAL_FEATURES, get_machine_id, issue_license


def main() -> int:
    parser = argparse.ArgumentParser(description="Issue an offline signed commercial license key.")
    parser.add_argument("--customer", required=True, help="Customer or property name")
    parser.add_argument("--tier", default="standard", choices=["trial", "standard", "enterprise"], help="License tier")
    parser.add_argument("--max-elevators", type=int, default=16, help="Maximum elevator channels allowed")
    parser.add_argument("--expires", default="2099-12-31", help="Expiration date (YYYY-MM-DD)")
    parser.add_argument("--machine-id", default="*", help="Target machine fingerprint or * for floating")
    args = parser.parse_args()

    key = issue_license(
        customer_name=args.customer,
        tier=args.tier,
        max_elevators=args.max_elevators,
        expires_at=args.expires,
        machine_id=args.machine_id,
        features=ALL_COMMERCIAL_FEATURES,
    )
    print(f"LOCAL_MACHINE_ID={get_machine_id()}")
    print(f"LICENSE_KEY={key}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
