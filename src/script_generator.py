"""Script, scene, title, and caption generator for Hindi Tech Reels.

Supports:
1. Google Gemini API (Free Tier via Google AI Studio)
2. Local Ollama LLM (100% offline & free)
3. Live free Hacker News tech headline fetcher (no API key required)
4. Built-in fallback scripts across coding, AI, market, and tech news
"""

from __future__ import annotations

import json
import random
import re
from dataclasses import asdict, dataclass, field
from typing import Any

import requests

from .config import Settings

CATEGORIES = ("coding", "ai", "market", "news")


@dataclass
class ReelScene:
    """Single animated scene synchronized with a segment of Hindi voiceover."""

    heading: str
    card_type: str  # "comparison" | "code" | "stat" | "bullets"
    narration: str  # Spoken Hindi (Devanagari) for natural TTS pronunciation
    caption: str = ""
    bullets: list[str] = field(default_factory=list)
    left_title: str = ""
    left_points: list[str] = field(default_factory=list)
    right_title: str = ""
    right_points: list[str] = field(default_factory=list)
    code_lang: str = "python"
    code_lines: list[str] = field(default_factory=list)
    stat_value: str = ""
    stat_label: str = ""


@dataclass
class ReelScript:
    """Complete structured content for one Instagram Reel."""

    category: str
    topic: str
    hook_title: str
    hook_subtitle: str
    hook_narration: str
    scenes: list[ReelScene]
    cta_text: str
    cta_narration: str
    ig_title: str
    ig_caption: str
    hashtags: list[str]

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    def full_instagram_caption(self) -> str:
        tags = " ".join(
            tag if tag.startswith("#") else f"#{tag}" for tag in self.hashtags
        )
        return f"{self.ig_title}\n\n{self.ig_caption}\n\n{tags}".strip()


def fetch_trending_tech_news(limit: int = 5) -> list[dict[str, str]]:
    """Fetch top tech headlines from Hacker News Firebase API (100% free, no key)."""
    try:
        resp = requests.get(
            "https://hacker-news.firebaseio.com/v0/topstories.json", timeout=8
        )
        resp.raise_for_status()
        story_ids = resp.json()[:20]
        stories: list[dict[str, str]] = []
        for sid in story_ids:
            if len(stories) >= limit:
                break
            item_resp = requests.get(
                f"https://hacker-news.firebaseio.com/v0/item/{sid}.json", timeout=6
            )
            if not item_resp.ok:
                continue
            item = item_resp.json() or {}
            title = (item.get("title") or "").strip()
            if title and item.get("type") == "story":
                stories.append(
                    {
                        "title": title,
                        "url": item.get("url", ""),
                        "score": str(item.get("score", 0)),
                    }
                )
        return stories
    except Exception:
        return []


def _build_llm_prompt(category: str, topic: str, news_context: str = "") -> str:
    extra = f"\nLive Tech News Context:\n{news_context}\n" if news_context else ""
    return f"""You are a viral Indian tech Instagram Reels creator (like @road.to.offer / tech explainers in Hindi).
Create a punchy, educational 30-45 second Instagram Reel in Hindi/Hinglish for the category "{category}" on the topic: "{topic}".
{extra}
STRICT RULES:
1. "hook_narration", every scene's "narration", and "cta_narration" MUST be written in natural conversational **Hindi (Devanagari script)** with common English tech terms kept natural (e.g. "API", "AI", "loop", "Python", "GPU", "market") so Hindi TTS sounds natural and energetic.
2. Keep ALL on-screen text ("hook_title", "hook_subtitle", "heading", "bullets", "left_title", "left_points", "right_title", "right_points", "code_lines", "stat_value", "stat_label", "cta_text", "caption") in crisp **English / Hinglish (Latin script)** so it looks ultra-clean on dark tech motion-graphics cards.
3. Keep on-screen text concise (short phrases, max 6-8 words per bullet, max 6 lines of code).
4. Include 3 to 4 scenes using a mix of card_type values: "comparison", "code", "stat", "bullets".
5. Return ONLY valid JSON matching this exact schema (no markdown fences, no commentary):

{{
  "category": "{category}",
  "topic": "{topic}",
  "hook_title": "Short punchy 2-5 word title",
  "hook_subtitle": "Short 3-6 word subtitle",
  "hook_narration": "Energetic 1-sentence Hindi hook (8-14 words)",
  "scenes": [
    {{
      "heading": "Card Heading",
      "card_type": "comparison",
      "narration": "2 short crisp Hindi sentences explaining this card.",
      "caption": "Short Hinglish takeaway",
      "bullets": [],
      "left_title": "Option A",
      "left_points": ["Point 1", "Point 2"],
      "right_title": "Option B",
      "right_points": ["Point 1", "Point 2"],
      "code_lang": "python",
      "code_lines": [],
      "stat_value": "",
      "stat_label": ""
    }}
  ],
  "cta_text": "Save & Follow for Daily Tech!",
  "cta_narration": "Short Hindi call to action to save the reel and follow.",
  "ig_title": "Catchy Reel Title with 1 emoji",
  "ig_caption": "2-3 lines Hindi/Hinglish Instagram caption summarizing the value + question for comments.",
  "hashtags": ["techhindi", "coding", "ai", "technews", "programming", "developers"]
}}"""


