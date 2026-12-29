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

# Section name on the page -> news feed address
FEEDS = {
    "India (TOI)": "https://timesofindia.indiatimes.com/rssfeedstopstories.cms",
    "World (BBC)": "https://feeds.bbci.co.uk/news/world/rss.xml",
    "Business (BBC)": "https://feeds.bbci.co.uk/news/business/rss.xml",
    "Markets (Economic Times)": "https://economictimes.indiatimes.com/markets/rssfeeds/1977021501.cms",
}

MODEL = "llama3.2"            # the AI model installed in Ollama
NEWS_PER_SECTION = 5          # how many news items to show in each section
HEADLINES_TO_TRY = 20         # extra headlines, in case some cannot be read
SHORTEST_ARTICLE = 800        # fewer letters than this = not a full article

# ---------- Fixed values ----------

OLLAMA_URL = "http://localhost:11434/api/generate"
BROWSER_HEADERS = {"User-Agent": "Mozilla/5.0"}   # some sites block scripts without this
OUTPUT_FILE = pathlib.Path(__file__).with_name("today.html")


# ---------- Step 1: get headlines ----------

def get_headlines(feed_url):
    """Return the latest headlines from one news feed."""
    response = requests.get(feed_url, headers=BROWSER_HEADERS, timeout=30)
    response.raise_for_status()   # stop here if the site returned an error
    feed = feedparser.parse(response.content)
    return feed.entries[:HEADLINES_TO_TRY]


# ---------- Step 2: read the article ----------

def read_article(article_url):
    """Return the text of one article, or "" if it cannot be read."""
    try:
        response = requests.get(article_url, headers=BROWSER_HEADERS, timeout=30)
        response.raise_for_status()
    except requests.RequestException as error:
        print(f"  Could not open the page: {error}")
        return ""

    text = trafilatura.extract(response.text, include_comments=False)
    return text or ""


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
        f"Details: {article}"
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
            "num_ctx": 16384,     # how much text the AI can read at once
        },
    }
    response = requests.post(OLLAMA_URL, json=request_body, timeout=900)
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
    # html.escape stops text from a website being treated as code
    summary = "<br>".join(html.escape(line) for line in lines)
    return (
        f"<li><h3>{html.escape(topic)}</h3>"
        f"<p>{summary}<br>"
        f"<a href='{html.escape(link)}'>Read more</a></p></li>"
    )


def headline_to_html(headline, link):
    """Show only the headline when the article cannot be read."""
    # unescape first, so "&amp;" shows as "&"
    title = html.escape(html.unescape(headline))
    return (
        f"<li><h3>{title}</h3>"
        f"<p>Full article could not be read.<br>"
        f"<a href='{html.escape(link)}'>Read more</a></p></li>"
    )


def save_page(page, finished):
    """Write everything collected so far into today.html."""
    if finished:
        refresh = ""
        status = "All news is ready."
    else:
        refresh = "<meta http-equiv='refresh' content='15'>"   # reload every 15 seconds
        status = "Still reading. More news is coming..."

    content = refresh + "\n".join(page) + f"<p><i>{status}</i></p>"
    OUTPUT_FILE.write_text(content, encoding="utf-8")


# ---------- Putting it together ----------

def add_section(page, section_name, feed_url):
    """Add one section, saving the page after every news item."""
    print("Reading", section_name)
    page.append(f"<h2>{section_name}</h2><ul>")
    count = 0

    try:
        for item in get_headlines(feed_url):
            article = read_article(item.link)
            print(f"  {len(article)} letters: {item.title}")

            if len(article) < SHORTEST_ARTICLE:
                page.append(headline_to_html(item.title, item.link))
                save_page(page, finished=False)
                continue          # no AI summary, go to the next headline

            topic, lines = summarise(item.title, article)
            page.append(news_to_html(topic, lines, item.link))
            save_page(page, finished=False)

            count += 1
            if count == NEWS_PER_SECTION:
                break

    except Exception as error:    # one broken site should not stop the others
        page.append(f"<li>Could not load: {html.escape(str(error))}</li>")

    page.append("</ul>")


def main():
    today = datetime.date.today().isoformat()
    page = [
        "<meta charset='utf-8'>"
        "<body style='max-width:700px;margin:auto;font:18px sans-serif'>"
        f"<h1>News {today}</h1>"
    ]

    # Open the page first, so news appears as soon as it is ready
    save_page(page, finished=False)
    webbrowser.open(OUTPUT_FILE.resolve().as_uri())

    for section_name, feed_url in FEEDS.items():
        add_section(page, section_name, feed_url)

    save_page(page, finished=True)


if __name__ == "__main__":
    main()
