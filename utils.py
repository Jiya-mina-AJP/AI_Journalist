import os
import re
from pathlib import Path
from datetime import datetime
from dotenv import load_dotenv

import requests
from langchain_google_genai import ChatGoogleGenerativeAI
from langchain_core.messages import SystemMessage, HumanMessage

try:
    from elevenlabs import ElevenLabs
    ELEVENLABS_AVAILABLE = True
except ImportError:
    ELEVENLABS_AVAILABLE = False

try:
    from gtts import gTTS
    GTTS_AVAILABLE = True
except ImportError:
    GTTS_AVAILABLE = False

load_dotenv()

GEMINI_MODEL = "gemini-3.1-flash-lite"


def _extract_text(content) -> str:
    """Extract plain text from a Gemini response that may be a string or a list of content blocks."""
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return "".join(
            block["text"]
            for block in content
            if isinstance(block, dict) and block.get("type") == "text"
        )
    return str(content)


def summarize_with_gemini_news_script(api_key: str, headlines: str) -> str:
    """Turn raw Google News RSS headlines into a TTS-ready broadcast script using Gemini."""
    system_prompt = (
        "You are my personal news editor and scriptwriter for a news podcast. "
        "Turn raw headlines into a clean, professional, TTS-friendly news script.\n\n"
        "Rules:\n"
        "- No special characters, emojis, markdown, or formatting symbols.\n"
        "- No preamble (e.g. 'Here is your summary').\n"
        "- Write in full spoken-language paragraphs.\n"
        "- Formal, broadcast-style tone.\n"
        "- Start immediately with the content.\n"
        "- Your output is read aloud directly — make it sound natural."
    )

    try:
        llm = ChatGoogleGenerativeAI(
            model=GEMINI_MODEL,
            google_api_key=api_key,
            temperature=0.4,
        )
        response = llm.invoke([
            SystemMessage(content=system_prompt),
            HumanMessage(content=headlines)
        ])
        return _extract_text(response.content)
    except Exception as e:
        err_str = str(e)
        if "RESOURCE_EXHAUSTED" in err_str or "429" in err_str:
            raise RuntimeError(
                "Gemini API quota exceeded. "
                "Get a fresh key at https://aistudio.google.com/apikey and update GEMINI_API_KEY in your .env file."
            )
        raise RuntimeError(f"Gemini summarization failed: {err_str}")


def generate_broadcast_news(api_key: str, news_data: dict, reddit_data: dict, topics: list) -> str:
    """Generate a final TTS-ready broadcast script combining news and Reddit data using Gemini."""
    system_prompt = (
        "You are broadcast_news_writer, a professional virtual news reporter. "
        "Generate natural, TTS-ready news reports using available sources.\n\n"
        "For each topic, structure based on available data:\n"
        "1. If news exists: 'According to official reports...' + summary\n"
        "2. If Reddit exists: 'Online discussions on Reddit reveal...' + summary\n"
        "3. If both exist: present news first, then Reddit reactions\n"
        "4. If neither: skip the topic\n\n"
        "Formatting rules:\n"
        "- Start directly with content, NO introductions\n"
        "- Keep audio length 60-120 seconds per topic\n"
        "- Use natural speech transitions\n"
        "- Incorporate 1-2 short Reddit quotes when available\n"
        "- Maintain neutral tone\n"
        "- End each topic with 'To wrap up this segment...' summary\n"
        "- Write full paragraphs for speech synthesis. No markdown."
    )

    topic_blocks = []
    for topic in topics:
        news_content = (news_data or {}).get("news_analysis", {}).get(topic, "")
        reddit_content = (reddit_data or {}).get("reddit_analysis", {}).get(topic, "")

        context = []
        if news_content:
            context.append(f"OFFICIAL NEWS CONTENT:\n{news_content}")
        if reddit_content:
            context.append(f"REDDIT DISCUSSION CONTENT:\n{reddit_content}")

        if context:
            topic_blocks.append(f"TOPIC: {topic}\n\n" + "\n\n".join(context))

    if not topic_blocks:
        return "No content was available to generate a broadcast."

    user_prompt = (
        "Create broadcast segments for these topics using available sources:\n\n"
        + "\n\n--- NEW TOPIC ---\n\n".join(topic_blocks)
    )

    try:
        llm = ChatGoogleGenerativeAI(
            model=GEMINI_MODEL,
            google_api_key=api_key,
            temperature=0.3,
        )
        response = llm.invoke([
            SystemMessage(content=system_prompt),
            HumanMessage(content=user_prompt)
        ])
        return _extract_text(response.content)
    except Exception as e:
        err_str = str(e)
        if "RESOURCE_EXHAUSTED" in err_str or "429" in err_str:
            raise RuntimeError(
                "Gemini API quota exceeded. "
                "Get a fresh key at https://aistudio.google.com/apikey and update GEMINI_API_KEY in your .env file."
            )
        raise


