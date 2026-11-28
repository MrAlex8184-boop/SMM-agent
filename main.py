import os
import re
import io
import json
import textwrap
from datetime import datetime, timezone, timedelta
from concurrent.futures import ThreadPoolExecutor, as_completed

import requests
from bs4 import BeautifulSoup
from PIL import Image, ImageDraw, ImageFont, ImageFilter

# --- ASOSIY SOZLAMALAR ---
TELEGRAM_BOT_TOKEN = os.environ["TELEGRAM_BOT_TOKEN"]
GEMINI_API_KEY = os.environ["GEMINI_API_KEY"]
GROQ_API_KEY = os.environ.get("GROQ_API_KEY", "").strip()
POST_MODE_INPUT = os.environ.get("POST_MODE", "auto").strip().lower()

TARGET_CHANNEL = "@yordammarkaz"
CHANNEL_LINK = "https://t.me/yordammarkaz"
HISTORY_FILE = "history.json"
IMAGE_PATH = "poster.png"

# 1. Turistik va biznes vizalar uchun saralangan kanallar (XBA va Umra kanallari olib tashlangan)
VISA_CHANNELS = [
    "grandviza", "americauz_vc", "visalab_uz", "visacentuz", "visa4you_uz",
    "VisaInfoUz", "mirmuhammad_ergashev", "getvisauzb", "yevropa_orzusi",
    "canadali", "bestglobalize", "international_migration_line",
    "germaniyada_uzbeklar", "talimvizasi", "humogroupofficial",
    "humovizamarkazi", "USAUzbekistan", "ukinuzbekistan", "uzbekmfa",
    "uzbektourismofficial", "green_card_yangiliklari",
    "SamarkandTourism_Official", "bahromismailov", "shustrusa",
    "koreyavizastudent", "ganiev_tarjimon", "globuz_vizachi",
    "tlscontact_tashkent", "garant_immigration", "teachernobleman",
    "mingazov_lawyer", "easy_visa_consulting", "globalconsult_uzb",
    "buran_consult"
]

# 2. Sayohat va goryachiy turlar uchun kanallar (Umra kanallari olib tashlangan)
TOUR_CHANNELS = [
    "visatouruz", "engarzonbiletchi", "saftravel", "asialux",
    "kompastour_uz", "funsun_uz", "easybooking_uz", "prestige_travel_uz",
    "uzbektourismofficial", "SamarkandTourism_Official", "uzairways"
]

# Qat'iyan taqiqlangan mavzular: ish vakansiyalari, XBA, Umra va Haj
BLOCKED_KEYWORDS = [
    "vakansiya", "ish o'rin", "ish o‘rin", "ishchi kerak", "xodim kerak",
    "oylik maosh", "maosh:", "soatiga $", "soatiga €", "xususiy bandlik",
    "xba", "mavsumiy ish", "eps-topik", "eps topik", "ishga taklif",
    "zavodga", "fabrikaga", "qurilishga", "issiqxonaga", "fermaga",
    "qadoqlash", "haydovchi kerak", "oshpaz kerak", "ishchi vizasi",
    "ish vizasi", "ishga joylash", "umra", "haj ", "xaj ", "hajga",
    "xajga", "umraga", "ziyorat tur", "makka", "madina", "ehrom"
]

TEASER_ONLY_PHRASES = [
    "faylni yuklab oling", "pdf faylda", "pastdagi faylda",
    "qo'llanmani yuklab", "qo‘llanmani yuklab", "chek-listni yuklab",
    "ro'yxatni yuklab", "ro‘yxatni yuklab"
]

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
}

WIKI_HEADERS = {
    "User-Agent": "YordamMarkazTravelBot/1.0 (https://t.me/yordammarkaz)"
}


def determine_mode() -> str:
    if POST_MODE_INPUT in ("tours", "visa"):
        return POST_MODE_INPUT
    tashkent_hour = datetime.now(timezone(timedelta(hours=5))).hour
    return "tours" if tashkent_hour < 12 else "visa"