def _extract_json(raw_text: str) -> dict[str, Any]:
    """Extract JSON object from an LLM response even if wrapped in code fences."""
    cleaned = raw_text.strip()
    fence_match = re.search(r"```(?:json)?\s*(\{.*\})\s*```", cleaned, re.DOTALL)
    if fence_match:
        cleaned = fence_match.group(1)
    else:
        start = cleaned.find("{")
        end = cleaned.rfind("}")
        if start != -1 and end != -1 and end > start:
            cleaned = cleaned[start : end + 1]
    return json.loads(cleaned)


def _call_gemini(prompt: str, settings: Settings) -> dict[str, Any]:
    headers = {"x-goog-api-key": settings.gemini_api_key}
    payload = {
        "contents": [{"parts": [{"text": prompt}]}],
        "generationConfig": {
            "temperature": 0.7,
            "responseMimeType": "application/json",
        },
    }
    models_to_try = [settings.gemini_model]
    for fallback_model in ("gemini-3.5-flash-lite", "gemini-flash-latest"):
        if fallback_model not in models_to_try:
            models_to_try.append(fallback_model)

    last_err: Exception | None = None
    for model_name in models_to_try:
        url = (
            f"https://generativelanguage.googleapis.com/v1beta/models/"
            f"{model_name}:generateContent"
        )
        try:
            resp = requests.post(url, headers=headers, json=payload, timeout=45)
            if resp.status_code == 404:
                continue
            resp.raise_for_status()
            data = resp.json()
            text = data["candidates"][0]["content"]["parts"][0]["text"]
            return _extract_json(text)
        except Exception as exc:
            last_err = exc
    raise RuntimeError(f"All Gemini models failed: {last_err}")


def _call_ollama(prompt: str, settings: Settings) -> dict[str, Any]:
    payload = {
        "model": settings.ollama_model,
        "prompt": prompt,
        "stream": False,
        "format": "json",
    }
    resp = requests.post(settings.ollama_url, json=payload, timeout=60)
    resp.raise_for_status()
    data = resp.json()
    return _extract_json(data["response"])


