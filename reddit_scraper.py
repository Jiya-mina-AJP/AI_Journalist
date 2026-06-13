import asyncio
import os
from datetime import datetime, timedelta
from typing import List

from dotenv import load_dotenv
from langchain_google_genai import ChatGoogleGenerativeAI
from langchain_mcp_adapters.tools import load_mcp_tools
from langgraph.prebuilt import create_react_agent
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from tenacity import retry, retry_if_exception_type, stop_after_attempt, wait_exponential

load_dotenv()

TWO_WEEKS_AGO = (datetime.today() - timedelta(days=14)).strftime("%Y-%m-%d")


class MCPOverloadedError(Exception):
    """Raised when the Apify MCP server reports an overload."""
    pass


@retry(
    stop=stop_after_attempt(3),
    wait=wait_exponential(multiplier=1, min=10, max=30),
    retry=retry_if_exception_type(MCPOverloadedError),
    reraise=True,
)
async def _process_topic(agent, topic: str) -> str:
    """Run the Apify Reddit scraper actor for a single topic via the React agent."""
    prompt = f"""You are a Reddit analysis expert. Use the Apify 'apify/reddit-scraper' actor \
to find and analyze Reddit discussions about '{topic}'.

Run the actor with these parameters:
- searches: ["{topic}"]
- searchType: "posts"
- maxItems: 5
- sort: "new"

After getting the results, provide a comprehensive summary including:
- Main discussion points from the posts and comments
- Key opinions and sentiments expressed
- Any notable trends or patterns
- 1-2 interesting quotes from comments (without mentioning usernames)
- Overall sentiment: positive, neutral, or negative

Only include posts from {TWO_WEEKS_AGO} onwards. Skip older posts.
Return a clean summary paragraph ready to be read as a news broadcast."""

    try:
        response = await agent.ainvoke({"messages": [{"role": "user", "content": prompt}]})
        return response["messages"][-1].content
    except Exception as e:
        if "Overloaded" in str(e):
            raise MCPOverloadedError("Apify service overloaded")
        raise


async def scrape_reddit_topics(topics: List[str]) -> dict:
    """
    Open one Apify MCP session, then process each topic sequentially.
    Returns: {"reddit_analysis": {topic: summary_str}}
    """
    apify_token = os.getenv("APIFY_TOKEN")
    if not apify_token:
        raise ValueError(
            "APIFY_TOKEN environment variable is missing or empty. "
            "Add it to your .env file to enable Reddit scraping."
        )

    gemini_key = os.getenv("GEMINI_API_KEY")
    if not gemini_key:
        raise ValueError("GEMINI_API_KEY environment variable is missing.")

    model = ChatGoogleGenerativeAI(
        model="gemini-3.1-flash-lite",
        google_api_key=gemini_key,
        temperature=0.3,
    )

    import sys
    npx_cmd = "npx.cmd" if sys.platform == "win32" else "npx"
    server_params = StdioServerParameters(
        command=npx_cmd,
        args=["-y", "@apify/actors-mcp-server", "--actors", "apify/reddit-scraper"],
        env={**os.environ, "APIFY_TOKEN": apify_token},
    )

    async with stdio_client(server_params) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()
            tools = await load_mcp_tools(session)
            agent = create_react_agent(model, tools)

            reddit_results = {}
            for topic in topics:
                try:
                    summary = await _process_topic(agent, topic)
                    reddit_results[topic] = summary
                except Exception as e:
                    reddit_results[topic] = f"Error analysing Reddit for '{topic}': {str(e)}"
                await asyncio.sleep(2)

            return {"reddit_analysis": reddit_results}
