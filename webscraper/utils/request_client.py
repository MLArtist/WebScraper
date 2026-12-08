import re
import socket
import traceback
from urllib.parse import urlsplit

from bs4.dammit import EncodingDetector

from utils.proxy_utils.proxy import ProxyPool, ProxyUnavailable, proxy_name, ua
import requests
import config

try:
    import socks
except ImportError:
    # PySocks, needed only for SOCKS proxies
    socks = None

# the functions of urllib3 and http.client a request passes through before it reaches the website through its proxy:
# connecting to the proxy (for a SOCKS proxy, also asking it to connect to the website), TLS with an https:// proxy,
# and asking it to open a tunnel to the website (CONNECT, for an https:// page)
_PROXY_STEPS = {"_new_conn", "_connect_tls_proxy", "_tunnel"}
# of which those that run once the proxy has been reached
_PROXY_REACHED_STEPS = {"_tunnel", "_negotiate_SOCKS4", "_negotiate_SOCKS5"}
# SOCKS replies that the proxy could not reach the website. SOCKS5: network unreachable, host unreachable, connection
# refused, TTL expired; SOCKS4: request rejected or failed
_SOCKS5_SITE_ERRORS = ("0x03", "0x04", "0x05", "0x06")
_SOCKS4_SITE_ERRORS = ("0x5b",)


class ProxyFailed(Exception):
    """A request failed because of its proxy rather than the website. auth_refused: the proxy refused the username
    and password. unreachable: the proxy could not be reached at all. uncertain: the proxy answered that it could not
    reach the website, which may be down, or the proxy or its upstream, such as a provider's exit node, may have
    failed. response: the proxy's answer, when it answered with an HTTP error page, which is the page's result
    if every proxy answers the same."""

    def __init__(self, error, auth_refused=False, unreachable=False, uncertain=False, response=None):
        super().__init__(error)
        self.auth_refused = auth_refused
        self.unreachable = unreachable
        self.uncertain = uncertain
        self.response = response


def _causes(error):
    """Return error and the errors it wraps or was raised from, which requests and urllib3 keep in attributes such as
    reason and socket_err as well as in __cause__."""
    found, todo = [], [error]
    while todo:
        e = todo.pop()
        if isinstance(e, BaseException) and all(e is not f for f in found):
            found.append(e)
            todo += [e.__cause__, e.__context__, getattr(e, "reason", None), getattr(e, "socket_err", None), *e.args]
    return found


def _forwarded(url, proxy):
    """Return whether a request for url through proxy is sent to the proxy itself, which asks the website for it and
    answers: an http:// page through an http:// or https:// proxy. Other requests go through a tunnel to the website."""
    return urlsplit(url).scheme == "http" and not urlsplit(proxy).scheme.startswith("socks")


def proxy_failure(url, proxy, error):
    """Return a ProxyFailed when a request for url through proxy failed with error because of the proxy, or may
    have (see ProxyFailed.uncertain), or None when the website failed or it cannot be told.

    A proxy that does not answer in time counts as failed, though it may be waiting for a slow website: the page is
    asked again through another proxy, if there is another, which is right in both cases."""
    request = getattr(error, "request", None)
    if request is not None and request.url:
        # after a redirect, the request that failed is not the one for url
        url = request.url
    causes = _causes(error)
    for e in causes:
        # the proxy's answer to the CONNECT that opens the tunnel to an https:// page's website
        answer = re.match(r"Tunnel connection failed: (\d{3})", str(e))
        if answer:
            code = int(answer.group(1))
            if code == 407:
                return ProxyFailed(error, auth_refused=True)
            # 5xx: the proxy could not reach the website. The tunnel is not open, so the proxy or its upstream
            # answered, not the website: the page is asked again through another proxy, whose answer tells which failed
            return ProxyFailed(error, uncertain=code >= 500)
        if socks is not None:
            if isinstance(e, socks.SOCKS5AuthError):
                return ProxyFailed(error, auth_refused=True)
            # the proxy could not reach the website: like a CONNECT answered 5xx, the website or the proxy may
            # have failed, so the page is asked again through another proxy
            if isinstance(e, socks.SOCKS5Error) and str(e).startswith(_SOCKS5_SITE_ERRORS):
                return ProxyFailed(error, uncertain=True)
            if isinstance(e, socks.SOCKS4Error) and str(e).startswith(_SOCKS4_SITE_ERRORS):
                return ProxyFailed(error, uncertain=True)
            if isinstance(e, socks.GeneralProxyError) and isinstance(e.socket_err, socket.gaierror):
                # through socks5:// and socks4://, the website's name is looked up here, not by the proxy
                return None
    steps = {frame.f_code.co_name for e in causes for frame, _ in traceback.walk_tb(e.__traceback__)}
    if steps & _PROXY_STEPS:
        return ProxyFailed(error, unreachable=not steps & _PROXY_REACHED_STEPS)
    if _forwarded(url, proxy) and (isinstance(error, requests.exceptions.ProxyError)
                                   or isinstance(error, requests.exceptions.Timeout) and "getresponse" in steps):
        # the proxy closed the connection, or did not answer in time. A proxy that cannot reach the website answers
        # 502 or 504 instead
        return ProxyFailed(error)
    return None


