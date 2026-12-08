from bs4.dammit import EncodingDetector
from requests.auth import HTTPProxyAuth

from utils.proxy_utils.proxy import Proxy, ua
import requests
import config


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


class ReqestClient(Proxy):
    def __init__(self):
        # loading the proxy list may scrape it from the web, so do it only when proxies are used
        if config.USE_PROXY_SERVER:
            super().__init__()

    def request_with_proxy_header(self, url):
        """Fetch a URL; returns None when the request fails. The body of a response that is not
        a web page (see is_html) is not downloaded."""
        header = {'User-Agent': ua.user_agent()}

        try:
            if config.USE_PROXY_SERVER:
                proxy = self.generate_proxy()
                auth = HTTPProxyAuth("", "")
                try:
                    return fetch(url, proxies=proxy, auth=auth, headers=header)
                except requests.RequestException:
                    # remove the invalid proxy from the proxy list and update in the file
                    self.remove_proxy(proxy["http"])
                    raise
            else:
                return fetch(url, headers=header)
        except requests.RequestException:
            return None


if __name__ == '__main__':
    cli = ReqestClient()
    print(cli.request_with_proxy_header("https://www.wikipedia.org/").text)
