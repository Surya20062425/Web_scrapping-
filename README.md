

---

## 1. HTTP Request Engineering

### Complete Header Fingerprinting
Websites fingerprint browsers via headers. A naive request looks like a bot instantly.

```python
import requests
from fake_useragent import UserAgent

ua = UserAgent(browsers=['chrome', 'firefox'], os=['windows', 'macos'])

headers = {
    "User-Agent": ua.random,
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,*/*;q=0.8",
    "Accept-Language": "en-US,en;q=0.5",
    "Accept-Encoding": "gzip, deflate, br",
    "DNT": "1",
    "Connection": "keep-alive",
    "Upgrade-Insecure-Requests": "1",
    "Sec-Fetch-Dest": "document",
    "Sec-Fetch-Mode": "navigate",
    "Sec-Fetch-Site": "none",
    "Sec-Fetch-User": "?1",
    "Cache-Control": "max-age=0",
}

# Session persists cookies and connection pooling
session = requests.Session()
session.headers.update(headers)

# HTTP/2 and TLS fingerprint mimicry
# Use curl_cffi to bypass JA3 fingerprinting
from curl_cffi import requests as curl_requests
r = curl_requests.get("https://example.com", impersonate="chrome124")
```

### Connection Pooling & Timeouts
```python
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

session = requests.Session()

# Retry strategy
retry_strategy = Retry(
    total=3,
    backoff_factor=1,  # 0.5, 1, 2 seconds
    status_forcelist=[429, 500, 502, 503, 504],
    allowed_methods=["HEAD", "GET", "OPTIONS"]
)

adapter = HTTPAdapter(
    pool_connections=10,   # Connections to keep open
    pool_maxsize=20,      # Max connections in pool
    max_retries=retry_strategy
)

session.mount("https://", adapter)
session.mount("http://", adapter)

response = session.get(
    "https://example.com",
    timeout=(3.05, 27)  # (connect timeout, read timeout)
)
```

---

## 2. BeautifulSoup: Advanced Extraction Patterns

### Navigation & Traversal
```python
from bs4 import BeautifulSoup, NavigableString

soup = BeautifulSoup(html, "lxml")

# Parent/ancestor traversal
tag = soup.find("span", class_="price")
parent_div = tag.find_parent("div", class_="product-card")
grandparent = tag.find_parent("div", recursive=False)

# Sibling navigation
next_sibling = tag.find_next_sibling("span")
previous_sibling = tag.find_previous_sibling("div")

# Mixed navigation with CSS + traversal
for item in soup.select(".product-list > li"):
    # .contents gives list of children (including strings)
    children = [c for c in item.contents if isinstance(c, NavigableString)]
    
    # .stripped_strings generator for text
    text_parts = list(item.stripped_strings)
    
    # Extract specific attribute
    data_id = item.get("data-product-id")  # None-safe
    
    # Find nested with multiple class constraints
    badge = item.find("span", class_=lambda x: x and "badge" in x.split())
```

### Handling Malformed HTML
```python
# lxml is fastest but stricter; html5lib is most forgiving
soup = BeautifulSoup(broken_html, "html5lib")

# Remove script/style before parsing
for tag in soup(["script", "style", "noscript", "iframe"]):
    tag.decompose()

# Normalize whitespace
text = " ".join(soup.get_text().split())

# Unicode normalization
import unicodedata
clean_text = unicodedata.normalize("NFKC", text)
```

---

## 3. Scrapy: Production Architecture

### Project Structure
```
project/
├── scrapy.cfg
├── project/
│   ├── __init__.py
│   ├── items.py          # Data models
│   ├── middlewares.py    # Request/response processing
│   ├── pipelines.py      # Data processing & storage
│   ├── settings.py       # Configuration
│   └── spiders/
│       └── example.py
```

### Custom Item with Validation
```python
# items.py
import scrapy
from itemloaders.processors import TakeFirst, MapCompose, Join
from w3lib.html import remove_tags

def clean_price(value):
    return float(value.replace("$", "").replace(",", "").strip())

class ProductItem(scrapy.Item):
    name = scrapy.Field(
        input_processor=MapCompose(str.strip, remove_tags),
        output_processor=TakeFirst()
    )
    price = scrapy.Field(
        input_processor=MapCompose(clean_price),
        output_processor=TakeFirst()
    )
    description = scrapy.Field(
        output_processor=Join(" ")
    )
    url = scrapy.Field(output_processor=TakeFirst())
```

