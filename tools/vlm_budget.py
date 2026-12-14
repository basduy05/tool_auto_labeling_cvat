"""Show what the cloud evaluators have recorded and close requests whose cost is unknown. Never calls an API."""

import argparse
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from autocvat.services import vlm_client  # noqa: E402

PROFILES = {"openrouter": "openrouter_38_flash", "qwencloud": "qwencloud_38_flash"}


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--provider", choices=PROFILES, help="nhà cung cấp cần đối soát")
    parser.add_argument("--accept-max", action="store_true", help="ghi mức cao nhất có thể cho yêu cầu chưa rõ phí")
    parser.add_argument("--usd", type=float, help="ghi số USD đã tra trên trang nhà cung cấp cho mỗi yêu cầu chưa rõ phí")
    args = parser.parse_args()
    settling = args.accept_max or args.usd is not None
    if args.accept_max and args.usd is not None or args.usd is not None and not 0 <= args.usd < 1000:
        parser.error("Chọn --accept-max hoặc --usd với số không âm.")
    if settling and not args.provider:
        parser.error("Thêm --provider openrouter hoặc --provider qwencloud.")
    for name in [args.provider] if args.provider else PROFILES:
        ledger = vlm_client.CLOUD[name].LEDGER
        if settling:
            print("Đã đối soát", ledger.reconcile(ROOT, args.usd), "yêu cầu.")
        used, pending = ledger.spent(ROOT)
        budget = vlm_client.config(ROOT, PROFILES[name])["budget_usd"]
        print(f"{ledger.label}: đã ghi {used:.6f} / {budget:g} USD. Yêu cầu chưa rõ phí: {pending}.")
        if pending:
            print(f"Tra chi phí trên trang {ledger.label} rồi chạy lại với --provider {name} --usd SỐ_TIỀN, hoặc --accept-max.")


if __name__ == "__main__":
    main()