def contains_blocked_topic(text: str) -> bool:
    lowered = f" {text.lower()} "
    return any(kw in lowered for kw in BLOCKED_KEYWORDS)


def is_valid_source_post(text: str, mode: str) -> bool:
    if contains_blocked_topic(text):
        return False
    lowered = text.lower()
    if mode == "visa" and len(text) < 220 and any(p in lowered for p in TEASER_ONLY_PHRASES):
        return False
    return True


def fetch_channel_posts(username: str, mode: str, hours_limit: int = 48) -> list[str]:
    url = f"https://t.me/s/{username}"
    posts = []
    now_utc = datetime.now(timezone.utc)
    try:
        resp = requests.get(url, headers=HEADERS, timeout=12)
        if resp.status_code != 200:
            return []
        soup = BeautifulSoup(resp.text, "html.parser")
        wraps = soup.select(".tgme_widget_message_wrap")[-5:]
        for w in wraps:
            has_doc = w.select_one(".tgme_widget_message_document") is not None
            time_tag = w.select_one("time[datetime]")
            if time_tag and time_tag.has_attr("datetime"):
                try:
                    msg_dt = datetime.fromisoformat(time_tag["datetime"])
                    if (now_utc - msg_dt).total_seconds() > hours_limit * 3600:
                        continue
                except ValueError:
                    pass
            text_div = w.select_one(".tgme_widget_message_text")
            if not text_div:
                continue
            for br in text_div.find_all("br"):
                br.replace_with("\n")
            text = re.sub(r"\n{3,}", "\n\n", text_div.get_text()).strip()

            if has_doc and len(text) < 350:
                continue
            if len(text) >= 85 and is_valid_source_post(text, mode):
                posts.append(f"[@{username}]: {text[:1000]}")
    except Exception:
        return []
    return posts


def gather_telegram_news(mode: str) -> list[str]:
    target_list = TOUR_CHANNELS if mode == "tours" else VISA_CHANNELS
    collected = []
    with ThreadPoolExecutor(max_workers=8) as executor:
        futures = {executor.submit(fetch_channel_posts, ch, mode, 48): ch for ch in target_list}
        for future in as_completed(futures):
            collected.extend(future.result())

    if len(collected) < 6:
        with ThreadPoolExecutor(max_workers=8) as executor:
            futures = {executor.submit(fetch_channel_posts, ch, mode, 120): ch for ch in target_list}
            for future in as_completed(futures):
                collected.extend(future.result())

    return collected[:30]


def load_history() -> list[str]:
    if os.path.exists(HISTORY_FILE):
        try:
            with open(HISTORY_FILE, "r", encoding="utf-8") as f:
                data = json.load(f)
                return data if isinstance(data, list) else []
        except Exception:
            return []
    return []


def save_history(history: list[str], new_topic: str) -> None:
    updated = ([new_topic] + history)[:30]
    with open(HISTORY_FILE, "w", encoding="utf-8") as f:
        json.dump(updated, f, ensure_ascii=False, indent=2)


def get_gemini_models() -> list[str]:
    fallback = [
        "models/gemini-2.5-flash",
        "models/gemini-flash-latest",
        "models/gemini-3-flash-preview",
        "models/gemini-flash-lite-latest",
    ]
    try:
        resp = requests.get(
            f"https://generativelanguage.googleapis.com/v1beta/models?key={GEMINI_API_KEY}",
            timeout=15,
        )
        if resp.ok:
            dynamic = []
            for m in resp.json().get("models", []):
                name = m.get("name", "")
                methods = m.get("supportedGenerationMethods", [])
                if (
                    "generateContent" in methods
                    and ("flash" in name.lower() or "pro" in name.lower())
                    and not any(x in name.lower() for x in ["image", "tts", "audio", "embedding", "computer"])
                ):
                    dynamic.append(name)
            dynamic.sort(key=lambda n: ("lite" in n.lower(), "pro" in n.lower(), "preview" in n.lower()))
            seen = set()
            ordered = []
            for m in dynamic + fallback:
                if m not in seen:
                    seen.add(m)
                    ordered.append(m)
            return ordered
    except Exception:
        pass
    return fallback


