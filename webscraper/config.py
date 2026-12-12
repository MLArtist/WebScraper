import os
HOME_DIR = os.path.dirname(os.path.realpath(__file__))

DATA_DIR = os.path.join(HOME_DIR, os.pardir, r"data/")

# SQLite database of queued and processed URLs, used to resume a crawl
URL_DB_PATH = os.path.join(DATA_DIR, "urls.db")

# times a page that fails with a temporary error (no response, 408, 429, 5xx) is fetched before it is given up;
# each resumed crawl tries such pages again until they reach this number
MAX_FETCH_ATTEMPTS = 3

# a web page whose download takes longer than MAX_PAGE_SECONDS, counted from when it is requested, or that is larger
# than MAX_PAGE_MB is given up, and counts as a page that failed with a temporary error. Through proxies, a page too
# slow is first asked again through another proxy, which may be the faster one (see PROXY_ATTEMPTS). The request's
# timeout limits only each wait for more of the page, so a website that sends a page slowly, or without end, would
# hold the crawl
MAX_PAGE_SECONDS = 120
MAX_PAGE_MB = 20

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
