import json
import urllib.parse
import xml.etree.ElementTree as ET

import requests
from mcp.server.fastmcp import FastMCP

mcp = FastMCP("NewsScraperServer")


@mcp.tool()
def search_google_news(query: str) -> str:
    """
    Fetch the latest headlines from Google News for a given topic.
    Returns up to 10 articles with title, link, publication date, and source.
    """
    try:
        encoded_query = urllib.parse.quote(query)
        url = f"https://news.google.com/rss/search?q={encoded_query}"
        headers = {
            "User-Agent": (
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/120.0.0.0 Safari/537.36"
            )
        }
        resp = requests.get(url, headers=headers, timeout=10)
        resp.raise_for_status()

        root = ET.fromstring(resp.content)
        articles = []
        for item in root.findall(".//item")[:10]:
            title_el = item.find("title")
            link_el = item.find("link")
            pub_date_el = item.find("pubDate")
            source_el = item.find("source")
            articles.append({
                "title": title_el.text if title_el is not None else "",
                "link": link_el.text if link_el is not None else "",
                "pub_date": pub_date_el.text if pub_date_el is not None else "",
                "source": source_el.text if source_el is not None else "",
            })

        return json.dumps(articles, indent=2)
    except Exception as e:
        return f"Error fetching Google News: {str(e)}"


if __name__ == "__main__":
    mcp.run()
