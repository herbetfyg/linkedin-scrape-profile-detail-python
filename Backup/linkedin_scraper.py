import pandas as pd
from playwright.sync_api import sync_playwright, TimeoutError as PlaywrightTimeoutError, Page
import time
import json
import os
from dotenv import load_dotenv
import logging
import random # For human-like delays

# Load environment variables from .env file
load_dotenv()

# --- Configuration ---
LOGS_DIR = 'logs'
OUTPUT_DIR = 'output'
ENV_FILE = '.env' # This file is loaded by load_dotenv()
COOKIES_FILE = 'cookies.json'
INPUT_CSV_FILE = 'linkedin_urls.csv' # Make sure this file exists with a 'URL' column

# Create directories if they don't exist
os.makedirs(LOGS_DIR, exist_ok=True)
os.makedirs(OUTPUT_DIR, exist_ok=True)

# --- Logging Configuration ---
logging.basicConfig(level=logging.INFO,
                    format='%(asctime)s - %(levelname)s - %(message)s',
                    handlers=[
                        logging.FileHandler(os.path.join(LOGS_DIR, 'scraper.log')),
                        logging.StreamHandler()
                    ])

def human_like_delay():
    """Introduces a random, human-like delay to avoid bot detection."""
    time.sleep(2 + 2 * random.random()) # Delay between 2 and 4 seconds

def login_linkedin(page: Page, email, password):
    """
    Logs into LinkedIn using provided credentials.
    Saves cookies for future sessions.
    """
    logging.info("Attempting to log in to LinkedIn...")
    page.goto("https://www.linkedin.com/login")

    try:
        # Wait for email field and fill it
        page.wait_for_selector("#username", timeout=20000)
        page.fill("#username", email)

        # Wait for password field and fill it
        page.wait_for_selector("#password", timeout=20000)
        page.fill("#password", password)

        # Click the sign-in button
        page.click(".btn__primary--large.from__button--floating")

        # Wait for successful login (e.g., presence of the home feed or a common element after login)
        page.wait_for_url(lambda url: "feed" in url or "profile" in url, timeout=30000)

        logging.info("Successfully logged in to LinkedIn.")

        # Save cookies
        cookies = page.context.cookies()
        with open(COOKIES_FILE, 'w') as f:
            json.dump(cookies, f)
        logging.info("Cookies saved to cookies.json.")
        return True

    except PlaywrightTimeoutError:
        logging.error("Timeout during LinkedIn login. Check your credentials or internet connection.")
        return False
    except Exception as e:
        logging.error(f"An unexpected error occurred during login: {e}")
        return False

def load_cookies_and_navigate(page: Page):
    """
    Loads cookies from a file and adds them to the browser context.
    Returns True if cookies were loaded successfully, False otherwise.
    """
    if os.path.exists(COOKIES_FILE):
        with open(COOKIES_FILE, 'r') as f:
            cookies = json.load(f)

        # Add cookies to the current context
        page.context.add_cookies(cookies)
        logging.info("Cookies loaded successfully into browser context.")
        return True
    else:
        logging.info("No cookies.json found. A fresh login will be required.")
        return False

def scroll_to_bottom(page: Page):
    """Scrolls to the bottom of the page to load dynamic content."""
    # Removed 'return' keyword as it's implicit in Playwright's evaluate for single expressions
    last_height = page.evaluate("document.body.scrollHeight")
    while True:
        page.evaluate("window.scrollTo(0, document.body.scrollHeight);")
        human_like_delay() # Wait for page to load
        # Removed 'return' keyword
        new_height = page.evaluate("document.body.scrollHeight")
        if new_height == last_height:
            break
        last_height = new_height
    logging.info("Scrolled to bottom of the page.")

def expand_sections(page: Page):
    """Clicks 'See more' or 'Show all' buttons to expand sections."""
    # The 'About' section expansion code is removed as per your request
    # No changes needed here for 'Show all' for Experience/Education as it's generic

    # Expand experience and education if collapsed
    try:
        # Find all buttons that might expand sections (e.g., "Show all")
        # Ensure only visible buttons are clicked
        expand_buttons = page.locator("button[aria-expanded='false']:has-text('Show all'), button[aria-expanded='false']:has-text('See all')").all()
        for button in expand_buttons:
            try:
                if button.is_visible():
                    button.click(timeout=3000)
                    human_like_delay()
                    logging.info(f"Clicked 'Show all' or 'See all' button.")
            except PlaywrightTimeoutError:
                logging.warning("Could not click an expand button within timeout.")
            except Exception as e:
                logging.warning(f"Error clicking expand button: {e}")
    except Exception as e:
        logging.info(f"No 'Show all' buttons found or error finding them: {e}")