def set_encoding(response):
    """Decode a page by the charset it declares when the Content-Type header names none.

    requests assumes ISO-8859-1 for text/* responses without a charset, which garbles UTF-8 pages.
    """
    if "charset" not in response.headers.get("Content-Type", "").lower():
        declared = EncodingDetector.find_declared_encoding(response.content, is_html=True)
        response.encoding = declared or response.apparent_encoding


def is_html(response):
    """Return whether a response is a web page, by its Content-Type header; a response without one counts as one."""
    content_type = response.headers.get("Content-Type", "").split(";")[0].strip().lower()
    return content_type in ("", "text/html", "application/xhtml+xml")


def fetch(url, **kwargs):
    """GET a URL, downloading the body only of a web page."""
    response = requests.get(url, timeout=20, verify=True, stream=True, **kwargs)
    if is_html(response):
        # download the body now, so a download that fails counts as a failed request
        response.content
        set_encoding(response)
    else:
        # a file such as a PDF, an image or a video: close the connection without downloading it
        response.close()
    return response


def _refuses_credentials(proxy, url):
    """Return whether proxy refuses the username and password, after it answered 407 for url, an http:// page.

    The proxy passes on the website's own answer for an http:// page, which may be a 407 too. So it is asked to open a
    tunnel to url's host instead, which it answers itself: with a 407 when it refuses the username and password.
    """
    host = urlsplit(url).hostname
    host = "[{}]".format(host) if ":" in host else host
    probe = "https://{}/".format(host)
    try:
        requests.head(probe, proxies={"http": proxy, "https": proxy}, timeout=20)
    except requests.RequestException as e:
        failure = proxy_failure(probe, proxy, e)
        return failure is not None and failure.auth_refused
    return False


def _proxy_names(proxies, shown=3):
    """Name proxies for a message, without their usernames and passwords."""
    names = [proxy_name(p) for p in proxies]
    more = " and {} more".format(len(names) - shown) if len(names) > shown else ""
    return ("proxy " if len(names) == 1 else "proxies ") + ", ".join(names[:shown]) + more


def _unusable_message(unusable):
    """Say why no proxy could be used, from {proxy: the ProxyFailed of its last attempt}."""
    refused = [p for p, e in unusable.items() if e.auth_refused]
    unreached = [p for p, e in unusable.items() if not e.auth_refused]
    reasons = []
    if refused:
        reasons.append("{} refused the username and password: check them in PROXY_URLS, and your account with the "
                       "provider".format(_proxy_names(refused)))
    if unreached:
        reasons.append("could not reach {}: {}: check the addresses in PROXY_URLS, and that the proxies are up".format(
            _proxy_names(unreached), unusable[unreached[-1]]))
    return "; ".join(reasons)


