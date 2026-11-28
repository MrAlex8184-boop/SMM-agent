import os
import re
import json
import textwrap
from datetime import datetime, timezone, timedelta
from concurrent.futures import ThreadPoolExecutor, as_completed

import requests
from bs4 import BeautifulSoup
from PIL import Image, ImageDraw, ImageFont

# --- ASOSIY SOZLAMALAR ---
TELEGRAM_BOT_TOKEN = os.environ["TELEGRAM_BOT_TOKEN"]
GEMINI_API_KEY = os.environ["GEMINI_API_KEY"]
GROQ_API_KEY = os.environ.get("GROQ_API_KEY", "").strip()
POST_MODE_INPUT = os.environ.get("POST_MODE", "auto").strip().lower()

TARGET_CHANNEL = "@yordammarkaz"
CHANNEL_LINK = "https://t.me/yordammarkaz"
HISTORY_FILE = "history.json"
IMAGE_PATH = "infographic.png"

# 1. Tushlikdagi viza va sayohat ekspert posti uchun saralangan kanallar (XBA va vakansiyalar olib tashlangan)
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

# 2. Ertalabki "Goryachiy turlar" posti uchun sayohat va chipta kanallari
TOUR_CHANNELS = [
    "visatouruz", "engarzonbiletchi", "umrabilet", "saftravel",
    "ravzagamarhamat", "uzbektourismofficial", "SamarkandTourism_Official"
]

# XBA, ish vakansiyalari va chala PDF fayl reklamasini bloklovchi so'zlar
BLOCKED_JOB_KEYWORDS = [
    "vakansiya", "ish o'rin", "ish o‘rin", "ishchi kerak", "xodim kerak",
    "oylik maosh", "maosh:", "soatiga $", "soatiga €", "xususiy bandlik",
    "xba", "mavsumiy ish", "eps-topik", "eps topik", "ishga taklif",
    "zavodga", "fabrikaga", "qurilishga", "issiqxonaga", "fermaga",
    "qadoqlash", "haydovchi kerak", "oshpaz kerak", "ishchi vizasi",
    "ish vizasi", "ishga joylash"
]

TEASER_ONLY_PHRASES = [
    "faylni yuklab oling", "pdf faylda", "pastdagi faylda",
    "qo'llanmani yuklab", "qo‘llanmani yuklab", "chek-listni yuklab",
    "ro'yxatni yuklab", "ro‘yxatni yuklab"
]

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
}


def determine_mode() -> str:
    if POST_MODE_INPUT in ("tours", "visa"):
        return POST_MODE_INPUT
    tashkent_hour = datetime.now(timezone(timedelta(hours=5))).hour
    return "tours" if tashkent_hour < 11 else "visa"