def _parse_script(data: dict[str, Any], fallback_category: str) -> ReelScript:
    scenes: list[ReelScene] = []
    for raw_scene in data.get("scenes", []):
        ctype = str(raw_scene.get("card_type", "bullets")).lower().strip()
        if ctype not in ("comparison", "code", "stat", "bullets"):
            ctype = "bullets"
        scenes.append(
            ReelScene(
                heading=str(raw_scene.get("heading", "Key Point")),
                card_type=ctype,
                narration=str(raw_scene.get("narration", "")),
                caption=str(raw_scene.get("caption", "")),
                bullets=[str(x) for x in raw_scene.get("bullets", [])][:5],
                left_title=str(raw_scene.get("left_title", "")),
                left_points=[str(x) for x in raw_scene.get("left_points", [])][:4],
                right_title=str(raw_scene.get("right_title", "")),
                right_points=[str(x) for x in raw_scene.get("right_points", [])][:4],
                code_lang=str(raw_scene.get("code_lang", "python")),
                code_lines=[str(x) for x in raw_scene.get("code_lines", [])][:7],
                stat_value=str(raw_scene.get("stat_value", "")),
                stat_label=str(raw_scene.get("stat_label", "")),
            )
        )

    return ReelScript(
        category=str(data.get("category", fallback_category)).lower(),
        topic=str(data.get("topic", "Tech Update")),
        hook_title=str(data.get("hook_title", "Tech Secret!")),
        hook_subtitle=str(data.get("hook_subtitle", "30 Second Breakdown")),
        hook_narration=str(data.get("hook_narration", "चलिए आज एक कमाल का टेक कॉन्सेप्ट समझते हैं।")),
        scenes=scenes,
        cta_text=str(data.get("cta_text", "Save & Follow for Daily Tech!")),
        cta_narration=str(
            data.get(
                "cta_narration",
                "रील काम की लगी हो तो सेव करें और रोज़ ऐसी टेक वीडियो के लिए फॉलो करें।",
            )
        ),
        ig_title=str(data.get("ig_title", "Tech Breakdown 🚀")),
        ig_caption=str(data.get("ig_caption", "")),
        hashtags=[str(t).lstrip("#") for t in data.get("hashtags", [])][:12],
    )


