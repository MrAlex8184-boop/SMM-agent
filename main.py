import os
import re
import io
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
IMAGE_PATH = "poster.png"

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

TOUR_CHANNELS = [
    "visatouruz", "engarzonbiletchi", "saftravel", "asialux",
    "kompastour_uz", "funsun_uz", "easybooking_uz", "prestige_travel_uz",
    "uzbektourismofficial", "SamarkandTourism_Official", "uzairways"
]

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
5. Sof o'zbek tilida (lotin alifbosida), faqat Telegram HTML teglari (<b>, <i>) bilan yoz. Oxiriga kanal havolasini qo'shma.

Javobni FAQAT quyidagi JSON formatida qaytar:
{{
  "topic_summary": "Qisqa mavzu nomi",
  "headline_top": "HAFTANING QAYNOQ",
  "headline_accent": "TURLARI",
  "subtitle": "YANGI SAYOHAT UFQLARI",
  "tours": [
    {{"country": "MISR", "price": "$420 dan", "image_query": "Sharm el Sheikh beach resort Red Sea Egypt"}},
    {{"country": "DUBAY", "price": "$390 dan", "image_query": "Burj Al Arab Dubai skyline beach"}},
    {{"country": "TURKIYA", "price": "$490 dan", "image_query": "Cappadocia hot air balloons Turkey"}},
    {{"country": "TAILAND", "price": "$650 dan", "image_query": "Phuket tropical beach Thailand boats"}},
    {{"country": "OZARBAYJON", "price": "$290 dan", "image_query": "Flame Towers Baku Azerbaijan skyline"}}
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
4. Tanlangan davlat uchun "country_code" (masalan: USA, EU, UK, JAPAN, BRAZIL, TURKEY, KOREA, CANADA, UAE, CHINA, EGYPT yoki GLOBE) va "landmark_query" (o'sha davlatning mashhur ramziy obidasi ingliz tilida) maydonlarini aniq to'ldir.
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
    {{"title": "1-qadam sarlavhasi", "detail": "Qisqa aniq fakt (ko'pi bilan 8 ta so'z)"}},
    {{"title": "2-qadam sarlavhasi", "detail": "Qisqa aniq fakt (ko'pi bilan 8 ta so'z)"}},
    {{"title": "3-qadam sarlavhasi", "detail": "Qisqa aniq fakt (ko'pi bilan 8 ta so'z)"}}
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
        "generationConfig": {"temperature": 0.35, "responseMimeType": "application/json"},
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
    groq_models = ["llama-3.3-70b-versatile", "openai/gpt-oss-120b", "qwen/qwen3-32b"]
    headers = {"Authorization": f"Bearer {GROQ_API_KEY}", "Content-Type": "application/json"}
    last_error = None
    for model in groq_models:
        payload = {
            "model": model,
            "messages": [
                {"role": "system", "content": "Sen professional o'zbek tilidagi sayohat va viza muharririsan. Javobni faqat JSON formatida qaytar."},
                {"role": "user", "content": prompt},
            ],
            "temperature": 0.35,
            "response_format": {"type": "json_object"},
        }
        try:
            resp = requests.post("https://api.groq.com/openai/v1/chat/completions", headers=headers, json=payload, timeout=90)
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
        ["/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf"]
        if bold
        else ["/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf"]
    )
    for path in candidates:
        if os.path.exists(path):
            return ImageFont.truetype(path, size)
    return ImageFont.load_default()


def fetch_destination_photo(query: str, width: int, height: int, seed: int = 0) -> Image.Image:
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
                img_url = infos[0].get("thumburl") or infos[0].get("url")
                if not img_url:
                    continue
                img_resp = requests.get(img_url, headers=WIKI_HEADERS, timeout=12)
                if img_resp.ok:
                    pil_img = Image.open(io.BytesIO(img_resp.content)).convert("RGB")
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
    flag = Image.new("RGB", (w, h), (255, 255, 255))
    d = ImageDraw.Draw(flag)
    c = (code or "").upper()
    cx, cy = w // 2, h // 2

    if "USA" in c or "AQSH" in c:
        for i in range(7):
            if i % 2 == 0:
                d.rectangle([0, i * h // 7, w, (i + 1) * h // 7], fill=(220, 38, 38))
        d.rectangle([0, 0, int(w * 0.46), int(h * 0.56)], fill=(30, 58, 138))
    elif "EU" in c or "SHENGEN" in c or "YEVROPA" in c:
        d.rectangle([0, 0, w, h], fill=(29, 78, 216))
        d.ellipse([cx - 12, cy - 12, cx + 12, cy + 12], outline=(250, 204, 21), width=3)
    elif "JAPAN" in c or "YAPON" in c:
        d.ellipse([cx - 11, cy - 11, cx + 11, cy + 11], fill=(220, 38, 38))
    elif "TURK" in c:
        d.rectangle([0, 0, w, h], fill=(225, 29, 72))
        d.ellipse([14, 10, 36, 34], fill=(255, 255, 255))
        d.ellipse([19, 12, 38, 32], fill=(225, 29, 72))
    elif "UK" in c or "BRIT" in c or "ANGL" in c:
        d.rectangle([0, 0, w, h], fill=(30, 58, 138))
        d.line([(0, 0), (w, h)], fill=(255, 255, 255), width=6)
        d.line([(w, 0), (0, h)], fill=(255, 255, 255), width=6)
        d.rectangle([cx - 5, 0, cx + 5, h], fill=(255, 255, 255))
        d.rectangle([0, cy - 5, w, cy + 5], fill=(255, 255, 255))
        d.rectangle([cx - 3, 0, cx + 3, h], fill=(220, 38, 38))
        d.rectangle([0, cy - 3, w, cy + 3], fill=(220, 38, 38))
    elif "BRAZ" in c:
        d.rectangle([0, 0, w, h], fill=(22, 163, 74))
        d.polygon([(cx, 5), (w - 6, cy), (cx, h - 5), (6, cy)], fill=(250, 204, 21))
        d.ellipse([cx - 9, cy - 9, cx + 9, cy + 9], fill=(30, 58, 138))
    elif "KOREA" in c or "KOREYA" in c:
        d.ellipse([cx - 11, cy - 11, cx + 11, cy + 11], fill=(220, 38, 38))
        d.pieslice([cx - 11, cy - 11, cx + 11, cy + 11], 0, 180, fill=(29, 78, 216))
    elif "CANAD" in c or "KANAD" in c:
        d.rectangle([0, 0, w // 4, h], fill=(220, 38, 38))
        d.rectangle([w - w // 4, 0, w, h], fill=(220, 38, 38))
        d.ellipse([cx - 8, cy - 8, cx + 8, cy + 8], fill=(220, 38, 38))
    elif "UAE" in c or "BAA" in c or "DUBAY" in c:
        d.rectangle([0, 0, w, h // 3], fill=(22, 163, 74))
        d.rectangle([0, 2 * h // 3, w, h], fill=(15, 23, 42))
        d.rectangle([0, 0, w // 4, h], fill=(220, 38, 38))
    else:
        d.rectangle([0, 0, w, h], fill=(14, 116, 144))
        d.ellipse([cx - 13, cy - 13, cx + 13, cy + 13], outline=(255, 255, 255), width=2)
        d.line([(cx - 13, cy), (cx + 13, cy)], fill=(255, 255, 255), width=2)
        d.line([(cx, cy - 13), (cx, cy + 13)], fill=(255, 255, 255), width=2)

    rounded = round_corners(flag, 8)
    canvas.paste(rounded, (x, y), rounded)


def create_tours_poster(data: dict, output_path: str) -> None:
    W, H = 1080, 1080
    canvas = Image.new("RGBA", (W, H), (235, 246, 255, 255))
    draw = ImageDraw.Draw(canvas)

    for y in range(H):
        ratio = y / H
        r = int(175 + (242 - 175) * ratio)
        g = int(224 + (249 - 224) * ratio)
        b = int(252 + (255 - 252) * ratio)
        draw.line([(0, y), (W, y)], fill=(r, g, b, 255))

    overlay = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    od = ImageDraw.Draw(overlay)
    od.ellipse((780, -80, 1140, 280), fill=(255, 255, 255, 110))
    od.arc((680, 50, 980, 260), start=190, end=330, fill=(14, 116, 144, 150), width=4)
    od.polygon([(920, 75), (975, 58), (955, 112), (945, 92)], fill=(12, 74, 110, 230))
    canvas = Image.alpha_composite(canvas, overlay)
    draw = ImageDraw.Draw(canvas)

    f_top = load_font(56, bold=True)
    f_acc = load_font(60, bold=True)
    f_sub = load_font(22, bold=True)
    f_card_country = load_font(26, bold=True)
    f_price = load_font(22, bold=True)
    f_footer = load_font(26, bold=True)
    f_date = load_font(22, bold=False)

    h_top = data.get("headline_top", "HAFTANING QAYNOQ").upper()
    h_acc = data.get("headline_accent", "TURLARI").upper()
    sub = data.get("subtitle", "YANGI SAYOHAT UFQLARI").upper()

    tb1 = draw.textbbox((0, 0), h_top, font=f_top)
    draw.text(((W - (tb1[2] - tb1[0])) // 2, 48), h_top, font=f_top, fill=(12, 52, 88))

    tb2 = draw.textbbox((0, 0), h_acc, font=f_acc)
    draw.text(((W - (tb2[2] - tb2[0])) // 2, 112), h_acc, font=f_acc, fill=(234, 88, 12))

    sb = draw.textbbox((0, 0), sub, font=f_sub)
    sw = sb[2] - sb[0]
    sx = (W - sw) // 2
    draw.line([(sx - 70, 198), (sx - 18, 198)], fill=(12, 74, 110), width=3)
    draw.text((sx, 185), sub, font=f_sub, fill=(12, 74, 110))
    draw.line([(sx + sw + 18, 198), (sx + sw + 70, 198)], fill=(12, 74, 110), width=3)

    tours = data.get("tours", [])[:5]
    if not tours:
        tours = [{"country": "SAYOHAT", "price": "Qulay narx", "image_query": "tropical beach resort"}]

    margin = 48
    gap = 22
    grid_top = 235
    grid_bottom = 985

    if len(tours) == 5:
        rows = [tours[:3], tours[3:5]]
    elif len(tours) == 4:
        rows = [tours[:2], tours[2:4]]
    else:
        rows = [tours]

    row_count = len(rows)
    row_h = (grid_bottom - grid_top - gap * (row_count - 1)) // row_count
    card_idx = 0

    for r_i, row_items in enumerate(rows):
        cols = len(row_items)
        card_w = (W - 2 * margin - gap * (cols - 1)) // cols
        cy = grid_top + r_i * (row_h + gap)

        for c_i, item in enumerate(row_items):
            cx = margin + c_i * (card_w + gap)
            draw.rounded_rectangle([cx + 4, cy + 6, cx + card_w + 4, cy + row_h + 6], radius=24, fill=(148, 163, 184, 70))
            draw.rounded_rectangle([cx, cy, cx + card_w, cy + row_h], radius=24, fill=(255, 255, 255, 255))

            pad = 12
            footer_bar_h = 64
            photo_w = card_w - 2 * pad
            photo_h = row_h - 2 * pad - footer_bar_h

            photo = fetch_destination_photo(item.get("image_query", item.get("country", "travel")), photo_w, photo_h, seed=card_idx)
            rounded_photo = round_corners(photo, 16)
            canvas.paste(rounded_photo, (cx + pad, cy + pad), rounded_photo)
            draw = ImageDraw.Draw(canvas)

            bar_y = cy + pad + photo_h + 14
            draw_pin_icon(draw, cx + pad + 14, bar_y + 16, color=(234, 88, 12))

            country_label = item.get("country", "TUR").upper()[:14]
            draw.text((cx + pad + 32, bar_y + 3), country_label, font=f_card_country, fill=(15, 23, 42))

            price_txt = item.get("price", "")[:14]
            if price_txt:
                pb = draw.textbbox((0, 0), price_txt, font=f_price)
                pw = (pb[2] - pb[0]) + 22
                px = cx + card_w - pad - pw
                draw.rounded_rectangle([px, bar_y, px + pw, bar_y + 34], radius=17, fill=(14, 116, 144))
                draw.text((px + 11, bar_y + 5), price_txt, font=f_price, fill=(255, 255, 255))

            card_idx += 1

    tashkent_date = datetime.now(timezone(timedelta(hours=5))).strftime("%d.%m.%Y")
    draw.text((margin, 1012), "@yordammarkaz  •  Goryachiy turlar to'plami", font=f_footer, fill=(12, 52, 88))
    db = draw.textbbox((0, 0), tashkent_date, font=f_date)
    draw.text((W - margin - (db[2] - db[0]), 1016), tashkent_date, font=f_date, fill=(71, 85, 105))

    canvas.convert("RGB").save(output_path, "PNG", optimize=True)


def create_visa_poster(data: dict, output_path: str) -> None:
    W, H = 1080, 1080
    canvas = Image.new("RGBA", (W, H), (15, 23, 42, 255))

    landmark_q = data.get("landmark_query", "famous world landmark travel")
    hero_photo = fetch_destination_photo(landmark_q, 680, 560, seed=2)
    hero_rgba = hero_photo.convert("RGBA")

    alpha_mask = Image.new("L", (680, 560), 255)
    md = ImageDraw.Draw(alpha_mask)
    for x in range(680):
        val = int(255 * min(1.0, max(0.0, (x - 40) / 360)))
        md.line([(x, 0), (x, 560)], fill=val)
    hero_rgba.putalpha(alpha_mask)
    canvas.paste(hero_rgba, (400, 0), hero_rgba)

    draw = ImageDraw.Draw(canvas)
    draw.rounded_rectangle([0, 470, W, H], radius=36, fill=(241, 245, 249, 255))

    margin = 60
    draw_country_flag(canvas, data.get("country_code", "GLOBE"), margin, 58, w=68, h=46)
    draw = ImageDraw.Draw(canvas)

    f_country = load_font(26, bold=True)
    f_badge = load_font(22, bold=True)
    f_title = load_font(48, bold=True)
    f_card_num = load_font(26, bold=True)
    f_card_title = load_font(28, bold=True)
    f_card_desc = load_font(24, bold=False)
    f_brand = load_font(28, bold=True)
    f_sub = load_font(22, bold=False)

    country_name = data.get("country_name", "XALQARO VIZA YANGILIGI").upper()[:32]
    draw.text((margin + 84, 67), country_name, font=f_country, fill=(250, 204, 21))

    headline = data.get("headline", "Viza olish bo'yicha muhim qo'llanma")
    wrapped_h = textwrap.wrap(headline, width=22)[:3]
    hy = 135
    for line in wrapped_h:
        draw.text((margin + 2, hy + 2), line, font=f_title, fill=(10, 15, 30))
        draw.text((margin, hy), line, font=f_title, fill=(255, 255, 255))
        hy += 62

    badge_txt = data.get("badge", "TURISTIK VA BIZNES VIZA").upper()[:28]
    bb = draw.textbbox((0, 0), badge_txt, font=f_badge)
    bw = (bb[2] - bb[0]) + 40
    draw.rounded_rectangle([margin, 365, margin + bw, 413], radius=24, fill=(14, 165, 233))
    draw.text((margin + 20, 376), badge_txt, font=f_badge, fill=(255, 255, 255))

    cards = data.get("cards", [])[:3]
    gap = 22
    card_w = (W - 2 * margin - 2 * gap) // 3
    card_top = 515
    card_bottom = 945

    for idx, card in enumerate(cards):
        cx = margin + idx * (card_w + gap)
        draw.rounded_rectangle([cx + 3, card_top + 5, cx + card_w + 3, card_bottom + 5], radius=24, fill=(203, 213, 225, 160))
        draw.rounded_rectangle([cx, card_top, cx + card_w, card_bottom], radius=24, fill=(255, 255, 255, 255))

        draw.rounded_rectangle([cx + 24, card_top + 26, cx + 76, card_top + 78], radius=16, fill=(15, 23, 42))
        num_s = f"0{idx + 1}"
        nb = draw.textbbox((0, 0), num_s, font=f_card_num)
        draw.text((cx + 50 - (nb[2] - nb[0]) // 2, card_top + 37), num_s, font=f_card_num, fill=(56, 189, 248))

        c_title = card.get("title", "Muhim talab")
        ty = card_top + 102
        for tl in textwrap.wrap(c_title, width=16)[:2]:
            draw.text((cx + 24, ty), tl, font=f_card_title, fill=(15, 23, 42))
            ty += 36

        draw.line([(cx + 24, ty + 10), (cx + 84, ty + 10)], fill=(14, 165, 233), width=4)

        c_detail = card.get("detail", "")
        dy = ty + 28
        for dl in textwrap.wrap(c_detail, width=20)[:4]:
            draw.text((cx + 24, dy), dl, font=f_card_desc, fill=(71, 85, 105))
            dy += 32

    tashkent_date = datetime.now(timezone(timedelta(hours=5))).strftime("%d.%m.%Y")
    draw.text((margin, 995), "@yordammarkaz", font=f_brand, fill=(15, 23, 42))
    sub_r = f"Turizm va biznes viza markazi  •  {tashkent_date}"
    sb = draw.textbbox((0, 0), sub_r, font=f_sub)
    draw.text((W - margin - (sb[2] - sb[0]), 1000), sub_r, font=f_sub, fill=(100, 116, 139))

    canvas.convert("RGB").save(output_path, "PNG", optimize=True)


def sanitize_telegram_html(text: str) -> str:
    text = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", text)
    text = re.sub(r"<br\s*/?>", "\n", text, flags=re.IGNORECASE)
    text = re.sub(r"</?p>", "\n", text, flags=re.IGNORECASE)
    text = re.sub(r"<(?!/?(b|i|u|s|a|code|pre)\b)[^>]+>", "", text)
    text = re.sub(r"\n{3,}", "\n\n", text).strip()
    return text


def send_single_post(image_path: str, post_text: str) -> None:
    clean_text = sanitize_telegram_html(post_text)
    if contains_blocked_topic(clean_text):
        raise RuntimeError("Xavfsizlik filtri: matnda taqiqlangan (Umra/Haj yoki ish vakansiyasi) so'z aniqlandi.")

    footer = f'\n\n👉 <a href="{CHANNEL_LINK}">@yordammarkaz</a>'
    max_cap_len = 995 - len(footer)

    if len(clean_text) > max_cap_len:
        clean_text = clean_text[:max_cap_len].rsplit(" ", 1)[0] + "..."

    photo_url = f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/sendPhoto"
    with open(image_path, "rb") as photo:
        resp = requests.post(
            photo_url,
            data={"chat_id": TARGET_CHANNEL, "caption": clean_text + footer, "parse_mode": "HTML"},
            files={"photo": photo},
            timeout=30,
        )
    if not resp.ok:
        raise RuntimeError(f"Telegram sendPhoto xatosi: {resp.status_code} - {resp.text}")


def main():
    mode = determine_mode()
    print("Ishga tushgan rejim:", mode)

    tg_news = gather_telegram_news(mode)
    google_research = search_google_via_gemini(mode)

    if not tg_news and not google_research:
        raise RuntimeError("Manbalardan ma'lumot olinmadi.")

    history = load_history()
    prompt = build_editorial_prompt(mode, tg_news, google_research, history)

    try:
        ai_result = call_gemini(prompt)
    except Exception as gemini_err:
        print("Gemini xatolik berdi, Groq zaxiraga o'tilmoqda:", gemini_err)
        ai_result = call_groq_fallback(prompt)

    if mode == "tours":
        create_tours_poster(ai_result, IMAGE_PATH)
    else:
        create_visa_poster(ai_result, IMAGE_PATH)

    send_single_post(IMAGE_PATH, ai_result["post_text"])
    save_history(history, ai_result.get("topic_summary", "post"))
    print("Bitta yagona post muvaffaqiyatli e'lon qilindi:", ai_result.get("topic_summary"))


if __name__ == "__main__":
    main()
