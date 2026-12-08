import re
from collections import Counter
from urllib.parse import urljoin, urlsplit

from bs4 import BeautifulSoup

from utils.url_utils import is_local_url, url_split


def get_links(text, website_full_url, page_url):
    """
    get the local links and their frequency in a webpage
    :param
        text: response.text
        website_full_url: homepage of website which is being scrapped
        page_url: URL of the page the text came from; relative links are resolved against it, or against
            the page's <base href> if it has one
    """

    local_urls = list()

    soup = BeautifulSoup(text, "lxml")

    # as in a browser, the first <base href> of a page, if it is a web address, replaces the page's URL
    # as the address relative links are resolved against
    document_url = page_url
    base_tag = soup.find("base", href=True)
    if base_tag is not None:
        try:
            base_href = urljoin(page_url, base_tag["href"].strip())
            if urlsplit(base_href).scheme in ("http", "https"):
                document_url = base_href
        except ValueError:
            pass

    base_url = url_split(document_url)["base_url"]
    scheme = url_split(document_url)["scheme"]

    for link in soup.find_all("a"):
        href = link.attrs.get("href")
        if not isinstance(href, str):
            continue
        anchor = href.strip()
        if anchor.startswith('//'):
            anchor = "{}:{}".format(scheme, anchor)
        # drop the #fragment: it points into a page, so "/guide#install" is the page "/guide"
        anchor = anchor.split("#", 1)[0]
        if not anchor:
            continue
        # skip mailto:, tel:, javascript:, ftp:, etc. and malformed links
        try:
            link_scheme = urlsplit(anchor).scheme
        except ValueError:
            continue
        if link_scheme not in ("", "http", "https"):
            continue
        if link_scheme:
            link_url = anchor
        elif anchor.startswith('/'):
            link_url = base_url + anchor
        else:
            # a link written without its scheme, such as "www.example.com/x". Not one with a username, such as an
            # email address written without "mailto:" ("contact@example.com"): a browser takes it for a relative link
            link_url = "{}://{}".format(scheme, anchor)
            if "@" in re.split(r"[/?]", anchor, maxsplit=1)[0] or not is_local_url(link_url, website_full_url):
                # a relative link, including one whose name starts with "http", such as "http-client.html"
                link_url = urljoin(document_url, anchor)
        # a <base href> on another website takes the page's relative links there too
        if is_local_url(link_url, website_full_url):
            local_urls.append(link_url)
    return dict(Counter(local_urls))


if __name__ == '__main__':
    # get_links(text, website_full_url, page_url)
    pass