def _fallback_scripts() -> dict[str, list[dict[str, Any]]]:
    """High-craft built-in Hindi tech scripts so the pipeline works offline too."""
    return {
        "coding": [
            {
                "category": "coding",
                "topic": "for vs while loop",
                "hook_title": "for vs while loop?",
                "hook_subtitle": "90% Beginners Confuse This",
                "hook_narration": "इंटरव्यू में अगर आपने कह दिया कि फॉर और वाइल लूप सेम हैं, तो वहीं फंस जाएंगे।",
                "scenes": [
                    {
                        "heading": "Exact Difference",
                        "card_type": "comparison",
                        "narration": "जब आपको पहले से पता हो कि कोड कितनी बार चलाना है, तब फॉर लूप यूज़ करें। लेकिन जब सिर्फ कंडीशन पता हो और काउंट नहीं, तब वाइल लूप बेस्ट है।",
                        "caption": "Count pata hai -> for | Condition pata hai -> while",
                        "left_title": "FOR LOOP",
                        "left_points": ["Fixed count pata hai", "Arrays & ranges", "Clean 1-line setup"],
                        "right_title": "WHILE LOOP",
                        "right_points": ["Sirf condition pata hai", "User input / streams", "Runs until False"],
                    },
                    {
                        "heading": "Real Code Example",
                        "card_type": "code",
                        "narration": "पायथन में फॉर लूप रेंज के साथ पांच बार चलता है, जबकि वाइल लूप तब तक चलता है जब तक यूज़र स्टॉप न लिखे।",
                        "caption": "Python for vs while in action",
                        "code_lang": "python",
                        "code_lines": [
                            "# Known iterations -> for",
                            "for i in range(5):",
                            "    process(i)",
                            "",
                            "# Unknown count -> while",
                            "while cmd != 'stop':",
                            "    cmd = get_input()",
                        ],
                    },
                    {
                        "heading": "Interview Cheat Sheet",
                        "card_type": "bullets",
                        "narration": "और अगर कोड कम से कम एक बार हर हाल में चलाना हो, तो डू वाइल का लॉजिक यूज़ होता है।",
                        "caption": "Kam se kam 1 baar -> do-while",
                        "bullets": [
                            "Count fixed -> for loop",
                            "Condition based -> while loop",
                            "At least 1 run -> do...while",
                            "Avoid infinite loops: update state!",
                        ],
                    },
                ],
                "cta_text": "Save & Comment 'DSA' for Part 2!",
                "cta_narration": "इस रील को सेव करें और कोडिंग के ऐसे ही आसान वीडियो के लिए फॉलो करें।",
                "ig_title": "for vs while loop — 30 सेकंड में पक्का करें 🔁",
                "ig_caption": "Count पता है → for\nसिर्फ Condition पता है → while\nकम से कम 1 बार → do...while\n\nकमेंट में बताओ अगला टॉपिक कौन सा चाहिए?",
                "hashtags": ["codinghindi", "python", "dsa", "programming", "btech", "techhindi"],
            }
        ],
        "ai": [
            {
                "category": "ai",
                "topic": "AI Agents vs Normal Chatbots",
                "hook_title": "Chatbot vs AI Agent",
                "hook_subtitle": "2026 Ka Sabse Bada Shift",
                "hook_narration": "नॉर्मल चैटबॉट और एआई एजेंट एक जैसे नहीं हैं, और यही फर्क टेक की दुनिया बदल रहा है।",
                "scenes": [
                    {
                        "heading": "What Changed?",
                        "card_type": "comparison",
                        "narration": "चैटबॉट सिर्फ आपके सवाल का जवाब टेक्स्ट में देता है। लेकिन एआई एजेंट खुद प्लान बनाता है, टूल्स चलाता है, और पूरा काम खत्म करके लाता है।",
                        "caption": "Chatbot talks | AI Agent executes",
                        "left_title": "CHATBOT",
                        "left_points": ["Sirf text reply", "Human does the work", "Single step Q&A"],
                        "right_title": "AI AGENT",
                        "right_points": ["Plans & reasons", "Uses APIs & tools", "Completes full tasks"],
                    },
                    {
                        "heading": "How Agents Work",
                        "card_type": "bullets",
                        "narration": "हर एआई एजेंट तीन स्टेप में काम करता है: गोल समझना, कोड या ब्राउज़र टूल चुनना, और रिजल्ट चेक करके सुधारना।",
                        "caption": "Plan -> Act -> Verify Loop",
                        "bullets": [
                            "1. Goal ko steps mein break karna",
                            "2. Code, Web ya API tools chalana",
                            "3. Errors dekh kar khud fix karna",
                        ],
                    },
                    {
                        "heading": "Developer Impact",
                        "card_type": "stat",
                        "narration": "इसलिए आज सिर्फ प्रॉम्प्ट लिखना काफी नहीं है, आपको एजेंट वर्कफ़्लो और एपीआई इंटीग्रेशन सीखना होगा।",
                        "caption": "Learn Agentic Workflows & APIs",
                        "stat_value": "10x",
                        "stat_label": "Faster workflows when AI uses real tools",
                    },
                ],
                "cta_text": "Follow for Free AI Build Guides!",
                "cta_narration": "अगर आप फ्री में खुद का एआई एजेंट बनाना सीखना चाहते हैं, तो रील सेव करें और फॉलो करें।",
                "ig_title": "Chatbot vs AI Agent — असली फर्क समझो 🤖",
                "ig_caption": "2026 में सिर्फ चैटिंग नहीं, AI Agents खुद कोड लिखकर और टूल्स चलाकर पूरा काम कर रहे हैं।\n\nक्या आपने कोई AI Agent बनाया है? कमेंट में बताएं!",
                "hashtags": ["aihindi", "aiagents", "artificialintelligence", "techhindi", "coding", "futuretech"],
            }
        ],
        "market": [
            {
                "category": "market",
                "topic": "Tech Hiring Shift: Skills Over Degrees",
                "hook_title": "Tech Market Reality",
                "hook_subtitle": "Kya Coding Jobs Khatam Ho Rahi Hain?",
                "hook_narration": "क्या एआई की वजह से टेक मार्केट में कोडिंग जॉब्स खत्म हो रही हैं? डेटा कुछ और कहता है।",
                "scenes": [
                    {
                        "heading": "Market Shift",
                        "card_type": "comparison",
                        "narration": "बेसिक कॉपी-पेस्ट कोडिंग की डिमांड ज़रूर गिरी है, लेकिन जो डेवलपर सिस्टम डिज़ाइन, एआई टूल्स और रियल प्रॉब्लम सॉल्व कर सकते हैं, उनकी डिमांड तेज़ी से बढ़ी है।",
                        "caption": "Basic coding down | AI-native devs up",
                        "left_title": "LOW DEMAND",
                        "left_points": ["Basic CRUD templates", "Zero AI workflow", "Sirf theory knowledge"],
                        "right_title": "HIGH DEMAND",
                        "right_points": ["System design & APIs", "AI + Automation skills", "Production debugging"],
                    },
                    {
                        "heading": "What Companies Want",
                        "card_type": "bullets",
                        "narration": "टेक कंपनियां अब ऐसे इंजीनियर्स ढूंढ रही हैं जो एक हफ्ते का काम दो दिन में शिप कर सकें।",
                        "caption": "Ship faster with strong fundamentals",
                        "bullets": [
                            "Strong DSA + Backend basics",
                            "AI copilots & automation mastery",
                            "Live deployed projects on GitHub",
                        ],
                    },
                ],
                "cta_text": "Save & Share with a Tech Friend!",
                "cta_narration": "ये रील अपने किसी डेवलपर दोस्त के साथ शेयर करें और डेली टेक मार्केट अपडेट्स के लिए फॉलो करें।",
                "ig_title": "Tech Market Reality 2026 — Jobs Khatam Ya Shift? 📈",
                "ig_caption": "टेक जॉब्स खत्म नहीं हो रहीं, बल्कि स्किल्स का स्टैंडर्ड बदल रहा है।\n\nआप किस स्किल पर फोकस कर रहे हैं? कमेंट करें!",
                "hashtags": ["techmarket", "softwareengineer", "techhindi", "careertips", "indiantech", "coding"],
            }
        ],
        "news": [
            {
                "category": "news",
                "topic": "Open-Source Local AI Models Explosion",
                "hook_title": "Big AI Tech News!",
                "hook_subtitle": "Free Local AI Models Beat Paid APIs?",
                "hook_narration": "टेक वर्ल्ड की बड़ी खबर: अब महंगे पेड एआई मॉडल की जगह फ्री ओपन-सोर्स मॉडल्स लैपटॉप पर ही चलने लगे हैं।",
                "scenes": [
                    {
                        "heading": "Why It Matters",
                        "card_type": "bullets",
                        "narration": "नए ओपन-वेट मॉडल्स कम रैम में तेज़ कोडिंग और रीजनिंग दे रहे हैं, जिससे स्टार्टअप्स और स्टूडेंट्स का एपीआई खर्च ज़ीरो हो रहा है।",
                        "caption": "Zero API cost + Full privacy",
                        "bullets": [
                            "Runs offline via Ollama",
                            "Zero monthly API bills",
                            "100% data privacy on your PC",
                        ],
                    },
                    {
                        "heading": "Zero Cost Stack",
                        "card_type": "stat",
                        "narration": "सिर्फ आठ जीबी रैम वाले लैपटॉप पर भी अब आप अपना खुद का फ्री कोडिंग और कंटेंट असिस्टेंट चला सकते हैं।",
                        "caption": "Free local AI on regular laptops",
                        "stat_value": "₹0",
                        "stat_label": "Monthly cost with local open-source AI",
                    },
                ],
                "cta_text": "Follow for Daily Tech News!",
                "cta_narration": "रोज़ की बड़ी टेक और एआई न्यूज़ हिंदी में पाने के लिए अभी फॉलो करें।",
                "ig_title": "Free Local AI Models — टेक वर्ल्ड की बड़ी अपडेट ⚡",
                "ig_caption": "अब बिना महंगे सब्सक्रिप्शन के भी आप Ollama से लोकल AI अपने लैपटॉप पर चला सकते हैं।\n\nक्या आप लोकल AI ट्राई करेंगे?",
                "hashtags": ["technews", "ainews", "opensource", "ollama", "techhindi", "ai"],
            }
        ],
    }