def search_google_via_gemini(mode: str) -> str:
    tashkent_date = datetime.now(timezone(timedelta(hours=5))).strftime("%Y-%m-%d")

    if mode == "tours":
        search_prompt = f"""
Bugungi sana: {tashkent_date}.
Google Search orqali O'zbekistondagi turoperatorlar va turagentliklarning (Fun&Sun Uzbekistan / funsun.uz, EasyBooking / easybooking.uz, Mashhur Travel, Saf Travel, Asialux Travel, Kompas Tour, Prestige Travel) oxirgi kunlardagi eng arzon dam olish va sayohat ("goryachiy") turlarini qidir.
MUHIM: Umra va Haj paketlarini QIDIRMA va KO'RSATMA! Faqat dengiz bo'yi, ekskursiya va dam olish turlarini (Misr, Dubay, Turkiya, Tailand, Vyetnam, Maldiv, Ozarbayjon, Gruziya, Malayziya, Xitoy va h.k.) top.
Har bir tur uchun: davlat/shahar, uchish sanasi yoki kunlar soni, mehmonxona, narxi (1 kishiga) va turagentlik nomi + telefon raqami yoki Telegram @username manzilini ko'rsat.
"""
    else:
        search_prompt = f"""
Bugungi sana: {tashkent_date}.
Google Search orqali O'zbekiston fuqarolari uchun eng so'nggi TURISTIK va BIZNES viza hamda xalqaro sayohat yangiliklarini qidir:
- Shengen (Yevropa), AQSH (B1/B2), Green Card (DV Lottery), Yaponiya, Braziliya, Turkiya, Buyuk Britaniya, Janubiy Koreya, Kanada vizalari yoki vizasiz rejim yangiliklari.
- Elchixonalar, TIV, TLScontact, VFS Global rasmiy xabarlari va hujjat topshirish talablari.
MUHIM: Ishchi vizalar, ish vakansiyalari va Umra/Haj haqida yozma.
Topilgan eng dolzarb 1-2 ta yangilikni aniq hujjat nomlari, to'lov miqdorlari va sanalari bilan batafsil yoz.
"""

    payload = {
        "contents": [{"parts": [{"text": search_prompt}]}],
        "tools": [{"google_search": {}}],
        "generationConfig": {"temperature": 0.3},
    }

    for model_name in get_gemini_models()[:3]:
        url = f"https://generativelanguage.googleapis.com/v1beta/{model_name}:generateContent?key={GEMINI_API_KEY}"
        try:
            resp = requests.post(url, json=payload, timeout=90)
            if resp.ok:
                parts = resp.json()["candidates"][0]["content"]["parts"]
                text = "\n".join(p.get("text", "") for p in parts if "text" in p).strip()
                if len(text) > 120 and not contains_blocked_topic(text):
                    print("Google Search bajarildi:", model_name)
                    return text
        except Exception:
            continue
    return ""


