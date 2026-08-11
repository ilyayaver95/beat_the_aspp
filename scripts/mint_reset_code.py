"""
scripts/mint_reset_code.py
==========================
Mint a password-reset code for a locked-out user, by hand.

Email delivery needs a domain the deployment does not have yet (Vercel
blocks SMTP; Resend requires a verified domain), so until one exists
the owner IS the delivery channel: run this, send the code to the user
over any channel you trust, and point them at /forgot -> "I have a
code". Codes expire in 15 minutes and work exactly once — both enforced
server-side and verified against production.

Usage:
    python scripts/mint_reset_code.py someone@example.com
"""
import os
import sys
import warnings

warnings.filterwarnings("ignore")

# Runnable from anywhere: the modules live in the repo root, one level up.
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from dotenv import load_dotenv

load_dotenv()

import auth_db  # noqa: E402


def main() -> int:
    if len(sys.argv) != 2:
        print(__doc__)
        return 2
    email = sys.argv[1].strip()
    code = auth_db.create_password_reset_code(email)
    if code is None:
        # Same ambiguity the API keeps on purpose; here the caller is
        # the owner, so being concrete is fine.
        print("No code issued — either no account has that email, or one "
              "was issued less than 60 seconds ago.")
        return 1
    print(f"Reset code for {email}:  {code}")
    print("Valid for 15 minutes, single use. They enter it on /forgot.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
