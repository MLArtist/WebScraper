import importlib.util
import random
import re
from urllib.parse import urlsplit

import requests
from bs4 import BeautifulSoup

from utils.user_agent_utils.user_agent import UserAgent

ua = UserAgent()

FREE_PROXY_LIST_URL = "https://www.sslproxies.org/"

# requests sent through one proxy before another is picked
REQUESTS_PER_PROXY = 10

PROXY_SCHEMES = ("http", "https", "socks4", "socks4a", "socks5", "socks5h")


class ProxyUnavailable(Exception):
    """No proxy can be used, so no page can be fetched until the proxy settings, the network or the proxy account
    are fixed."""


def fetch_free_proxies():
    """Return the free public proxies listed on FREE_PROXY_LIST_URL, as http://ip:port addresses."""
    try:
        response = requests.get(FREE_PROXY_LIST_URL, headers={'User-Agent': ua.user_agent()}, timeout=20)
        response.raise_for_status()
    except requests.RequestException as e:
        raise ProxyUnavailable("could not get the free proxy list from {}: {}".format(FREE_PROXY_LIST_URL, e))

    soup = BeautifulSoup(response.text, 'html.parser')

    # take every table row that starts with an IP address and a port, whatever the table's markup. [0-9], not \d or
    # isdigit(), which take other digits too, such as "٣" or "²"
    proxies = []
    for row in soup.find_all('tr'):
        cells = [td.get_text(strip=True) for td in row.find_all('td')[:2]]
        if (len(cells) == 2 and re.fullmatch(r"[0-9]{1,3}(\.[0-9]{1,3}){3}", cells[0])
                and re.fullmatch(r"[0-9]{1,5}", cells[1]) and 0 < int(cells[1]) <= 65535):
            proxies.append("http://{}:{}".format(*cells))
    # each proxy once: ProxyPool.failed drops a proxy by removing one copy of it
    proxies = list(dict.fromkeys(proxies))
    if not proxies:
        raise ProxyUnavailable("found no proxies on {}".format(FREE_PROXY_LIST_URL))
    return proxies


def parse_proxy_urls(text):
    """Return the proxy addresses in text, separated by commas or white space, as
    scheme://[username:password@]host:port; http:// is assumed when the scheme is left out."""
    proxies = []
    for number, proxy in enumerate(text.replace(",", " ").split(), 1):
        if "://" not in proxy:
            proxy = "http://" + proxy
        try:
            parts = urlsplit(proxy)
            # nothing after the host and port: a / # or ? in the password would have cut the address there, and made
            # a host of the username
            whole = parts.path in ("", "/") and not parts.query and not parts.fragment
            host_given = parts.scheme in PROXY_SCHEMES and bool(parts.hostname) and whole
            valid = host_given and parts.port is not None
            no_port = host_given and parts.port is None
        except ValueError:
            valid = no_port = False
        # the address is not shown: it may hold a password
        if no_port:
            raise ProxyUnavailable("proxy address {} in PROXY_URLS has no port: give it as "
                                   "scheme://username:password@host:port".format(number))
        if not valid:
            raise ProxyUnavailable(
                "proxy address {} in PROXY_URLS is malformed: give it as scheme://username:password@host:port, with "
                "any of @ : / # ? % , or a space in the username or password percent-encoded, such as @ as %40 and a "
                "space as %20".format(number))
        if parts.scheme.startswith("socks") and importlib.util.find_spec("socks") is None:
            raise ProxyUnavailable("SOCKS proxies need PySocks: pip install 'requests[socks]'")
        proxies.append(proxy)
    if not proxies:
        raise ProxyUnavailable("PROXY_MODE is provider but PROXY_URLS is empty: set it to your proxy's address, "
                               "such as http://username:password@host:port")
    return proxies


def proxy_name(proxy):
    """A proxy's host and port, without its username and password, for messages."""
    return urlsplit(proxy).netloc.rpartition("@")[2]


class ProxyPool:
    """The proxies requests are sent through. One is used for REQUESTS_PER_PROXY requests, then another is picked
    at random.

    mode "provider": the proxies in proxy_urls, such as a proxy provider's gateway, which sends each request out from
    a new IP address itself, or a list of dedicated proxies. One that fails is used again later.
    mode "free": free public proxies, scraped from FREE_PROXY_LIST_URL. One that fails is dropped, and the list is
    scraped again when every one has failed.

    Raises ProxyUnavailable when proxy_urls is malformed, or the free proxy list cannot be had.
    """

    def __init__(self, mode, proxy_urls=""):
        if mode not in ("provider", "free"):
            raise ProxyUnavailable("PROXY_MODE is {!r}: set it to off, provider or free".format(mode))
        self.free = mode == "free"
        self.proxies = fetch_free_proxies() if self.free else parse_proxy_urls(proxy_urls)
        self.current = None
        self.count = 0
        # requests sent through the proxies of this list, and how many of them found their proxy unusable
        self.sent = 0
        self.unusable = 0

    def get(self, avoid=()):
        """Return the address of the proxy to send the next request through. When a proxy is picked, it is another
        one not in avoid; failing that, the current one, if it is not in avoid; failing that, another one.

        Raises ProxyUnavailable when every free proxy has failed and none of them could be used, or a new free proxy
        list cannot be had.
        """
        if self.current is None or self.count >= REQUESTS_PER_PROXY:
            if not self.proxies:
                # every free proxy has failed
                if self.unusable == self.sent:
                    raise ProxyUnavailable(
                        "none of the free proxies from {} could be reached: check that your network lets "
                        "connections out to other ports than 80 and 443, or use PROXY_MODE provider".format(
                            FREE_PROXY_LIST_URL))
                self.proxies = fetch_free_proxies()
                self.sent = self.unusable = 0
            # change proxy, if there is another one. Rather than one in avoid, keep the current one: when it is the
            # only proxy left that could be used, a page is not sent again through those that could not
            others = [p for p in self.proxies if p != self.current]
            allowed = [p for p in self.proxies if p not in avoid]
            self.current = random.choice([p for p in others if p not in avoid] or allowed or others or self.proxies)
            self.count = 0
        self.count += 1
        self.sent += 1
        return self.current

    def failed(self, proxy, unusable=False, drop=True):
        """Record that a request through a proxy failed because of the proxy: the next request goes through
        another one, if there is another one, and a free proxy is not used again, unless drop is False. unusable:
        the proxy could not be reached, or refused the username and password."""
        if unusable:
            self.unusable += 1
        if drop and self.free and proxy in self.proxies:
            self.proxies.remove(proxy)
        if proxy == self.current:
            self.count = REQUESTS_PER_PROXY


if __name__ == '__main__':
    print(ProxyPool("free").get())