def scrape_profile_data(page: Page, url: str):
    """
    Scrapes various data points from a LinkedIn profile URL.
    Returns a dictionary of scraped data.
    """
    logging.info(f"Navigating to {url}")
    try:
        page.goto(url, wait_until="domcontentloaded", timeout=60000) # Increased timeout
        human_like_delay() # Initial delay after loading the page
    except PlaywrightTimeoutError:
        logging.error(f"Page navigation timed out for {url}. Skipping.")
        return None
    except Exception as e:
        logging.error(f"An error occurred during navigation to {url}: {e}")
        return None

    # Anti-bot mechanism: Check for CAPTCHA or verification page
    if "security-check" in page.url or "verify" in page.url:
        logging.warning(f"Bot detection triggered for URL: {url}. Please resolve manually.")
        return None # Indicate that scraping failed for this URL

    # Wait for the main content to load before scrolling/expanding
    try:
        page.wait_for_selector("main", timeout=10000)
    except PlaywrightTimeoutError:
        logging.warning(f"Main content not loaded for {url}. May result in incomplete data.")

    scroll_to_bottom(page)
    expand_sections(page)

    profile_data = {
        'URL': url,
        'Name': 'N/A',
        'Headline': 'N/A',
        'Location': 'N/A',
        'Phone': 'N/A',
        'Email': 'N/A',
        'Experience': [],
        'Education History': []
    }

    try:
        # Main Profile Data - Updated with the latest discussed selectors
        try:
            profile_data['Name'] = page.locator("h1.inline.t-24.v-align-middle.break-words span[aria-hidden='true']").text_content(timeout=5000).strip()
        except PlaywrightTimeoutError:
            logging.warning(f"Name not found for {url} using h1.inline.t-24...")
        except Exception as e:
            logging.warning(f"Error scraping Name for {url}: {e}")

        try:
            profile_data['Headline'] = page.locator("div.text-body-medium.break-words").first.text_content(timeout=5000).strip()
        except PlaywrightTimeoutError:
            logging.warning(f"Headline not found for {url} using div.text-body-medium.break-words")
        except Exception as e:
            logging.warning(f"Error scraping Headline for {url}: {e}")

        try:
            profile_data['Location'] = page.locator("span.text-body-small.inline.t-black--light.break-words").first.text_content(timeout=5000).strip()
        except PlaywrightTimeoutError:
            logging.warning(f"Location not found for {url} using span.text-body-small...")
        except Exception as e:
            logging.warning(f"Error scraping Location for {url}: {e}")

        # Contact Info (Phone and Email) - KEPT
        try:
            # Using the stable 'id' attribute for the contact info button
            contact_info_button = page.locator("#top-card-text-details-contact-info")

            if contact_info_button.is_visible(): # Check if the button is visible before clicking
                logging.info(f"Clicking 'Contact info' button for {url}...")
                contact_info_button.click(timeout=5000)
                human_like_delay()

                page.wait_for_selector(".pv-contact-info__contact-type", timeout=10000)
                logging.info("Contact info modal appeared.")

                # --- Scrape Phone Number ---
                try:
                    phone_section = page.locator("section.pv-contact-info__contact-type:has(h3:has-text('Phone'))").first
                    if phone_section.is_visible():
                        phone_number = phone_section.locator("li.t-14 span.t-14.t-black.t-normal").first.text_content(timeout=3000).strip()
                        profile_data['Phone'] = phone_number
                        logging.info(f"Scraped phone: {phone_number}")
                    else:
                        logging.info("Phone section not found or not visible in contact info modal.")
                except PlaywrightTimeoutError:
                    logging.info("Timeout finding phone details in contact info modal.")
                except Exception as e:
                    logging.warning(f"Error scraping phone number: {e}")

                # --- Scrape Email ---
                try:
                    email_section = page.locator("section.pv-contact-info__contact-type:has(h3:has-text('Email'))").first
                    if email_section.is_visible():
                        email_address = email_section.locator("a[href^='mailto:']").first.text_content(timeout=3000).strip()
                        profile_data['Email'] = email_address
                        logging.info(f"Scraped email: {email_address}")
                    else:
                        logging.info("Email section not found or not visible in contact info modal.")
                except PlaywrightTimeoutError:
                    logging.info("Timeout finding email details in contact info modal.")
                except Exception as e:
                    logging.warning(f"Error scraping email address: {e}")

                # Close the pop-up
                try:
                    page.locator("button.artdeco-modal__dismiss, button[aria-label='Dismiss']").first.click(timeout=3000)
                    human_like_delay()
                    logging.info("Closed contact info modal.")
                except PlaywrightTimeoutError:
                    logging.warning("Could not find or click close button for contact info pop-up within timeout.")
                except Exception as e:
                    logging.warning(f"Error closing contact info pop-up: {e}")

            else:
                logging.info(f"No 'Contact info' button visible for {url}.")

        except PlaywrightTimeoutError:
            logging.info(f"The 'Contact info' button was not found or clickable for {url}.")
        except Exception as e:
            logging.warning(f"An error occurred while handling contact info for {url}: {e}")

 # ... (inside scrape_profile_data function)

        # Experience History - REVISED WITH MORE WAITING
        try:
            # First, ensure the main experience section itself is visible
            page.wait_for_selector("section[data-section='experience']", timeout=15000)
            logging.info("Experience section container found.")

            # Now, wait for at least one individual experience item to appear
            # This is crucial if elements are dynamically loaded.
            page.wait_for_selector("section[data-section='experience'] li.artdeco-list__item", timeout=15000)
            logging.info("At least one experience item (li.artdeco-list__item) found.")

            # Attempt to click any "Show all X experiences" button if present within the section
            try:
                # Look for a button that specifically expands 'experience' items
                # LinkedIn often uses data-control-name for these, or a specific text.
                # Example: data-control-name="show_more_experience" or text="Show all X experiences"
                show_more_exp_button = page.locator("section[data-section='experience'] button:has-text('Show all')").first
                if show_more_exp_button.is_visible():
                    show_more_exp_button.click(timeout=5000)
                    human_like_delay()
                    logging.info("Clicked 'Show all' button in Experience section.")
            except PlaywrightTimeoutError:
                logging.info("No specific 'Show all' button found for Experience or already expanded.")
            except Exception as e:
                logging.warning(f"Error clicking experience expansion button: {e}")

            # Now, get all the experience sections after waiting and potential expansion
            experience_sections = page.locator("section[data-section='experience'] li.artdeco-list__item").all()

            logging.info(f"Found {len(experience_sections)} experience sections.") # Added for debugging

            for exp in experience_sections:
                try:
                    # 1. Job Title
                    title_locator = exp.locator("div.hoverable-link-text.t-bold span[aria-hidden='true']").first
                    title = title_locator.text_content(timeout=1000).strip() if title_locator.is_visible() else 'N/A'

                    # 2. Company Name & Employment Type (e.g., "Axis Max Life Insurance Limited · Full-time")
                    company_and_type_locator = exp.locator("span.t-14.t-normal span[aria-hidden='true']").first
                    company_and_type_text = company_and_type_locator.text_content(timeout=1000).strip() if company_and_type_locator.is_visible() else 'N/A'

                    company = company_and_type_text.split('·')[0].strip() if '·' in company_and_type_text else company_and_type_text
                    employment_type = company_and_type_text.split('·')[1].strip() if '·' in company_and_type_text and len(company_and_type_text.split('·')) > 1 else 'N/A'

                    # 3. Dates
                    duration_locator = exp.locator("span.t-14.t-normal.t-black--light span.pvs-entity__caption-wrapper[aria-hidden='true']").first
                    duration = duration_locator.text_content(timeout=1000).strip() if duration_locator.is_visible() else 'N/A'
                    
                    # 4. Location
                    location = 'N/A' # Default
                    all_t14_spans = exp.locator("span.t-14.t-normal.t-black--light span[aria-hidden='true']").all()
                    for s_elem in all_t14_spans:
                        s_text = s_elem.text_content().strip()
                        # Ensure it's not the duration text itself and contains common location keywords or a comma (for city, state/country)
                        if s_text != duration and ("Area" in s_text or "Remote" in s_text or "Hybrid" in s_text or "," in s_text):
                            location = s_text
                            break

                    profile_data['Experience'].append({
                        'Title': title,
                        'Company': company,
                        'Employment Type': employment_type,
                        'Duration': duration,
                        'Location': location
                    })
                except PlaywrightTimeoutError:
                    logging.warning("Skipping incomplete experience entry due to missing elements or timeout within the item.")
                except Exception as e:
                    logging.warning(f"Error parsing an experience entry: {e}")
        except Exception as e:
            logging.warning(f"Error in Experience section processing: {e}")

            
        # Education History (unchanged)
        try:
            education_sections = page.locator("section[data-section='education'] ul.pvs-list__outer-container > li").all()
            for edu in education_sections:
                try:
                    institution = edu.locator("div.pvs-entity__content-wrapper span[aria-hidden='true']").first.text_content(timeout=1000).strip()
                    degree = edu.locator("div.pvs-entity__content-wrapper > div > span[aria-hidden='true']").nth(1).text_content(timeout=1000).strip() if edu.locator("div.pvs-entity__content-wrapper > div > span[aria-hidden='true']").count() > 1 else 'N/A'
                    field_of_study = edu.locator("div.pvs-entity__content-wrapper > div > span[aria-hidden='true']").nth(2).text_content(timeout=1000).strip() if edu.locator("div.pvs-entity__content-wrapper > div > span[aria-hidden='true']").count() > 2 else 'N/A'
                    dates_attended = edu.locator("div.pvs-entity__content-wrapper .pvs-entity__secondary-metadata span[aria-hidden='true']").text_content(timeout=1000).strip()

                    profile_data['Education History'].append({
                        'Institution': institution,
                        'Degree': degree,
                        'Field of Study': field_of_study,
                        'Dates Attended': dates_attended
                    })
                except PlaywrightTimeoutError:
                    logging.warning("Skipping incomplete education entry due to missing elements.")
                except Exception as e:
                    logging.warning(f"Error parsing an education entry: {e}")
        except Exception as e:
            logging.warning(f"Error scraping education history: {e}")

    except Exception as e:
        logging.error(f"An unexpected error occurred while scraping {url}: {e}")
        return None

    return profile_data