def build_editorial_prompt(mode: str, tg_news: list[str], google_research: str, history: list[str]) -> str:
    history_text = "\n".join(f"- {h}" for h in history) if history else "Hali post chiqarilmagan."
    tg_blob = "\n---\n".join(tg_news) if tg_news else "Telegram manbalardan qo'shimcha xabar olinmadi."
    google_blob = google_research if google_research else "Google qidiruv natijasi bo'sh."

    if mode == "tours":
        return f"""
Sen @yordammarkaz Telegram kanalining bosh muharririsan. Kanal faqat turizm, biznes vizalar va dam olish sayohatlari bilan shug'ullanadi.
Hozir ERTALABKI "GORYACHIY TURLAR" posti tayyorlanmoqda.

VAZIFA:
Quyidagi manbalardan BUGUNGI ENG QAYNOQ VA ARZON 4 yoki 5 TA DAM OLISH TURINI tanla (masalan: Misr, Dubay, Turkiya, Tailand, Vyetnam, Maldiv, Boku, Gruziya).

QAT'IY QOIDALAR:
1. UMRA, HAJ, ZIYORAT paketlari hamda ISH VAKANSIYALARI QAT'IYAN TAQIQLANGAN! Ularni umuman kiritma.
2. Post BITTA xabar sifatida rasm ostiga sig'ishi shart! Shuning uchun "post_text" uzunligi 700 dan 910 belgigacha bo'lsin (920 belgidan oshmasin!).
3. Kirish so'zlarini cho'zma — darhol 4 yoki 5 ta tur ro'yxatini ixcham, lekin to'liq yoz. Har bir turda:
   - Davlat bayrog'i emojisi va yo'nalish
   - Kunlar soni / uchish sanasi va mehmonxona (masalan: 7 kun, 4★ AI)
   - Narxi (1 kishi uchun)
   - Qaysi turagentlik taklifi ekani va bog'lanish uchun telefon raqami yoki Telegram @username manzili (manbada bo'lsa, albatta yoz!).
4. Avval chiqqan mavzularni takrorlama:
{history_text}
5. Sof o'zbek tilida (lotin alifbosida), faqat Telegram HTML teglari (<b>, <i>) bilan yoz. Oxiriga kanal havolasini qo'shma (dastur o'zi qo'shadi).

Javobni FAQAT quyidagi JSON formatida qaytar:
{{
  "topic_summary": "Qisqa mavzu nomi",
  "headline_top": "HAFTANING QAYNOQ",
  "headline_accent": "TURLARI",
  "subtitle": "YANGI SAYOHAT UFQLARI",
  "tours": [
    {{
      "country": "MISR",
      "price": "$420 dan",
      "image_query": "Sharm el Sheikh beach resort Red Sea Egypt"
    }},
    {{
      "country": "DUBAY",
      "price": "$390 dan",
      "image_query": "Burj Al Arab Dubai skyline beach"
    }},
    {{
      "country": "TURKIYA",
      "price": "$490 dan",
      "image_query": "Cappadocia hot air balloons Turkey"
    }},
    {{
      "country": "TAILAND",
      "price": "$650 dan",
      "image_query": "Phuket tropical beach Thailand boats"
    }},
    {{
      "country": "OZARBAYJON",
      "price": "$290 dan",
      "image_query": "Flame Towers Baku Azerbaijan skyline"
    }}
  ],
  "post_text": "Telegram rasm ostida chiqadigan 700-910 belgilik tayyor HTML matn"
}}

GOOGLE QIDIRUV NATIJALARI:
{google_blob}

TELEGRAM SAYOHAT KANALLARI XABARLARI:
{tg_blob}
"""
    else:
        return f"""
Sen @yordammarkaz Telegram kanalining bosh muharririsan. Kanal faqat TURISTIK va BIZNES vizalar hamda xalqaro sayohat qoidalari bo'yicha ekspert ma'lumot beradi.
Hozir TUSHLIK VAQTIDAGI VIZA YANGILIGI / QO'LLANMASI tayyorlanmoqda.

VAZIFA:
Quyidagi manbalardan o'zbekistonlik sayohatchilar uchun ENG DOLZARB 1 TA VIZA MAVZUSINI tanla (masalan: Shengen, AQSH B1/B2, Green Card, Yaponiya, Braziliya, Turkiya, Buyuk Britaniya, Janubiy Koreya yoki vizasiz rejim).

QAT'IY QOIDALAR:
1. ISH VAKANSIYALARI, XBA, ISHCHI VIZALARI hamda UMRA/HAJ mavzulari QAT'IYAN TAQIQLANGAN!
2. CHALA GAP YOZMA! Masalan, "hujjat yig'ish kerak" deb umumiy gap yozmasdan, o'sha viza uchun kerakli HUJJATLARNING ANIQ NOMLARI, to'lov miqdori, qayerga topshirilishi va muhim shartlarini aniq sanab o't.
3. Post BITTA xabar sifatida rasm ostiga sig'ishi kerak! Shuning uchun "post_text" uzunligi 750 dan 920 belgigacha bo'lsin (930 belgidan oshmasin!). Ortiqcha kirish gaplarsiz, darhol aniq faktlar va ro'yxat bilan yoz.
4. Tanlangan davlat uchun "country_code" (masalan: USA, EU, UK, JAPAN, BRAZIL, TURKEY, KOREA, CANADA, UAE, CHINA, EGYPT yoki GLOBE) va "landmark_query" (o'sha davlatning mashhur ramziy obidasi ingliz tilida, masalan: "Statue of Liberty New York" yoki "Eiffel Tower Paris") maydonlarini aniq to'ldir.
5. Avval yoritilgan mavzularni takrorlama:
{history_text}
6. Sof o'zbek tilida (lotin alifbosida), faqat Telegram HTML teglari (<b>, <i>) bilan yoz. Oxiriga kanal havolasini qo'shma.

Javobni FAQAT quyidagi JSON formatida qaytar:
{{
  "topic_summary": "Qisqa mavzu nomi",
  "badge": "TURISTIK VA BIZNES VIZA",
  "country_name": "AQSH • B1/B2 VIZA",
  "country_code": "USA",
  "landmark_query": "Statue of Liberty New York skyline",
  "headline": "Infografika uchun qisqa sarlavha (ko'pi bilan 6 ta so'z)",
  "cards": [
    {{
      "title": "1-qadam sarlavhasi (2-3 so'z)",
      "detail": "Qisqa aniq fakt (ko'pi bilan 8 ta so'z)"
    }},
    {{
      "title": "2-qadam sarlavhasi (2-3 so'z)",
      "detail": "Qisqa aniq fakt (ko'pi bilan 8 ta so'z)"
    }},
    {{
      "title": "3-qadam sarlavhasi (2-3 so'z)",
      "detail": "Qisqa aniq fakt (ko'pi bilan 8 ta so'z)"
    }}
  ],
  "post_text": "Telegram rasm ostida chiqadigan 750-920 belgilik batafsil HTML matn"
}}

GOOGLE QIDIRUV NATIJALARI:
{google_blob}

TELEGRAM VIZA KANALLARI XABARLARI:
{tg_blob}
"""


