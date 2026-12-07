"""Opens the Streamlit app like a visitor would; clicks the wake-up button if the app is asleep."""
from playwright.sync_api import sync_playwright

URL = "https://itelvo-report-demo.streamlit.app/"

with sync_playwright() as p:
    browser = p.chromium.launch()
    page = browser.new_page()
    page.goto(URL, wait_until="domcontentloaded", timeout=60000)
    page.wait_for_timeout(5000)
    wake = page.get_by_role("button", name="Yes, get this app back up!")
    if wake.count():
        print("App was asleep: waking it up")
        wake.first.click()
        page.wait_for_timeout(60000)
    else:
        print("App is awake")
    browser.close()
