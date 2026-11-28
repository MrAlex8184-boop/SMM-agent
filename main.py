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
TARGET_CHANNEL = "@yordammarkaz"
CHANNEL_LINK = "https://t.me/yordammarkaz"
HISTORY_FILE = "history.json"
IMAGE_PATH = "infographic.png"

# Faqat sayohat, turizm, elchixona va viza yo'nalishidagi kanallar
CHANNELS = [
    "grandviza", "americauz_vc", "visalab_uz", "visacentuz", "visa4you_uz",
    "visatouruz", "VisaInfoUz", "mirmuhammad_ergashev", "getvisauzb",
    "yevropa_orzusi", "canadali", "bestglobalize",
    "international_migration_line", "germaniyada_uzbeklar",
    "talimvizasi", "humogroupofficial", "humovizamarkazi", "USAUzbekistan",
    "ukinuzbekistan", "uzbekmfa", "uzbektourismofficial",
    "green_card_yangiliklari", "engarzonbiletchi", "umrabilet",
    "SamarkandTourism_Official", "saftravel", "bahromismailov",
    "shustrusa", "koreyavizastudent", "ganiev_tarjimon",
    "globuz_vizachi", "tlscontact_tashkent", "garant_immigration",
    "ravzagamarhamat", "teachernobleman", "mingazov_lawyer",
    "easy_visa_consulting", "globalconsult_uzb", "buran_consult"
]

# Ish vakansiyalari va XBA e'lonlarini avtomatik bloklovchi so'zlar
BLOCKED_KEYWORDS = [
    "vakansiya", "ish o'rin", "ish o‘rin", "ishchi kerak", "xodim kerak",
    "oylik maosh", "maosh:", "soatiga $", "soatiga €", "xususiy bandlik",
    "xba", "mavsumiy ish", "eps-topik", "eps topik", "ishga taklif",
    "zavodga", "fabrikaga", "qurilishga", "issiqxonaga", "fermaga",
    "qadoqlash", "haydovchi kerak", "oshpaz kerak", "ishchi vizasi",
    "ish vizasi", "ishga joylash"
]

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
}


def is_job_advertisement(text: str) -> bool:
    lowered = text.lower()
    return any(kw in lowered for kw in BLOCKED_KEYWORDS)


def fetch_channel_posts(username: str, hours_limit: int = 36) -> list[str]:
    url = f"https://t.me/s/{username}"
    posts = []
    now_utc = datetime.now(timezone.utc)
    try:
        resp = requests.get(url, headers=HEADERS, timeout=10)
        if resp.status_code != 200:
            return []
        soup = BeautifulSoup(resp.text, "html.parser")
        wraps = soup.select(".tgme_widget_message_wrap")[-5:]
        for w in wraps:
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
            if len(text) >= 70 and not is_job_advertisement(text):
                posts.append(f"[@{username}]: {text[:360]}")
    except Exception:
        return []
    return posts


def gather_all_news() -> list[str]:
    collected = []
    with ThreadPoolExecutor(max_workers=8) as executor:
        futures = {executor.submit(fetch_channel_posts, ch, 36): ch for ch in CHANNELS}
        for future in as_completed(futures):
            collected.extend(future.result())

    if len(collected) < 8:
        with ThreadPoolExecutor(max_workers=8) as executor:
            futures = {executor.submit(fetch_channel_posts, ch, 96): ch for ch in CHANNELS}
            for future in as_completed(futures):
                collected.extend(future.result())

    return collected[:45]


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
    updated = ([new_topic] + history)[:25]
    with open(HISTORY_FILE, "w", encoding="utf-8") as f:
        json.dump(updated, f, ensure_ascii=False, indent=2)


def get_available_flash_models() -> list[str]:
    fallback = [
        "models/gemini-flash-lite-latest",
        "models/gemini-flash-latest",
        "models/gemini-2.5-flash",
        "models/gemini-3-flash-preview",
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
                    and "flash" in name.lower()
                    and not any(x in name.lower() for x in ["image", "tts", "audio", "embedding"])
                ):
                    dynamic.append(name)
            dynamic.sort(key=lambda n: ("preview" in n.lower(), "lite" not in n.lower()))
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


