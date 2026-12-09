"""
IS MU Authentication & Cookie Setup Helper
"""

from __future__ import annotations

import argparse
import asyncio
import contextlib
import sys

from .client import ISMuniClient
from .config import CONFIG_FILE, PROFILES, ScopesConfig


async def async_main() -> None:
    parser = argparse.ArgumentParser(description="IS MU Authentication & Cookie Setup Helper")
    parser.add_argument("--cookie", "-c", type=str, help="Cookie header string or token from browser")
    parser.add_argument("--status", "-s", action="store_true", help="Check current authentication status")
    parser.add_argument("--clear", action="store_true", help="Clear saved credentials")
    parser.add_argument("--scopes", type=str, help="Set enabled scopes (comma-separated or profile: read_only, read_and_mail, full)")
    parser.add_argument("--login", action="store_true", help="Open browser to log in and auto-save session cookies")
    parser.add_argument("--setup", action="store_true", help="Interactive setup: choose scope profile and optionally run browser login")
    args = parser.parse_args()

    client = ISMuniClient()

    if args.clear:
        if CONFIG_FILE.exists():
            CONFIG_FILE.unlink()
            print(f"[OK] Configuration cleared at {CONFIG_FILE}")  # noqa: T201
        else:
            print("[INFO] No configuration file found.")  # noqa: T201
        return

    if args.scopes:
        if args.scopes in PROFILES:
            scopes = ScopesConfig.from_profile(args.scopes)
        else:
            scope_list = [s.strip().lower() for s in args.scopes.replace(",", " ").split() if s.strip()]
            scopes = ScopesConfig(enabled=scope_list)
        client.set_scopes(scopes)
        print(f"[OK] Scopes set to: {scopes.enabled}")  # noqa: T201

    if args.cookie:
        cookies = client.parse_cookie_input(args.cookie)
        if not cookies:
            print("[ERROR] No valid cookies found in input.")  # noqa: T201
            sys.exit(1)
        await client.save_credentials_async(cookies)
        print(f"[OK] Saved {len(cookies)} cookies")  # noqa: T201

    if args.setup:
        await interactive_setup(client)
        return

    if args.login:
        await browser_login(client)
        return

    if not (args.clear or args.scopes or args.cookie or args.setup or args.login):
        status = await client.check_auth_status()
        if status.get("authenticated"):
            print("\n=== IS MU Authentication Successful ===")  # noqa: T201
            print(f"Student:  {status.get('student_name')}")  # noqa: T201
            print(f"UCO:      {status.get('uco')}")  # noqa: T201
            print(f"Semester: {status.get('current_semester')}")  # noqa: T201
            print(f"URL:      {status.get('url')}")  # noqa: T201
        else:
            print("\n=== IS MU Authentication Inactive / Expired ===")  # noqa: T201
            print(status.get("message"))  # noqa: T201
            print("\nHow to obtain cookies from your browser:")  # noqa: T201
            print("1. Open https://is.muni.cz/auth/student/?lang=en in Chrome / Firefox.")  # noqa: T201
            print("2. Open Developer Tools (F12) -> Network tab.")  # noqa: T201
            print("3. Refresh the page, click the first request ('student/?lang=en').")  # noqa: T201
            print("4. In 'Request Headers', copy the value of the 'Cookie:' header.")  # noqa: T201
            print("5. Run:")  # noqa: T201
            print('   mcp-is-muni-auth --cookie "__Host-issession=...; __Host-iscreds=..."')  # noqa: T201
            print("\nOr use automatic browser login:")  # noqa: T201
            print("   mcp-is-muni-auth --login")  # noqa: T201
            print("   mcp-is-muni-auth --setup  # interactive setup with scope profile")  # noqa: T201

    await client.aclose()


def main() -> None:
    asyncio.run(async_main())