async def generate_broadcast_news_async(api_key: str, news_data: dict, reddit_data: dict, topics: list) -> str:
    """Async wrapper — runs blocking generate_broadcast_news in a thread executor."""
    import asyncio
    loop = asyncio.get_running_loop()
    return await loop.run_in_executor(
        None,
        lambda: generate_broadcast_news(api_key, news_data, reddit_data, topics)
    )


def text_to_audio_elevenlabs_sdk(
    text: str,
    voice_id: str = "JBFqnCBsd6RMkjVDRZzb",
    model_id: str = "eleven_multilingual_v2",
    output_format: str = "mp3_44100_128",
    output_dir: str = "audio",
    api_key: str = None
) -> str:
    """Convert text to speech using ElevenLabs SDK."""
    if not ELEVENLABS_AVAILABLE:
        raise ImportError("ElevenLabs is not installed.")

    api_key = api_key or os.getenv("ELEVEN_API_KEY")
    if not api_key:
        raise ValueError("ElevenLabs API key (ELEVEN_API_KEY) is missing.")

    client = ElevenLabs(api_key=api_key)
    audio_stream = client.text_to_speech.convert(
        text=text,
        voice_id=voice_id,
        model_id=model_id,
        output_format=output_format
    )

    os.makedirs(output_dir, exist_ok=True)
    filename = f"tts_{datetime.now().strftime('%Y%m%d_%H%M%S')}.mp3"
    filepath = os.path.join(output_dir, filename)

    with open(filepath, "wb") as f:
        for chunk in audio_stream:
            f.write(chunk)

    return filepath


def tts_to_audio(text: str, language: str = "en") -> str:
    """Convert text to speech using gTTS. Splits long text into chunks to avoid limits."""
    if not GTTS_AVAILABLE:
        raise ImportError("gTTS is not installed.")

    audio_dir = Path("audio")
    audio_dir.mkdir(exist_ok=True)

    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    filepath = audio_dir / f"tts_{timestamp}.mp3"

    MAX_CHUNK = 500
    sentences = re.split(r'(?<=[.!?])\s+', text.strip())

    chunks: list[str] = []
    current = ""
    for sentence in sentences:
        if len(current) + len(sentence) + 1 <= MAX_CHUNK:
            current = (current + " " + sentence).strip()
        else:
            if current:
                chunks.append(current)
            if len(sentence) > MAX_CHUNK:
                words = sentence.split()
                sub = ""
                for word in words:
                    if len(sub) + len(word) + 1 <= MAX_CHUNK:
                        sub = (sub + " " + word).strip()
                    else:
                        if sub:
                            chunks.append(sub)
                        sub = word
                if sub:
                    chunks.append(sub)
            else:
                current = sentence
    if current:
        chunks.append(current)

    try:
        with open(str(filepath), "wb") as out_f:
            for chunk_text in chunks:
                tts = gTTS(text=chunk_text, lang=language, slow=False)
                import io
                buf = io.BytesIO()
                tts.write_to_fp(buf)
                out_f.write(buf.getvalue())
    except Exception as e:
        print(f"[gTTS] Error during synthesis: {e}")
        raise

    return str(filepath)
