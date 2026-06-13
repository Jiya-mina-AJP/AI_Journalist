import asyncio
import os
import threading
import streamlit as st
import requests
import json
from typing import Literal
from pathlib import Path
import base64
from datetime import datetime

from news_scraper import NewsScraper
from utils import generate_broadcast_news_async, tts_to_audio

try:
    from reddit_scraper import scrape_reddit_topics
    _REDDIT_AVAILABLE = True
except Exception:
    _REDDIT_AVAILABLE = False
    scrape_reddit_topics = None

def clean_html(html_str: str) -> str:
    """Strip indentation and newlines from HTML to prevent Markdown parser treating it as a code block."""
    return "".join(line.strip() for line in html_str.splitlines())


SOURCE_TYPES = Literal["news", "reddit", "both"]
BACKEND_URL = "http://localhost:1234"
HISTORY_FILE = Path("broadcast_history.json")


def load_broadcast_history() -> list:
    """Load broadcast history from disk. Falls back to [] on any error."""
    try:
        if HISTORY_FILE.exists():
            return json.loads(HISTORY_FILE.read_text(encoding="utf-8"))
    except Exception as e:
        print(f"[History] Load error: {e}")
    return []


def save_broadcast_history(history: list) -> None:
    """Persist the last 10 broadcasts to JSON. Audio bytes are stripped — historical items show metadata only."""
    try:
        slim = []
        for item in history[-10:]:
            slim_item = {k: v for k, v in item.items() if k != "chat_history"}
            slim_chat = []
            for msg in item.get("chat_history", []):
                if msg.get("type") == "player":
                    msg_copy = {k: v for k, v in msg.items() if k != "audio_b64"}
                    msg_copy["audio_unavailable"] = True
                    slim_chat.append(msg_copy)
                else:
                    slim_chat.append(dict(msg))
            slim_item["chat_history"] = slim_chat
            slim.append(slim_item)
        HISTORY_FILE.write_text(json.dumps(slim, indent=2), encoding="utf-8")
    except Exception as e:
        print(f"[History] Save error: {e}")