### Spider with Pagination & Callbacks
```python
# spiders/products.py
import scrapy
from scrapy.http import Request
from project.items import ProductItem

class ProductSpider(scrapy.Spider):
    name = "products"
    allowed_domains = ["example.com"]
    start_urls = ["https://example.com/products"]
    
    custom_settings = {
        "CONCURRENT_REQUESTS": 8,
        "DOWNLOAD_DELAY": 1.5,
        "RANDOMIZE_DOWNLOAD_DELAY": 0.5,
        "AUTOTHROTTLE_ENABLED": True,
        "AUTOTHROTTLE_START_DELAY": 1,
        "AUTOTHROTTLE_MAX_DELAY": 10,
        "AUTOTHROTTLE_TARGET_CONCURRENCY": 2.0,
        "RETRY_TIMES": 3,
        "RETRY_HTTP_CODES": [500, 502, 503, 504, 408, 429],
        "COOKIES_ENABLED": False,
        "DOWNLOADER_MIDDLEWARES": {
            "project.middlewares.RotateUserAgentMiddleware": 110,
            "project.middlewares.ProxyMiddleware": 120,
            "scrapy.downloadermiddlewares.retry.RetryMiddleware": 90,
        },
        "ITEM_PIPELINES": {
            "project.pipelines.ValidationPipeline": 100,
            "project.pipelines.DatabasePipeline": 200,
        }
    }

    def parse(self, response):
        # Extract product links
        for link in response.css("a.product-link::attr(href)").getall():
            yield Request(
                url=response.urljoin(link),
                callback=self.parse_product,
                meta={"playwright": True, "playwright_include_page": True},
                errback=self.errback_httpbin
            )
        
        # Pagination
        next_page = response.css("a.next::attr(href)").get()
        if next_page:
            yield response.follow(next_page, callback=self.parse)

    def parse_product(self, response):
        loader = ItemLoader(item=ProductItem(), response=response)
        loader.add_css("name", "h1.product-title::text")
        loader.add_css("price", "span.price::text")
        loader.add_css("description", "div.description p::text")
        loader.add_value("url", response.url)
        yield loader.load_item()

    def errback_httpbin(self, failure):
        self.logger.error(f"Request failed: {failure.getErrorMessage()}")
        # Could send to dead-letter queue here
```

### Custom Middleware: Proxy & UA Rotation
```python
# middlewares.py
import random
from fake_useragent import UserAgent

class RotateUserAgentMiddleware:
    def __init__(self):
        self.ua = UserAgent(fallback="Mozilla/5.0")
    
    def process_request(self, request, spider):
        request.headers["User-Agent"] = self.ua.random
        
        # Rotate Accept-Language per request
        languages = ["en-US,en;q=0.9", "en-GB,en;q=0.8", "fr-FR,fr;q=0.7"]
        request.headers["Accept-Language"] = random.choice(languages)

class ProxyMiddleware:
    def __init__(self, proxy_list):
        self.proxy_list = proxy_list
    
    @classmethod
    def from_crawler(cls, crawler):
        return cls(proxy_list=crawler.settings.get("PROXY_LIST"))
    
    def process_request(self, request, spider):
        proxy = random.choice(self.proxy_list)
        request.meta["proxy"] = proxy
        
        # Proxy authentication if needed
        # request.headers["Proxy-Authorization"] = basic_auth_header(...)
```

### Pipeline: Async Database Insert
```python
# pipelines.py
import asyncpg
from itemadapter import ItemAdapter

class DatabasePipeline:
    def __init__(self, dsn):
        self.dsn = dsn
        self.pool = None
    
    @classmethod
    def from_crawler(cls, crawler):
        return cls(dsn=crawler.settings.get("DATABASE_DSN"))
    
    async def open_spider(self, spider):
        self.pool = await asyncpg.create_pool(self.dsn, min_size=5, max_size=20)
    
    async def close_spider(self, spider):
        await self.pool.close()
    
    async def process_item(self, item, spider):
        adapter = ItemAdapter(item)
        async with self.pool.acquire() as conn:
            await conn.execute(
                """INSERT INTO products (name, price, description, url)
                   VALUES ($1, $2, $3, $4)
                   ON CONFLICT (url) DO UPDATE SET
                   name = EXCLUDED.name,
                   price = EXCLUDED.price,
                   updated_at = NOW()""",
                adapter.get("name"),
                adapter.get("price"),
                adapter.get("description"),
                adapter.get("url")
            )
        return item
```

