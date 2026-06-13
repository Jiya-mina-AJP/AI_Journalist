import asyncio
import os
import urllib.parse
import xml.etree.ElementTree as ET
from typing import Dict, List

import requests
from tenacity import AsyncRetrying, stop_after_attempt, wait_exponential

from utils import summarize_with_gemini_news_script

GOOGLE_NEWS_RSS = "https://news.google.com/rss/search?q={query}"
HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/120.0.0.0 Safari/537.36"
    )
}


class NewsScraper:

    async def _fetch_feed(self, url: str) -> requests.Response:
        """Fetch a Google News RSS URL with up to 3 retries on failure."""
        async for attempt in AsyncRetrying(
            stop=stop_after_attempt(3),
            wait=wait_exponential(multiplier=1, min=2, max=10),
            reraise=True,
        ):
            with attempt:
                loop = asyncio.get_running_loop()
                response = await loop.run_in_executor(
                    None,
                    lambda u=url: requests.get(u, headers=HEADERS, timeout=10),
                )
                response.raise_for_status()
        return response  # type: ignore[return-value]

    async def scrape_news(self, topics: List[str]) -> Dict[str, str]:
        """
        For each topic, fetch Google News RSS headlines and summarise them
        into a broadcast-ready script using Gemini.
        """
        results = {}

        for topic in topics:
            try:
                url = GOOGLE_NEWS_RSS.format(query=urllib.parse.quote(topic))
                response = await self._fetch_feed(url)

                try:
                    root = ET.fromstring(response.content)
                except ET.ParseError:
                    results[topic] = (
                        f"The news feed for '{topic}' returned an unreadable response "
                        f"(possibly rate-limited). Try again in a moment."
                    )
                    continue

                headlines = [
                    item.find("title").text
                    for item in root.findall(".//item")[:10]
                    if item.find("title") is not None and item.find("title").text
                ]

                if not headlines:
                    results[topic] = f"No headlines found for topic: {topic}"
                    continue

                headlines_text = "\n".join(headlines)
                loop = asyncio.get_running_loop()
                summary = await loop.run_in_executor(
                    None,
                    lambda ht=headlines_text: summarize_with_gemini_news_script(
                        api_key=os.getenv("GEMINI_API_KEY"),
                        headlines=ht,
                    )
                )
                results[topic] = summary

            except Exception as e:
                results[topic] = f"Error fetching news for '{topic}': {str(e)}"

            await asyncio.sleep(1)

        return {"news_analysis": results}
