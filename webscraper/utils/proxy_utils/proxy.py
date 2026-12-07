import json
import os
import random
import re
import requests
from bs4 import BeautifulSoup

from config import HOME_DIR
from utils.user_agent_utils.user_agent import UserAgent

ua = UserAgent()

PROXY_LIST_FILE = os.path.join(HOME_DIR, "utils/proxy_utils/proxy_list.json")


class Proxy:
    def __init__(self):
        self.proxy_list = self.read_proxy_list()
        if not self.proxy_list:
            self.proxy_list = self.update_proxy_list()
            self.write_proxy_list()
        self.count = 0
        self.proxy = None

    @staticmethod
    def read_proxy_list():
        if os.path.exists(PROXY_LIST_FILE):
            with open(PROXY_LIST_FILE, "r") as fp:
                return json.load(fp)
        return None

    @staticmethod
    def update_proxy_list():
        # Retrieve latest proxies
        url = 'https://www.sslproxies.org/'
        try:
            response = requests.get(url, headers={'User-Agent': ua.user_agent()}, timeout=20)
        except requests.RequestException:
            raise Exception("Could not scrape proxies from {}!".format(url))

        soup = BeautifulSoup(response.text, 'html.parser')

        # take every table row that starts with an IP address and a port, whatever the table's markup
        proxy_list = []
        for row in soup.find_all('tr'):
            cells = [td.get_text(strip=True) for td in row.find_all('td')[:2]]
            if len(cells) == 2 and re.fullmatch(r"\d{1,3}(\.\d{1,3}){3}", cells[0]) and cells[1].isdigit():
                proxy_list.append("{}:{}".format(*cells))
        if not proxy_list:
            raise Exception("Found no proxies on {}!".format(url))
        return proxy_list

    def write_proxy_list(self):
        with open(PROXY_LIST_FILE, "w") as fp:
            json.dump(self.proxy_list, fp)

    def generate_proxy(self):
        """Choose a random proxy; keeps the same proxy for 10 requests then changes it
        """
        if self.proxy is None or self.count >= 10:
            if not self.proxy_list:
                # every proxy has failed: fetch a new list
                self.proxy_list = self.update_proxy_list()
                self.write_proxy_list()
            self.proxy = random.choice(self.proxy_list)
            self.count = 0
        # number of requests made through the current proxy
        self.count += 1
        return {
            "http": self.proxy,
            "https": self.proxy
        }

    def remove_proxy(self, proxy):
        """Stop using a proxy that failed, and save the list without it."""
        if proxy in self.proxy_list:
            self.proxy_list.remove(proxy)
            self.write_proxy_list()
        if self.proxy == proxy:
            # choose another proxy for the next request
            self.proxy = None


if __name__ == '__main__':
    pro = Proxy()
    print(pro.generate_proxy())
