# WebScraper

WebScraper is a Python-based web scraping tool designed to crawl websites efficiently while implementing sophisticated techniques to evade website security mechanisms and prevent blocking. Whether you require data extraction for research, analysis, or any other purpose, WebScraper streamlines the web scraping process, making it both effective and user-friendly.


## Features

WebScraper offers several essential features to enhance your web scraping experience:

- **Request Throttling:** Avoid overwhelming target websites by intelligently throttling your requests, ensuring a respectful and non-disruptive scraping process.

- **Random Time Intervals:** Implement randomized time intervals between requests to mimic human browsing behavior, reducing the likelihood of triggering website security measures.

- **User-Agent Rotation:** Automatically switch User-Agents for each request to make your scraping activities appear more like legitimate user interactions.

- **IP Rotation via Proxy Server:** Enable IP rotation through a proxy server to further disguise your scraping activities, making it challenging for websites to detect and block your access.

These features collectively enhance the reliability and stealthiness of your web scraping tasks, enabling you to gather data with minimal disruption and increased success rates.


## Getting Started

Follow these instructions to get a copy of WebScraper up and running on your local machine.

### Prerequisites

Make sure you have the following prerequisites installed:

- Python 3.x
- Pip (Python package manager)

### Installation

#### Direct Installation

1. Clone this repository to your local machine:

   ```bash
   git clone https://github.com/MLArtist/WebScraper.git
   ```

2. Navigate to the project directory:

   ```bash
   cd WebScraper
   ```

3. Install the required Python dependencies:

   ```bash
   pip install -r requirements.txt
   ```

Now, you're ready to start using WebScraper!

#### Docker Installation

If you prefer to use Docker for installation, follow these steps:

1. Make sure you have Docker installed on your system.

2. build the WebScraper Docker image:

   ```bash
   docker build -t webscraper -f Dockerfile .
   ```

Now, you can use WebScraper in a Docker container!


### Usage

#### Direct Usage

To start scraping, use the following command:

   ```bash
   cd webscraper
   python -m webscraper URL
  ```

Replace `URL` with the URL of the website you want to scrape.

Progress is saved in `data/urls.db`, a SQLite database that records every URL queued, fetched or failed for each website. If the crawl stops (Ctrl+C, a crash or a restart), run the same command with the same `URL` to resume: URLs already fetched are skipped, and the page that was being fetched is fetched again. Pages that failed with a temporary error (no response, a timeout, `429 Too Many Requests` or a `5xx` server error) are also tried again on each run, up to `MAX_FETCH_ATTEMPTS` times in all (set in `config.py`); pages that returned another error, such as `404`, are not.

Addresses that differ only by `http://` or `https://`, by `www.`, by the case of the host name, by a trailing `.` at the end of the host name, by a default port (`:80` for `http://`, `:443` for `https://`), by a trailing `/` after the host name or by a `#fragment` count as the same page, and as the same website. The addresses a page is reached through by redirects are recorded too, so they are not fetched again.

Only web pages (HTML) are saved and searched for links. Other files, such as PDFs or images linked without a file extension, are recorded but not downloaded. A link that redirects to another website, such as a sign-in link that leads to an identity provider, is recorded too, but the page it ends at is neither saved nor searched for links.

> If you wish to start the crawling process again from a supplied address, discarding the saved progress for that website, you can use the following command. Pages fetched again replace their earlier copies in `data/`:
> 
>   ```bash
>   cd webscraper
>   python -m webscraper URL --start_afresh true
>   ```
> Replace `URL` with the URL of the website you want to scrape.


#### Via Docker

To run WebScraper using Docker, execute the following command:

   ```bash
   docker run -d -v $(pwd):/app -w /app/webscraper webscraper \
   python -m webscraper URL
   ```

Replace `URL` with the URL of the website you want to scrape.

#### Output

WebScraper generates output in the form of JSON files, which are stored in the `/data/` directory. Each JSON file contains the raw HTML content of a webpage, keyed by the page's URL:

   ```json
   {
     "https://example.com/page": "Raw HTML content of the webpage associated with the URL"
   }
   ```

Each saved page is also recorded in `data/urls.db`, where the row of its URL names its file in the `file` column. `file` is empty for URLs whose page was not saved: those not fetched yet, those that failed, files that are not web pages, and URLs that redirected to another website or to a page saved already. When a URL redirected, the `final_url` column holds the address it ended at, and its file holds the page at that address. A page reached only through a redirect therefore has no file of its own: look for its address in `final_url`. To list the saved pages:

   ```bash
   sqlite3 data/urls.db "SELECT url, final_url, file FROM urls WHERE file IS NOT NULL"
   ```


## Acknowledgments

- Special thanks to the open-source community for providing valuable libraries and tools that made this project possible.


## Note

Web scraping should always be done responsibly and in compliance with the website's terms of service and legal regulations. Before using WebScraper, make sure you have the necessary permissions to scrape data from the targeted website.

Additionally, keep in mind that scraping large amounts of data or scraping too frequently from a website can put strain on the site's resources and may result in IP bans or legal action. Please use WebScraper responsibly and ethically.

The maintainers of this repository are not responsible for any misuse or legal consequences arising from the use of WebScraper. Users are encouraged to familiarize themselves with web scraping best practices and legal guidelines before using this tool.