---

## 4. Playwright: Advanced Browser Automation

### Stealth Configuration
```python
from playwright.sync_api import sync_playwright

def create_stealth_context(p):
    browser = p.chromium.launch(
        headless=True,
        args=[
            "--disable-blink-features=AutomationControlled",
            "--disable-web-security",
            "--disable-features=IsolateOrigins,site-per-process",
        ]
    )
    
    context = browser.new_context(
        viewport={"width": 1920, "height": 1080},
        user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36...",
        locale="en-US",
        timezone_id="America/New_York",
        geolocation={"latitude": 40.7128, "longitude": -74.0060},
        permissions=["geolocation"],
        color_scheme="dark",
        java_script_enabled=True,
    )
    
    # Inject stealth scripts to mask webdriver
    context.add_init_script("""
        Object.defineProperty(navigator, 'webdriver', {
            get: () => undefined
        });
        Object.defineProperty(navigator, 'plugins', {
            get: () => [1, 2, 3, 4, 5]
        });
        window.chrome = { runtime: {} };
    """)
    
    return context

with sync_playwright() as p:
    context = create_stealth_context(p)
    page = context.new_page()
    
    # Intercept and block unnecessary resources
    page.route("**/*.{png,jpg,jpeg,gif,svg,css,woff,woff2}", lambda route: route.abort())
    
    page.goto("https://example.com")
    
    # Wait for network idle or specific element
    page.wait_for_load_state("networkidle")
    page.wait_for_selector("[data-testid='content-loaded']", state="visible", timeout=10000)
    
    # Extract data from shadow DOM
    shadow_content = page.evaluate("""() => {
        const host = document.querySelector('custom-element');
        const shadow = host.shadowRoot;
        return shadow.querySelector('.content').innerText;
    }""")
    
    # Handle infinite scroll
    for _ in range(5):
        page.evaluate("window.scrollTo(0, document.body.scrollHeight)")
        page.wait_for_timeout(2000)
    
    content = page.content()
    context.close()
```

### Playwright + Scrapy Integration
```python
# settings.py
DOWNLOAD_HANDLERS = {
    "http": "scrapy_playwright.handler.ScrapyPlaywrightDownloadHandler",
    "https": "scrapy_playwright.handler.ScrapyPlaywrightDownloadHandler",
}

TWISTED_REACTOR = "twisted.internet.asyncioreactor.AsyncioSelectorReactor"

# In spider
def start_requests(self):
    yield scrapy.Request(
        url="https://spa-example.com",
        meta={
            "playwright": True,
            "playwright_page_methods": [
                PageMethod("wait_for_selector", "div.loaded"),
                PageMethod("evaluate", "window.scrollTo(0, document.body.scrollHeight)"),
                PageMethod("wait_for_timeout", 2000),
            ]
        }
    )
```

---

## 5. Anti-Detection Architecture

### Full Evasion Stack
| Layer | Technique | Tool |
|-------|-----------|------|
| TLS/JA3 fingerprint | Mimic real browser TLS | `curl_cffi`, `scrapy-impersonate` |
| HTTP/2 fingerprint | Enable HTTP/2 | `httpx`, `curl_cffi` |
| Browser fingerprint | Mask webdriver, plugins | Playwright stealth scripts |
| IP reputation | Residential/mobile proxies | Bright Data, Oxylabs |
| Behavior analysis | Human-like mouse movements | `playwright-stealth`, custom scripts |
| CAPTCHA | Solving services or ML | 2Captcha, Anti-Captcha |
| Rate limiting | Exponential backoff | `tenacity`, Scrapy autothrottle |

### Proxy Rotation Architecture
```python
from tenacity import retry, stop_after_attempt, wait_exponential

class ProxyManager:
    def __init__(self, proxy_api):
        self.proxies = []
        self.failed_proxies = set()
        self.proxy_api = proxy_api
    
    def get_proxy(self):
        # Filter out recently failed proxies
        available = [p for p in self.proxies if p not in self.failed_proxies]
        if len(available) < 5:
            self._refresh_proxies()
        return random.choice(available)
    
    def _refresh_proxies(self):
        # Fetch new proxy list from provider
        response = requests.get(self.proxy_api)
        self.proxies = response.json()["proxies"]
    
    def mark_failed(self, proxy):
        self.failed_proxies.add(proxy)

@retry(stop=stop_after_attempt(3), wait=wait_exponential(multiplier=1, min=4, max=10))
def fetch_with_proxy(url, proxy_manager):
    proxy = proxy_manager.get_proxy()
    try:
        response = requests.get(url, proxies={"http": proxy, "https": proxy}, timeout=10)
        response.raise_for_status()
        return response
    except Exception:
        proxy_manager.mark_failed(proxy)
        raise
```

