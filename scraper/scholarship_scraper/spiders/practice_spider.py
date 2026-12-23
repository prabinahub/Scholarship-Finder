import scrapy


class PracticeSpider(scrapy.Spider):
    """A learning spider. It reads quotes from a practice website and prints them.
    The real scholarship spiders will have exactly this shape."""

    # The spider's name. We start it with:  scrapy crawl practice
    name = "practice"

    # Safety fence: Scrapy will not follow links that leave this domain.
    allowed_domains = ["quotes.toscrape.com"]

    # The first page(s) the spider opens.
    start_urls = ["https://quotes.toscrape.com/"]

    def parse(self, response):
        """Scrapy calls this once for every page it downloads.
        'response' is the page: we ask it for pieces using CSS selectors,
        the same selectors used to style web pages."""

        # Every quote on the page sits inside <div class="quote">.
        for quote in response.css("div.quote"):
            # 'yield' hands one finished record (an item) to Scrapy.
            # ::text means "the words inside the tag", .get() takes the first match,
            # and .getall() takes every match as a list.
            yield {
                "text": quote.css("span.text::text").get(),
                "author": quote.css("small.author::text").get(),
                "tags": quote.css("div.tags a.tag::text").getall(),
            }

        # Pagination: find the "Next" button's link, and if there is one,
        # open that page and run this same parse() again.
        next_page = response.css("li.next a::attr(href)").get()
        if next_page is not None:
            yield response.follow(next_page, callback=self.parse)
            