async def browser_login(client: ISMuniClient) -> bool:
    """
    Launch a visible browser to log in to IS MU and save session cookies.
    Lazy-imports playwright so it's not required for normal MCP usage.
    Returns True on success, False on failure.
    """
    try:
        from playwright._impl._errors import TargetClosedError
        from playwright.async_api import async_playwright
    except ImportError:
        print("[ERROR] Playwright not installed. Install it with:")  # noqa: T201
        print("  uv pip install playwright")  # noqa: T201
        print("  playwright install chromium")  # noqa: T201
        print("Or run with: uv run --with playwright mcp-is-muni-auth --login")  # noqa: T201
        return False

    print("[INFO] Launching browser for IS MU login...")  # noqa: T201
    print("[INFO] A browser window will open. Please log in with your UČO and password.")  # noqa: T201
    print("[INFO] Waiting for session cookies (up to 180 seconds)...")  # noqa: T201

    browser = None
    context = None
    page = None
    # Try chromium channels first, then firefox as fallback
    chromium_channels: list[str | None] = ["chrome", "msedge", "chromium", None]
    browser_types: list[tuple[str, list[str | None]]] = [
        ("chromium", chromium_channels),
        ("firefox", [None]),
    ]

    async with async_playwright() as p:
        for browser_type_name, channels in browser_types:
            for channel in channels:
                try:
                    launch_kwargs: dict[str, object] = {"headless": False}
                    if channel:
                        launch_kwargs["channel"] = channel
                    browser = await getattr(p, browser_type_name).launch(**launch_kwargs)
                    context = await browser.new_context()
                    page = await context.new_page()
                    break
                except Exception:
                    if browser is not None:
                        with contextlib.suppress(Exception):
                            await browser.close()
                        browser = None
                        context = None
                        page = None
                    if channel is None and browser_type_name == "firefox":
                        print("[ERROR] No supported browser found. Tried chromium channels and firefox.")  # noqa: T201
                        print("[HINT] Install Chromium with: playwright install chromium")  # noqa: T201
                        return False
                    continue
            if browser is not None:
                break

        if browser is None:
            print("[ERROR] Failed to launch any browser.")  # noqa: T201
            return False

        assert context is not None  # noqa: assert-error
        assert page is not None  # noqa: assert-error

        try:
            try:
                await page.goto("https://is.muni.cz/auth/", wait_until="domcontentloaded")
            except (TargetClosedError, TimeoutError, Exception) as e:
                print(f"[ERROR] Failed to navigate to login page: {e}")  # noqa: T201
                return False

            # Wait for session cookies to appear
            cookies = {}
            for _ in range(180):  # 180 seconds timeout
                try:
                    await asyncio.sleep(1)
                except asyncio.CancelledError:
                    print("[INFO] Login cancelled.")  # noqa: T201
                    return False
                try:
                    ctx_cookies = await context.cookies("https://is.muni.cz")
                except (TargetClosedError, Exception):
                    print("[ERROR] Browser context closed unexpectedly.")  # noqa: T201
                    return False
                for c in ctx_cookies:
                    if c["name"] in ("__Host-issession", "__Host-iscreds"):
                        cookies[c["name"]] = c["value"]
                if "__Host-issession" in cookies:
                    break

            if "__Host-issession" not in cookies:
                print("[ERROR] Timeout: __Host-issession cookie not found after 180 seconds.")  # noqa: T201
                print("[HINT] Make sure you completed the login in the browser window.")  # noqa: T201
                return False

            print(f"[OK] Got session cookies: {list(cookies.keys())}")  # noqa: T201
            await client.save_credentials_async(cookies)

            # Verify login
            status = await client.check_auth_status()
            if status.get("authenticated"):
                print("\n=== IS MU Authentication Successful ===")  # noqa: T201
                print(f"Student:  {status.get('student_name')}")  # noqa: T201
                print(f"UCO:      {status.get('uco')}")  # noqa: T201
                print(f"Semester: {status.get('current_semester')}")  # noqa: T201
                print(f"URL:      {status.get('url')}")  # noqa: T201
                return True
            else:
                print("[ERROR] Cookies saved but authentication verification failed.")  # noqa: T201
                return False

        finally:
            try:
                if context is not None:
                    await context.close()
            except Exception:
                pass
            try:
                if browser is not None:
                    await browser.close()
            except Exception:
                pass


async def interactive_setup(client: ISMuniClient) -> None:
    """Interactive setup: pick scope profile and optionally run browser login."""
    print("\n=== IS MU Interactive Setup ===")  # noqa: T201
    print("Available scope profiles:")  # noqa: T201
    for name, scope_list in PROFILES.items():
        marker = " (default)" if name == "read_only" else ""
        print(f"  {name}: {scope_list}{marker}")  # noqa: T201
    print("  custom: specify your own scopes (read, mail_read, mail_send, homework_submit)")  # noqa: T201

    while True:
        choice = input("\nChoose profile [read_only/read_and_mail/full/custom]: ").strip().lower()
        if choice in PROFILES:
            scopes = ScopesConfig.from_profile(choice)
            client.set_scopes(scopes)
            print(f"[OK] Scopes set to: {scopes.enabled}")  # noqa: T201
            break
        elif choice == "custom":
            print("Available scopes: read, mail_read, mail_send, homework_submit")  # noqa: T201
            custom = input("Enter scopes (space/comma separated): ").strip()
            scope_list = [s.strip().lower() for s in custom.replace(",", " ").split() if s.strip()]
            if not scope_list:
                print("[ERROR] No scopes provided.")  # noqa: T201
                continue
            scopes = ScopesConfig(enabled=scope_list)
            client.set_scopes(scopes)
            print(f"[OK] Scopes set to: {scopes.enabled}")  # noqa: T201
            break
        else:
            print("[ERROR] Invalid choice. Try again.")  # noqa: T201

    # Ask if they want to run browser login
    run_login = input("\nRun browser login now? [y/N]: ").strip().lower()
    if run_login in ("y", "yes"):
        await browser_login(client)
    else:
        print("\nSetup complete. Run 'mcp-is-muni-auth --login' later to authenticate.")  # noqa: T201


if __name__ == "__main__":
    main()