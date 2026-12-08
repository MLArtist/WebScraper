import posixpath
import uuid
from urllib.parse import urlsplit

from utils.media_extensions import media_extensions_list

_DEFAULT_PORTS = {"http": 80, "https": 443}


def url_uuid(url):
    """Return the name-based UUID of a URL, used to name the file its page is saved in."""
    return str(uuid.uuid3(uuid.NAMESPACE_URL, url))


def strip_www(hostname):
    """Return a hostname without its "www." prefix."""
    return hostname[4:] if hostname.startswith("www.") else hostname


def url_key(url):
    """Return the form of a URL that identifies its page, so that variants of one URL are crawled once.

    The scheme is left out, so http:// and https:// give one page; the host is lowercased and loses its
    "www." prefix, a trailing dot and the scheme's default port; an empty path becomes "/"; and the #fragment,
    which points into the page, is dropped: "http://WWW.Example.com", "https://example.com:443/" and
    "https://example.com./#top" all give "example.com/".

    Changing what this returns changes the keys of URLs stored already: raise url_store.KEY_VERSION with it.

    A key is made for every URL found and stored, so this must not raise.
    """
    try:
        parts = urlsplit(url)
    except ValueError:
        # an address this version of Python rejects, such as "https://[example.com]/" stored by Python 3.10, which
        # accepted it, is its own key
        return url
    userinfo, at, host = parts.netloc.lower().rpartition("@")
    port = ""
    # split off the port, but not at a colon of an IPv6 address such as "[::1]"
    if ":" in host and not host.endswith("]"):
        host, _, port = host.rpartition(":")
    # an invalid port is kept as it is. The port is compared as text: int() refuses more than 4300 digits, and
    # isdigit() alone would let through digits that are not 0-9, such as "²"
    if port.isascii() and port.isdigit() and port.lstrip("0") == str(_DEFAULT_PORTS.get(parts.scheme)):
        port = ""
    netloc = userinfo + at + strip_www(host.rstrip(".")) + (":" + port if port else "")
    return netloc + (parts.path or "/") + ("?" + parts.query if parts.query else "")


def is_local_url(url, website_full_url):
    """Return whether a URL belongs to the site's hostname or a subdomain."""
    try:
        url_parts = urlsplit(url)
        website_parts = urlsplit(website_full_url)
        hostname = url_parts.hostname
        website_hostname = website_parts.hostname
    except ValueError:
        return False

    if url_parts.scheme.lower() not in ("http", "https") or not hostname or not website_hostname:
        return False

    hostname = strip_www(hostname.lower().rstrip("."))
    website_hostname = strip_www(website_hostname.lower().rstrip("."))

    return hostname == website_hostname or hostname.endswith("." + website_hostname)


def url_split(url):
    """ split the link into useful parts"""
    parts = urlsplit(url)
    scheme = parts.scheme
    base_url = "{0.scheme}://{0.netloc}".format(parts)
    return {
        "scheme": scheme,
        "base_url": base_url
}


def get_filtered_links(local_urls_list, website_full_url):
    """ get the filtered links for a list of local links"""
    filtered_list = []
    scheme = url_split(website_full_url)["scheme"]
    for anchor in local_urls_list:
        # add the site's scheme to links like "example.com/x" or "www.example.com/x"
        if not anchor.lower().startswith(("http://", "https://")):
            anchor = "{}://{}".format(scheme, anchor)
        # drop the #fragment: it points into a page, so "/guide#install" is the page "/guide"
        anchor = anchor.split("#", 1)[0]
        i = anchor.lower()
        # discard foreign links
        if not is_local_url(i, website_full_url):
            continue
        # discard media files, by the extension of the path: not of the host ("example.ai") or the query
        if posixpath.splitext(urlsplit(i).path)[1] in media_extensions_list:
            continue
        filtered_list.append(anchor)
    return filtered_list


if __name__ == '__main__':
    pass