class RequestClient:
    def __init__(self):
        if config.PROXY_MODE in ("off", "free") and config.PROXY_URLS.strip():
            # those proxies were meant to be used: do not fetch from this machine's own IP address, or through
            # strangers' proxies, without a word
            raise ProxyUnavailable(
                "PROXY_URLS is set but PROXY_MODE is {}, which does not use it: set PROXY_MODE=provider to fetch pages "
                "through those proxies, or unset PROXY_URLS to fetch them {}".format(
                    config.PROXY_MODE, "directly" if config.PROXY_MODE == "off" else "through free proxies"))
        # the free proxy list is scraped from the web, so only when proxies are used. Raises ProxyUnavailable when
        # the proxy settings are wrong or no free proxy can be had
        self.proxies = None if config.PROXY_MODE == "off" else ProxyPool(config.PROXY_MODE, config.PROXY_URLS)

    def request_with_proxy_header(self, url):
        """Fetch a URL; returns None when the request fails. The body of a response that is not
        a web page (see is_html) is not downloaded.

        Through proxies, a request whose proxy fails is sent again through another proxy, one not tried for this
        page if there is one, until config.PROXY_ATTEMPTS attempts have failed. A proxy that cannot be used at all,
        because it cannot be reached or refuses the username and password, says nothing about the page: it does not
        count as an attempt, and a free one is dropped. Once every proxy has been tried for the page, it is sent again
        through the proxies that could be used. A proxy that answers it could not reach the website counts as failed,
        and a free one is dropped, only once another proxy reaches the website: the website may be down.

        Raises ProxyUnavailable when no proxy can be used: with PROXY_MODE provider, when every proxy in PROXY_URLS
        has been tried for the page and none could be used; with free, when none of the free proxies on the list
        could be used, or a new list cannot be had (see ProxyPool.get). The crawl then stops, and leaves the page
        pending, rather than failing every page.
        """
        header = {'User-Agent': ua.user_agent()}
        if self.proxies is None:
            return self._fetch(url, headers=header)

        limit = max(1, config.PROXY_ATTEMPTS)
        attempts = 0
        tried = set()
        unusable = {}  # proxy: the ProxyFailed of its last attempt, of the proxies tried that could not be used
        unusable_tries = 0
        suspects = set()  # proxies that answered they could not reach the website
        answer = None  # the last 502 or 504 a proxy answered, returned if no proxy reaches the website
        while attempts < limit:
            # once every proxy has been tried for the page, it is sent again through those that could be used
            retrying = not self.proxies.free and tried >= set(self.proxies.proxies)
            proxy = self.proxies.get(avoid=set(unusable) if retrying else tried)
            tried.add(proxy)
            try:
                response = self._fetch(url, proxy, headers=header)
            except ProxyFailed as e:
                failure = e
                if e.response is not None:
                    answer = e.response
            else:
                if response is not None:
                    # the website could be reached, so the proxies that said it could not failed
                    for suspect in suspects - {proxy}:
                        self.proxies.failed(suspect)
                return response
            print("Proxy %s failed: %s" % (proxy_name(proxy), failure))
            usable = not (failure.unreachable or failure.auth_refused)
            self.proxies.failed(proxy, unusable=not usable, drop=not failure.uncertain)
            if failure.uncertain:
                suspects.add(proxy)
            if usable:
                unusable.pop(proxy, None)
                attempts += 1
                continue
            unusable[proxy] = failure
            unusable_tries += 1
            if self.proxies.free:
                # dropped: ProxyPool.get stops the crawl when no proxy on the list could be used
                continue
            # not an attempt: a usable proxy fails at least every other request from here, as the next proxy is one
            # that could be used when there is another, so the loop ends, unless none can be used
            if set(unusable) >= set(self.proxies.proxies) and unusable_tries >= limit:
                raise ProxyUnavailable(_unusable_message(unusable))
        return answer

    @staticmethod
    def _fetch(url, proxy=None, **kwargs):
        """fetch(), returning None when the request fails. Through a proxy, raises ProxyFailed when the proxy
        failed rather than the website."""
        if proxy is not None:
            kwargs["proxies"] = {"http": proxy, "https": proxy}
        try:
            response = fetch(url, **kwargs)
        except requests.RequestException as e:
            failure = proxy_failure(url, proxy, e) if proxy is not None else None
            if failure is not None:
                raise failure
            return None
        except ValueError as e:
            # a bad address, such as a redirect to a malformed one, can make requests raise a ValueError, not one of
            # its own errors: count it as a failed request, else the crawl stops, and stops again at this URL on
            # resume. Other errors, such as a missing CA bundle, would fail every page, so they stop the crawl
            print("Request failed: %s: %s: %s" % (url, type(e).__name__, e))
            return None
        if (proxy is not None and response.status_code == 407 and _forwarded(response.url, proxy)
                and _refuses_credentials(proxy, response.url)):
            # an http:// page is asked of the proxy itself, which answers 407 when it wants other credentials. Through
            # a tunnel a 407 is the website's: a proxy refuses to open the tunnel with a failed CONNECT instead
            response.close()
            raise ProxyFailed("407 Proxy Authentication Required", auth_refused=True)
        if proxy is not None and response.status_code in (502, 504) and _forwarded(response.url, proxy):
            # an http:// page is asked of the proxy itself, which answers 502 or 504 when it cannot reach the website,
            # as the website may itself: asked again through another proxy, whose answer tells which failed
            raise ProxyFailed("{} from the proxy or the website".format(response.status_code), uncertain=True,
                              response=response)
        return response


if __name__ == '__main__':
    cli = RequestClient()
    print(cli.request_with_proxy_header("https://www.wikipedia.org/").text)
