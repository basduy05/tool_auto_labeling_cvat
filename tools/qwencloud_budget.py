"""Show the local QwenCloud cost estimate and close requests whose cost is unknown. Never calls the API."""

import argparse
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from autocvat.services import vlm_client, vlm_qwencloud  # noqa: E402


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--accept-max", action="store_true", help="ghi nhận mức cao nhất có thể cho yêu cầu chưa rõ phí")
    parser.add_argument("--usd", type=float, help="ghi số USD đã tra trên trang QwenCloud cho mỗi yêu cầu chưa rõ phí")
    args = parser.parse_args()
    if args.accept_max and args.usd is not None or args.usd is not None and not 0 <= args.usd < 1000:
        parser.error("Chọn --accept-max hoặc --usd với số không âm.")
    if args.accept_max or args.usd is not None:
        print("Đã đối soát", vlm_qwencloud.reconcile(ROOT, args.usd), "yêu cầu.")
    used, pending = vlm_qwencloud.spent(ROOT)
    budget = vlm_client.config(ROOT, "qwencloud_38_flash")["budget_usd"]
    print(f"Ước tính đã dùng {used:.6f} / {budget:g} USD. Yêu cầu chưa rõ phí: {pending}.")
    if pending:
        print("Tra chi phí trên trang QwenCloud rồi chạy lại với --usd SỐ_TIỀN, hoặc dùng --accept-max.")


if __name__ == "__main__":
    main()
