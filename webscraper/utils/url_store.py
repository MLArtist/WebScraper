import os
import platform
import sqlite3

import config
from utils.url_utils import url_key

# the version of url_key the stored keys were made with; raise it whenever url_key changes, so the stored keys
# are made again: a pending URL whose key changed would no longer find its row, which would stay pending for ever.
# They are also made again when the version of Python changes, as versions split some URLs differently
KEY_VERSION = 2

# failed URLs worth fetching again: no response, request timeout, too many requests, or a server error
_RETRYABLE = ("site = ? AND status = 'failed' AND attempts < ? "
              "AND (status_code IS NULL OR status_code IN (408, 429) OR status_code >= 500)")

# how far a row's URL got: a row further on is kept when two rows get one key, and a done row, whose page was saved,
# over a skipped one
_PROGRESS = {"pending": 0, "failed": 1, "skipped": 2, "done": 3}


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
            self.conn.execute("CREATE TABLE IF NOT EXISTS meta (name TEXT PRIMARY KEY, value TEXT NOT NULL)")
            keys_made_by = "url_key {}, Python {}".format(KEY_VERSION, platform.python_version())
            row = self.conn.execute("SELECT value FROM meta WHERE name = 'keys_made_by'").fetchone()
            if row is None or row[0] != keys_made_by:
                self._remake_keys()
                self.conn.execute("INSERT OR REPLACE INTO meta (name, value) VALUES ('keys_made_by', ?)",
                                  (keys_made_by,))

    def _remake_keys(self):
        """Give each website and each URL the key the current url_key makes for it.

        A website's key is made from the address its crawl started from: the URL stored under the website's own key.
        Where several rows now get one key, one is kept: the one fetched furthest (see _PROGRESS), else the one
        found first, so a page fetched already is not fetched again. It takes the most attempts of the rows, so a
        page is not given more tries, and the file of one whose page was saved, if it has none of its own.
        """
        cursor = self.conn.cursor()
        cursor.row_factory = sqlite3.Row
        rows = cursor.execute("SELECT rowid, * FROM urls ORDER BY rowid").fetchall()
        start_urls = {r["site"]: r["url"] for r in rows if r["url_key"] == r["site"]}
        first_urls = {}
        for r in rows:
            first_urls.setdefault(r["site"], r["url"])

        def site_key(site):
            if site in start_urls:
                return url_key(start_urls[site])
            # keys made by KEY_VERSION 1, which gave a website and its start URL different keys: the website's key is
            # made again from itself, with the scheme of its first URL, normally the address its crawl started from
            return url_key(first_urls[site].partition(":")[0].lower() + "://" + site)

        site_keys = {site: site_key(site) for site in first_urls}
        groups = {}  # new (site, url_key): the rows that get it, oldest first
        for r in rows:
            groups.setdefault((site_keys[r["site"]], url_key(r["url"])), []).append(r)
        dropped, changed = [], []
        for (site, key), group in groups.items():
            kept = max(group, key=lambda r: (_PROGRESS[r["status"]], -r["rowid"]))
            attempts, file, final_url = kept["attempts"], kept["file"], kept["final_url"]
            if len(group) > 1:
                dropped += [r["rowid"] for r in group if r is not kept]
                attempts = max(r["attempts"] for r in group)
                saved = [r for r in group if r["file"] is not None]
                if file is None and saved:
                    file, final_url = saved[0]["file"], saved[0]["final_url"]
            new = (site, key, attempts, file, final_url)
            if new != (kept["site"], kept["url_key"], kept["attempts"], kept["file"], kept["final_url"]):
                changed.append(new + (kept["rowid"],))
        self.conn.executemany("DELETE FROM urls WHERE rowid = ?", [(rowid,) for rowid in dropped])
        # change the rows in two steps, so no row takes a key that another row still has. No key starts with "#"
        self.conn.executemany("UPDATE urls SET url_key = '#' || rowid WHERE rowid = ?", [(c[-1],) for c in changed])
        self.conn.executemany(
            "UPDATE urls SET site = ?, url_key = ?, attempts = ?, file = ?, final_url = ? WHERE rowid = ?", changed)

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