TOPIC_IDEAS: dict[str, list[str]] = {
    "coding": [
        "REST API vs GraphQL vs gRPC",
        "Git Merge vs Git Rebase Explained",
        "SQL vs NoSQL: When to Choose Which",
        "Docker Containers vs Virtual Machines",
        "JWT vs Session Authentication",
        "Sync vs Async Programming in Python",
        "Redis Caching: Why Apps Feel 10x Faster",
        "Clean Code: 3 Mistakes Beginners Make",
        "Time Complexity O(1) vs O(n) vs O(log n)",
        "WebSockets vs Polling for Real-Time Apps",
    ],
    "ai": [
        "AI Agents vs Normal Chatbots",
        "How RAG (Retrieval-Augmented Generation) Works",
        "Fine-Tuning vs Prompt Engineering vs RAG",
        "Running Free Local LLMs with Ollama",
        "Model Context Protocol (MCP) Explained Simply",
        "Tokens & Context Window: Why AI Forgets",
        "AI Coding Copilots: How to Use Them Right",
        "Multimodal AI: Text, Image, Voice & Video",
    ],
    "market": [
        "Tech Hiring Shift: Skills Over Degrees in 2026",
        "Why Startups Prefer AI-Native Developers",
        "Nvidia vs AMD vs Custom AI Chips Market",
        "SaaS vs AI Agents Business Model Shift",
        "Open-Source AI vs Closed AI Pricing War",
        "Remote Tech Jobs & Global Freelance Demand",
        "Why Cloud Bills Drop with Edge Computing",
    ],
    "news": [
        "Open-Source Local AI Models Explosion",
        "AI Browser & Desktop Agents Taking Over Workflows",
        "New Fast Inference Chips Reshaping AI Costs",
    ],
}


