# WebScraper

WebScraper is a Python-based web scraping tool designed to crawl websites efficiently while implementing sophisticated techniques to evade website security mechanisms and prevent blocking. Whether you require data extraction for research, analysis, or any other purpose, WebScraper streamlines the web scraping process, making it both effective and user-friendly.

## Features

WebScraper offers several essential features to enhance your web scraping experience:

- **Request Throttling:** Avoid overwhelming target websites by intelligently throttling your requests, ensuring a respectful and non-disruptive scraping process.

- **Random Time Intervals:** Implement randomized time intervals between requests to mimic human browsing behavior, reducing the likelihood of triggering website security measures.

- **User-Agent Rotation:** Automatically switch User-Agents for each request to make your scraping activities appear more like legitimate user interactions.

- **IP Rotation via Proxies:** Send requests through a proxy provider's rotating proxies, your own proxies, or free public proxies (see [Proxies](#proxies)), making it challenging for websites to detect and block your access.

These features collectively enhance the reliability and stealthiness of your web scraping tasks, enabling you to gather data with minimal disruption and increased success rates.

## Installation

Requires Python 3.10 or newer. If Brotli or brotlicffi is installed in the same environment, it must be 1.2.0 or newer (`pip install -U brotli`).

```bash
git clone https://github.com/MLArtist/WebScraper.git
cd WebScraper
pip install -r requirements.txt
```

Or build the Docker image:

```bash
docker build -t webscraper .
```

## Usage

```bash
cd webscraper
python -m webscraper https://example.com
```

Give the full address, including `http://` or `https://`.

With Docker:

```bash
docker run -d -v $(pwd):/app -w /app/webscraper webscraper python -m webscraper https://example.com
```

### Resuming

Progress is saved in `data/urls.db`. If a crawl stops, run the same command again to resume it. Pages that failed with a temporary error (timeout, `429`, `5xx`) are retried, up to `MAX_FETCH_ATTEMPTS` times (set in `config.py`).

To discard the saved progress and start over:

```bash
python -m webscraper https://example.com --start_afresh true
```

### Proxies

Set `PROXY_MODE` to choose how pages are fetched:

- `off`: directly (the default).
- `provider`: through the proxies in `PROXY_URLS`.
- `free`: through free public proxies from [sslproxies.org](https://www.sslproxies.org/). They are unreliable and can read `http://` traffic, so use them for testing only.

`PROXY_URLS` takes one or more addresses as `scheme://username:password@host:port`, separated by commas or spaces. Percent-encode special characters in the username or password (`@` as `%40`). SOCKS proxies need `pip install 'requests[socks]'`.

```bash
export PROXY_MODE=provider
export PROXY_URLS='http://USERNAME:PASSWORD@gateway.example-provider.com:7000'
python -m webscraper https://example.com
```

With Docker, add `-e PROXY_MODE=provider -e PROXY_URLS` to `docker run`.

If the proxies can't be reached, the crawl stops; fix the setting and run the same command to resume.

## Output

Each page is saved as a JSON file in `data/`, keyed by its URL:

```json
{
  "https://example.com/page": "<html>...</html>"
}
```

Only HTML pages are saved. A page larger than 20 MB, or that takes more than 2 minutes to download, is given up and retried like a page that failed with a temporary error (`MAX_PAGE_MB` and `MAX_PAGE_SECONDS` in `config.py`). Through proxies, a page that is too slow is first requested again through another proxy.

To list saved pages and their files:

```bash
sqlite3 data/urls.db "SELECT url, final_url, file FROM urls WHERE file IS NOT NULL"
```

## Note

Scrape responsibly: follow each website's terms of service and the law, and avoid putting heavy load on the sites you crawl.
