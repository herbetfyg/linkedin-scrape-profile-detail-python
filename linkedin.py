import pandas as pd
from playwright.sync_api import sync_playwright, TimeoutError as PlaywrightTimeoutError, Page
import time
import json
import os
from dotenv import load_dotenv
import logging
import random

# Load environment variables
load_dotenv()

# --- Configuration ---
LOGS_DIR = 'logs'
OUTPUT_DIR = 'output'
COOKIES_FILE = 'cookies.json'
INPUT_CSV_FILE = 'linkedin_urls.csv'

os.makedirs(LOGS_DIR, exist_ok=True)
os.makedirs(OUTPUT_DIR, exist_ok=True)

# --- Logging ---
logging.basicConfig(level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s',
    handlers=[logging.FileHandler(os.path.join(LOGS_DIR, 'scraper.log')), logging.StreamHandler()])

def human_like_delay():
    time.sleep(2 + 2 * random.random())  # 2–4s

def type_like_human(page: Page, selector: str, text: str):
    page.wait_for_selector(selector, timeout=15000)
    for char in text:
        page.type(selector, char, delay=random.randint(80, 150))

def login_linkedin(page: Page, email, password):
    logging.info("Navigating to LinkedIn login page...")
    page.goto("https://www.linkedin.com/login", wait_until="domcontentloaded")

    # 1. Attempt automated login first
    try:
        # Check for email field (might not exist on "Welcome Back" screen)
        user_field = page.get_by_label("Email or Phone")
        if user_field.is_visible(timeout=3000):
            user_field.fill(email)
        
        # Target the password field
        pw_field = page.get_by_label("Password")
        if pw_field.is_visible(timeout=3000):
            pw_field.fill(password)
            page.get_by_role("button", name="Sign in").click()
    except Exception:
        logging.warning("Automated input failed. Entering manual wait mode...")

    # 2. Manual Intervention Loop
    # The script will stay here until it detects you are logged in
    logging.info("PLEASE MANUALLY LOG IN NOW. Script is waiting for 'feed' URL...")
    
    max_wait = 120  # Wait up to 2 minutes for you to finish
    start_time = time.time()
    
    while time.time() - start_time < max_wait:
        if "feed" in page.url:
            logging.info("✅ Login detected! Resuming script...")
            
            # Save the manual session cookies so you don't have to do this again
            cookies = page.context.cookies()
            with open(COOKIES_FILE, 'w') as f:
                json.dump(cookies, f)
            return True
        
        time.sleep(2) # Check every 2 seconds
    
    logging.error("Manual login timed out.")
    return False

def load_cookies_and_navigate(page: Page):
    if os.path.exists(COOKIES_FILE):
        with open(COOKIES_FILE, 'r') as f:
            cookies = json.load(f)
        page.context.add_cookies(cookies)
        logging.info("Cookies loaded successfully into browser context.")

        try:
            page.goto("https://www.linkedin.com/feed/", wait_until="domcontentloaded", timeout=30000)
            human_like_delay()
            if "feed" in page.url:
                logging.info("✅ Cookies are valid. Session active, skipping login.")
                return True
            else:
                logging.warning("⚠️ Cookies expired or invalid. Login required.")
                return False
        except Exception as e:
            logging.warning(f"⚠️ Cookies may be invalid, will require login. Error: {e}")
            return False
    else:
        logging.info("ℹ️ No cookies.json found. Fresh login required.")
        return False

def scroll_to_bottom(page: Page):
    last_height = page.evaluate("document.body.scrollHeight")
    while True:
        page.evaluate("window.scrollTo(0, document.body.scrollHeight);")
        human_like_delay()
        new_height = page.evaluate("document.body.scrollHeight")
        if new_height == last_height:
            break
        last_height = new_height
    logging.info("Scrolled to bottom.")

def safe_text(page_or_locator, selectors, timeout=5000):
    for sel in selectors:
        try:
            elem = page_or_locator.locator(sel).first
            if elem.is_visible():
                return elem.text_content(timeout=timeout).strip()
        except Exception:
            continue
    return "N/A"

def scrape_profile_data(page: Page, url: str):
    # ... (keep your navigation and scroll logic) ...

    # Improved Profile Header Selectors
    profile_data = {
        'URL': url,
        'Name': safe_text(page, ["h1.text-heading-xlarge"]),
        'Headline': safe_text(page, ["div.text-body-medium"]),
        'Location': safe_text(page, ["span.text-body-small.inline.t-black--light"]),
        'Experience': [],
        'Education History': []
    }

    # Better Experience Scraper
    try:
        # Locate the experience section specifically
        exp_section = page.locator("section:has(#experience)")
        # Look for the list items that actually contain data
        items = exp_section.locator("li.artdeco-list__item").all()
        
        for item in items:
            # LinkedIn uses nested spans with aria-hidden="true" for the actual text
            title = safe_text(item, ["div.display-flex.flex-column.full-width span[aria-hidden='true']"])
            company = safe_text(item, ["span.t-14.t-normal span[aria-hidden='true']"])
            
            if title != "N/A":
                profile_data['Experience'].append({
                    'Title': title, 
                    'Company': company.split(' · ')[0] if company != "N/A" else "N/A"
                })
    except Exception as e:
        logging.warning(f"Experience scraping failed: {e}")

    return profile_data

# --- Main ---
if __name__ == "__main__":
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=False, args=['--no-sandbox', '--disable-setuid-sandbox'])
        context = browser.new_context()
        page = context.new_page()

        if not load_cookies_and_navigate(page):
            email = os.getenv('LINKEDIN_EMAIL')
            password = os.getenv('LINKEDIN_PASSWORD')
            if not email or not password:
                logging.error("Missing credentials in .env")
                browser.close()
                exit()
            if not login_linkedin(page, email, password):
                logging.error("Login failed. Exiting.")
                browser.close()
                exit()

        try:
            df_urls = pd.read_csv(INPUT_CSV_FILE)
            linkedin_urls = df_urls['URL'].tolist()
        except Exception as e:
            logging.error(f"Error reading URLs: {e}")
            browser.close()
            exit()

        all_data = []
        for i, url in enumerate(linkedin_urls):
            logging.info(f"Scraping profile {i+1}/{len(linkedin_urls)}: {url}")
            data = scrape_profile_data(page, url)
            if data:
                all_data.append(data)
            # Add a human-like delay between profiles
            time.sleep(5 + 5 * random.random())

        # Save results to JSON
        output_file = os.path.join(OUTPUT_DIR, 'linkedin_scraped_data.json')
        with open(output_file, 'w', encoding='utf-8') as f:
            json.dump(all_data, f, ensure_ascii=False, indent=4)
        logging.info(f"Scraping complete. Data saved to {output_file}")

        # Refresh cookies at the end of the run
        cookies = page.context.cookies()
        with open(COOKIES_FILE, 'w') as f:
            json.dump(cookies, f)
        logging.info("Cookies refreshed and saved at end of run.")

        browser.close()
        logging.info("Browser closed.")
