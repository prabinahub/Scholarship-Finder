from datetime import date

import scrapy

from scholarship_scraper.items import ScholarshipItem
from scholarship_scraper.cleaning import (
    to_english, has_english, is_scholarship_call, parse_date,
    remove_trailing_date, shorten, tidy_summary)

# Every KU notice page has an address like  https://ku.edu.np/news-app/<words-of-the-title>
NOTICE_PREFIX = "https://ku.edu.np/news-app/"

# We only open a notice if its address OR its title on the list page contains one of these.
SCHOLARSHIP_WORDS = ("scholarship", "fellowship", "stipend", "financial support")


class KuSpider(scrapy.Spider):
    """Reads scholarship notices from Kathmandu University (ku.edu.np).

    Stage 1  parse()         opens the notice LIST pages (10 per page, newest first) and picks
                             out the notices that look like scholarships.
    Stage 2  parse_notice()  opens each picked notice and reads title, date, link and summary.

    Run:  scrapy crawl ku -a pages=20 -a max_age_days=400 -O ku.json
      pages=20          read the newest 20 list pages (= 200 notices)
      max_age_days=400  skip notices published more than 400 days ago (they are expired)"""

    name = "ku"
    allowed_domains = ["ku.edu.np"]

    def __init__(self, pages=10, max_age_days=400, query="?search_keyword=scholarship", *args, **kwargs):
        super().__init__(*args, **kwargs)
        pages = int(pages)                       # values given with -a arrive as text
        self.max_age_days = int(max_age_days)
        # 'query' is an optional ending added to every list address, e.g.  ?show_on_home=0
        self.start_urls = [f"https://ku.edu.np/news-app{query}"] + [
            f"https://ku.edu.np/news-app/{n * 10}{query}" for n in range(1, pages)]

    def parse(self, response):
        """Stage 1: called for every LIST page."""
        notices = {}    # notice address -> words to test (address words + the link texts shown on the page)
        for link in response.css("a"):
            href = link.attrib.get("href")
            if not href:
                continue
            url = response.urljoin(href).split("?")[0]       # full address, without ?search_...
            if not url.startswith(NOTICE_PREFIX):
                continue
            slug = url[len(NOTICE_PREFIX):].strip("/")        # the words part of the address
            # skip page-number links (/news-app/10) and links with extra path parts
            if not slug or slug.isdigit() or "/" in slug:
                continue
            link_text = " ".join(link.xpath("string(.)").get("").split())
            words = notices.get(url, slug.replace("-", " "))  # the same notice is linked several times
            notices[url] = f"{words} {link_text}"

        opened = 0
        for url, words in notices.items():
            if any(w in words.lower() for w in SCHOLARSHIP_WORDS):
                opened += 1
                yield response.follow(url, callback=self.parse_notice)
        # Tells us at once whether discovery works. Expect about 10 notice links per page.
        self.logger.info("LIST %s -> %d notice links, %d look like scholarships", response.url, len(notices), opened)

    def parse_notice(self, response):
        """Stage 2: called for every NOTICE page. Yields one ScholarshipItem, or nothing if skipped."""

        # ---- title: the first <h3 class="theme-color"> on the page ----
        title_parts = response.xpath("(//h3[contains(@class,'theme-color')])[1]//text()").getall()
        raw_title = remove_trailing_date(" ".join(" ".join(title_parts).split()))

        # ---- skip anything that is not a scholarship call a student could apply for ----
        if not raw_title or not has_english(raw_title) or not is_scholarship_call(raw_title):
            self.logger.info("SKIPPED (not a scholarship call): %s", raw_title)
            return

        title = to_english(raw_title)

        # ---- published date: "Published Date: 2026-07-15, Wednesday" ----
        published_text = " ".join(response.css("p.theme-color ::text").getall())
        published_on = parse_date(published_text)

        # ---- skip old notices (their deadline has certainly passed) ----
        # If the date is unknown (None) we keep the notice and let the admin decide.
        if published_on and (date.today() - published_on).days > self.max_age_days:
            self.logger.info("SKIPPED (older than %d days): %s", self.max_age_days, title)
            return

        # ---- the school that published it, e.g. "School of Science" ----
        published_by = self.labelled(response, "Published By:")

        # ---- short summary from the body paragraphs, English only ----
        body_text = " ".join(response.css("div.col-lg-8 div.mb-2 p ::text").getall())
        body_text = tidy_summary(to_english(" ".join(body_text.split())))
        if body_text.startswith(title):                  # the body often repeats the title; cut that off
            body_text = body_text[len(title):].strip()
        summary = f"Published by {published_by}. {body_text}".strip() if published_by else body_text

        # ---- a form or attachment link (real web links only, never mailto:) ----
        body_links = [response.urljoin(h) for h in response.css("div.col-lg-8 div.mb-2 a::attr(href)").getall()]
        body_links = [u for u in body_links if u.startswith(("http://", "https://"))]
        image_link = response.xpath("//div[contains(@class,'col-lg-8')]/a/@href").get()
        link = body_links[0] if body_links else (response.urljoin(image_link) if image_link else None)

        yield ScholarshipItem(
            title=title,
            provider_name="Kathmandu University",
            source_name="ku",
            source_url=response.url.split("?")[0],
            published_on=published_on,
            summary=shorten(summary, 400),
            attachment_url=link,
        )

    def labelled(self, response, label):
        """Find the line that starts with a label such as 'Published By:' and return the text after it."""
        text = response.xpath(
            f"normalize-space(//div[contains(@class,'mb-2')][starts-with(normalize-space(.), '{label}')])"
        ).get()
        return text.replace(label, "", 1).strip() if text else ""
    