# --- Main Script ---
if __name__ == "__main__":
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=False, args=['--no-sandbox', '--disable-setuid-sandbox'])
        context = browser.new_context()
        page = context.new_page()

        # Attempt to load cookies, otherwise perform a fresh login
        if not load_cookies_and_navigate(page):
            linkedin_email = os.getenv('LINKEDIN_EMAIL')
            linkedin_password = os.getenv('LINKEDIN_PASSWORD')

            if not linkedin_email or not linkedin_password:
                logging.error("LinkedIn email and password not found in .env file.")
                logging.error("Please add LINKEDIN_EMAIL and LINKEDIN_PASSWORD to your .env file.")
                browser.close()
                exit()

            if not login_linkedin(page, linkedin_email, linkedin_password):
                logging.error("Failed to log in to LinkedIn. Exiting.")
                browser.close()
                exit()
        else:
            # After loading cookies, navigate to a LinkedIn page to ensure they are active
            try:
                page.goto("https://www.linkedin.com/feed/", wait_until="domcontentloaded", timeout=30000)
                human_like_delay() # Give it time to load after applying cookies
                logging.info("Cookies loaded and driver navigated to LinkedIn feed.")
            except PlaywrightTimeoutError:
                logging.error("Failed to navigate to LinkedIn feed after loading cookies. Cookies might be invalid.")
                # Force a re-login if navigation fails
                linkedin_email = os.getenv('LINKEDIN_EMAIL')
                linkedin_password = os.getenv('LINKEDIN_PASSWORD')
                if not login_linkedin(page, linkedin_email, linkedin_password):
                    logging.error("Failed to re-login to LinkedIn. Exiting.")
                    browser.close()
                    exit()

        # Read URLs from CSV
        try:
            df_urls = pd.read_csv(INPUT_CSV_FILE)
            linkedin_urls = df_urls['URL'].tolist()
            logging.info(f"Loaded {len(linkedin_urls)} URLs from {INPUT_CSV_FILE}")
        except FileNotFoundError:
            logging.error(f"Error: {INPUT_CSV_FILE} not found. Please create it with a 'URL' column.")
            browser.close()
            exit()
        except KeyError:
            logging.error(f"Error: '{INPUT_CSV_FILE}' must contain a 'URL' column.")
            browser.close()
            exit()

        all_scraped_data = []
        for i, url in enumerate(linkedin_urls):
            logging.info(f"Scraping profile {i+1}/{len(linkedin_urls)}: {url}")

            scraped_data = scrape_profile_data(page, url)
            if scraped_data:
                all_scraped_data.append(scraped_data)

            # Implement a longer delay between profiles to reduce bot detection risk
            # Also vary the delay slightly
            time.sleep(5 + 5 * random.random()) # Delay between 5 and 10 seconds

        # Save results to a JSON file
        output_filename = os.path.join(OUTPUT_DIR, 'linkedin_scraped_data.json')
        with open(output_filename, 'w', encoding='utf-8') as f:
            json.dump(all_scraped_data, f, ensure_ascii=False, indent=4)
        logging.info(f"Scraping complete. Data saved to {output_filename}")

        browser.close()
        logging.info("Browser closed.")