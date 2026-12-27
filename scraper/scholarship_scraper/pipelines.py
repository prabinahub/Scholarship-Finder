import logging
import re
import sys
from pathlib import Path

from .cleaning import shorten

# The website code lives two folders above this file (D:\scholarship-finder).
# Adding that folder to Python's search path lets us import `app.models` from here.
ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

# Read DATABASE_URL and SECRET_KEY from the same .env file the website uses.
try:
    from dotenv import load_dotenv
    load_dotenv(ROOT / ".env")
except ImportError:
    pass

log = logging.getLogger(__name__)


def title_key(text):
    """'Scholarship Form (2026)!' and 'scholarship form 2026' give the same key: only letters and digits, lowercase."""
    return re.sub(r"[^a-z0-9]", "", (text or "").lower())


class SaveToDatabasePipeline:
    """Saves every scraped item into the website's database as a PENDING scholarship.

    Turn it off for a test run with:  scrapy crawl ku -s SAVE_TO_DB=0 ...
    """

    def __init__(self, enabled):
        self.enabled = enabled
        self.counts = {"saved": 0, "already_saved": 0, "possible_duplicates": 0, "errors": 0}

    @classmethod
    def from_crawler(cls, crawler):
        # reads the SAVE_TO_DB setting (default: on)
        return cls(crawler.settings.getbool("SAVE_TO_DB", True))

    def open_spider(self, spider=None):
        """Runs once when the crawl starts: connect to the website's database."""
        if not self.enabled:
            return
        from app import create_app
        from app.models import db, Scholarship, Provider, User, Notification
        self.db, self.Scholarship, self.Provider = db, Scholarship, Provider
        self.User, self.Notification = User, Notification
        self.app = create_app()          # same factory the website uses, so it reads the same DATABASE_URL

    def process_item(self, item, spider=None):
        """Runs once for every scraped item."""
        if not self.enabled:
            return item
        try:
            with self.app.app_context():     # Flask-SQLAlchemy only works inside an app context
                self.save(item)
        except Exception:
            self.db.session.rollback()
            self.counts["errors"] += 1
            log.exception("Could not save: %s", item.get("title"))
        return item

    def close_spider(self, spider=None):
        """Runs once at the end: print a summary, and tell the admins if there is something new to review."""
        if not self.enabled:
            return
        log.info("DATABASE SUMMARY: %s", self.counts)

        saved = self.counts["saved"]
        if saved:
            try:
                with self.app.app_context():
                    for admin in self.User.query.filter_by(role="admin"):
                        self.db.session.add(self.Notification(
                            user_id=admin.id,
                            message=f"{saved} new scholarship{'' if saved == 1 else 's'} scraped and waiting for review",
                            link="/admin/review"))
                    self.db.session.commit()
            except Exception:
                self.db.session.rollback()
                log.exception("Could not create the admin notification")

    # ------------------------------------------------------------------
    def save(self, item):
        db, Scholarship = self.db, self.Scholarship

        # 1. Already saved from this exact notice page? Then do nothing (we never overwrite admin edits).
        source_url = item.get("source_url")
        if Scholarship.query.filter_by(source_url=source_url).first():
            self.counts["already_saved"] += 1
            return

        # 2. Same title as an existing scholarship (from another page)? Remember it as a possible duplicate.
        title = shorten(item["title"], 200)                 # the column holds 200 characters
        key = title_key(title)
        same = next((row for row in Scholarship.query.with_entities(Scholarship.id, Scholarship.title)
                     if title_key(row.title) == key), None)

        # 3. Find or create the provider (the college or university that published the notice).
        provider = self.get_provider(item.get("provider_name") or "Unknown source")

        # 4. The official link. The column holds 300 characters; a cut-off link would be broken, so leave it empty instead.
        link = item.get("attachment_url")
        if link and len(link) > 300:
            link = None

        published = item.get("published_on")
        description = ((f"Notice published on {published}. " if published else "") + (item.get("summary") or "")).strip()

        db.session.add(Scholarship(
            provider_id=provider.id,
            title=title,
            description=description,
            official_url=link,
            source_url=source_url,
            status="pending",                               # the admin must verify before students see it
            duplicate_of_id=same.id if same else None,
        ))
        db.session.commit()
        self.counts["saved"] += 1
        if same:
            self.counts["possible_duplicates"] += 1

    def get_provider(self, name):
        provider = self.Provider.query.filter_by(name=name).first()
        if not provider:
            provider = self.Provider(name=name, type="university")   # 'type' must be one of the values your table allows
            self.db.session.add(provider)
            self.db.session.flush()                                  # gives the new row an id without finishing the transaction
        return provider
    