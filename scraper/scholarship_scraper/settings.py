# Settings for the scholarship scraper.
# Scrapy reads this file every time a spider runs.

BOT_NAME = "scholarship_scraper"
SPIDER_MODULES = ["scholarship_scraper.spiders"]      # the folder where Scrapy looks for spiders
NEWSPIDER_MODULE = "scholarship_scraper.spiders"

# Tell websites honestly who is visiting. A named bot is easier for a site owner to trust than a disguise.
USER_AGENT = "ScholarshipFinderBot/1.0 (student project, Kathmandu University ITEX 499)"

# Read the site's robots.txt and obey it. Never switch this off for a real website.
ROBOTSTXT_OBEY = True

# Wait 2 seconds between requests and ask for one page at a time, so we never overload a site.
DOWNLOAD_DELAY = 2
CONCURRENT_REQUESTS_PER_DOMAIN = 1

# AutoThrottle slows us down further if the site answers slowly.
AUTOTHROTTLE_ENABLED = True
AUTOTHROTTLE_START_DELAY = 2
AUTOTHROTTLE_MAX_DELAY = 10

# If a page fails, try again twice and then give up.
RETRY_TIMES = 2

# Save output files as UTF-8, so any language is written correctly.
FEED_EXPORT_ENCODING = "utf-8"

MEMUSAGE_ENABLED = False
ITEM_PIPELINES = {"scholarship_scraper.pipelines.SaveToDatabasePipeline": 300}