---

## 6. Data Pipeline Patterns

### ETL with Pydantic Validation
```python
from pydantic import BaseModel, HttpUrl, validator
from datetime import datetime
from typing import Optional

class ProductSchema(BaseModel):
    name: str
    price: float
    currency: str = "USD"
    url: HttpUrl
    scraped_at: datetime = datetime.utcnow()
    image_urls: list[HttpUrl] = []
    
    @validator("price")
    def price_must_be_positive(cls, v):
        if v <= 0:
            raise ValueError("Price must be positive")
        return v
    
    @validator("name")
    def name_not_empty(cls, v):
        if not v or not v.strip():
            raise ValueError("Name cannot be empty")
        return v.strip()

# Usage in pipeline
def process_item(self, item, spider):
    try:
        validated = ProductSchema(**item)
        # Send to queue or database
        return dict(validated)
    except ValidationError as e:
        spider.logger.error(f"Validation failed: {e}")
        raise DropItem(f"Invalid item: {e}")
```

### Streaming to Message Queue
```python
import json
import pika

class RabbitMQPipeline:
    def __init__(self, rabbit_url):
        self.rabbit_url = rabbit_url
        self.connection = None
        self.channel = None
    
    def open_spider(self, spider):
        params = pika.URLParameters(self.rabbit_url)
        self.connection = pika.BlockingConnection(params)
        self.channel = self.connection.channel()
        self.channel.queue_declare(queue="scraped_items", durable=True)
    
    def process_item(self, item, spider):
        self.channel.basic_publish(
            exchange="",
            routing_key="scraped_items",
            body=json.dumps(dict(item), default=str),
            properties=pika.BasicProperties(delivery_mode=2)  # Persistent
        )
        return item
    
    def close_spider(self, spider):
        self.connection.close()
```

---

## 7. Monitoring & Observability

### Structured Logging
```python
import logging
from pythonjsonlogger import jsonlogger

logHandler = logging.StreamHandler()
formatter = jsonlogger.JsonFormatter(
    "%(timestamp)s %(levelname)s %(name)s %(message)s %(spider)s %(url)s"
)
logHandler.setFormatter(formatter)

logger = logging.getLogger("scrapy")
logger.addHandler(logHandler)
logger.setLevel(logging.INFO)

# In spider
self.logger.info("Page scraped", extra={"url": response.url, "items": len(items)})
```

### Metrics with Prometheus
```python
from prometheus_client import Counter, Histogram, start_http_server

REQUESTS_TOTAL = Counter("scraper_requests_total", "Total requests", ["domain", "status"])
REQUEST_DURATION = Histogram("scraper_request_duration_seconds", "Request latency")
ITEMS_SCRAPED = Counter("scraper_items_total", "Items scraped", ["spider"])

# In middleware
def process_response(self, request, response, spider):
    REQUESTS_TOTAL.labels(
        domain=request.meta.get("domain"),
        status=response.status
    ).inc()
    return response
```

---

## 8. Distributed Scraping

### Scrapy Cluster with Redis
```python
# settings.py for distributed mode
SCHEDULER = "scrapy_redis.scheduler.Scheduler"
DUPEFILTER_CLASS = "scrapy_redis.dupefilter.RFPDupeFilter"
REDIS_URL = "redis://redis-master:6379"
SCHEDULER_PERSIST = True  # Keep queue between runs

# Multiple spider instances can now consume from same Redis queue
```

### Docker Deployment
```dockerfile
FROM python:3.11-slim

WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .
CMD ["scrapy", "crawl", "products", "-s", "LOG_LEVEL=INFO"]
```

```yaml
# docker-compose.yml
version: '3.8'
services:
  scraper:
    build: .
    deploy:
      replicas: 3
    environment:
      - REDIS_URL=redis://redis:6379
      - DATABASE_DSN=postgresql://...
    depends_on:
      - redis
      - postgres
  
  redis:
    image: redis:7-alpine
  
  postgres:
    image: postgres:15
    environment:
      POSTGRES_DB: scraper
      POSTGRES_PASSWORD: secret
```