def generate_post_with_gemini(news_items: list[str], history: list[str]) -> dict:
    history_text = "\n".join(f"- {h}" for h in history) if history else "Hali post chiqarilmagan."
    news_blob = "\n---\n".join(news_items)

    prompt = f"""
Sen @yordammarkaz Telegram kanalining bosh muharririsan. Kanal muallifi — xususiy bandlik agentligi (XBA) EMAS, balki SAYOHAT (turistik) va BIZNES vizalari bilan shug'ullanuvchi professional viza mutaxassisi.

VAZIFA:
Quyidagi manbalardan olingan xabarlarni tahlil qilib, o'zbekistonlik sayohatchilar va tadbirkorlar uchun ENG FOYDALI, DOLZARB va ISHONCHLI 1 ta mavzuni tanla.

USTUVOR MAVZULAR (faqat shulardan tanla):
- Turistik (sayohat) va biznes vizalar (AQSH B1/B2, Shengen, Buyuk Britaniya, Kanada, Yaponiya, Koreya, BAA, Xitoy va boshqalar).
- Elchixonalar va viza markazlari (TLScontact, VFS Global) yangiliklari, suhbat sanalari, hujjat topshirish va viza olish bo'yicha amaliy tavsiyalar.
- O'zbekiston fuqarolari uchun vizasiz rejim yangiliklari, E-Visa va chegara/bojxona qoidalari.
- Xalqaro aviareyslar, aviakompaniya talablari va sayohat bo'yicha foydali ma'lumotlar.

QAT'IY TAQIQLAR:
1. HECH QACHON ish vakansiyalari, xorijda ishlash, mavsumiy ishlar, zavod/qurilish ishlari, oylik maosh ko'rsatilgan e'lonlar, XBA takliflari yoki ishchi vizalari haqida post YARATMA!
2. Boshqa viza firmalari yoki turagentliklarning to'g'ridan-to'g'ri reklamasini ("joylar soni cheklangan", "arzon narxda olib beramiz", shaxsiy telefon raqamlar) CHIQARIB TASHLA. Faqat umumiy va foydali yangilik/maslahat shaklida yoz.
3. Quyidagi avval yoritilgan mavzularni TAKRORLAMA:
{history_text}
4. Post matni (telegram_post) sof o'zbek tilida (lotin alifbosida), tushunarli, xatosiz va ekspert uslubida bo'lsin.
5. telegram_post matnida faqat Telegram HTML teglaridan (<b>, <i>) foydalan. Hech qanday <br>, <p>, ** yoki # belgilarini ishlatma.
6. telegram_post uzunligi 550 dan 800 belgigacha bo'lsin (chunki oxiriga kanal havolasi qo'shiladi).
7. Matn oxiriga kanal havolasini o'zing yozma, uni dastur avtomatik qo'shadi.

Javobni FAQAT quyidagi JSON formatida qaytar:
{{
  "topic_summary": "Qisqa mavzu nomi (takrorlanishni tekshirish uchun)",
  "badge": "Qisqa kategoriya (masalan: VIZA YANGILIGI yoki SAYOHAT QOIDALARI yoki BIZNES VIZA)",
  "country_tag": "Davlat yoki yo'nalish (masalan: AQSH • B1/B2 VIZA yoki YEVROPA • SHENGEN)",
  "headline": "Infografika uchun qisqa va ta'sirli sarlavha (ko'pi bilan 7 ta so'z)",
  "key_points": [
    "1-asosiy fakt (ko'pi bilan 9 ta so'z)",
    "2-asosiy fakt (ko'pi bilan 9 ta so'z)",
    "3-asosiy fakt (ko'pi bilan 9 ta so'z)"
  ],
  "theme": "navy yoki emerald yoki royal yoki crimson",
  "telegram_post": "Telegram kanal uchun tayyor HTML formatdagi post matni"
}}

MANBA XABARLAR:
{news_blob}
"""

    payload = {
        "contents": [{"parts": [{"text": prompt}]}],
        "generationConfig": {
            "temperature": 0.4,
            "responseMimeType": "application/json"
        }
    }

    last_error = None
    for model_name in get_available_flash_models():
        url = f"https://generativelanguage.googleapis.com/v1beta/{model_name}:generateContent?key={GEMINI_API_KEY}"
        try:
            resp = requests.post(url, json=payload, timeout=120)
        except (requests.exceptions.Timeout, requests.exceptions.ConnectionError) as e:
            last_error = f"{model_name}: {e}"
            continue

        if resp.status_code in (400, 404, 429, 500, 503):
            last_error = f"{model_name}: {resp.status_code} - {resp.text}"
            continue

        resp.raise_for_status()
        print("Tanlangan AI model:", model_name)
        raw_text = resp.json()["candidates"][0]["content"]["parts"][0]["text"]
        raw_text = re.sub(r"^```(?:json)?\s*|\s*```$", "", raw_text.strip())
        return json.loads(raw_text)

    raise RuntimeError(f"Mos Gemini modeli topilmadi. Oxirgi xato: {last_error}")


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
    f_title = load_font(52, bold=True)
    f_num = load_font(28, bold=True)
    f_point = load_font(33, bold=False)
    f_brand = load_font(30, bold=True)
    f_sub = load_font(24, bold=False)

    margin = 72
    tashkent_now = datetime.now(timezone(timedelta(hours=5)))
    date_str = tashkent_now.strftime("%d.%m.%Y")

    badge_text = data.get("badge", "VIZA YANGILIGI").upper()[:26]
    bbox = draw.textbbox((0, 0), badge_text, font=f_badge)
    bw = (bbox[2] - bbox[0]) + 44
    bh = 52
    draw.rounded_rectangle([margin, 68, margin + bw, 68 + bh], radius=26, fill=pal["accent"])
    draw.text((margin + 22, 68 + 11), badge_text, font=f_badge, fill=pal["badge_text"])

    d_bbox = draw.textbbox((0, 0), date_str, font=f_date)
    draw.text((W - margin - (d_bbox[2] - d_bbox[0]), 80), date_str, font=f_date, fill=(203, 213, 225))

    country_tag = data.get("country_tag", "SAYOHAT • BIZNES VIZA").upper()[:34]
    draw.text((margin, 155), country_tag, font=f_tag, fill=pal["accent"])

    headline = data.get("headline", "Sayohatchilar uchun muhim yangilik")
    wrapped_title = textwrap.wrap(headline, width=26)[:3]
    y_cursor = 205
    for line in wrapped_title:
        draw.text((margin, y_cursor), line, font=f_title, fill=(255, 255, 255))
        y_cursor += 68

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
    text = re.sub(r"<br\s*/?>", "\n", text, flags=re.IGNORECASE)
    text = re.sub(r"</?p>", "\n", text, flags=re.IGNORECASE)
    text = re.sub(r"<(?!/?(b|i|u|s|a|code|pre)\b)[^>]+>", "", text)
    text = re.sub(r"\n{3,}", "\n\n", text).strip()
    return text


