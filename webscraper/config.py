import os
HOME_DIR = os.path.dirname(os.path.realpath(__file__))

DATA_DIR = os.path.join(HOME_DIR, os.pardir, r"data/")

# SQLite database of queued and processed URLs, used to resume a crawl
URL_DB_PATH = os.path.join(DATA_DIR, "urls.db")

# times a page that fails with a temporary error (no response, 408, 429, 5xx) is fetched before it is given up;
# each resumed crawl tries such pages again until they reach this number
MAX_FETCH_ATTEMPTS = 3

# URL exclusions
EXCLUDED_URL_EXTENSIONS = ["application", "audio", "video", "image"]

USE_PROXY_SERVER = False
