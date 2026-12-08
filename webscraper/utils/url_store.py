import os
import sqlite3

import config
from utils.url_utils import url_key

# the version of url_key the stored keys were made with; raise it whenever url_key changes, so the stored keys
# are made again: a pending URL whose key changed would no longer find its row, which would stay pending for ever
KEY_VERSION = 1

# failed URLs worth fetching again: no response, request timeout, too many requests, or a server error
_RETRYABLE = ("site = ? AND status = 'failed' AND attempts < ? "
              "AND (status_code IS NULL OR status_code IN (408, 429) OR status_code >= 500)")


class UrlStore:
    """Records the crawl queue and the processed URLs of each website in SQLite, so a crawl can be resumed.

    Each page of a website is stored once, under url_key(url), so variants of a URL such as
    "http://www.example.com/a" and "https://example.com/a" share one row; the row keeps the variant
    found first, which is the one fetched. Websites are identified the same way. Each row has a status:
        pending: found, not fetched yet
        done:    fetched with status code 200
        skipped: fetched, but neither saved nor searched for links: either the response, with status code 200,
                 is not an HTML page, or the fetch was redirected to another website
        failed:  fetched with another status code, or the request failed (status_code is NULL)
    and the number of times it was fetched, directly or through a redirect (attempts), which limits how often
    a failed URL is retried.

    A fetched URL's row also records where its page went:
        file:      the name of the file in config.DATA_DIR its page was saved in; NULL unless the page was saved
        final_url: the address the redirects ended at, if the fetch was redirected; NULL otherwise
    A page that was reached only through a redirect has no file of its own: it is in the file of the row whose
    final_url it is.
    """

    def __init__(self, db_path=None):
        db_path = db_path or config.URL_DB_PATH
        os.makedirs(os.path.dirname(os.path.abspath(db_path)), exist_ok=True)
        self.conn = sqlite3.connect(db_path)
        with self.conn:
            self.conn.execute("""
                CREATE TABLE IF NOT EXISTS urls (
                    site TEXT NOT NULL,
                    url_key TEXT NOT NULL,
                    url TEXT NOT NULL,
                    status TEXT NOT NULL DEFAULT 'pending',
                    status_code INTEGER,
                    attempts INTEGER NOT NULL DEFAULT 0,
                    added_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                    processed_at TEXT,
                    file TEXT,
                    final_url TEXT,
                    PRIMARY KEY (site, url_key)
                )
            """)
            self.conn.execute("CREATE INDEX IF NOT EXISTS urls_site_status ON urls (site, status)")
            if self.conn.execute("PRAGMA user_version").fetchone()[0] < KEY_VERSION:
                self._remake_keys()
                self.conn.execute("PRAGMA user_version = {}".format(KEY_VERSION))

    def _remake_keys(self):
        """Give each URL the key the current url_key makes for it.

        Where two URLs of a website now get one key, the row that has it already is kept and the other is dropped.
        Websites keep their keys: a crawl started from an address whose key changed starts again from the start.
        """
        for rowid, key, url in self.conn.execute("SELECT rowid, url_key, url FROM urls").fetchall():
            new_key = url_key(url)
            if new_key != key:
                self.conn.execute("UPDATE OR IGNORE urls SET url_key = ? WHERE rowid = ?", (new_key, rowid))
                self.conn.execute("DELETE FROM urls WHERE rowid = ? AND url_key = ?", (rowid, key))

    def clear(self, site):
        """Forget every URL recorded for a website."""
        with self.conn:
            self.conn.execute("DELETE FROM urls WHERE site = ?", (url_key(site),))

    def add_pending(self, site, urls):
        """Queue URLs that have not been recorded yet; URLs already queued or processed are left as they are."""
        with self.conn:
            self._insert_pending(url_key(site), urls)

    def requeue_failed(self, site, max_attempts):
        """Queue again the URLs that failed with a temporary error and were fetched fewer than max_attempts times.

        Returns how many were queued.
        """
        with self.conn:
            return self.conn.execute(
                "UPDATE urls SET status = 'pending' WHERE " + _RETRYABLE, (url_key(site), max_attempts)
            ).rowcount

    def count_retryable(self, site, max_attempts):
        """Return how many URLs requeue_failed would queue again."""
        return self.conn.execute(
            "SELECT COUNT(*) FROM urls WHERE " + _RETRYABLE, (url_key(site), max_attempts)
        ).fetchone()[0]

    def next_pending(self, site):
        """Return the oldest queued URL of a website, or None when nothing is left to crawl."""
        row = self.conn.execute(
            "SELECT url FROM urls WHERE site = ? AND status = 'pending' ORDER BY rowid LIMIT 1", (url_key(site),)
        ).fetchone()
        return row[0] if row else None

    def is_crawled(self, site, url):
        """Return whether the page of a URL was fetched successfully already."""
        row = self.conn.execute(
            "SELECT status FROM urls WHERE site = ? AND url_key = ?", (url_key(site), url_key(url))
        ).fetchone()
        return row is not None and row[0] in ("done", "skipped")

    def mark_processed(self, site, url, status_code, found_urls=(), reached_urls=(), status=None, file=None,
                       final_url=None):
        """Record the result of fetching a URL and queue the URLs found on it, in one transaction.

        reached_urls are the addresses the fetch passed through by redirects and ended at; they get the
        same result, and count the fetch as an attempt, so they are not fetched again, unless they were fetched
        successfully already.
        status is "done" or "failed" by status_code, unless given.
        file is the name of the file the page was saved in, if it was saved, and final_url the address the
        redirects ended at, if the fetch was redirected; both are recorded on the row of url only.
        """
        if status is None:
            status = "done" if status_code == 200 else "failed"
        site = url_key(site)
        with self.conn:
            self.conn.execute(
                "UPDATE urls SET file = ?, final_url = ? WHERE site = ? AND url_key = ?",
                (file, final_url, site, url_key(url)),
            )
            # url is usually among reached_urls too: record each page once, so its attempts go up by one
            addresses = {}
            for address in [url, *reached_urls]:
                addresses.setdefault(url_key(address), address)
            for key, address in addresses.items():
                self._insert_pending(site, [address])
                self.conn.execute(
                    "UPDATE urls SET status = ?, status_code = ?, attempts = attempts + 1, "
                    "processed_at = CURRENT_TIMESTAMP "
                    "WHERE site = ? AND url_key = ? AND status IN ('pending', 'failed')",
                    (status, status_code, site, key),
                )
            self._insert_pending(site, found_urls)

    def counts(self, site):
        """Return the number of URLs of a website in each status."""
        counts = {"pending": 0, "done": 0, "skipped": 0, "failed": 0}
        for status, count in self.conn.execute(
                "SELECT status, COUNT(*) FROM urls WHERE site = ? GROUP BY status", (url_key(site),)):
            counts[status] = count
        return counts

    def _insert_pending(self, site_key, urls):
        self.conn.executemany(
            "INSERT OR IGNORE INTO urls (site, url_key, url) VALUES (?, ?, ?)",
            [(site_key, url_key(url), url) for url in urls],
        )
