import os
from contextlib import asynccontextmanager
from pathlib import Path

from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException
from fastapi.responses import Response

from models import NewsRequest
from utils import generate_broadcast_news_async, text_to_audio_elevenlabs_sdk, tts_to_audio
from news_scraper import NewsScraper
from reddit_scraper import scrape_reddit_topics

load_dotenv()


@asynccontextmanager
async def lifespan(app: FastAPI):
    required = ["GEMINI_API_KEY", "APIFY_TOKEN"]
    missing = [k for k in required if not os.getenv(k)]
    if missing:
        raise RuntimeError(
            f"[Startup] Missing required environment variables: {missing}. "
            f"Add them to your .env file and restart the server."
        )
    print("[Startup] All required env vars present. AI Journalist backend is ready.")
    yield
    print("[Shutdown] Backend stopping.")


app = FastAPI(
    title="AI Journalist API",
    description="Generates audio news summaries from Google News and Reddit.",
    version="1.0.0",
    lifespan=lifespan,
)


@app.get("/health")
def health():
    return {"status": "ok", "version": "1.0.0"}


@app.post("/generate-news-audio")
async def generate_news_audio(request: NewsRequest):
    """
    Scrape news/Reddit for the given topics, generate a broadcast script with Gemini,
    and return it as an MP3 audio file.
    """
    try:
        results = {}

        if request.source_type in ["news", "both"]:
            news_scraper = NewsScraper()
            results["news"] = await news_scraper.scrape_news(request.topics)

        if request.source_type in ["reddit", "both"]:
            results["reddit"] = await scrape_reddit_topics(request.topics)

        news_data = results.get("news", {})
        reddit_data = results.get("reddit", {})

        news_summary = await generate_broadcast_news_async(
            api_key=os.getenv("GEMINI_API_KEY"),
            news_data=news_data,
            reddit_data=reddit_data,
            topics=request.topics
        )

        # TTS: ElevenLabs first, gTTS as automatic fallback
        audio_path = None
        try:
            audio_path = text_to_audio_elevenlabs_sdk(
                text=news_summary,
                voice_id="JBFqnCBsd6RMkjVDRZzb",
                model_id="eleven_multilingual_v2",
                output_format="mp3_44100_128",
                output_dir="audio"
            )
        except Exception as eleven_err:
            err_str = str(eleven_err)
            if "quota_exceeded" in err_str or "credits" in err_str:
                print("[ElevenLabs] Monthly quota exhausted — falling back to gTTS (free Google TTS).")
            else:
                print(f"[ElevenLabs] Failed: {eleven_err}. Falling back to gTTS...")
            try:
                audio_path = tts_to_audio(text=news_summary, language="en")
            except Exception as gtts_err:
                raise HTTPException(
                    status_code=500,
                    detail=f"Both TTS engines failed. ElevenLabs: {eleven_err} | gTTS: {gtts_err}"
                )

        if not audio_path or not Path(audio_path).exists():
            raise HTTPException(status_code=500, detail="Audio file was not created.")

        with open(audio_path, "rb") as f:
            audio_bytes = f.read()

        return Response(
            content=audio_bytes,
            media_type="audio/mpeg",
            headers={"Content-Disposition": "attachment; filename=news-summary.mp3"}
        )

    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


if __name__ == "__main__":
    import uvicorn
    uvicorn.run("backend:app", host="0.0.0.0", port=1234, reload=True)
