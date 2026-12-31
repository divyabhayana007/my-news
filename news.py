"""
My daily news in very simple English.

How it works:
1. Get the latest headlines from each news site.
2. Open each article and read its full text.
3. Ask the local AI (Ollama) to pick the key points.
4. Add them to today.html, which is open in your browser.
"""

import datetime
import html
import json
import pathlib
import webbrowser

import feedparser
import requests
import trafilatura

# ---------- Settings you can change ----------

# Section name on the page -> list of backup news feeds for that topic
FEEDS = {
    "India": [
        "https://feeds.bbci.co.uk/news/world/asia/india/rss.xml",
        "https://www.thehindu.com/news/national/feeder/default.rss",
        "https://indianexpress.com/section/india/feed/",
        "https://timesofindia.indiatimes.com/rssfeedstopstories.cms",
    ],
    "UK": [
        "https://feeds.bbci.co.uk/news/uk/rss.xml",
        "https://www.theguardian.com/uk-news/rss",
    ],
    "Finance": [
        "https://feeds.bbci.co.uk/news/business/rss.xml",
        "https://economictimes.indiatimes.com/markets/rssfeeds/1977021501.cms",
        "https://www.theguardian.com/uk/business/rss",
        "https://www.livemint.com/rss/markets",
    ],
}

MODEL = "llama3.2"            # the AI model installed in Ollama
NEWS_PER_SECTION = 10         # at least 10 news items per topic
HEADLINES_TO_TRY = 40         # extra headlines, in case some cannot be read
SHORTEST_ARTICLE = 400        # fewer letters than this = skip it

# ---------- Fixed values ----------

OLLAMA_URL = "http://localhost:11434/api/generate"
BROWSER_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/124.0.0.0 Safari/537.36"
    ),
    "Accept-Language": "en-US,en;q=0.9",
}
OUTPUT_FILE = pathlib.Path(__file__).with_name("today.html")


# ---------- Step 1: get headlines ----------

def get_headlines(feed_urls):
    """Return latest headlines mixed evenly across all feeds for a topic."""
    feed_lists = []
    for url in feed_urls:
        try:
            response = requests.get(url, headers=BROWSER_HEADERS, timeout=20)
            response.raise_for_status()
            feed = feedparser.parse(response.content)
            feed_lists.append(feed.entries)
        except Exception as error:
            print(f"  Could not load feed {url}: {error}")

    # Pick 1st from each site, then 2nd from each site, etc.
    mixed = []
    max_len = max((len(entries) for entries in feed_lists), default=0)
    for i in range(max_len):
        for entries in feed_lists:
            if i < len(entries):
                mixed.append(entries[i])
                if len(mixed) >= HEADLINES_TO_TRY:
                    return mixed
    return mixed


# ---------- Step 2: read the article ----------

def read_article(article_url):
    """Return the text of one article, or "" if it cannot be read."""
    try:
        response = requests.get(article_url, headers=BROWSER_HEADERS, timeout=20)
        response.raise_for_status()
    except requests.RequestException as error:
        print(f"  Could not open the page: {error}")
        return ""

    text = trafilatura.extract(
        response.text,
        include_comments=False,
        favor_recall=True,
    )
    return (text or "").strip()


# ---------- Step 3: ask the AI ----------

def build_prompt(headline, article):
    """Write the instructions we send to the AI."""
    return (
        "Read the whole article in Details. "
        "Pick only the most important points about the Headline: "
        "what happened, who, where, when, why and what comes next. "
        "Skip ads, old background and repeats. "
        "Write them in very simple English, as if to a 10 year old. "
        "Use only facts written in Details. Do not add anything you know yourself. "
        'Reply in JSON with two keys: "topic" (2 to 4 simple words) '
        'and "lines" (a list of 7 to 10 short sentences).\n\n'
        f"Headline: {headline}\n"
        f"Details: {article[:6000]}"
    )


def summarise(headline, article):
    """Return a short topic and a list of simple sentences."""
    request_body = {
        "model": MODEL,
        "prompt": build_prompt(headline, article),
        "stream": False,          # send the answer in one piece
        "format": "json",         # make the AI answer in JSON
        "options": {
            "temperature": 0,     # less creative, sticks to the facts
            "num_ctx": 4096,      # faster and uses less RAM on GitHub Actions
        },
    }
    response = requests.post(OLLAMA_URL, json=request_body, timeout=300)
    response.raise_for_status()
    answer = json.loads(response.json()["response"])

    topic = str(answer.get("topic") or headline)
    lines = answer.get("lines")
    if not isinstance(lines, list) or not lines:
        lines = [headline]        # the AI gave a bad answer, show the headline

    return topic, [str(line) for line in lines]


# ---------- Step 4: build the web page ----------

def news_to_html(topic, lines, link):
    """Turn one news item into HTML."""
    summary = "<br>".join(html.escape(line) for line in lines)
    return (
        f"<li><h3>{html.escape(topic)}</h3>"
        f"<p>{summary}<br>"
        f"<a href='{html.escape(link)}' target='_blank'>Read more</a></p></li>"
    )


def save_page(page, finished):
    """Write everything collected so far into today.html."""
    if finished:
        refresh = ""
        status = "All news is ready."
    else:
        refresh = "<meta http-equiv='refresh' content='15'>"
        status = "Still reading. More news is coming..."

    content = refresh + "\n".join(page) + f"<p><i>{status}</i></p>"
    OUTPUT_FILE.write_text(content, encoding="utf-8")


# ---------- Putting it together ----------

def add_section(page, section_name, feed_urls):
    """Add one section, saving the page after every news item."""
    print("Reading", section_name)
    page.append(f"<h2>{html.escape(section_name)}</h2><ul>")
    count = 0
    seen_links = set()

    for item in get_headlines(feed_urls):
        link = getattr(item, "link", "")
        title = getattr(item, "title", "")
        if not link or link in seen_links:
            continue
        seen_links.add(link)

        article = read_article(link)
        print(f"  {len(article)} letters: {title}")

        # Skip short/unreadable pages silently instead of printing bare headings
        if len(article) < SHORTEST_ARTICLE:
            continue

        try:
            topic, lines = summarise(title, article)
        except Exception as error:
            print(f"  Could not summarise '{title}': {error}")
            continue

        page.append(news_to_html(topic, lines, link))
        save_page(page, finished=False)

        count += 1
        if count == NEWS_PER_SECTION:
            break

    page.append("</ul>")


def main():
    today = datetime.date.today().isoformat()
    page = [
        "<meta charset='utf-8'>"
        "<body style='max-width:700px;margin:auto;font:18px sans-serif'>"
        f"<h1>News {today}</h1>"
    ]

    save_page(page, finished=False)
    webbrowser.open(OUTPUT_FILE.resolve().as_uri())

    for section_name, feed_urls in FEEDS.items():
        add_section(page, section_name, feed_urls)

    save_page(page, finished=True)


if __name__ == "__main__":
    main()
