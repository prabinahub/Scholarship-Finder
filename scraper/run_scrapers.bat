@echo off
rem Runs every scraper and saves new notices into the database as PENDING scholarships.
rem Needs XAMPP MySQL running. The log is appended to scraper.log in this folder.
cd /d D:\scholarship-finder\scraper
D:\scholarship-finder\venv\Scripts\python.exe -m scrapy crawl ku >> scraper.log 2>&1
rem When the UGC spider exists, add one more line here: ... -m scrapy crawl ugc >> scraper.log 2>&1