def _fetch_recent_ig_text(settings: Settings) -> str:
    """Fetch recent Instagram post captions so stateless cloud runs avoid repeats."""
    if not (settings.ig_user_id and settings.ig_access_token):
        return ""
    try:
        resp = requests.get(
            f"{settings.ig_graph_base_url}/{settings.ig_graph_version}/{settings.ig_user_id}/media",
            params={"fields": "caption", "limit": 20, "access_token": settings.ig_access_token},
            timeout=10,
        )
        if not resp.ok:
            return ""
        items = resp.json().get("data", [])
        return " ".join(str(it.get("caption", "")).lower() for it in items)
    except Exception:
        return ""


def _pick_fresh_topic(category: str, settings: Settings, exclude_topics: set[str] | None = None) -> str:
    """Pick a topic not yet used locally or in recent Instagram posts."""
    local_names = (
        " ".join(p.name.lower() for p in settings.output_dir.iterdir())
        if settings.output_dir.exists()
        else ""
    )
    ig_text = _fetch_recent_ig_text(settings)
    seen_blob = f"{local_names} {ig_text}"
    excluded = exclude_topics or set()

    candidates = TOPIC_IDEAS.get(category, TOPIC_IDEAS["ai"])
    unused = [
        t
        for t in candidates
        if t not in excluded
        and re.sub(r"[^a-zA-Z0-9]+", "-", t.lower()).strip("-")[:24] not in seen_blob
        and t.lower().split(":")[0] not in seen_blob
    ]
    if unused:
        return random.choice(unused)
    remaining = [t for t in candidates if t not in excluded]
    return random.choice(remaining or candidates)


def generate_script(
    settings: Settings,
    category: str = "ai",
    topic: str | None = None,
    exclude_topics: set[str] | None = None,
) -> ReelScript:
    """Generate a structured Hindi ReelScript using Gemini, Ollama, or built-in fallback."""
    cat = category.lower().strip()
    if cat not in CATEGORIES:
        cat = "ai"

    news_context = ""
    chosen_topic = (topic or "").strip()

    if cat == "news" and not chosen_topic:
        stories = fetch_trending_tech_news(limit=3)
        if stories:
            top_story = stories[0]
            chosen_topic = top_story["title"]
            news_context = "\n".join(
                f"- {s['title']} (score: {s['score']})" for s in stories
            )

    if not chosen_topic:
        chosen_topic = _pick_fresh_topic(cat, settings, exclude_topics=exclude_topics)

    prompt = _build_llm_prompt(cat, chosen_topic, news_context=news_context)

    if settings.gemini_api_key:
        try:
            raw = _call_gemini(prompt, settings)
            return _parse_script(raw, cat)
        except Exception as exc:
            print(f"[script_generator] Gemini call failed ({exc}); trying fallback...")

    # Try local Ollama if available
    try:
        raw = _call_ollama(prompt, settings)
        return _parse_script(raw, cat)
    except Exception:
        pass

    # Built-in offline fallback
    bank = _fallback_scripts()
    choice = random.choice(bank.get(cat, bank["ai"]))
    return _parse_script(choice, cat)