def parse_json_response(raw_text: str) -> dict:
    cleaned = re.sub(r"^```(?:json)?\s*|\s*```$", "", raw_text.strip())
    start = cleaned.find("{")
    end = cleaned.rfind("}")
    if start != -1 and end != -1:
        cleaned = cleaned[start : end + 1]
    return json.loads(cleaned)


def call_gemini(prompt: str) -> dict:
    payload = {
        "contents": [{"parts": [{"text": prompt}]}],
        "generationConfig": {
            "temperature": 0.35,
            "responseMimeType": "application/json",
        },
    }
    last_error = None
    for model_name in get_gemini_models():
        url = f"https://generativelanguage.googleapis.com/v1beta/{model_name}:generateContent?key={GEMINI_API_KEY}"
        try:
            resp = requests.post(url, json=payload, timeout=120)
        except Exception as e:
            last_error = f"{model_name}: {e}"
            continue

        if resp.status_code in (400, 404, 429, 500, 503):
            last_error = f"{model_name}: {resp.status_code} - {resp.text[:200]}"
            continue

        resp.raise_for_status()
        print("Asosiy AI ishladi (Gemini):", model_name)
        raw_text = resp.json()["candidates"][0]["content"]["parts"][0]["text"]
        return parse_json_response(raw_text)

    raise RuntimeError(f"Gemini xatolik berdi: {last_error}")