def is_valid_source_post(text: str, mode: str) -> bool:
    lowered = text.lower()
    if any(kw in lowered for kw in BLOCKED_JOB_KEYWORDS):
        return False
    # Agar post faqat biriktirilgan PDF faylga ishora qilib, o'zida ma'lumot bermasa — o'tkazib yuboramiz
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
            # Hujjat (PDF) ilova qilingan qisqa tizerlarni filtrlaymiz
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
            if len(text) >= 90 and is_valid_source_post(text, mode):
                posts.append(f"[@{username}]: {text[:1200]}")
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
            # Kuchli standart Flash modellarini birinchi o'ringa qo'yamiz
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
    """Gemini Google Search Grounding orqali veb-saytlardan eng so'nggi ma'lumotlarni qidiradi."""
    tashkent_date = datetime.now(timezone(timedelta(hours=5))).strftime("%Y-%m-%d")

    if mode == "tours":
        search_prompt = f"""
Bugungi sana: {tashkent_date}.
Google Search orqali O'zbekistondagi yirik turoperatorlar va turagentliklarning (Fun&Sun Uzbekistan / funsun.uz, EasyBooking / easybooking.uz, Mashhur Travel, Saf Travel, Asialux Travel, Kompas Tour) oxirgi kunlardagi eng arzon va qaynoq ("goryachiy") tur paketlarini qidir.
Topilgan turlar bo'yicha quyidagi aniq ma'lumotlarni jamlab ber:
1. Yo'nalish (Misr, Dubay, Turkiya, Tailand, Vyetnam, Maldiv, Umra va h.k.)
2. Uchish sanalari, kunlar soni, mehmonxona va ovqatlanish turi
3. Narxi (1 kishi uchun)
4. Qaysi turoperator/turagentlik ekani va ularning rasmiy telefon raqami, sayti yoki Telegram manzili.
Faqat real topilgan ma'lumotlarni yoz.
"""
    else:
        search_prompt = f"""
Bugungi sana: {tashkent_date}.
Google Search orqali O'zbekiston fuqarolari uchun eng so'nggi viza va xalqaro sayohat yangiliklarini qidir:
- Shengen (Yevropa) vizasi, AQSH (B1/B2) vizasi, Green Card (DV Lottery), Yaponiya, Braziliya, Turkiya, Buyuk Britaniya, Koreya vizalari yoki vizasiz rejim yangiliklari.
- O'zbekiston TIV (gov.uz/mfa), elchixonalar, TLScontact, VFS Global rasmiy xabarlari va hujjat topshirish talablari.
Topilgan eng dolzarb 2-3 ta yangilikni barcha aniq tafsilotlari, hujjat nomlari, to'lov miqdorlari va sanalari bilan batafsil bayon qil.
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
                if len(text) > 120:
                    print("Google Search muvaffaqiyatli bajarildi:", model_name)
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
Sen @yordammarkaz Telegram kanalining bosh muharririsan. Hozir ERTALABKI "GORYACHIY TURLAR" rukni uchun post tayyorlayapsan.

VAZIFA:
Quyidagi Google qidiruv natijalari (Fun&Sun, EasyBooking, Mashhur Travel, Saf Travel va boshqalar) hamda sayohat kanallaridan olingan ma'lumotlarni tahlil qilib, o'zbekistonlik sayohatchilar uchun BUGUNGI ENG QAYNOQ VA ARZON 3–4 TA TUR PAKETNI saralab, chiroyli jamlanma post tayyorla.

MUHIM QOIDALAR:
1. Har bir tanlangan tur uchun quyidagilarni ANIQ ko'rsat:
   - Davlat / shahar va uchish sanasi (yoki davomiyligi)
   - Mehmonxona darajasi va ovqatlanish turi (masalan: 4* / All Inclusive)
   - Narxi (1 kishi uchun)
   - Qaysi turagentlik yoki turoperator taklif qilayotgani va MUROJAAT UCHUN TELEFON RAQAMI yoki TELEGRAM @USERNAME manzili (agar manbada bo'lsa, albatta qoldir — o'chirib tashlama!).
2. Quyidagi avval chiqqan mavzularni takrorlama:
{history_text}
3. Xabar sof o'zbek tilida (lotin alifbosida) bo'lsin. Faqat Telegram HTML teglaridan (<b>, <i>) foydalan. Markdown (** yoki #) va <br>/<p> teglarini ishlatma.
4. "short_caption" — infografika rasm ostida chiqadigan qisqa anons (450–650 belgi).
5. "full_article" — barcha goryachiy turlar, narxlar, shartlar va operator kontaktlari to'liq yozilgan batafsil matn (1200–2200 belgi).

Javobni FAQAT quyidagi JSON formatida qaytar:
{{
  "topic_summary": "Qisqa mavzu nomi",
  "badge": "GORYACHIY TURLAR",
  "country_tag": "BUGUNGI ENG ARZON YO'NALISHLAR",
  "headline": "Infografika uchun ta'sirli sarlavha (ko'pi bilan 7 ta so'z)",
  "key_points": [
    "1-yo'nalish va narx (ko'pi bilan 8 ta so'z)",
    "2-yo'nalish va narx (ko'pi bilan 8 ta so'z)",
    "3-yo'nalish va narx (ko'pi bilan 8 ta so'z)"
  ],
  "theme": "crimson",
  "short_caption": "Rasm ostidagi qisqa kirish matni (HTML)",
  "full_article": "Turlar ro'yxati, narxlar va operator kontaktlari yozilgan batafsil matn (HTML)"
}}

GOOGLE QIDIRUV NATIJALARI:
{google_blob}

TELEGRAM SAYOHAT KANALLARI XABARLARI:
{tg_blob}
"""
    else:
        return f"""
Sen @yordammarkaz Telegram kanalining bosh muharririsan. Kanal egasi — XBA EMAS, balki SAYOHAT (turistik) va BIZNES vizalar bo'yicha professional viza mutaxassisi.
Hozir TUSHLIK VAQTIDAGI ASOSIY EKSPERT POSTNI tayyorlayapsan.

VAZIFA:
Quyidagi Google qidiruv natijalari hamda viza/elchixona kanallaridan olingan ma'lumotlarni tahlil qilib, o'zbekistonlik sayohatchilar uchun ENG DOLZARB 1 TA MAVZUNI tanla (masalan: Shengen, AQSH B1/B2, Green Card, Yaponiya, Braziliya, Turkiya, Buyuk Britaniya vizasi yoki vizasiz sayohat qoidalari).

QAT'IY SIFAT QOIDALARI (JUDA MUHIM!):
1. HECH QACHON CHALA YOKI UMUMIY GAP YOZMA! Masalan, "48 ta hujjat yig'ish kerak" deb yozib, u hujjatlar nima ekanini aytmasdan tashlab ketish QAT'IYAN TAQIQLANADI.
2. Tanlangan mavzu bo'yicha o'quvchi boshqa joydan ma'lumot qidirmaydigan darajada TO'LIQ, BATAFSIL va AMALIY qo'llanma yoz:
   - Kerakli hujjatlarning ANIQ NOMLARI (masalan: xorijga chiqish pasporti, ish joyidan ma'lumotnoma, oxirgi 3 oylik bank ko'chirmasi, tibbiy sug'urta va h.k.)
   - Har bir hujjat yoki bosqich qanday to'g'ri rasmiylashtirilishi, qayerga topshirilishi (elchixona, TLScontact, VFS Global, onlayn portal), to'lov miqdori va ko'rib chiqish muddati.
3. Ish vakansiyalari, XBA, mavsumiy ishlar yoki ishchi vizalari haqida umuman yozma! Boshqa viza firmalarining reklama raqamlarini qo'shma.
4. Quyidagi avval yoritilgan mavzularni TAKRORLAMA:
{history_text}
5. Sof o'zbek tilida (lotin alifbosida), tushunarli va professional ekspert uslubida yoz. Faqat Telegram HTML teglaridan (<b>, <i>) foydalan.
6. "short_caption" — infografika rasm ostida chiqadigan qisqa anons (450–650 belgi).
7. "full_article" — barcha hujjat nomlari, bosqichlar va amaliy tavsiyalar batafsil yozilgan to'liq maqola (1400–2500 belgi).

Javobni FAQAT quyidagi JSON formatida qaytar:
{{
  "topic_summary": "Qisqa mavzu nomi",
  "badge": "VIZA QO'LLANMASI",
  "country_tag": "Davlat yoki yo'nalish (masalan: SHENGEN • YEVROPA VIZASI)",
  "headline": "Infografika uchun aniq sarlavha (ko'pi bilan 7 ta so'z)",
  "key_points": [
    "1-asosiy bosqich yoki talab (ko'pi bilan 8 ta so'z)",
    "2-asosiy bosqich yoki talab (ko'pi bilan 8 ta so'z)",
    "3-asosiy bosqich yoki talab (ko'pi bilan 8 ta so'z)"
  ],
  "theme": "navy",
  "short_caption": "Rasm ostidagi qisqa kirish matni (HTML)",
  "full_article": "Barcha hujjat nomlari va qadam-baqadam tartib yozilgan batafsil ekspert maqola (HTML)"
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
        print("Post tayyorlagan asosiy AI (Gemini):", model_name)
        raw_text = resp.json()["candidates"][0]["content"]["parts"][0]["text"]
        return parse_json_response(raw_text)

    raise RuntimeError(f"Gemini barcha modellarda xatolik berdi: {last_error}")


def call_groq_fallback(prompt: str) -> dict:
    if not GROQ_API_KEY:
        raise RuntimeError("GROQ_API_KEY kiritilmagan, zaxira AI ishga tushmadi.")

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
                    "content": "Sen professional o'zbek tilidagi sayohat va viza muharririsan. Javobni faqat so'ralgan JSON formatida qaytar.",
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
            print("Zaxira AI ishga tushdi (Groq):", model)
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


def create_infographic(data: dict, output_path: str) -> None:
    W, H = 1080, 1080
    palettes = {
        "navy": {"bg1": (10, 22, 48), "bg2": (21, 44, 84), "card": (17, 34, 68), "accent": (56, 189, 248), "badge_text": (10, 22, 48)},
        "emerald": {"bg1": (8, 38, 36), "bg2": (16, 68, 62), "card": (13, 54, 50), "accent": (52, 211, 153), "badge_text": (8, 38, 36)},
        "royal": {"bg1": (20, 24, 62), "bg2": (42, 48, 112), "card": (30, 36, 88), "accent": (251, 191, 36), "badge_text": (20, 24, 62)},
        "crimson": {"bg1": (48, 14, 24), "bg2": (86, 24, 40), "card": (68, 20, 34), "accent": (251, 146, 60), "badge_text": (48, 14, 24)},
    }
    pal = palettes.get(data.get("theme", "navy"), palettes["navy"])

    img = Image.new("RGBA", (W, H), pal["bg1"])
    draw = ImageDraw.Draw(img)

    for y in range(H):
        ratio = y / H
        r = int(pal["bg1"][0] + (pal["bg2"][0] - pal["bg1"][0]) * ratio)
        g = int(pal["bg1"][1] + (pal["bg2"][1] - pal["bg1"][1]) * ratio)
        b = int(pal["bg1"][2] + (pal["bg2"][2] - pal["bg1"][2]) * ratio)
        draw.line([(0, y), (W, y)], fill=(r, g, b, 255))

    overlay = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    ov_draw = ImageDraw.Draw(overlay)
    ov_draw.ellipse((740, -140, 1220, 340), fill=(*pal["accent"], 28))
    ov_draw.ellipse((-160, 760, 320, 1240), fill=(*pal["accent"], 22))
    img = Image.alpha_composite(img, overlay)
    draw = ImageDraw.Draw(img)

    f_badge = load_font(24, bold=True)
    f_date = load_font(24, bold=False)
    f_tag = load_font(26, bold=True)
    f_title = load_font(50, bold=True)
    f_num = load_font(28, bold=True)
    f_point = load_font(32, bold=False)
    f_brand = load_font(30, bold=True)
    f_sub = load_font(24, bold=False)

    margin = 72
    tashkent_now = datetime.now(timezone(timedelta(hours=5)))
    date_str = tashkent_now.strftime("%d.%m.%Y")

    badge_text = data.get("badge", "VIZA QO'LLANMASI").upper()[:26]
    bbox = draw.textbbox((0, 0), badge_text, font=f_badge)
    bw = (bbox[2] - bbox[0]) + 44
    bh = 52
    draw.rounded_rectangle([margin, 68, margin + bw, 68 + bh], radius=26, fill=pal["accent"])
    draw.text((margin + 22, 68 + 11), badge_text, font=f_badge, fill=pal["badge_text"])

    d_bbox = draw.textbbox((0, 0), date_str, font=f_date)
    draw.text((W - margin - (d_bbox[2] - d_bbox[0]), 80), date_str, font=f_date, fill=(203, 213, 225))

    country_tag = data.get("country_tag", "SAYOHAT • BIZNES VIZA").upper()[:36]
    draw.text((margin, 155), country_tag, font=f_tag, fill=pal["accent"])

    headline = data.get("headline", "Sayohatchilar uchun batafsil qo'llanma")
    wrapped_title = textwrap.wrap(headline, width=26)[:3]
    y_cursor = 205
    for line in wrapped_title:
        draw.text((margin, y_cursor), line, font=f_title, fill=(255, 255, 255))
        y_cursor += 66

    y_cursor += 14
    draw.rounded_rectangle([margin, y_cursor, margin + 120, y_cursor + 8], radius=4, fill=pal["accent"])

    card_top = max(y_cursor + 45, 455)
    card_bottom = 925
    draw.rounded_rectangle(
        [margin, card_top, W - margin, card_bottom],
        radius=28,
        fill=(*pal["card"], 235),
        outline=(*pal["accent"], 90),
        width=2,
    )

    points = data.get("key_points", [])[:3]
    py = card_top + 46
    for idx, pt in enumerate(points, start=1):
        draw.ellipse([margin + 36, py + 4, margin + 84, py + 52], fill=pal["accent"])
        num_str = str(idx)
        nb = draw.textbbox((0, 0), num_str, font=f_num)
        draw.text(
            (margin + 60 - (nb[2] - nb[0]) // 2, py + 11),
            num_str,
            font=f_num,
            fill=pal["badge_text"],
        )

        pt_lines = textwrap.wrap(pt, width=34)[:2]
        line_y = py + 4
        for pl in pt_lines:
            draw.text((margin + 108, line_y), pl, font=f_point, fill=(241, 245, 249))
            line_y += 42
        py += 135

    draw.line([(margin, 965), (W - margin, 965)], fill=(255, 255, 255, 45), width=2)
    draw.text((margin, 992), "@yordammarkaz", font=f_brand, fill=(255, 255, 255))

    sub_txt = "Sayohat va biznes vizalar"
    sb = draw.textbbox((0, 0), sub_txt, font=f_sub)
    draw.text((W - margin - (sb[2] - sb[0]), 997), sub_txt, font=f_sub, fill=(148, 163, 184))

    img.convert("RGB").save(output_path, "PNG", optimize=True)


def sanitize_telegram_html(text: str) -> str:
    text = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", text)
    text = re.sub(r"<br\s*/?>", "\n", text, flags=re.IGNORECASE)
    text = re.sub(r"</?p>", "\n", text, flags=re.IGNORECASE)
    text = re.sub(r"<(?!/?(b|i|u|s|a|code|pre)\b)[^>]+>", "", text)
    text = re.sub(r"\n{3,}", "\n\n", text).strip()
    return text


def send_to_telegram(image_path: str, ai_data: dict) -> None:
    footer = f'\n\n👉 <a href="{CHANNEL_LINK}">@yordammarkaz</a>'

    short_caption = sanitize_telegram_html(ai_data.get("short_caption", ""))
    full_article = sanitize_telegram_html(ai_data.get("full_article", ""))

    if not short_caption:
        short_caption = full_article[:550]

    max_cap_len = 1000 - len(footer)
    if len(short_caption) > max_cap_len:
        short_caption = short_caption[:max_cap_len].rsplit(" ", 1)[0] + "..."

    # 1-xabar: Infografika rasm + qisqa kirish
    photo_url = f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/sendPhoto"
    with open(image_path, "rb") as photo:
        resp = requests.post(
            photo_url,
            data={
                "chat_id": TARGET_CHANNEL,
                "caption": short_caption + footer,
                "parse_mode": "HTML",
            },
            files={"photo": photo},
            timeout=30,
        )
    if not resp.ok:
        raise RuntimeError(f"Telegram sendPhoto xatosi: {resp.status_code} - {resp.text}")

    # 2-xabar: Rasm ostida to'liq va batafsil qo'llanma (ovozsiz bildirishnoma bilan)
    if full_article and len(full_article) > 250:
        max_msg_len = 4080 - len(footer)
        if len(full_article) > max_msg_len:
            full_article = full_article[:max_msg_len].rsplit(" ", 1)[0] + "..."

        msg_url = f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/sendMessage"
        msg_resp = requests.post(
            msg_url,
            data={
                "chat_id": TARGET_CHANNEL,
                "text": full_article + footer,
                "parse_mode": "HTML",
                "disable_web_page_preview": True,
                "disable_notification": True,
            },
            timeout=30,
        )
        if not msg_resp.ok:
            raise RuntimeError(f"Telegram sendMessage xatosi: {msg_resp.status_code} - {msg_resp.text}")


def main():
    mode = determine_mode()
    print("Ishga tushgan rejim:", mode)

    tg_news = gather_telegram_news(mode)
    google_research = search_google_via_gemini(mode)

    if not tg_news and not google_research:
        raise RuntimeError("Manbalardan va Google qidiruvdan ma'lumot olinmadi.")

    history = load_history()
    prompt = build_editorial_prompt(mode, tg_news, google_research, history)

    try:
        ai_result = call_gemini(prompt)
    except Exception as gemini_err:
        print("Gemini xatolik berdi, Groq zaxiraga o'tilmoqda:", gemini_err)
        ai_result = call_groq_fallback(prompt)

    create_infographic(ai_result, IMAGE_PATH)
    send_to_telegram(IMAGE_PATH, ai_result)
    save_history(history, ai_result.get("topic_summary", ai_result.get("headline", "")))
    print("Post muvaffaqiyatli e'lon qilindi:", ai_result.get("headline"))


if __name__ == "__main__":
    main()