---

## 9. Legal Deep Dive

### robots.txt Parsing
```python
from urllib.robotparser import RobotFileParser

rp = RobotFileParser()
rp.set_url("https://example.com/robots.txt")
rp.read()

can_fetch = rp.can_fetch("*", "https://example.com/private/data")
crawl_delay = rp.crawl_delay("*")  # Respect this!
```

### Key Legal Precedents
| Case | Jurisdiction | Ruling |
|------|--------------|--------|
| **hiQ v. LinkedIn** (2022) | US (9th Circuit) | Scraping public data is NOT a CFAA violation |
| **Craigslist v. 3Taps** | US | Circumventing IP blocks violates CFAA |
| **Ryanair v. PR Aviation** | EU | Database rights may protect structured data |
| **Clearview AI** | Multiple | Facial data scraping triggered GDPR fines |

**Rule of thumb**: Public, non-personal, factual data with respectful rate limits is generally low-risk. Always consult legal counsel for commercial use.

---

## 10. Performance Optimization

### Async Concurrency with httpx
```python
import asyncio
import httpx
from bs4 import BeautifulSoup

async def fetch(client, url):
    response = await client.get(url)
    return BeautifulSoup(response.text, "lxml")

async def main(urls):
    limits = httpx.Limits(max_connections=50, max_keepalive_connections=20)
    async with httpx.AsyncClient(
        limits=limits,
        timeout=httpx.Timeout(10.0, connect=2.0),
        headers={"User-Agent": "..."}
    ) as client:
        tasks = [fetch(client, url) for url in urls]
        results = await asyncio.gather(*tasks, return_exceptions=True)
        return [r for r in results if not isinstance(r, Exception)]

urls = [f"https://example.com/page/{i}" for i in range(100)]
soups = asyncio.run(main(urls))
```

### Memory Efficiency for Large Scrapes
```python
# Generator-based parsing (no full DOM in memory)
from lxml import etree

def iterparse_large_xml(file_path):
    context = etree.iterparse(file_path, events=("end",), tag="product")
    context = iter(context)
    for event, elem in context:
        yield {
            "id": elem.get("id"),
            "name": elem.findtext("name"),
            "price": elem.findtext("price")
        }
        elem.clear()  # Free memory
        while elem.getprevious() is not None:
            del elem.getparent()[0]
```

---

## 11. Complete Production-Ready Template