def call_groq_fallback(prompt: str) -> dict:
    if not GROQ_API_KEY:
        raise RuntimeError("GROQ_API_KEY kiritilmagan.")

    groq_models = [
        "llama-3.3-70b-versatile",
        "openai/gpt-oss-120b",
        "qwen/qwen3-32b",
    ]
    headers = {
        "Authorization": f"Bearer {GROQ_API_KEY}",
        "Content-Type": "application/json",
    }
    last_error = None
    for model in groq_models:
        payload = {
            "model": model,
            "messages": [
                {
                    "role": "system",
                    "content": "Sen professional o'zbek tilidagi sayohat va viza muharririsan. Javobni faqat JSON formatida qaytar.",
                },
                {"role": "user", "content": prompt},
            ],
            "temperature": 0.35,
            "response_format": {"type": "json_object"},
        }
        try:
            resp = requests.post(
                "https://api.groq.com/openai/v1/chat/completions",
                headers=headers,
                json=payload,
                timeout=90,
            )
            if not resp.ok:
                last_error = f"{model}: {resp.status_code} - {resp.text[:200]}"
                continue
            print("Zaxira AI ishladi (Groq):", model)
            raw_text = resp.json()["choices"][0]["message"]["content"]
            return parse_json_response(raw_text)
        except Exception as e:
            last_error = f"{model}: {e}"
            continue

    raise RuntimeError(f"Groq zaxira AI ham xatolik berdi: {last_error}")


def load_font(size: int, bold: bool = False) -> ImageFont.FreeTypeFont:
    candidates = (
        [
            "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
            "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
        ]
        if bold
        else [
            "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
            "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
        ]
    )
    for path in candidates:
        if os.path.exists(path):
            return ImageFont.truetype(path, size)
    return ImageFont.load_default()


