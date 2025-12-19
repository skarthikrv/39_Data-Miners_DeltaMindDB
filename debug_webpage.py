#!/usr/bin/env python3
"""
Debug script to capture what happens when clicking Bitbucket search buttons
"""

import asyncio
from playwright.async_api import async_playwright

async def test_bitbucket_search():
    """Test the Bitbucket search functionality and capture errors"""

    async with async_playwright() as p:
        # Launch browser (non-headless to see what's happening)
        browser = await p.chromium.launch(headless=False)
        context = await browser.new_context()
        page = await context.new_page()

        # Listen for console messages
        page.on("console", lambda msg: print(f"[BROWSER CONSOLE] {msg.type}: {msg.text}"))

        # Listen for page errors
        page.on("pageerror", lambda err: print(f"[PAGE ERROR] {err}"))

        # Listen for network responses
        async def handle_response(response):
            if '/api/bitbucket/search' in response.url:
                print(f"[API RESPONSE] Status: {response.status}")
                try:
                    body = await response.text()
                    print(f"[API RESPONSE] Body: {body[:500]}")
                except:
                    pass

        page.on("response", handle_response)

        try:
            # Navigate to the app
            print("[TEST] Navigating to http://localhost:5001")
            await page.goto('http://localhost:5001', wait_until="networkidle")

            # Wait for page to load
            await page.wait_for_timeout(2000)

            # Enter a search term
            print("[TEST] Entering search term...")
            search_input = page.locator('#searchTerm')
            await search_input.fill('P2K_PR_VENDORS')

            # Take screenshot before clicking
            await page.screenshot(path='before_click.png')
            print("[TEST] Screenshot saved: before_click.png")

            # Try to click the Legacy button
            print("[TEST] Looking for Search Legacy button...")

            # Wait a bit
            await page.wait_for_timeout(1000)

            # Find all buttons with text containing "Legacy"
            legacy_button = page.locator('button:has-text("Search Legacy")')

            if await legacy_button.count() > 0:
                print(f"[TEST] Found {await legacy_button.count()} Legacy button(s)")

                # Take screenshot
                await page.screenshot(path='found_button.png')

                # Click the button
                print("[TEST] Clicking Search Legacy button...")
                await legacy_button.first.click()

                # Wait for loading or response
                print("[TEST] Waiting for search to complete...")
                await page.wait_for_timeout(10000)  # Wait 10 seconds to see what happens

                # Take screenshot after click
                await page.screenshot(path='after_click.png')
                print("[TEST] Screenshot saved: after_click.png")

                # Check if there are any error messages
                error_divs = page.locator('.error, [class*="error"]')
                if await error_divs.count() > 0:
                    print(f"[TEST] Found {await error_divs.count()} error elements")
                    for i in range(await error_divs.count()):
                        error_text = await error_divs.nth(i).inner_text()
                        print(f"[ERROR MESSAGE] {error_text}")

                # Check results
                results = page.locator('#resultsContainer')
                if await results.is_visible():
                    print("[TEST] Results container is visible")
                    results_text = await results.inner_text()
                    print(f"[RESULTS] {results_text[:200]}")
                else:
                    print("[TEST] Results container is NOT visible")

            else:
                print("[TEST] ERROR: Could not find Legacy button!")

                # Take screenshot
                await page.screenshot(path='button_not_found.png')

                # Print all buttons
                all_buttons = page.locator('button')
                button_count = await all_buttons.count()
                print(f"[TEST] Found {button_count} buttons on page:")
                for i in range(min(button_count, 10)):  # Print first 10
                    button_text = await all_buttons.nth(i).inner_text()
                    print(f"  Button {i}: {button_text}")

        except Exception as e:
            print(f"[TEST ERROR] {e}")
            import traceback
            traceback.print_exc()

            # Take error screenshot
            await page.screenshot(path='error_state.png')

        finally:
            print("[TEST] Closing browser...")
            await browser.close()

if __name__ == "__main__":
    print("=" * 80)
    print("Bitbucket Search Debug Test")
    print("=" * 80)
    asyncio.run(test_bitbucket_search())