def send_to_telegram(image_path: str, post_text: str) -> None:
    clean_text = sanitize_telegram_html(post_text)
    footer = f'\n\n👉 <a href="{CHANNEL_LINK}">@yordammarkaz</a>'
    max_body_len = 1015 - len(footer)

    if len(clean_text) > max_body_len:
        clean_text = clean_text[:max_body_len].rsplit(" ", 1)[0] + "..."

    caption = clean_text + footer

    url = f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/sendPhoto"
    with open(image_path, "rb") as photo:
        resp = requests.post(
            url,
            data={
                "chat_id": TARGET_CHANNEL,
                "caption": caption,
                "parse_mode": "HTML",
            },
            files={"photo": photo},
            timeout=30,
        )
    if not resp.ok:
        raise RuntimeError(f"Telegram API xatosi: {resp.status_code} - {resp.text}")


def main():
    news_items = gather_all_news()
    if not news_items:
        raise RuntimeError("Manbalardan yangi xabarlar olinmadi.")

    history = load_history()
    ai_result = generate_post_with_gemini(news_items, history)

    create_infographic(ai_result, IMAGE_PATH)
    send_to_telegram(IMAGE_PATH, ai_result["telegram_post"])
    save_history(history, ai_result.get("topic_summary", ai_result.get("headline", "")))
    print("Post muvaffaqiyatli e'lon qilindi:", ai_result.get("headline"))


if __name__ == "__main__":
    main()
