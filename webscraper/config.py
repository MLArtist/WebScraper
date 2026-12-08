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

# Proxies. How pages are fetched, set by the PROXY_MODE environment variable:
#   off       directly (the default)
#   provider  through the proxies in PROXY_URLS, such as those of a proxy provider
#   free      through free public proxies listed on https://www.sslproxies.org/. Strangers run them: they can read and
#             change pages fetched over http://, and many are slow or dead. Use them for testing only
PROXY_MODE = (os.environ.get("PROXY_MODE") or "off").strip().lower()

# for PROXY_MODE provider, from the environment so passwords stay out of the code: proxy addresses, as
# scheme://username:password@host:port, separated by commas or white space. A provider's gateway, which sends each
# request out from a new IP address, is one address
PROXY_URLS = os.environ.get("PROXY_URLS", "")

# times a page is requested when its proxy fails, each time through another proxy if there is another; at least once
PROXY_ATTEMPTS = 3
