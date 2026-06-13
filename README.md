# 🎙️ AI Journalist

> An AI-powered news broadcast generator — scrapes live news from Google News and Reddit, writes a professional broadcast script with Gemini, and converts it to audio using ElevenLabs. All through a conversational chat interface.

---

## ✨ What It Does

1. You type a **topic** (e.g. *Artificial Intelligence*, *World News*)
2. You pick a **source** — `news`, `reddit`, or `both`
3. It scrapes live content, writes a broadcast script with Gemini, and returns a **ready-to-play MP3**

No buttons. No forms. Just a chat.

---

## 📸 Preview

```
🥷  Welcome to Easifai! Let's get your customized news broadcast.
    Step 1: What topic would you like to cover today?

👤  Artificial Intelligence

🥷  Understood! I've saved Artificial Intelligence as the summary topic.
    Step 2: Choose your data sources — 'news', 'reddit', or 'both'

👤  both

🥷  [generating...]

🥷  📻 Broadcast Report
    Topic: Artificial Intelligence | Source: both | 2026-06-14 10:32
    ▶ [Audio Player]
    💾 Download Audio Summary (MP3)
```

---

## 🏗️ Architecture

```
User (Streamlit Chat UI — port 8501)
          │
          ▼
  FastAPI Backend (port 1234)
          │
          ├─── Google News RSS
          │         └──► Gemini 3.1 Flash Lite
          │               (summarise headlines per topic)
          │
          ├─── Reddit via Apify MCP Server
          │         └──► LangGraph ReAct Agent + Gemini
          │               (analyse posts & comments)
          │
          ├─── Gemini 3.1 Flash Lite
          │         (write final broadcast script)
          │
          └─── ElevenLabs TTS  ──►  MP3 audio
                    └── gTTS fallback (auto, if ElevenLabs quota exceeded)
```

---

## 📁 Project Structure

```
AI-Journalist/
├── backend.py              # FastAPI — orchestrates scraping, LLM, TTS
├── frontend.py             # Streamlit chat UI with audio player
├── news_scraper.py         # Google News RSS fetcher + Gemini summariser
├── reddit_scraper.py       # Apify MCP client + LangGraph ReAct agent
├── utils.py                # Gemini broadcast writer + ElevenLabs/gTTS TTS
├── models.py               # Pydantic request schema
├── local_scraper_server.py # Local MCP server exposing Google News as a tool
├── requirements.txt        # Python dependencies
└── .env                    # API keys (not committed)
```

---

## ⚙️ Setup

### 1. Clone the repo

```bash
git clone https://github.com/Jiya-mina-AJP/AI-Journalist.git
cd AI-Journalist
```

### 2. Install dependencies

```bash
pip install -r requirements.txt
```

### 3. Create a `.env` file

```env
GEMINI_API_KEY=your_gemini_api_key        # Google AI Studio
APIFY_TOKEN=your_apify_token              # Apify (for Reddit scraping)
ELEVEN_API_KEY=your_elevenlabs_key        # ElevenLabs (optional — falls back to gTTS)
```

| Key | Where to get it |
|-----|----------------|
| `GEMINI_API_KEY` | [aistudio.google.com/apikey](https://aistudio.google.com/apikey) |
| `APIFY_TOKEN` | [console.apify.com/account/integrations](https://console.apify.com/account/integrations) |
| `ELEVEN_API_KEY` | [elevenlabs.io](https://elevenlabs.io) — optional |

### 4. Run

Open two terminals:

```bash
# Terminal 1 — Backend
python backend.py
```

```bash
# Terminal 2 — Frontend
streamlit run frontend.py
```

Open **http://localhost:8501** in your browser.

---

## 🛠️ Tech Stack

| Layer | Technology |
|-------|-----------|
| Frontend | Streamlit |
| Backend | FastAPI + Uvicorn |
| LLM | Google Gemini 3.1 Flash Lite |
| LLM Framework | LangChain + LangGraph |
| Reddit Scraping | Apify MCP Server (`apify/reddit-scraper`) |
| News Scraping | Google News RSS |
| TTS (primary) | ElevenLabs |
| TTS (fallback) | gTTS (free Google TTS) |
| Agent Framework | LangGraph ReAct Agent |
| MCP Protocol | Model Context Protocol (MCP) |

---

## 🎛️ Features

- **Conversational UI** — chat-style step-by-step flow (topic → source → broadcast)
- **Live news scraping** — Google News RSS fetched in real time
- **Reddit analysis** — top Reddit posts analysed via Apify MCP + AI agent
- **AI broadcast writer** — Gemini writes a natural, TTS-ready script
- **Audio broadcast** — ElevenLabs voice with automatic gTTS fallback
- **Broadcast history** — sidebar with past broadcasts, persisted across sessions
- **Voice assistant** — browser speech recognition for hands-free control
- **Keyboard shortcuts** — `P` play/pause · `C` contrast · `H` help · `Space` voice input
- **High-contrast accessibility mode** — full WCAG-style contrast toggle
- **Retry on failure** — error state preserves topic/source context, no re-entry needed
- **Download** — every broadcast available as an MP3 download

---

## 🔑 How the MCP Integration Works

Reddit scraping uses the **Model Context Protocol (MCP)**:

1. The backend spawns the Apify MCP server as a subprocess via `npx`
2. A **LangGraph ReAct agent** connects to the MCP session
3. The agent calls the `apify/reddit-scraper` actor as an MCP tool
4. Results are summarised into a broadcast-ready paragraph per topic

This means the AI agent decides *how* to query Reddit — not hardcoded queries.

---

## 📝 API

### `GET /health`
Returns backend status.
```json
{ "status": "ok", "version": "1.0.0" }
```

### `POST /generate-news-audio`
Generates an MP3 broadcast for the given topics.

**Request:**
```json
{
  "topics": ["Artificial Intelligence"],
  "source_type": "news"
}
```
`source_type` can be `"news"`, `"reddit"`, or `"both"`.

**Response:** `audio/mpeg` binary (MP3 file)

---

## ⚠️ Notes

- Reddit scraping requires Node.js (`npx`) installed for the Apify MCP server
- ElevenLabs has a monthly free quota; the app falls back to gTTS automatically when exhausted
- Gemini API has a free tier (1,500 requests/day on AI Studio)
- Broadcast audio files are saved locally in the `audio/` directory

---

## 📄 License

MIT
