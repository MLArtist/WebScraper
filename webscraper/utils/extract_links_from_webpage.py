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
        page_url: URL of the page the text came from; relative links are resolved against it
    """

    local_urls = list()
    foreign_urls = list()

    base_url = url_split(page_url)["base_url"]
    scheme = url_split(page_url)["scheme"]

    soup = BeautifulSoup(text, "lxml")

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
            if is_local_url(anchor, website_full_url):
                local_urls.append(anchor)
            else:
                foreign_urls.append(anchor)
        elif anchor.startswith('/'):
            local_link = base_url + anchor
            local_urls.append(local_link)
        elif is_local_url("{}://{}".format(scheme, anchor), website_full_url):
            # a link written without its scheme, such as "www.example.com/x"
            local_link = "{}://{}".format(scheme, anchor)
            local_urls.append(local_link)
        else:
            # a relative link, including one whose name starts with "http", such as "http-client.html"
            local_link = urljoin(page_url, anchor)
            local_urls.append(local_link)
    return dict(Counter(local_urls))


if __name__ == '__main__':
    # get_links(text, website_full_url, page_url)
    pass