def fetch_destination_photo(query: str, width: int, height: int, seed: int = 0) -> Image.Image:
    """Wikimedia Commons orqali real sayohat/obida rasmini yuklaydi; topilmasa chiroyli peyzaj chizadi."""
    try:
        params = {
            "action": "query",
            "generator": "search",
            "gsrsearch": f"filetype:bitmap {query}",
            "gsrnamespace": 6,
            "gsrlimit": 6,
            "prop": "imageinfo",
            "iiprop": "url|size",
            "iiurlwidth": 800,
            "format": "json",
        }
        resp = requests.get("https://commons.wikimedia.org/w/api.php", params=params, headers=WIKI_HEADERS, timeout=12)
        if resp.ok:
            pages = resp.json().get("query", {}).get("pages", {})
            for page in pages.values():
                title = page.get("title", "").lower()
                if any(bad in title for bad in ["map", "flag", "logo", "coat_of_arms", "diagram", "chart", ".svg"]):
                    continue
                infos = page.get("imageinfo", [])
                if not infos:
                    continue
                info = infos[0]
                img_url = info.get("thumburl") or info.get("url")
                if not img_url:
                    continue
                img_resp = requests.get(img_url, headers=WIKI_HEADERS, timeout=12)
                if img_resp.ok:
                    pil_img = Image.open(io.BytesIO(img_resp.content)).convert("RGB")
                    # Kerakli o'lchamga markazdan kesib moslash (crop-to-fill)
                    src_w, src_h = pil_img.size
                    target_ratio = width / height
                    src_ratio = src_w / src_h
                    if src_ratio > target_ratio:
                        new_w = int(src_h * target_ratio)
                        left = (src_w - new_w) // 2
                        pil_img = pil_img.crop((left, 0, left + new_w, src_h))
                    else:
                        new_h = int(src_w / target_ratio)
                        top = (src_h - new_h) // 2
                        pil_img = pil_img.crop((0, top, src_w, top + new_h))
                    return pil_img.resize((width, height), Image.Resampling.LANCZOS)
    except Exception:
        pass

    # Zaxira chiroyli quyosh botishi va dengiz peyzaji
    palettes = [
        ((14, 116, 144), (56, 189, 248), (253, 224, 71)),
        ((194, 65, 12), (251, 146, 60), (254, 240, 138)),
        ((29, 78, 216), (96, 165, 250), (224, 242, 254)),
        ((15, 118, 110), (45, 212, 191), (204, 251, 241)),
        ((109, 40, 217), (167, 139, 250), (253, 186, 116)),
    ]
    c1, c2, sun = palettes[seed % len(palettes)]
    fallback = Image.new("RGB", (width, height), c1)
    d = ImageDraw.Draw(fallback)
    for y in range(height):
        r_ratio = y / height
        r = int(c1[0] + (c2[0] - c1[0]) * r_ratio)
        g = int(c1[1] + (c2[1] - c1[1]) * r_ratio)
        b = int(c1[2] + (c2[2] - c1[2]) * r_ratio)
        d.line([(0, y), (width, y)], fill=(r, g, b))
    d.ellipse((width // 2 - 45, height // 3 - 45, width // 2 + 45, height // 3 + 45), fill=sun)
    d.polygon([(0, height), (0, int(height * 0.72)), (int(width * 0.45), int(height * 0.58)), (width, int(height * 0.75)), (width, height)], fill=(15, 23, 42))
    return fallback


def round_corners(im: Image.Image, radius: int) -> Image.Image:
    mask = Image.new("L", im.size, 0)
    draw = ImageDraw.Draw(mask)
    draw.rounded_rectangle([(0, 0), im.size], radius=radius, fill=255)
    out = im.convert("RGBA")
    out.putalpha(mask)
    return out


def draw_pin_icon(draw: ImageDraw.ImageDraw, cx: int, cy: int, color=(239, 68, 68)):
    draw.ellipse((cx - 9, cy - 12, cx + 9, cy + 6), fill=color)
    draw.polygon([(cx - 8, cy + 1), (cx + 8, cy + 1), (cx, cy + 14)], fill=color)
    draw.ellipse((cx - 3, cy - 6, cx + 3, cy), fill=(255, 255, 255))


def draw_country_flag(canvas: Image.Image, code: str, x: int, y: int, w: int = 64, h: int = 44):
    """Viza tegishli bo'lgan davlat bayrog'ini chizadi."""
    flag = Image.new("RGB", (w, h), (255, 255, 255))
    d = ImageDraw.Draw(flag)
    c = (code or "").upper()

    if "USA" in c or "AQSH" in c:
        for i in range(7):
            if i % 2 == 0:
                d.rectangle([0, i * h // 7, w, (i + 1) * h // 7], fill=(220, 38, 38))
        d.rectangle([0, 0, int(w * 0.46), int(h * 0.56)], fill=(30, 58, 138))
    elif "EU" in c or "SHENGEN" in c or "YEVROPA" in c:
        d.rectangle([0, 0, w, h], fill=(29, 78, 216))
        d.ellipse([w // 2 - 12, h // 2 - 12, w // 2 + 12, h // 2 + 12], outline=(250, 204, 21), width=3)
    elif "JAPAN" in c or "YAPON" in c:
        d.ellipse([w // 2 - 11, h // 2 - 11, w // 2 + 11, h // 2 + 11], fill=(220, 38, 38))
    elif "TURK" in c:
        d.rectangle([0, 0, w, h], fill=(225, 29, 72))
        d.ellipse([14, 10, 36, 34], fill=(255, 255, 255))
        d.ellipse([19, 12, 38, 32], fill=(225, 29, 72))
    elif "UK" in c or "BRIT" in c or "ANGL" in c:
        d.rectangle([0, 0, w, h], fill=(30, 58, 138))
        d.line([(0, 0), (w, h)], fill=(255, 255, 255), width=6)
        d.line([(w, 0), (0, h)], fill=(255, 255, 255), width=6)
        d.rectangle([w // 2 - 5, 0, w // 2 + 5, h], fill=(255, 255, 255))
        d.rectangle([0, h // 2 - 5, w, h // 2 + 5], fill=(255, 255, 255))
        d.rectangle([w // 2 - 3, 0, w // 2 + 3, h], fill=(220, 38, 38))
        d.rectangle([0, h // 2 - 3, w, h // 2 + 3], fill=(220, 38, 38))
    elif "BRAZ" in c:
        d.rectangle([0, 0, w, h], fill=(22, 163, 74))
        d.polygon([(w // 2, 5), (w - 6, h // 2), (w // 2, h - 5), (6, h // 2)], fill=(250, 204, 21))
        d.ellipse([w // 2 - 9, h // 2