```python
#!/usr/bin/env python3
"""
Production-grade scraper with:
- Structured logging
- Retry logic
- Proxy rotation
- Pydantic validation
- Async database storage
- Signal handling for graceful shutdown
"""

import asyncio
import signal
import sys
from contextlib import asynccontextmanager
from dataclasses import dataclass
from typing import AsyncIterator, Optional

import aiohttp
import aioredis
import asyncpg
from bs4 import BeautifulSoup
from pydantic import BaseModel, HttpUrl, validator
from tenacity import (
    retry, stop_after_attempt, wait_exponential_jitter,
    retry_if_exception_type, before_sleep_log
)
import logging

logger = logging.getLogger("scraper")

# --- Data Models ---

class Product(BaseModel):
    name: str
    price: float
    url: HttpUrl
    in_stock: bool = True
    
    @validator("price")
    def validate_price(cls, v):
        if v < 0:
            raise ValueError("Price cannot be negative")
        return round(v, 2)

# --- Infrastructure ---

@dataclass
class Config:
    db_dsn: str = "postgresql://user:pass@localhost/scraper"
    redis_url: str = "redis://localhost:6379"
    proxy_api: Optional[str] = None
    max_concurrency: int = 10
    request_timeout: int = 30

class Database:
    def __init__(self, dsn: str):
        self.dsn = dsn
        self.pool: Optional[asyncpg.Pool] = None
    
    async def connect(self):
        self.pool = await asyncpg.create_pool(self.dsn, min_size=5, max_size=20)
        logger.info("Database connected")
    
    async def close(self):
        if self.pool:
            await self.pool.close()
    
    async def insert_product(self, product: Product):
        async with self.pool.acquire() as conn:
            await conn.execute(
                """INSERT INTO products (name, price, url, in_stock)
                   VALUES ($1, $2, $3, $4)
                   ON CONFLICT (url) DO UPDATE SET
                   name = $1, price = $2, in_stock = $4, updated_at = NOW()""",
                product.name, product.price, str(product.url), product.in_stock
            )

class ProxyRotator:
    def __init__(self, api_url: Optional[str]):
        self.api_url = api_url
        self.proxies: list[str] = []
        self.index = 0
    
    async def refresh(self):
        if not self.api_url:
            return
        async with aiohttp.ClientSession() as session:
            async with session.get(self.api_url) as resp:
                data = await resp.json()
                self.proxies = [f"http://{p}" for p in data["proxies"]]
                logger.info(f"Loaded {len(self.proxies)} proxies")
    
    def get_next(self) -> Optional[str]:
        if not self.proxies:
            return None
        proxy = self.proxies[self.index % len(self.proxies)]
        self.index += 1
        return proxy

# --- Scraper Core ---

class Scraper:
    def __init__(self, config: Config):
        self.config = config
        self.db = Database(config.db_dsn)
        self.proxies = ProxyRotator(config.proxy_api)
        self.semaphore = asyncio.Semaphore(config.max_concurrency)
        self._shutdown = asyncio.Event()
        
        # Signal handling
        for sig in (signal.SIGINT, signal.SIGTERM):
            asyncio.get_event_loop().add_signal_handler(sig, self._signal_handler)
    
    def _signal_handler(self):
        logger.warning("Shutdown signal received")
        self._shutdown.set()
    
    @asynccontextmanager
    async def session(self) -> AsyncIterator[aiohttp.ClientSession]:
        timeout = aiohttp.ClientTimeout(total=self.config.request_timeout)
        connector = aiohttp.TCPConnector(
            limit=100,
            limit_per_host=10,
            enable_cleanup_closed=True,
            force_close=True,
        )
        async with aiohttp.ClientSession(
            timeout=timeout,
            connector=connector,
            headers={
                "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
                "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
                "Accept-Language": "en-US,en;q=0.5",
                "Accept-Encoding": "gzip, deflate, br",
                "DNT": "1",
                "Connection": "keep-alive",
            }
        ) as session:
            yield session
    
    @retry(
        retry=retry_if_exception_type((aiohttp.ClientError, asyncio.TimeoutError)),
        stop=stop_after_attempt(3),
        wait=wait_exponential_jitter(initial=1, max=10),
        before_sleep=before_sleep_log(logger, logging.WARNING),
        reraise=True
    )
    async def fetch(self, session: aiohttp.ClientSession, url: str) -> str:
        proxy = self.proxies.get_next()
        async with self.semaphore:
            if self._shutdown.is_set():
                raise asyncio.CancelledError("Shutdown in progress")
            
            async with session.get(url, proxy=proxy) as response:
                response.raise_for_status()
                return await response.text()
    
    def parse(self, html: str, url: str) -> Optional[Product]:
        soup = BeautifulSoup(html, "lxml")
        
        name_tag = soup.select_one("h1.product-title")
        price_tag = soup.select_one("span.price")
        stock_tag = soup.select_one("span.stock-status")
        
        if not name_tag or not price_tag:
            return None
        
        try:
            price_text = price_tag.get_text(strip=True).replace("$", "").replace(",", "")
            return Product(
                name=name_tag.get_text(strip=True),
                price=float(price_text),
                url=url,
                in_stock="out" not in (stock_tag.get_text(strip=True).lower() if stock_tag else "")
            )
        except (ValueError, Exception) as e:
            logger.error(f"Parse error for {url}: {e}")
            return None
    
    async def process_url(self, session: aiohttp.ClientSession, url: str):
        try:
            html = await self.fetch(session, url)
            product = self.parse(html, url)
            if product:
                await self.db.insert_product(product)
                logger.info(f"Inserted: {product.name} @ ${product.price}")
        except Exception as e:
            logger.error(f"Failed {url}: {e}")
    
    async def run(self, urls: list[str]):
        await self.db.connect()
        await self.proxies.refresh()
        
        async with self.session() as session:
            tasks = [self.process_url(session, url) for url in urls]
            await asyncio.gather(*tasks, return_exceptions=True)
        
        await self.db.close()
        logger.info("Scraper finished")

# --- Entry Point ---

if __name__ == "__main__":
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s"
    )
    
    urls = [f"https://example.com/products/{i}" for i in range(1, 101)]
    scraper = Scraper(Config())
    asyncio.run(scraper.run(urls))
```

---

This architecture provides **fault tolerance**, **observability**, **scalability**, and **legal safety rails** for production scraping operations.
