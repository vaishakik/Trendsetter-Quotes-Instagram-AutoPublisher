#!/usr/bin/env python3
"""
Helper script for Instagram Graph API credentials.

Flow:
1. Exchange a short-lived USER token for a long-lived USER token
2. List pages available to that token
3. Resolve Instagram Business Account ID from a selected page
4. Print .env values to use in this project
"""

from typing import Any, Dict, List

import requests


GRAPH_API_VERSION = "v22.0"
GRAPH_BASE_URL = f"https://graph.facebook.com/{GRAPH_API_VERSION}"


def graph_get(endpoint: str, params: Dict[str, Any]) -> Dict[str, Any]:
    response = requests.get(f"{GRAPH_BASE_URL}/{endpoint.lstrip('/')}", params=params, timeout=45)
    response.raise_for_status()
    payload = response.json()
    if "error" in payload:
        raise RuntimeError(payload["error"])
    return payload


def exchange_for_long_lived_user_token(app_id: str, app_secret: str, short_lived_token: str) -> str:
    payload = graph_get(
        "/oauth/access_token",
        {
            "grant_type": "fb_exchange_token",
            "client_id": app_id,
            "client_secret": app_secret,
            "fb_exchange_token": short_lived_token,
        },
    )
    token = payload.get("access_token")
    if not token:
        raise RuntimeError("No access_token returned while exchanging long-lived token.")
    return token


def list_pages(user_token: str) -> List[Dict[str, Any]]:
    payload = graph_get(
        "/me/accounts",
        {
            "fields": "id,name,access_token",
            "access_token": user_token,
            "limit": 200,
        },
    )
    return payload.get("data", [])


def get_instagram_business_account_id(page_id: str, page_access_token: str) -> Dict[str, Any]:
    payload = graph_get(
        f"/{page_id}",
        {
            "fields": "id,name,instagram_business_account{id,username}",
            "access_token": page_access_token,
        },
    )
    return payload.get("instagram_business_account", {}) or {}


def main() -> None:
    print("=" * 72)
    print("INSTAGRAM GRAPH API CREDENTIAL HELPER")
    print("=" * 72)
    print()
    print("Required permissions on your USER token:")
    print("- instagram_basic")
    print("- instagram_content_publish")
    print("- pages_show_list")
    print("- pages_read_engagement")
    print()

    app_id = input("APP_ID: ").strip()
    app_secret = input("APP_SECRET: ").strip()
    short_token = input("Short-lived USER access token: ").strip()

    if not app_id or not app_secret or not short_token:
        raise RuntimeError("APP_ID, APP_SECRET and short-lived token are required.")

    # IGA... tokens are Instagram Basic Display tokens, not Facebook User tokens.
    # Graph API /oauth/access_token with fb_exchange_token needs a Facebook USER token (typically EA...).
    if short_token.startswith("IGA"):
        raise RuntimeError(
            "You entered an Instagram token (IGA...). "
            "Use a Facebook USER access token (usually starts with EA...) from Graph API Explorer."
        )

    print("\nExchanging for long-lived user token...")
    long_lived_user_token = exchange_for_long_lived_user_token(app_id, app_secret, short_token)
    print("✅ Long-lived USER token acquired.\n")

    print("Fetching pages for this user token...")
    pages = list_pages(long_lived_user_token)
    if not pages:
        raise RuntimeError("No pages found for this user token.")

    for idx, page in enumerate(pages, start=1):
        print(f"{idx}. {page.get('name')} (id: {page.get('id')})")

    selected_index = int(input("\nSelect page number: ").strip()) - 1
    if selected_index < 0 or selected_index >= len(pages):
        raise RuntimeError("Invalid page selection.")

    selected_page = pages[selected_index]
    page_id = selected_page.get("id")
    page_token = selected_page.get("access_token")
    if not page_id or not page_token:
        raise RuntimeError("Selected page is missing id or access token.")

    print("\nResolving Instagram Business Account ID...")
    ig_account = get_instagram_business_account_id(page_id, page_token)
    ig_business_id = ig_account.get("id")
    ig_username = ig_account.get("username", "")

    if not ig_business_id:
        raise RuntimeError(
            "No instagram_business_account found on this page. "
            "Link your Instagram Professional account to this Facebook Page first."
        )

    print("\n✅ Done. Add these values to your .env:")
    print("-" * 72)
    print(f"INSTAGRAM_ACCESS_TOKEN={page_token}")
    print(f"INSTAGRAM_BUSINESS_ACCOUNT_ID={ig_business_id}")
    print("INSTAGRAM_GRAPH_API_VERSION=v22.0")
    print("PUBLIC_IMAGE_BASE_URL=https://your-public-domain/path-to-output/")
    print(f"# IG username resolved: {ig_username}")
    print("-" * 72)


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print(f"\n❌ {exc}")
