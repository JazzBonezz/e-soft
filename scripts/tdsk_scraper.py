import re
import time
import random
from datetime import datetime, timezone
import requests
from bs4 import BeautifulSoup
import pandas as pd
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

from config import get_default_config, Config

class ApartmentParser:
    @staticmethod
    def parse_address_parts(address_value: str) -> tuple[str, str]:
        if not address_value:
            return '', ''

        text = ' '.join(str(address_value).split())
        m = re.search(r'(ГП-\d+(?:[.,]\d+)?)', text, flags=re.IGNORECASE)
        gp = m.group(1).upper().replace(',', '.') if m else ''
        clean = re.sub(r',?\s*ГП-\d+(?:[.,]\d+)?', '', text, flags=re.IGNORECASE).strip(' ,')
        return gp, clean

    @staticmethod
    def parse_price(s: str) -> float | None:
        if not s:
            return None
        s = re.sub(r"[^0-9,\.]+", "", s)
        s = s.replace(',', '.')
        try:
            return float(s)
        except Exception:
            return None

    @staticmethod
    def parse_area(text: str) -> float | None:
        if not text:
            return None
        normalized = text.replace('\xa0', ' ').lower()
        patterns = [
            r"(\d+[.,]?\d*)\s*м\s*[²2]",
            r"(\d+[.,]?\d*)\s*кв\.?\s*м",
            r"площад[ья]\s*(?:квартиры)?\s*[:]?\s*(\d+[.,]?\d*)",
        ]
        for pattern in patterns:
            m = re.search(pattern, normalized)
            if not m:
                continue
            v = m.group(1).replace(',', '.')
            try:
                return float(v)
            except Exception:
                return None
        return None

    def parse_page(self, html: str) -> tuple[list, str | None]:
        soup = BeautifulSoup(html, 'html.parser')
        items = soup.find_all('a', class_='search-result__item-flat')
        records = []

        for a in items:
            attrs = a.attrs
            data_price = attrs.get('data-price') or attrs.get('data-price-sale')
            data_price_sale = attrs.get('data-price-sale')
            rooms = attrs.get('data-rooms')

            address_div = None
            if a.parent:
                address_div = a.parent.find('div', class_='search-result__address')
            if address_div is None:
                card = a.find_parent(lambda tag: tag.name in {'div', 'li'} and tag.find('div', class_='search-result__address') is not None)
                if card is not None:
                    address_div = card.find('div', class_='search-result__address')

            raw_address = ''
            if address_div is not None:
                raw_address = address_div.get('data-address') or address_div.get_text(separator=' ', strip=True)
            gp, address = self.parse_address_parts(raw_address)

            rec = {
                'data_id': attrs.get('data-id'),
                'data_price': self.parse_price(data_price),
                'data_price_sale': self.parse_price(data_price_sale),
                'rooms': int(rooms) if rooms and rooms.isdigit() else rooms,
                'floor': attrs.get('data-floor'),
                'apartment_number': attrs.get('data-number'),
                'action_type': attrs.get('data-action-type'),
                'gp': gp,
                'address': address,
            }

            text_block = a.parent.get_text(separator=' ', strip=True) if a.parent else a.get_text(separator=' ', strip=True)
            rec['area'] = self.parse_area(text_block)
            rec['scraped_at'] = datetime.now(timezone.utc).isoformat()
            records.append(rec)

        next_param = None
        more_btn = soup.find('a', class_='search-result__more') or soup.find('a', class_='load_more')
        if more_btn and more_btn.has_attr('data-url'):
            data_url = more_btn['data-url']
            m = re.search(r'(PAGEN_\d+)=', data_url)
            if m:
                next_param = m.group(1)

        return records, next_param


class Scraper:
    def __init__(self, config: Config):
        self.config = config
        self.session = self._create_session()
        self.parser = ApartmentParser()

    def _create_session(self) -> requests.Session:
        s = requests.Session()
        s.headers.update({'User-Agent': self.config.scraper_user_agent})

        retries = Retry(
            total=self.config.retry_total,
            backoff_factor=self.config.retry_backoff_factor,
            status_forcelist=self.config.retry_status_forcelist
        )
        s.mount('https://', HTTPAdapter(max_retries=retries))
        s.mount('http://', HTTPAdapter(max_retries=retries))
        return s

    def scrape_page(self, url: str, params: dict = None) -> tuple[list, str | None]:
        if params is None:
            params = {'objects': 'all'}

        resp = self.session.get(url, params=params, timeout=self.config.scraper_timeout)
        resp.raise_for_status()

        return self.parser.parse_page(resp.text)

    def scrape_all(self) -> pd.DataFrame:
        all_records = []
        seen_ids = set()

        records, pagen_param = self.scrape_page(self.config.scraper_url, params={'objects': 'all'})
        new = self._deduplicate(records, seen_ids)
        all_records.extend(new)
        print(f'Page 1: found {len(new)} new items (total {len(all_records)})')

        if pagen_param:
            for page in range(2, self.config.scraper_max_pages + 1):
                params = {'objects': 'all', pagen_param: page}
                records, _ = self.scrape_page(self.config.scraper_url, params=params)
                new = self._deduplicate(records, seen_ids)

                if not new:
                    break

                all_records.extend(new)
                print(f'Page {page}: found {len(new)} new items (total {len(all_records)})')
                time.sleep(random.uniform(self.config.scraper_sleep_min, self.config.scraper_sleep_max))

        return pd.DataFrame(all_records)

    @staticmethod
    def _deduplicate(records: list, seen_ids: set) -> list:
        new = []
        for r in records:
            rid = r.get('data_id')
            if rid is None:
                rid = f"{r.get('rooms')}-{r.get('data_price')}-{r.get('apartment_number')}-{r.get('gp')}"
            if rid in seen_ids:
                continue
            seen_ids.add(rid)
            new.append(r)
        return new


def main():
    config = get_default_config()
    scraper = Scraper(config)

    df = scraper.scrape_all()

    out_csv = config.get_new_data_csv()
    out_xlsx = config.get_new_data_xlsx()
    df.to_csv(out_csv, index=False)
    df.to_excel(out_xlsx, index=False)
    print(f'Scraped {len(df)} items -> CSV: {out_csv} | XLSX: {out_xlsx}')

if __name__ == '__main__':
    main()
