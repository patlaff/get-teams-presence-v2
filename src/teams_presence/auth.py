import logging
import os
import sys

import msal
from msal_extensions import FilePersistence, PersistedTokenCache

from .config import Settings

logger = logging.getLogger(__name__)

SCOPES = ["Presence.Read", "offline_access"]


def _build_persistence(path: str):
    expanded = os.path.expanduser(path)
    try:
        if sys.platform.startswith("win"):
            from msal_extensions import FilePersistenceWithDataProtection
            return FilePersistenceWithDataProtection(expanded)
        if sys.platform == "darwin":
            from msal_extensions import KeychainPersistence
            return KeychainPersistence(expanded, "teams-presence-poller", "token-cache")
        # Linux: try libsecret, fall back to plaintext file
        from msal_extensions import LibsecretPersistence
        return LibsecretPersistence(
            expanded,
            schema_name="teams_presence_poller",
            attributes={"application": "teams-presence-poller"},
        )
    except Exception:
        logger.warning("Platform encryption unavailable; using plaintext token cache at %s", expanded)
        return FilePersistence(expanded)


def build_msal_app(settings: Settings) -> msal.PublicClientApplication:
    persistence = _build_persistence(settings.token_cache_path)
    cache = PersistedTokenCache(persistence)
    return msal.PublicClientApplication(
        client_id=settings.client_id,
        authority=f"https://login.microsoftonline.com/{settings.tenant_id}",
        token_cache=cache,
    )


def get_token(app: msal.PublicClientApplication) -> str:
    accounts = app.get_accounts()
    if accounts:
        result = app.acquire_token_silent(SCOPES, account=accounts[0])
        if result and "access_token" in result:
            return result["access_token"]

    # No valid cached token — start device code flow
    flow = app.initiate_device_flow(scopes=SCOPES)
    if "user_code" not in flow:
        raise RuntimeError(f"Failed to start device flow: {flow.get('error_description', flow)}")

    print("\n" + "=" * 60)
    print(flow["message"])
    print("=" * 60 + "\n", flush=True)

    result = app.acquire_token_by_device_flow(flow)
    if "access_token" in result:
        logger.info("Authentication successful")
        return result["access_token"]

    raise RuntimeError(
        f"Authentication failed: {result.get('error_description', result.get('error', 'unknown error'))}"
    )
