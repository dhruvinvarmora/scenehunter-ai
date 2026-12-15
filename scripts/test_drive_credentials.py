"""Quick CLI check for Google Drive OAuth credentials and saved connection."""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.drive.client import DriveClient
from src.drive.credentials import (
    CredentialStore,
    create_pkce_auth_url,
    get_oauth_app_config,
    get_valid_tokens,
)


def main() -> int:
    cfg = get_oauth_app_config()
    print("1. OAuth App Config:")
    print(f"   - Client ID set     : {bool(cfg.client_id)}")
    print(f"   - Client Secret set : {bool(cfg.client_secret)}")
    print(f"   - Redirect URI      : {cfg.redirect_uri}")

    if not cfg.configured:
        print("\nERROR: Set SCENEHUNTER_GOOGLE_CLIENT_ID and SCENEHUNTER_GOOGLE_CLIENT_SECRET in .env")
        return 1

    auth_url, _state = create_pkce_auth_url(cfg, return_to="/drive")
    print("\n2. PKCE Auth URL Check: OK")
    print(f"   - Starts with       : {auth_url[:65]}...")

    store = CredentialStore()
    tokens = get_valid_tokens(cfg, store=store)
    if not tokens:
        print("\n3. Saved Token Check  : Not signed in yet.")
        print("   -> Open http://localhost:3000/drive and click 'Sign in with Google'.")
        return 0

    print("\n3. Saved Token Check  : Found valid token")
    print(f"   - Account Email     : {tokens.get('email') or '(unknown)'}")
    try:
        client = DriveClient(lambda: tokens["access_token"])
        about = client.verify_access()
        user = about.get("user") or {}
        print("4. Live Drive API     : OK")
        print(f"   - Drive User        : {user.get('displayName')} <{user.get('emailAddress')}>")
    except Exception as exc:
        print(f"4. Live Drive API     : FAILED ({exc})")
        return 2

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
