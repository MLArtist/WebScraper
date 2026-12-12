import argparse
import json
import os
import sys
import time
from random import randint
from urllib.parse import urlsplit

from utils.extract_links_from_webpage import get_links
from utils.proxy_utils.proxy import ProxyUnavailable
from utils.request_client import RequestClient, is_html
from utils.url_store import UrlStore
from utils.url_utils import get_filtered_links, is_local_url, url_key, url_uuid
import config


def write_url_data(url, response_text):
    """Save a page, replacing any earlier copy of it, and return the name of its file in config.DATA_DIR."""
    os.makedirs(config.DATA_DIR, exist_ok=True)
    file_name = url_uuid(url) + ".json"
    file_path = os.path.join(config.DATA_DIR, file_name)
    # write a temporary file and then move it into place, so a crawl stopped mid-write leaves no broken file
    tmp_path = file_path + ".tmp"
    with open(tmp_path, "w") as fp:
        json.dump({url: response_text}, fp)
    os.replace(tmp_path, file_path)
    return file_name


class Websitescrap:
    def __init__(self, url, start_afresh=False):
        self.url = url
        # first, so wrong proxy settings stop the crawl before the saved progress is touched
        self.request_client = RequestClient()
        self.store = UrlStore()
        if start_afresh:
            self.store.clear(url)
        # pages that failed with a temporary error are tried again, up to config.MAX_FETCH_ATTEMPTS times
        self.retried = self.store.requeue_failed(url, config.MAX_FETCH_ATTEMPTS)
        # queues the start URL only if it was not crawled before, so a finished crawl is not repeated
        self.store.add_pending(url, [url])

    def crawl(self, sleep_time_lower=30, sleep_time_upper=121):
        counts = self.store.counts(self.url)
        # failed pages queued again count: they are pending now, and may be all that was recorded
        if counts["done"] or counts["skipped"] or counts["failed"] or self.retried:
            print("\nresuming crawling: {done} done, {skipped} skipped (not web pages or off-site), "
                  "{failed} failed, {pending} pending\n".format(**counts))
            if self.retried:
                print("trying again {} pages that failed with a temporary error\n".format(self.retried))
        else:
            print("\ncrawling started\n")
        write_count = 0
        write_flag = 1
        while True:
            # a URL stays pending until its result is recorded, so an interrupted fetch is retried on resume
            url = self.store.next_pending(self.url)
            if url is None:
                break

            if write_count % 12 == 0:
                time.sleep(randint(sleep_time_lower, sleep_time_upper))
            else:
                # never below sleep_time_lower: randint fails when its upper bound is below its lower one
                time.sleep(randint(sleep_time_lower, max(sleep_time_lower, sleep_time_upper // 2)))

            if write_count % write_flag == 0:
                print('Processing %s' % url)

            write_count += 1

            # a ProxyUnavailable error leaves url pending, so it is fetched on resume
            response = self.request_client.request_with_proxy_header(url)
            if response is None:
                self.store.mark_processed(self.url, url, None)
                continue

            # the addresses the fetch passed through by redirects and ended at get the same result,
            # so they are not fetched again
            reached_urls = [r.url for r in response.history] + [response.url]
            reached_urls = [u for u in reached_urls if is_local_url(u, self.url)]
            # where the redirects ended, recorded on the row of url, so the page saved for url can be found by it
            final_url = response.url if response.history else None

            if not is_local_url(response.url, self.url):
                # redirected to another website: recorded, but its page is neither saved nor searched for links
                self.store.mark_processed(self.url, url, response.status_code, reached_urls=reached_urls,
                                          status="skipped", final_url=final_url)
                continue

            if response.status_code != 200:
                self.store.mark_processed(self.url, url, response.status_code, reached_urls=reached_urls,
                                          final_url=final_url)
                continue

            if not is_html(response):
                # a file such as a PDF or an image: recorded, but neither saved nor searched for links
                self.store.mark_processed(self.url, url, 200, reached_urls=reached_urls, status="skipped",
                                          final_url=final_url)
                continue

            if url_key(response.url) != url_key(url) and self.store.is_crawled(self.url, response.url):
                # redirected to a page crawled already: do not save it twice
                self.store.mark_processed(self.url, url, 200, reached_urls=reached_urls, final_url=final_url)
                continue

            # write response.text to a json dump file
            file_name = write_url_data(url, response.text)

            # get the urls for local page
            local_urls = [*get_links(response.text, self.url, response.url).keys()]

            # filter the urls of foreign urls or dummy urls
            local_urls = get_filtered_links(local_urls, self.url)

            # URLs already queued or processed are not queued again
            self.store.mark_processed(self.url, url, response.status_code, local_urls, reached_urls,
                                      file=file_name, final_url=final_url)
            if write_count % write_flag == 0:
                print('Processed')

        print("\ncrawling finished: {done} done, {skipped} skipped (not web pages or off-site), "
              "{failed} failed\n".format(**self.store.counts(self.url)))
        retryable = self.store.count_retryable(self.url, config.MAX_FETCH_ATTEMPTS)
        if retryable:
            print("{} pages failed with a temporary error; run the same command again to retry them\n".format(
                retryable))


def str2bool(v):
    if isinstance(v, bool):
        return v
    if v.lower() in ('yes', 'true', 't', 'y', '1'):
        return True
    elif v.lower() in ('no', 'false', 'f', 'n', '0'):
        return False
    else:
        raise argparse.ArgumentTypeError('Boolean value expected.')


def is_website_address(address):
    """Return whether an address is a full web address: an http or https scheme, a host name and a valid port,
    if it has one."""
    try:
        parts = urlsplit(address)
        # reading the port checks it
        parts.port
    except ValueError:
        # a malformed address, such as "http://[example.com" or "https://example.com:abc"
        return False
    return parts.scheme in ("http", "https") and bool(parts.hostname)


def main():
    """Crawl the website given on the command line. Returns the exit status: 0 when the crawl finished, 2 for a
    malformed address, as for other command-line errors, 1 when the crawl stopped for a proxy error, and 130 when it
    was interrupted, as for a command stopped by Ctrl-C."""
    parser = argparse.ArgumentParser()
    parser.add_argument('website_address')
    parser.add_argument("-s", "--start_afresh",
                        help="discard the saved progress for this website and crawl it again from the start; "
                             "by default an interrupted crawl is resumed",
                        required=False, default=False, action='store', dest='start_afresh', type=str2bool)

    args = parser.parse_args()
    website = args.website_address
    start_afresh = args.start_afresh

    if not is_website_address(website):
        print("\033[91m {}\033[00m".format(
            "Please give the website's full address, with its scheme (http/https), such as https://example.com"),
            file=sys.stderr)
        return 2

    try:
        scrapper = Websitescrap(website, start_afresh=start_afresh)
        scrapper.crawl(5, 18)
    except KeyboardInterrupt:
        print("\nstopped; run the same command again to resume", file=sys.stderr)
        return 130
    except ProxyUnavailable as e:
        print("\033[91m {}\033[00m".format("Proxy error: {}".format(e)), file=sys.stderr)
        print("stopped; run the same command again to resume once it is fixed", file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
