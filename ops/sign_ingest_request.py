import argparse
import hashlib
import hmac
import os
import re
import sys


def main():
    parser = argparse.ArgumentParser(
        description="Print an HMAC for an exact multipart request body."
    )
    parser.add_argument("timestamp", help="Unix timestamp in seconds")
    parser.add_argument("body_file", help="Path to the exact bytes curl will send")
    args = parser.parse_args()

    if not re.fullmatch(r"[0-9]{10}", args.timestamp):
        parser.error("timestamp must be 10 decimal digits")

    secret = os.environ.get("RECRUITMENT_INGEST_HMAC_SECRET", "").encode("utf-8")
    if len(secret) < 32:
        parser.error("RECRUITMENT_INGEST_HMAC_SECRET must contain at least 32 bytes")

    try:
        with open(args.body_file, "rb") as body_file:
            body = body_file.read()
    except OSError:
        parser.error("could not read the multipart body file")

    signed_bytes = args.timestamp.encode("ascii") + b"." + body
    print(hmac.new(secret, signed_bytes, hashlib.sha256).hexdigest())
    return 0


if __name__ == "__main__":
    sys.exit(main())
