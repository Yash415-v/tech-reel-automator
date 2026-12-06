# 100% Free Hindi Tech Reel Automator

Automated end-to-end Instagram Reels pipeline for **Coding, AI, Tech Market, and Tech News** in **Hindi voiceover** — built with 100% free tools and free API tiers.

## What It Automates
1. **Script, Title & Caption**: Uses **Google Gemini API (Free Tier)** or **Ollama (100% Local)** — plus a live free **Hacker News** fetcher for `news`, and built-in offline scripts so you can test immediately.
2. **Hindi Voiceover**: Uses free **Microsoft Edge TTS** (`hi-IN-MadhurNeural` or `hi-IN-SwaraNeural`) with segment-exact timing.
3. **Dark Motion-Graphics Editing**: Renders `1080×1920` @ `30fps` dark-mode animated cyber-road & tech glass cards (comparison cards, syntax-colored code blocks, stats, animated bullet lists, progress bar, and safe-zone captions) via Pillow + NumPy + bundled FFmpeg.
4. **Auto-Publishing (Free & Safe)**: Uploads temporarily to **Cloudinary (Free Tier)**, publishes via the official **Instagram Graph API** (`REELS`), and deletes the temporary Cloudinary file afterward.

---

## Quick Start (Test Locally First)

```powershell
cd C:\Users\dell\.gemini\antigravity\scratch\tech-reel-automator
.\.venv\Scripts\python.exe -m src.main --category coding
```

Other categories & options:
```powershell
.\.venv\Scripts\python.exe -m src.main --category ai
.\.venv\Scripts\python.exe -m src.main --category market
.\.venv\Scripts\python.exe -m src.main --category news
.\.venv\Scripts\python.exe -m src.main --category ai --topic "How RAG Works in 30 Seconds"
.\.venv\Scripts\python.exe -m src.main --category coding --voice hi-IN-SwaraNeural
```

Every run creates a timestamped folder inside `output/` containing:
- `reel.mp4` (ready for Instagram Reels)
- `caption.txt` (title + Hindi/Hinglish caption + hashtags)
- `script.json` (structured script & scene data)

### Optional Free Background Music
Drop any royalty-free `.mp3` or `.wav` (e.g., from Pixabay Music) into `assets\music\`. The renderer automatically loops it and lowers its volume to `10%` behind the Hindi voiceover.

---

## Setup Free Keys for Full Auto-Pilot (`--publish`)

Copy `.env.example` to `.env`:
```powershell
Copy-Item .env.example .env
```

### 1. Free Script AI (`GEMINI_API_KEY`)
1. Go to [Google AI Studio](https://aistudio.google.com/) and click **Create API key** (free tier).
2. Paste it into `GEMINI_API_KEY=` in `.env`.
*(Or install [Ollama](https://ollama.com/) locally for 100% offline script generation.)*

### 2. Free Temporary Video Hosting (`CLOUDINARY_*`)
Instagram's official API requires a public `https://` URL for your `.mp4`:
1. Create a free account at [Cloudinary](https://cloudinary.com/).
2. Copy **Cloud Name**, **API Key**, and **API Secret** from your Cloudinary Dashboard into `.env`.
3. The script automatically deletes the uploaded clip right after Instagram finishes importing it, keeping your free quota nearly empty.

### 3. Free Instagram API with Instagram Login (`IG_USER_ID`, `IG_ACCESS_TOKEN`) — **No Facebook Page Required**
Meta supports **Instagram API with Instagram Login** (`https://graph.instagram.com`), so you do **not** need to link a Facebook Page:
1. Switch your Instagram account to a free **Creator** or **Business** account (Instagram Settings → Account type and tools).
2. Go to [Meta for Developers](https://developers.facebook.com/) → **Create App** → choose **Instagram** (`Instagram API with Instagram Login`).
3. Enable permissions: `instagram_business_basic` and `instagram_business_content_publish`.
4. Generate your **Instagram User Access Token** (for your own account) and note your `IG_USER_ID`.
5. Paste them into `.env` (keep `IG_GRAPH_BASE_URL=https://graph.instagram.com`), then run:
```powershell
.\.venv\Scripts\python.exe -m src.main --category auto --publish
```

---

## Free Cloud Schedule + Telegram Phone Approval (GitHub Actions — Zero Laptop Needed)

The workflow in [.github/workflows/daily_reel.yml](.github/workflows/daily_reel.yml) runs every day at **6:00 AM IST** (`00:30 UTC`) on GitHub's free Linux runners:

1. **Create your free Telegram Bot (1 min on phone):**
   - Message `@BotFather` on Telegram → `/newbot` → copy your **Bot Token** (`TELEGRAM_BOT_TOKEN`).
   - Open your new bot and send `/start`.
   - Find your `TELEGRAM_CHAT_ID` locally by running:
     ```powershell
     .\.venv\Scripts\python.exe -m src.main --telegram-init
     ```
2. **Create a Private GitHub Repository** and upload the project files (never upload `.env`, `.venv/`, or `output/` — `.gitignore` excludes them).
3. **Add Repository Secrets** in GitHub → **Settings → Secrets and variables → Actions**:
   - `GEMINI_API_KEY`
   - `CLOUDINARY_CLOUD_NAME`, `CLOUDINARY_API_KEY`, `CLOUDINARY_API_SECRET`
   - `IG_USER_ID`, `IG_ACCESS_TOKEN`
   - `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID`
4. Every morning at **6:00 AM IST**, GitHub Actions renders a fresh Reel and sends it to your Telegram on your phone with **✅ Upload to Instagram**, **🔄 Regenerate New Topic**, and **❌ Skip Today** buttons!
5. Once GitHub Actions is active, disable the local Windows task (`schtasks /Delete /TN "TechReelAutomatorDaily" /F`) so you don't double-post.

---

## Free Local Daily Schedule (Windows Task Scheduler)
To run automatically every day for free:
1. Open **Task Scheduler** → **Create Basic Task** → Daily at your preferred time.
2. Action: **Start a program**
   - Program/script: `C:\Users\dell\.gemini\antigravity\scratch\tech-reel-automator\run_reel.bat`
   - Arguments: `ai --publish`
   - Start in: `C:\Users\dell\.gemini\antigravity\scratch\tech-reel-automator`
