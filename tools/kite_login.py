"""
Zerodha Kite Connect Login Helper
==================================
Run this script once every morning before trading to get a fresh access token.

Usage:
    python tools/kite_login.py

What it does:
    1. Opens the Kite login URL in your browser
    2. After you log in, Kite redirects to a URL like:
       http://127.0.0.1:5000/?request_token=XXXX&action=login&status=success
    3. You paste the request_token here
    4. The script generates and prints your access token
    5. You set KITE_ACCESS_TOKEN=<token> in your .env file

Requirements:
    - KITE_API_KEY and KITE_API_SECRET must be set in .env
    - kiteconnect must be installed: pip install kiteconnect

Note: Access tokens expire at the end of each trading day (6:30 PM IST).
"""

import os
import sys
import webbrowser
from pathlib import Path

from dotenv import load_dotenv, set_key

load_dotenv(Path(__file__).parent.parent / ".env")


def main():
    try:
        from kiteconnect import KiteConnect
    except ImportError:
        print("ERROR: kiteconnect not installed.")
        print("Run: pip install kiteconnect")
        sys.exit(1)

    api_key = os.getenv("KITE_API_KEY", "").strip()
    api_secret = os.getenv("KITE_API_SECRET", "").strip()

    if not api_key:
        print("ERROR: KITE_API_KEY not set in .env")
        print("Get your keys at https://developers.kite.trade/")
        sys.exit(1)
    if not api_secret:
        print("ERROR: KITE_API_SECRET not set in .env")
        sys.exit(1)

    kite = KiteConnect(api_key=api_key)
    login_url = kite.login_url()

    print("\n" + "="*60)
    print("ZERODHA KITE LOGIN")
    print("="*60)
    print(f"\nOpening login URL in browser...")
    print(f"URL: {login_url}\n")
    webbrowser.open(login_url)

    print("After logging in, Zerodha will redirect to a URL like:")
    print("  http://127.0.0.1:5000/?request_token=XXXX&status=success")
    print("\nCopy the request_token value from that URL and paste it below.")
    print("(It's the long alphanumeric string after 'request_token=')\n")

    request_token = input("Paste request_token here: ").strip()
    if not request_token:
        print("ERROR: No request token entered.")
        sys.exit(1)

    try:
        data = kite.generate_session(request_token, api_secret=api_secret)
        access_token = data["access_token"]
    except Exception as e:
        print(f"ERROR: Could not generate session: {e}")
        sys.exit(1)

    # Write to .env
    env_path = Path(__file__).parent.parent / ".env"
    set_key(str(env_path), "KITE_ACCESS_TOKEN", access_token)

    print("\n" + "="*60)
    print("SUCCESS! Access token generated.")
    print(f"Access token: {access_token}")
    print(f"Saved to: {env_path}")
    print("\nThis token is valid until 6:30 PM IST today.")
    print("Run this script again tomorrow morning before trading.")
    print("="*60 + "\n")


if __name__ == "__main__":
    main()
