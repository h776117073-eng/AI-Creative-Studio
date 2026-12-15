import time
from playwright.sync_api import sync_playwright

FLOW_URL = "https://labs.google/fx/tools/flow"

with sync_playwright() as p:
    context = p.chromium.launch_persistent_context(
        user_data_dir="/tmp/flow-profile",
        headless=False,
        args=[
            "--no-sandbox",
            "--disable-dev-shm-usage",
            "--disable-blink-features=AutomationControlled",
            "--start-maximized",
        ],
        no_viewport=True,
    )
    page = context.pages[0] if context.pages else context.new_page()
    page.goto(FLOW_URL, wait_until="domcontentloaded", timeout=120_000)
    print("Flow opened. Complete Google sign-in in the remote desktop.", flush=True)
    try:
        while True:
            time.sleep(5)
            if not context.pages:
                break
    finally:
        context.close()
