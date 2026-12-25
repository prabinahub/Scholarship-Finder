import scrapy


class ScholarshipItem(scrapy.Item):
    """One scraped notice. Every spider fills these same boxes,
    so the pipeline can treat KU, UGC and TU notices the same way."""

    title = scrapy.Field()           # English title (Nepali words already removed)
    provider_name = scrapy.Field()   # who offers it, e.g. "Kathmandu University"
    source_name = scrapy.Field()     # which site it came from: "ku", "ugc", "tu"
    source_url = scrapy.Field()      # address of the notice page; students are sent here to read and apply
    published_on = scrapy.Field()    # date the notice was published, or None if unknown
    summary = scrapy.Field()         # a short piece of text from the page, if the page has any
    attachment_url = scrapy.Field()  # a form or PDF link found on the page, if any
    