def main():
  # Page setup
  st.set_page_config(
      page_title="🥷 Easifai - Chat Assistant",
      page_icon="🎙️",
      layout="wide",
      initial_sidebar_state="expanded"
  )

  # Initialize state variables
  if 'chat_history' not in st.session_state:
      st.session_state.chat_history = []
  if 'step' not in st.session_state:
      st.session_state.step = "topic" # topic -> source -> generating -> ready
  if 'current_topic' not in st.session_state:
      st.session_state.current_topic = None
  if 'current_source' not in st.session_state:
      st.session_state.current_source = None
  if 'broadcast_history' not in st.session_state:
      st.session_state.broadcast_history = load_broadcast_history()
  if 'welcome_spoken' not in st.session_state:
      st.session_state.welcome_spoken = False

  st.markdown("""
  <style>
  @import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700&family=Outfit:wght@500;600;800&display=swap');

  /* Modern Dark Theme */
  html, body, [data-testid="stAppViewContainer"], [data-testid="stHeader"] {
      background: radial-gradient(circle at center, hsl(0, 0%, 9%) 0%, hsl(0, 0%, 3%) 100%) !important;
      color: #ffffff !important;
      font-family: 'Inter', system-ui, sans-serif !important;
      transition: background 0.3s ease, color 0.3s ease;
  }

  h1, h2, h3, h4, h5, h6, p, span, label, [data-testid="stWidgetLabel"] p {
      color: #ffffff !important;
      font-family: 'Outfit', sans-serif !important;
  }

  /* Accessible Focus Rings */
  input:focus, button:focus, [role="button"]:focus, select:focus, textarea:focus, [tabindex="0"]:focus, a:focus {
      outline: 5px solid #FFFF00 !important;
      outline-offset: 3px !important;
      box-shadow: 0 0 20px #FFFF00 !important;
  }

  /* Skip Link */
  .skip-link {
      position: absolute;
      top: -100px;
      left: 50%;
      transform: translateX(-50%);
      background-color: #FFFF00;
      color: #000000;
      padding: 12px 24px;
      border-radius: 0 0 8px 8px;
      font-weight: bold;
      z-index: 10000;
      text-decoration: none;
      border: 2px solid #000000;
      transition: top 0.2s ease;
  }
  .skip-link:focus {
      top: 0;
  }

  /* Left Sidebar Custom Style overrides */
  [data-testid="stSidebar"] {
      background-color: #0c0c0c !important;
      border-right: 1px solid rgba(255, 255, 255, 0.08) !important;
      box-shadow: var(--shadow-premium) !important;
  }

  .sidebar-title {
      font-size: 22px !important;
      font-weight: 800 !important;
      margin-bottom: 20px !important;
      color: #ffffff !important;
  }

  .sidebar-card {
      background: rgba(255, 255, 255, 0.02);
      border: 1px solid rgba(255, 255, 255, 0.06);
      border-radius: 12px;
      padding: 16px;
      margin-bottom: 20px;
  }

  /* Chat elements */
  .chat-container {
      max-width: 800px;
      margin: 0 auto;
      padding-bottom: 120px;
  }

  .chat-row {
      display: flex;
      width: 100%;
      margin-bottom: 24px;
      animation: fadeIn 0.4s ease forwards;
  }

  @keyframes fadeIn {
      from { opacity: 0; transform: translateY(10px); }
      to { opacity: 1; transform: translateY(0); }
  }

  .chat-row.user {
      justify-content: flex-end;
  }

  .chat-row.assistant {
      justify-content: flex-start;
  }

  .avatar {
      width: 40px;
      height: 40px;
      border-radius: 50%;
      display: flex;
      align-items: center;
      justify-content: center;
      font-weight: bold;
      font-size: 18px;
      box-shadow: 0 4px 10px rgba(0, 0, 0, 0.3);
  }

  .avatar.user-avatar {
      background: hsl(210, 100%, 50%);
      color: #ffffff;
      margin-left: 12px;
      order: 2;
  }

  .avatar.assistant-avatar {
      background: linear-gradient(135deg, hsl(330, 100%, 60%) 0%, hsl(280, 100%, 50%) 100%);
      color: #ffffff;
      margin-right: 12px;
      order: 1;
  }

  .bubble {
      max-width: 75%;
      padding: 16px 20px;
      border-radius: 18px;
      font-size: 16px;
      line-height: 1.5;
      box-shadow: 0 4px 20px rgba(0, 0, 0, 0.3);
      order: 1;
  }

  .chat-row.user .bubble {
      background-color: #2b2b2b;
      color: #ffffff;
      border-bottom-right-radius: 4px;
  }

  .chat-row.assistant .bubble {
      background: rgba(30, 30, 30, 0.7);
      border: 1px solid rgba(255, 255, 255, 0.08);
      color: #ffffff;
      border-bottom-left-radius: 4px;
      backdrop-filter: blur(12px);
  }

  /* Accessible Assist status panel at the top of Chat page */
  .assist-banner {
      background: rgba(255, 51, 102, 0.05) !important;
      border: 2px dashed rgba(255, 51, 102, 0.35) !important;
      border-radius: 12px;
      padding: 16px 24px;
      margin-bottom: 24px;
      display: flex;
      justify-content: space-between;
      align-items: center;
      flex-wrap: wrap;
      gap: 15px;
  }

  .assist-banner.listening {
      animation: borderPulse 1.5s infinite alternate !important;
  }

  /* Preset Selector Row */
  .presets-row {
      display: flex;
      flex-wrap: wrap;
      gap: 8px;
      margin-top: 12px;
  }

  .preset-btn {
      background: rgba(255, 255, 255, 0.03) !important;
      border: 1px dashed rgba(255, 255, 255, 0.25) !important;
      border-radius: 20px !important;
      color: #ffffff !important;
      padding: 6px 14px !important;
      font-size: 14px !important;
      cursor: pointer !important;
      transition: all 0.2s ease !important;
  }

  .preset-btn:hover {
      background: rgba(255, 255, 255, 0.1) !important;
      border-color: rgba(255, 255, 255, 0.5) !important;
  }

  /* Custom Audio Player styles inside Assistant Bubble */
  .custom-player {
      display: flex;
      flex-direction: column;
      gap: 16px;
      width: 100%;
      min-width: 280px;
  }

  .waveform-container {
      display: flex;
      align-items: flex-end;
      justify-content: center;
      gap: 4px;
      height: 45px;
      margin: 8px 0;
  }

  .bar {
      background: hsl(330, 100%, 60%);
      width: 5px;
      height: 5px;
      border-radius: 3px;
  }

  @keyframes bounce {
      0%, 100% { height: 10px; }
      50% { height: 35px; }
  }

  .waveform-container.playing .bar {
      animation: bounce 0.8s infinite ease-in-out alternate;
  }
  .waveform-container.playing .bar:nth-child(2n) { animation-delay: 0.15s; }
  .waveform-container.playing .bar:nth-child(3n) { animation-delay: 0.3s; }
  .waveform-container.playing .bar:nth-child(4n) { animation-delay: 0.45s; }

  .audio-controls-row {
      display: flex;
      justify-content: center;
      align-items: center;
      gap: 12px;
      flex-wrap: wrap;
  }

  .player-control-btn {
      background: rgba(255, 255, 255, 0.08);
      border: 1px solid rgba(255, 255, 255, 0.15);
      color: #ffffff;
      border-radius: 8px;
      padding: 10px 14px;
      font-size: 14px;
      font-weight: 600;
      cursor: pointer;
  }

  .play-pause-btn {
      background: linear-gradient(135deg, hsl(120, 100%, 45%) 0%, hsl(145, 100%, 40%) 100%);
      color: #000000;
      font-size: 16px;
      font-weight: 800;
      padding: 12px 24px;
      border: none;
      border-radius: 8px;
  }

  .volume-slider-container {
      display: flex;
      align-items: center;
      width: 80px;
  }

  .volume-slider {
      width: 100%;
      height: 5px;
      background: rgba(255, 255, 255, 0.2);
      outline: none;
      cursor: pointer;
  }

  .progress-container {
      display: flex;
      align-items: center;
      gap: 10px;
      width: 100%;
  }

  .time-label {
      font-size: 13px;
      color: hsl(0, 0%, 75%);
      font-family: monospace;
  }

  .progress-bar-slider {
      flex: 1;
      height: 6px;
      border-radius: 3px;
      background: rgba(255, 255, 255, 0.15);
      outline: none;
      cursor: pointer;
  }

  .download-btn {
      display: block;
      background: rgba(255, 255, 255, 0.05);
      border: 1px solid rgba(255, 255, 255, 0.15);
      border-radius: 8px;
      color: #ffffff;
      padding: 10px 16px;
      font-size: 14px;
      font-weight: 600;
      text-decoration: none;
      text-align: center;
      transition: all 0.2s ease;
  }

  /* High Contrast mode styling overrides */
  body[data-theme="contrast"],
  body[data-theme="contrast"] [data-testid="stAppViewContainer"],
  body[data-theme="contrast"] [data-testid="stHeader"] {
      background: #000000 !important;
      color: #FFFF00 !important;
  }

  body[data-theme="contrast"] h1,
  body[data-theme="contrast"] h2,
  body[data-theme="contrast"] h3,
  body[data-theme="contrast"] h4,
  body[data-theme="contrast"] p,
  body[data-theme="contrast"] span,
  body[data-theme="contrast"] label,
  body[data-theme="contrast"] [data-testid="stWidgetLabel"] p {
      color: #FFFF00 !important;
  }

  body[data-theme="contrast"] .bubble {
      background: #000000 !important;
      border: 3px solid #FFFF00 !important;
      color: #FFFF00 !important;
      box-shadow: none !important;
  }

  body[data-theme="contrast"] .sidebar-card,
  body[data-theme="contrast"] [data-testid="stSidebar"] {
      background: #000000 !important;
      border: 3px solid #FFFF00 !important;
      box-shadow: none !important;
  }

  body[data-theme="contrast"] button,
  body[data-theme="contrast"] [role="button"],
  body[data-theme="contrast"] input,
  body[data-theme="contrast"] .player-control-btn,
  body[data-theme="contrast"] .preset-btn {
      background: #000000 !important;
      border: 3px solid #FFFF00 !important;
      color: #FFFF00 !important;
      box-shadow: none !important;
  }

  body[data-theme="contrast"] button:hover,
  body[data-theme="contrast"] .preset-btn:hover {
      background: #FFFF00 !important;
      color: #000000 !important;
  }

  body[data-theme="contrast"] .bar {
      background: #FFFF00 !important;
  }

  /* Dynamic font scale size rules */
  body[data-size="small"] { font-size: 14px !important; }
  body[data-size="medium"] { font-size: 16px !important; }
  body[data-size="large"] { font-size: 19px !important; }
  body[data-size="xlarge"] { font-size: 22px !important; }

  /* Help Guidelines Drawer Modal Overlay */
  .modal-overlay {
      position: fixed;
      top: 0;
      left: 0;
      right: 0;
      bottom: 0;
      background: rgba(0, 0, 0, 0.85);
      display: flex;
      align-items: center;
      justify-content: center;
      z-index: 20000;
      padding: 20px;
      backdrop-filter: blur(8px);
  }

  .modal-content {
      background: hsl(0, 0%, 10%);
      border: 2px solid rgba(255, 255, 255, 0.15);
      border-radius: 16px;
      max-width: 600px;
      width: 100%;
      padding: 32px;
      position: relative;
  }

  body[data-theme="contrast"] .modal-content {
      background: #000000 !important;
      border: 3px solid #FFFF00 !important;
      color: #FFFF00 !important;
  }

  .close-modal-btn {
      position: absolute;
      top: 20px;
      right: 20px;
      background: transparent;
      border: none;
      color: #ffffff;
      font-size: 24px;
      cursor: pointer;
  }

  body[data-theme="contrast"] .close-modal-btn {
      color: #FFFF00 !important;
  }

  kbd {
      background: rgba(255, 255, 255, 0.1);
      border: 1px solid rgba(255, 255, 255, 0.2);
      border-radius: 4px;
      padding: 3px 6px;
      font-family: monospace;
      font-weight: bold;
  }

  body[data-theme="contrast"] kbd {
      background: #000000 !important;
      border: 2px solid #FFFF00 !important;
      color: #FFFF00 !important;
  }
  </style>
  """, unsafe_allow_html=True)

  # Invisible Skip Link for Screen Readers
  st.markdown('<a href="#chat-feed-anchor" class="skip-link">Skip to main content</a>', unsafe_allow_html=True)

  # ---------------------------------------------------------------------------
  # Left Sidebar Integration (History and Global Settings)
  # ---------------------------------------------------------------------------
  with st.sidebar:
      st.markdown('<div class="sidebar-title">🎙️ Easifai Chat</div>', unsafe_allow_html=True)

      if st.button("➕ New Broadcast", use_container_width=True):
          st.session_state.chat_history = []
          st.session_state.step = "topic"
          st.session_state.current_topic = None
          st.session_state.current_source = None
          st.rerun()

      st.markdown("#### Broadcast History", unsafe_allow_html=True)
      if not st.session_state.broadcast_history:
          st.markdown("<p style='font-size:13px; color:hsl(0,0%,60%)'>No past summaries. Choose topics to build a history.</p>", unsafe_allow_html=True)
      else:
          for idx, item in enumerate(st.session_state.broadcast_history):
              title_txt = f"📝 {item['topic']}"
              if st.button(title_txt, key=f"hist_btn_{idx}", use_container_width=True):
                  st.session_state.chat_history = item['chat_history']
                  st.session_state.step = "ready"
                  st.session_state.current_topic = item['topic']
                  st.session_state.current_source = item['source']
                  st.rerun()

  # ---------------------------------------------------------------------------
  # Main Layout Container (ChatGPT Chat Feed)
  # ---------------------------------------------------------------------------
  st.markdown('<div id="chat-feed-anchor"></div>', unsafe_allow_html=True)

  state_sync = st.empty()

  st.markdown('<div class="chat-container">', unsafe_allow_html=True)

  if not st.session_state.chat_history:
      st.session_state.chat_history.append({
          "role": "assistant",
          "type": "text",
          "content": "Welcome to Easifai! Let's get your customized news broadcast. <br><br><strong>Step 1: What topic would you like to cover today?</strong>"
      })

  for msg in st.session_state.chat_history:
      role_class = "user" if msg["role"] == "user" else "assistant"
      avatar_class = "user-avatar" if msg["role"] == "user" else "assistant-avatar"
      avatar_icon = "👤" if msg["role"] == "user" else "🥷"

      if msg.get("type") == "player":
          waveform_bars = "".join(['<div class="bar"></div>' for _ in range(12)])
          st.markdown(f"""
          <div class="chat-row assistant">
              <div class="avatar assistant-avatar">🥷</div>
              <div class="bubble" style="width:100%; max-width:600px;">
                  <div class="waveform-container" aria-hidden="true">{waveform_bars}</div>
                  <div style="text-align:center; margin-bottom:12px;">
                      <strong style="font-size:16px;">📻 Broadcast Report</strong><br>
                      <span style="font-size:12px; color:hsl(0,0%,75%);">Topic: {msg['topic']} &nbsp;|&nbsp; Source: {msg['source']} &nbsp;|&nbsp; {msg['timestamp']}</span>
                  </div>
              </div>
          </div>
          """, unsafe_allow_html=True)
          if msg.get("audio_unavailable"):
              st.info("🕐 Audio for this broadcast is from a previous session and is no longer available. Generate a new broadcast for the same topic!")
          else:
              audio_bytes = base64.b64decode(msg["audio_b64"])
              st.audio(audio_bytes, format="audio/mp3")
              st.download_button(
                  label="💾 Download Audio Summary (MP3)",
                  data=audio_bytes,
                  file_name="news-summary.mp3",
                  mime="audio/mpeg",
                  key=f"dl_{msg['timestamp'].replace(' ', '_').replace(':', '-')}"
              )
      else:
          bubble_content = msg["content"]
          st.markdown(f"""
          <div class="chat-row {role_class}">
              <div class="avatar {avatar_class}">{avatar_icon}</div>
              <div class="bubble">{bubble_content}</div>
          </div>
          """, unsafe_allow_html=True)

  st.markdown('</div>', unsafe_allow_html=True)

  if st.session_state.step == "topic":
      st.markdown("""
      <div class="presets-row" aria-label="Suggested presets to select">
          <span style="font-size:14px; font-weight:600; color:hsl(0,0%,75%); display:block; margin-right:8px; line-height:30px;">Suggested:</span>
          <button class="preset-btn" onclick="addPresetTopic('Artificial Intelligence')">Artificial Intelligence</button>
          <button class="preset-btn" onclick="addPresetTopic('World News')">World News</button>
          <button class="preset-btn" onclick="addPresetTopic('Science Discoveries')">Science Discoveries</button>
          <button class="preset-btn" onclick="addPresetTopic('Business &amp; Finance')">Business &amp; Finance</button>
          <button class="preset-btn" onclick="addPresetTopic('Health &amp; Biotech')">Health &amp; Biotech</button>
      </div>
      """, unsafe_allow_html=True)

  if st.session_state.step == "error_retry":
      col1, col2, col3 = st.columns([1, 2, 1])
      with col2:
          st.markdown("""
          <div style="text-align:center; padding:16px; background:rgba(255,51,102,0.07);
               border:1px dashed rgba(255,51,102,0.4); border-radius:12px; margin:12px 0;">
              <span style="font-size:14px; color:hsl(0,0%,75%);">Last topic: <strong style='color:#fff'>{topic}</strong> &nbsp;|&nbsp; Source: <strong style='color:#fff'>{source}</strong></span>
          </div>
          """.format(
              topic=st.session_state.current_topic or "—",
              source=st.session_state.current_source or "both"
          ), unsafe_allow_html=True)
          if st.button("🔄 Retry Broadcast", use_container_width=True, type="primary"):
              st.session_state.step = "generating"
              st.rerun()
          if st.button("🆕 Start New Topic", use_container_width=True):
              st.session_state.step = "topic"
              st.session_state.current_topic = None
              st.session_state.current_source = None
              st.rerun()

  # ---------------------------------------------------------------------------
  # Bottom Chat Input Bar
  # ---------------------------------------------------------------------------
  user_input = st.chat_input("Message Easifai...")

  if user_input:
      cleaned_input = user_input.strip()
      if cleaned_input:
          st.session_state.chat_history.append({
              "role": "user",
              "type": "text",
              "content": cleaned_input
          })

          if st.session_state.step == "topic":
              st.session_state.current_topic = cleaned_input
              st.session_state.step = "source"
              st.session_state.chat_history.append({
                  "role": "assistant",
                  "type": "text",
                  "content": f"Understood! I've saved <strong>{cleaned_input}</strong> as the summary topic. <br><br><strong>Step 2: Choose your data sources.</strong> Select or type <strong>'news'</strong> (Google News Only), <strong>'reddit'</strong> (Reddit Only), or <strong>'both'</strong> (Google News and Reddit)."
              })
              st.rerun()

          elif st.session_state.step == "source":
              normalized = cleaned_input.lower()
              source = "both"
              if "news" in normalized and "reddit" not in normalized:
                  source = "news"
              elif "reddit" in normalized and "news" not in normalized:
                  source = "reddit"

              st.session_state.current_source = source
              st.session_state.step = "generating"
              st.rerun()

          elif st.session_state.step == "ready":
              st.session_state.current_topic = cleaned_input
              st.session_state.step = "source"
              st.session_state.chat_history.append({
                  "role": "assistant",
                  "type": "text",
                  "content": f"Starting new broadcast for <strong>{cleaned_input}</strong>. <br><br><strong>Step 2: Choose data sources.</strong> Type <strong>'news'</strong>, <strong>'reddit'</strong>, or <strong>'both'</strong>."
              })
              st.rerun()

  if st.session_state.step == "generating":
      state_sync.markdown(
          f'<div id="state-sync-container" data-state="generating" data-topic="{st.session_state.current_topic}" style="display:none;"></div>',
          unsafe_allow_html=True
      )

      with st.spinner("Compiling details and writing voice report..."):
          try:
              topic = st.session_state.current_topic
              source = st.session_state.current_source
              gemini_key = os.getenv("GEMINI_API_KEY")

              if not gemini_key:
                  raise ValueError(
                      "GEMINI_API_KEY is not configured. "
                      "On Streamlit Cloud go to App Settings → Secrets and add: "
                      "GEMINI_API_KEY = \"your_key\""
                  )

              async def _generate():
                  results = {}
                  if source in ["news", "both"]:
                      results["news"] = await NewsScraper().scrape_news([topic])
                  if source in ["reddit", "both"] and _REDDIT_AVAILABLE:
                      try:
                          results["reddit"] = await scrape_reddit_topics([topic])
                      except Exception:
                          pass  # npx / Node.js not available on Streamlit Cloud — skip Reddit
                  script = await generate_broadcast_news_async(
                      api_key=gemini_key,
                      news_data=results.get("news", {}),
                      reddit_data=results.get("reddit", {}),
                      topics=[topic]
                  )
                  return tts_to_audio(script)

              result = [None]
              error = [None]
              def _run():
                  loop = asyncio.new_event_loop()
                  asyncio.set_event_loop(loop)
                  try:
                      result[0] = loop.run_until_complete(_generate())
                  except Exception as e:
                      error[0] = e
                  finally:
                      loop.close()

              t = threading.Thread(target=_run)
              t.start()
              t.join(timeout=300)

              if t.is_alive():
                  raise TimeoutError("Generation timed out (5-minute limit exceeded).")
              if error[0]:
                  raise error[0]
              if result[0] is None:
                  raise RuntimeError("Generation completed but produced no audio file.")

              audio_path = result[0]
              with open(audio_path, "rb") as f:
                  audio_b64 = base64.b64encode(f.read()).decode("utf-8")

              timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

              st.session_state.chat_history.append({
                  "role": "assistant",
                  "type": "player",
                  "topic": st.session_state.current_topic,
                  "source": st.session_state.current_source,
                  "timestamp": timestamp,
                  "audio_b64": audio_b64,
              })

              st.session_state.chat_history.append({
                  "role": "assistant",
                  "type": "text",
                  "content": "✅ Broadcast generated! Press play above to listen. Type a new topic anytime to generate another."
              })

              st.session_state.broadcast_history.append({
                  "topic": st.session_state.current_topic,
                  "source": st.session_state.current_source,
                  "chat_history": list(st.session_state.chat_history),
                  "timestamp": timestamp
              })
              save_broadcast_history(st.session_state.broadcast_history)

              st.session_state.step = "ready"
              st.rerun()
          except Exception as e:
              st.session_state.step = "error_retry"
              st.session_state.chat_history.append({
                  "role": "assistant",
                  "type": "text",
                  "content": f"🚨 Generation failed:<br><code>{str(e)[:200]}</code><br><br>Click <strong>Retry Broadcast</strong> below or type a new topic."
              })
              st.rerun()
  else:
      if st.session_state.step == "ready":
          state_sync.markdown('<div id="state-sync-container" data-state="ready" data-topic="" style="display:none;"></div>', unsafe_allow_html=True)
      else:
          state_sync.markdown('<div id="state-sync-container" data-state="idle" data-topic="" style="display:none;"></div>', unsafe_allow_html=True)

  # Accessibility shortcut help modal overlay
  st.markdown("""
  <div id="shortcuts-modal" class="modal-overlay" aria-modal="true" role="dialog" aria-labelledby="modal-title" style="display: none;">
      <div class="modal-content">
          <button class="close-modal-btn" onclick="closeHelpPanel()" aria-label="Close keyboard shortcuts dialog">✖</button>
          <h2 id="modal-title" style="font-size: 24px; font-weight: 700; margin-bottom: 20px; color: #ffffff;">⌨️ Keyboard Shortcuts & Accessibility Guide</h2>

          <table style="width: 100%; border-collapse: collapse; margin-bottom: 20px;">
              <thead>
                  <tr style="border-bottom: 2px solid rgba(255,255,255,0.15); text-align: left;">
                      <th style="padding: 10px; font-weight: bold;">Key Shortcut</th>
                      <th style="padding: 10px; font-weight: bold;">Action</th>
                  </tr>
              </thead>
              <tbody>
                  <tr style="border-bottom: 1px solid rgba(255,255,255,0.08);">
                      <td style="padding: 10px;"><kbd>Spacebar</kbd></td>
                      <td style="padding: 10px;">Activate microphone to speak queries or chat messages.</td>
                  </tr>
                  <tr style="border-bottom: 1px solid rgba(255,255,255,0.08);">
                      <td style="padding: 10px;"><kbd>P</kbd></td>
                      <td style="padding: 10px;">Play or Pause the latest news broadcast audio player.</td>
                  </tr>
                  <tr style="border-bottom: 1px solid rgba(255,255,255,0.08);">
                      <td style="padding: 10px;"><kbd>C</kbd></td>
                      <td style="padding: 10px;">Toggle High Contrast Theme mode (yellow on black outline styles).</td>
                  </tr>
                  <tr style="border-bottom: 1px solid rgba(255,255,255,0.08);">
                      <td style="padding: 10px;"><kbd>H</kbd></td>
                      <td style="padding: 10px;">Speak aloud accessibility guidelines.</td>
                  </tr>
                  <tr style="border-bottom: 1px solid rgba(255,255,255,0.08);">
                      <td style="padding: 10px;"><kbd>Esc</kbd></td>
                      <td style="padding: 10px;">Silence active speech voices or exit dialog guides.</td>
                  </tr>
              </tbody>
          </table>

          <div>
              <h3 style="font-size: 18px; margin-bottom: 8px;">Conversational Commands list:</h3>
              <ul style="padding-left: 20px;">
                  <li>Say <strong>"search [topic]"</strong> or <strong>"add [topic]"</strong> to input topic directly.</li>
                  <li>Say <strong>"play"</strong> or <strong>"pause"</strong> to control latest report player.</li>
                  <li>Say <strong>"contrast"</strong> to toggle contrast mode.</li>
                  <li>Say <strong>"help"</strong> to hear instructions.</li>
              </ul>
          </div>
      </div>
  </div>
  """, unsafe_allow_html=True)

  st.markdown("""
  <script>
  const docScopes = [document];
  try {
      if (window.parent && window.parent.document) {
          docScopes.push(window.parent.document);
      }
  } catch(e) {}

  function findSelector(sel) {
      for (let d of docScopes) {
          let el = d.querySelector(sel);
          if (el) return el;
      }
      return null;
  }

  function findSelectorAll(sel) {
      let accum = [];
      for (let d of docScopes) {
          let list = d.querySelectorAll(sel);
          if (list) accum = accum.concat(Array.from(list));
      }
      return accum;
  }

  function playTone(freq, dur) {
      try {
          const AudioContextClass = window.AudioContext || window.webkitAudioContext || window.parent.AudioContext || window.parent.webkitAudioContext;
          if (!AudioContextClass) return;
          const ctx = new AudioContextClass();
          const osc = ctx.createOscillator();
          const gain = ctx.createGain();
          osc.type = 'sine';
          osc.frequency.setValueAtTime(freq, ctx.currentTime);
          gain.gain.setValueAtTime(0.08, ctx.currentTime);
          gain.gain.exponentialRampToValueAtTime(0.00001, ctx.currentTime + dur);
          osc.connect(gain);
          gain.connect(ctx.destination);
          osc.start();
          osc.stop(ctx.currentTime + dur);
      } catch(e) {
          console.warn("Chime failed", e);
      }
  }

  const SpeechSynthesisEngine = window.speechSynthesis || window.parent.speechSynthesis;
  const SpeechRecognitionEngine = window.SpeechRecognition || window.webkitSpeechRecognition || window.parent.SpeechRecognition || window.parent.webkitSpeechRecognition;

  let assistantOn = false;
  let recognitionSession = null;
  let isAwaitingInput = false;

  function speakText(txt) {
      if (!SpeechSynthesisEngine || !assistantOn) return;
      SpeechSynthesisEngine.cancel();
      const cleanText = txt.replace(/<[^>]*>/g, '');
      const utt = new SpeechSynthesisUtterance(cleanText);
      utt.rate = 1.05;
      utt.pitch = 1.0;
      SpeechSynthesisEngine.speak(utt);
  }

  window.toggleAudioPlayback = function() {
      const audio = findSelector('audio');
      const wave = findSelector('#player-wave');
      const playBtn = findSelector('#player-play-pause-btn');

      if (!audio) return;
      if (audio.paused) {
          audio.play().then(() => {
              if (playBtn) playBtn.innerHTML = '⏸️ Pause';
              if (wave) wave.classList.add('playing');
              speakText("Playing news summary broadcast.");
          });
      } else {
          audio.pause();
          if (playBtn) playBtn.innerHTML = '▶️ Play';
          if (wave) wave.classList.remove('playing');
          speakText("Playback paused.");
      }
  };

  window.seekAudio = function(sec) {
      const audio = findSelector('audio');
      if (audio) {
          audio.currentTime = Math.max(0, Math.min(audio.duration || 0, audio.currentTime + sec));
          speakText(`${sec > 0 ? "Skipped forward" : "Rewound"} ${Math.abs(sec)} seconds.`);
      }
  };

  window.toggleMuteAudio = function() {
      const audio = findSelector('audio');
      const muteBtn = findSelector('#player-mute-btn');
      if (!audio) return;
      audio.muted = !audio.muted;
      if (muteBtn) {
          muteBtn.innerHTML = audio.muted ? '🔇 Unmute' : '🔊 Mute';
      }
      speakText(audio.muted ? "Muted." : "Unmuted.");
  };

  window.adjustAudioVolume = function(val) {
      const audio = findSelector('audio');
      if (audio) {
          audio.volume = parseFloat(val);
          audio.muted = (audio.volume === 0);
      }
  };

  window.seekToPercent = function(val) {
      const audio = findSelector('audio');
      if (audio && audio.duration) {
          audio.currentTime = (parseFloat(val) / 100) * audio.duration;
      }
  };

  function formatAudioDuration(sec) {
      if (isNaN(sec)) return '0:00';
      const m = Math.floor(sec / 60);
      const s = Math.floor(sec % 60);
      return `${m}:${s < 10 ? '0' : ''}${s}`;
  }

  setInterval(() => {
      const audio = findSelector('audio');
      const slider = findSelector('#player-prog-slider');
      const currText = findSelector('#player-time-curr');
      const totalText = findSelector('#player-time-total');
      const playBtn = findSelector('#player-play-pause-btn');
      const wave = findSelector('#player-wave');

      if (audio && slider) {
          if (!audio.paused) {
              const val = (audio.currentTime / audio.duration) * 100;
              slider.value = val;
              if (currText) currText.innerText = formatAudioDuration(audio.currentTime);
              if (totalText) totalText.innerText = formatAudioDuration(audio.duration);
              if (playBtn) playBtn.innerHTML = '⏸️ Pause';
              if (wave) wave.classList.add('playing');
          }
      }
  }, 500);

  window.addPresetTopic = function(topic) {
      const input = findSelector('textarea[placeholder="Message Easifai..."]');
      if (input) {
          input.value = topic;
          input.dispatchEvent(new Event('input', { bubbles: true }));

          setTimeout(() => {
              const submitBtn = findSelector('button[data-testid="stChatInputSubmitButton"]');
              if (submitBtn) {
                  submitBtn.click();
              }
          }, 200);
      }
  };

  let contrastOn = false;
  window.toggleContrastMode = function() {
      contrastOn = !contrastOn;
      const targetTheme = contrastOn ? 'contrast' : 'dark';

      docScopes.forEach(d => {
          d.body.setAttribute('data-theme', targetTheme);
          d.querySelectorAll('[data-testid="stAppViewContainer"]').forEach(el => {
              el.setAttribute('data-theme', targetTheme);
          });
      });
      speakText(contrastOn ? "High contrast mode enabled." : "Standard dark theme mode activated.");
  };

  let fontScaleSizes = ['small', 'medium', 'large', 'xlarge'];
  let activeFontSizeIdx = 1;
  window.adjustTextSize = function(direction) {
      activeFontSizeIdx = Math.max(0, Math.min(fontScaleSizes.length - 1, activeFontSizeIdx + direction));
      const sizeClass = fontScaleSizes[activeFontSizeIdx];

      docScopes.forEach(d => {
          d.body.setAttribute('data-size', sizeClass);
      });

      const indicator = findSelector('#size-text-indicator');
      if (indicator) {
          indicator.innerText = `Size: ${sizeClass.charAt(0).toUpperCase() + sizeClass.slice(1)}`;
      }
      speakText(`Text font size adjusted to ${sizeClass}.`);
  };

  window.openHelpPanel = function() {
      const modal = findSelector('#shortcuts-modal');
      if (modal) {
          modal.style.display = 'flex';
          modal.setAttribute('aria-hidden', 'false');
          speakHelpInstructions();
      }
  };

  window.closeHelpPanel = function() {
      const modal = findSelector('#shortcuts-modal');
      if (modal) {
          modal.style.display = 'none';
          modal.setAttribute('aria-hidden', 'true');
          if (SpeechSynthesisEngine) SpeechSynthesisEngine.cancel();
      }
  };

  function speakHelpInstructions() {
      speakText("Chat accessibility guide instructions. " +
                "Press spacebar to speak queries or conversation commands. " +
                "Press P to play or pause custom audio summary broadcasts. " +
                "Press C to toggle high contrast layout views. " +
                "Press H to repeat this guides instruction audio. " +
                "Press escape to silence reading speech.");
  }

  window.activateSpeechSystem = function() {
      const AudioCtx = window.AudioContext || window.webkitAudioContext || window.parent.AudioContext || window.parent.webkitAudioContext;
      if (AudioCtx) {
          new AudioCtx().resume();
      }

      assistantOn = !assistantOn;
      const toggleBtn = findSelector('#toggle-assistant-btn');

      if (assistantOn) {
          if (toggleBtn) {
              toggleBtn.innerText = "Voice Assistant Active";
              toggleBtn.style.background = "linear-gradient(90deg, #39FF14 0%, #1D976C 100%)";
              toggleBtn.style.color = "#000000";
          }
          playTone(440, 0.15);
          speakText("Voice Assistant activated. Press Spacebar to record your voice search command. Press H for help instructions.");
          updateStatusUI("Status: Ready. Spacebar to speak.", "var(--color-text-secondary)");
      } else {
          if (toggleBtn) {
              toggleBtn.innerText = "Enable Voice Assistant";
              toggleBtn.style.background = "";
              toggleBtn.style.color = "";
          }
          if (SpeechSynthesisEngine) SpeechSynthesisEngine.cancel();
          updateStatusUI("Status: Assistant inactive. Click Enable.", "var(--color-text-secondary)");
      }
  };

  function updateStatusUI(text, color) {
      const statusText = findSelector('#assist-status-text');
      if (statusText) {
          statusText.innerText = text;
          if (!contrastOn) {
              statusText.style.color = color;
          }
      }
  }

  function toggleSpeechListening() {
      if (!assistantOn) {
          window.activateSpeechSystem();
          return;
      }
      if (!SpeechRecognitionEngine) {
          speakText("Voice recognition not supported in this browser.");
          return;
      }

      if (isAwaitingInput) {
          recognitionSession.stop();
      } else {
          const audio = findSelector('audio');
          if (audio && !audio.paused) {
              audio.pause();
          }

          recognitionSession = new SpeechRecognitionEngine();
          recognitionSession.continuous = false;
          recognitionSession.lang = 'en-US';

          recognitionSession.onstart = () => {
              isAwaitingInput = true;
              const panel = findSelector('#assist-panel');
              if (panel) panel.classList.add('listening');
              updateStatusUI("Status: Listening... Speak now.", "#FF3366");
              playTone(660, 0.15);
          };

          recognitionSession.onresult = (evt) => {
              const res = evt.results[0][0].transcript.trim();
              processSpeechCommand(res);
          };

          recognitionSession.onerror = (evt) => {
              console.error("Speech Error:", evt.error);
              playTone(220, 0.3);
              speakText("Could not hear that. Press Spacebar to retry.");
              isAwaitingInput = false;
              const panel = findSelector('#assist-panel');
              if (panel) panel.classList.remove('listening');
          };

          recognitionSession.onend = () => {
              isAwaitingInput = false;
              const panel = findSelector('#assist-panel');
              if (panel) panel.classList.remove('listening');
              if (assistantOn) {
                  updateStatusUI("Status: Ready. Spacebar to speak.", "var(--color-text-secondary)");
              }
          };

          recognitionSession.start();
      }
  }

  function processSpeechCommand(cmd) {
      const lower = cmd.toLowerCase();
      updateStatusUI(`Status: Heard "${cmd}"`, "var(--color-focus)");

      if (lower.startsWith("search ") || lower.startsWith("add ")) {
          const topic = cmd.substring(lower.indexOf(" ") + 1).trim();
          if (topic) {
              speakText(`Searching details for topic ${topic}.`);
              window.addPresetTopic(topic);
          }
      }
      else if (lower === "play") {
          const audio = findSelector('audio');
          if (audio && audio.paused) window.toggleAudioPlayback();
      }
      else if (lower === "pause" || lower === "stop") {
          const audio = findSelector('audio');
          if (audio && !audio.paused) window.toggleAudioPlayback();
      }
      else if (lower === "contrast") {
          window.toggleContrastMode();
      }
      else if (lower === "help") {
          window.openHelpPanel();
      }
      else {
          speakText(`Sending query ${cmd}`);
          window.addPresetTopic(cmd);
      }
  }

  docScopes.forEach(scope => {
      scope.addEventListener('keydown', (e) => {
          const activeEl = scope.activeElement;
          const isTyping = activeEl && (
              activeEl.tagName === 'INPUT' ||
              activeEl.tagName === 'TEXTAREA' ||
              activeEl.isContentEditable
          );

          if (isTyping) {
              if (e.key === 'Escape') {
                  activeEl.blur();
                  speakText("Input exited.");
              }
              return;
          }

          if (e.key === ' ' || e.code === 'Space') {
              e.preventDefault();
              toggleSpeechListening();
          }
          else if (e.key === 'p' || e.key === 'P') {
              e.preventDefault();
              window.toggleAudioPlayback();
          }
          else if (e.key === 'c' || e.key === 'C') {
              e.preventDefault();
              window.toggleContrastMode();
          }
          else if (e.key === 'h' || e.key === 'H') {
              e.preventDefault();
              window.openHelpPanel();
          }
          else if (e.key === 'Escape') {
              if (SpeechSynthesisEngine) SpeechSynthesisEngine.cancel();
              const modal = findSelector('#shortcuts-modal');
              if (modal && modal.style.display === 'flex') {
                  window.closeHelpPanel();
              }
              if (isAwaitingInput && recognitionSession) {
                  recognitionSession.stop();
              }
          }
      });
  });

  let lastSyncState = "idle";
  setInterval(() => {
      const syncEl = findSelector('#state-sync-container');
      if (syncEl) {
          const state = syncEl.getAttribute('data-state');
          const topic = syncEl.getAttribute('data-topic');

          if (state !== lastSyncState) {
              if (state === "generating") {
                  speakText("Compiling custom audio news summaries for " + topic + ". Please wait.");
              } else if (state === "ready") {
                  playTone(523.25, 0.25);
                  speakText("Audio summary generated successfully. Starting broadcast playback.");

                  setTimeout(() => {
                      const audio = findSelector('audio');
                      if (audio && audio.paused) {
                          audio.play().catch(err => console.log("Waiting for user gesture activation."));
                      }
                  }, 800);
              }
              lastSyncState = state;
          }
      }
  }, 1000);
  </script>
  """, unsafe_allow_html=True)

if __name__ == "__main__":
  main()
