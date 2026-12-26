import os
import re
import json
import shutil
import asyncio
from contextlib import ExitStack
from datetime import datetime, timezone, timedelta
from concurrent.futures import ThreadPoolExecutor, as_completed

import requests
from bs4 import BeautifulSoup
from PIL import Image, ImageDraw, ImageFont, ImageOps
from telethon import TelegramClient
from telethon.sessions import StringSession
from telethon.tl.functions.channels import GetFullChannelRequest
from poster import render_tours_poster, render_visa_poster

TELEGRAM_BOT_TOKEN = os.environ["TELEGRAM_BOT_TOKEN"]
GEMINI_API_KEY = os.environ["GEMINI_API_KEY"]
GROQ_API_KEY = os.environ.get("GROQ_API_KEY", "").strip()
POST_MODE_INPUT = os.environ.get("POST_MODE", "auto").strip().lower()

TG_API_ID = os.environ.get("TG_API_ID", "").strip()
TG_API_HASH = os.environ.get("TG_API_HASH", "").strip()
TG_SESSION = os.environ.get("TG_SESSION", "").strip()
PRIVATE_CHANNELS_RAW = os.environ.get("PRIVATE_CHANNELS", "").strip()

TARGET_CHANNEL = "@yordammarkaz"
CHANNEL_LINK = "https://t.me/yordammarkaz"
HISTORY_FILE = "history.json"
IMAGE_PATH = "poster.png"
PHOTO_DIR = "source_photos"

SEARCH_QUOTA_EXHAUSTED = False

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
    "buran_consult",
]

TOUR_CHANNELS = [
    "asialuxetravel", "funsun_uzb", "easybookinguz", "mashhurtravel",
    "saftravel", "visatouruz", "engarzonbiletchi", "kompastouruz",
    "uzbektourismofficial", "SamarkandTourism_Official",
]

BLOCKED_REGEX = re.compile(
    r"\b(vakansiya\w*|ish\s+o['‘]rin\w*|ishchi\s+kerak|xodim\s+kerak|"
    r"xususiy\s+bandlik\w*|xba|mavsumiy\s+ish\w*|eps[\s-]?topik|"
    r"ishga\s+taklif|zavodga|fabrikaga|qurilishga|issiqxonaga|fermaga|"
    r"qadoqlash\w*|haydovchi\s+kerak|oshpaz\s+kerak|"
    r"ishchi\s+viza\w*|ish\s+viza\w*|ishga\s+joylash\w*|"
    r"umra\w*|haj|xaj|hajga|xajga|ziyorat\s+tur\w*|makka\w*|madina\w*|ehrom\w*)\b",
    flags=re.IGNORECASE,
)

OUTDATED_UK_TLS_REGEX = re.compile(
    r"(?:\buk\b|buyuk\s+britaniya|britaniya|angliya).{0,100}\b(?:tlscontact|tls\s*contact|tlc)\b"
    r"|\b(?:tlscontact|tls\s*contact|tlc)\b.{0,100}(?:\buk\b|buyuk\s+britaniya|britaniya|angliya)",
    flags=re.IGNORECASE | re.DOTALL,
)

VISA_RUBRICS = {
    "news_updates": {
        "badge": "VIZA YANGILIGI",
        "title": "So'nggi viza o'zgarishlari va rasmiy yangiliklar",
        "guide": (
            "DV Lottery (Green Card), UK, AQSH, Shengen, Yaponiya, Braziliya, Meksika, Koreya yoki "
            "vizasiz rejim bo'yicha ENG SO'NGGI real yangilik va o'zgarishlarni yorit. Agar muhim, "
            "tasdiqlangan yangilik bo'lmasa should_publish=false qaytar va skip_reason yoz."
        ),
        "search_hint": (
            "O'zbekiston fuqarolari uchun eng so'nggi rasmiy viza yangiliklari (DV-2027 Green Card holati, "
            "UK VFS Global va eVisa, AQSH B1/B2, Shengen EES/ETIAS va to'lovlar, Yaponiya, Braziliya, Meksika e-viza)."
        ),
    },
    "income_employment": {
        "badge": "RASMIY DAROMAD",
        "title": "Rasmiy ish haqi, daromad isboti va ma'lumotnomalar",
        "guide": (
            "Sayyohlik/biznes viza uchun 'rasmiy ish haqi' nima, u qanday olinadi va tasdiqlanadi, "
            "ish joyidan ma'lumotnomada qanday bandlar bo'lishi shart, my.gov.uz daromad ma'lumotnomasi "
            "yoki o'zini o'zi band qilgan/YATT shaxslar daromadini qanday ko'rsatishi haqida amaliy, tushunarli post yoz."
        ),
        "search_hint": (
            "O'zbekiston viza uchun rasmiy ish haqi my.gov.uz daromad ma'lumotnomasi ish joyidan spravka "
            "self-employed YATT elchixona talablari 2026."
        ),
    },
    "bank_cards_finance": {
        "badge": "BANK VA KARTALAR",
        "title": "Bank kartalari, Visa/Mastercard va moliyaviy kafolat",
        "guide": (
            "Viza topshirish va chet elga sayohat uchun qaysi karta turi qulay (Uzcard/Humo vs Visa/Mastercard), "
            "xalqaro to'lov/3D-Secure, bank ko'chirmasi (bank statement) qoldig'i va oylik aylanmasi "
            "qanday tayyorlanishi kerakligi haqida foydali qo'llanma yoz. Tekshirilmagan aniq bank tariflarini o'ylab topma — "
            "umumiy va amaliy mezonlar bo'yicha yoz."
        ),
        "search_hint": (
            "O'zbekiston sayohat uchun qaysi Visa Mastercard bank karta yaxshi viza uchun bank vypiska talablari 2026."
        ),
    },
    "easy_vs_hard": {
        "badge": "VIZA REYTINGI",
        "title": "Qaysi davlat vizasi oson, qaysi Shengen qiyin?",
        "guide": (
            "O'zbekiston fuqarolari uchun qaysi davlatlarga viza olish osonroq (vizasiz yoki e-viza yo'nalishlari) "
            "va qaysi Shengen/Yevropa davlatlarida navbat yoki talablar qiyinroq ekanini "
            "amaliy solishtirma ro'yxat qilib tushuntir. Aniq tasdiqlanmagan rad foizlarini o'ylab topma."
        ),
        "search_hint": (
            "O'zbekiston fuqarolari uchun eng oson viza beradigan davlatlar va eng qiyin Shengen davlatlari 2025 2026."
        ),
    },
    "travel_history_docs": {
        "badge": "SAYOHAT TARIXI",
        "title": "Sayohat tarixi nima va hujjatlarni qanday yig'ish kerak?",
        "guide": (
            "Sayohat tarixi (travel history) nima, uni noldan qaysi qulay yo'nalishlar bilan to'g'ri shakllantirish "
            "mumkin, hamda viza uchun asosiy hujjatlar chek-listi (pasport muddati, sug'urta, bron, "
            "tarjima/notarius, vatanga bog'liqlik hujjatlari) haqida amaliy qo'llanma yoz."
        ),
        "search_hint": (
            "sayohat tarixi nima qanday qilinadi O'zbekiston vizasiz davlatlar viza hujjatlar ro'yxati 2026."
        ),
    },
    "country_guide_mistakes": {
        "badge": "AMALIY QO'LLANMA",
        "title": "UK, AQSH, Shengen, Yaponiya, Braziliya, Meksika — xatolar va sirlar",
        "guide": (
            "Yuqoridagi asosiy davlatlardan biri (so'nggi postlarda takrorlanmaganini) bo'yicha "
            "rad javobining keng tarqalgan sabablari, intervyu savollari yoki hujjat topshirishdagi "
            "muhim xatolarni tushuntir. MUHIM: UK vizasi O'zbekistonda VFS Global orqali olinadi (TLScontact emas!)."
        ),
        "search_hint": (
            "UK VFS Global Uzbekistan eVisa OR US B1/B2 interview OR Japan Mexico Brazil visa Uzbekistan 2026."
        ),
    },
}

EDU_RUBRIC_KEYS = [
    "income_employment",
    "bank_cards_finance",
    "easy_vs_hard",
    "travel_history_docs",
    "country_guide_mistakes",
]

# Faqat viza mavzusidagi haqiqiy yangilik/o'zgarish xabarlarini aniqlash (narx/to'lov kabi oddiy so'zlarsiz)
VISA_SCOPE_REGEX = re.compile(
    r"\b(viza\w*|visa\w*|shengen\w*|schengen\w*|elchixona\w*|konsul\w*|"
    r"green\s*card|grin\s*karta|dv[\s-]?202\d|vfs\s*global|tlscontact|tls\s*contact|"
    r"e[\s-]?visa|e[\s-]?ta|ees|etias|vizasiz|b1/b2|ds[\s-]?160)\b",
    flags=re.IGNORECASE,
)

NEWS_KEYWORDS_REGEX = re.compile(
    r"\b(yangilik\w*|o['‘]zgar\w*|qaror\w*|sud\w*|bekor\s+qil\w*|to['‘]xtatil\w*|"
    r"ochild\w*|boshland\w*|yangi\s+qoida\w*|yangi\s+tartib\w*|rasmiy\s+xabar\w*|"
    r"dv[\s-]?202\d|green\s*card|grin\s*karta|ees|etias)\b",
    flags=re.IGNORECASE,
)

HEADERS = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/126.0.0.0"}

PHONE_PATTERNS = [
    re.compile(r"(?<!\d)(?:\+?998[\s\-\(\)]*(?:\d[\s\-\(\)]*){9})(?!\d)"),
    re.compile(
        r"(?<!\d)(?:\(\s*(?:90|91|93|94|95|97|98|99|88|77|78|71|55|50|33|20)\s*\)|"
        r"\b(?:90|91|93|94|95|97|98|99|88|77|78|71|55|50|33|20))"
        r"[\s\-]?\d{3}[\s\-]?\d{2}[\s\-]?\d{2}(?!\d)"
    ),
    re.compile(r"(?i)(?:tel|telefon|raqam|aloqa|murojaat|call|☎️|📞|📱)[:\s\-]*([1]\d{3})\b"),
]
USERNAME_REGEX = re.compile(r"(?<![A-Za-z0-9._%+-])@([A-Za-z][A-Za-z0-9_]{4,31})\b")
TME_LINK_REGEX = re.compile(r"(?:https?://)?(?:www\.)?t\.me/(?!s/)([A-Za-z0-9_+/]{4,40})", flags=re.IGNORECASE)
DOMAIN_REGEX = re.compile(
    r"\b(?:https?://)?(?:www\.)?([a-z0-9\-]+\.(?:uz|com|org|net|gov\.uk|gov|eu|ru|jp|br|mx))\b",
    flags=re.IGNORECASE,
)

SYSTEM_USERNAMES = {"yordammarkaz"}


def today_uz_str() -> str:
    return datetime.now(timezone(timedelta(hours=5))).strftime("%Y-%m-%d")


def determine_mode() -> str:
    if POST_MODE_INPUT in ("tours", "visa"):
        return POST_MODE_INPUT
    hour = datetime.now(timezone(timedelta(hours=5))).hour
    return "tours" if hour < 12 else "visa"


def contains_blocked(text: str) -> bool:
    return bool(BLOCKED_REGEX.search(text or ""))


def has_outdated_uk_tls(text: str) -> bool:
    t = text or ""
    if not OUTDATED_UK_TLS_REGEX.search(t):
        return False
    low = t.lower()
    if "vfs" in low and any(w in low for w in ("avval", "ilgari", "oldin", "o'tgan", "o‘tgan", "o'zgargan", "o‘zgargan", "emas")):
        return False
    return True


def normalize_phone_key(raw: str) -> str:
    digits = re.sub(r"\D", "", raw or "")
    if len(digits) == 4:
        return digits
    if len(digits) >= 9:
        return digits[-9:]
    return digits


def extract_contacts(text: str) -> dict:
    src = text or ""
    phones, seen_keys = [], set()
    for pat in PHONE_PATTERNS:
        for m in pat.finditer(src):
            val = (m.group(1) if m.lastindex else m.group(0)).strip()
            key = normalize_phone_key(val)
            if len(key) < 4 or key in seen_keys:
                continue
            seen_keys.add(key)
            phones.append(re.sub(r"\s+", " ", val).strip(" ,.;:()-"))

    usernames = []
    for u in USERNAME_REGEX.findall(src):
        low = u.lower()
        if low not in SYSTEM_USERNAMES and low not in usernames:
            usernames.append(low)

    tme_links = []
    for part in TME_LINK_REGEX.findall(src):
        clean = part.rstrip(".,;:)")
        if clean.lower() == "yordammarkaz" or clean.startswith("addlist"):
            continue
        link = f"https://t.me/{clean}"
        if link not in tme_links:
            tme_links.append(link)

    domains = []
    for d in DOMAIN_REGEX.findall(src):
        low = d.lower()
        if low not in ("t.me", "instagram.com", "facebook.com", "youtube.com", "youtu.be") and low not in domains:
            domains.append(low)

    return {"phones": phones[:4], "usernames": usernames[:4], "tme_links": tme_links[:3], "domains": domains[:3]}


def format_verified_contact(src: dict) -> str:
    mc = src.get("contacts", {})
    cc = src.get("channel_contacts", {})
    parts = []

    phones = mc.get("phones") or cc.get("phones") or []
    usernames = mc.get("usernames") or cc.get("usernames") or []
    ch_user = (src.get("channel_username") or "").lower().strip()

    if phones:
        parts.append(phones[0])
    if usernames:
        parts.append(f"@{usernames[0]}")
    elif ch_user and ch_user not in SYSTEM_USERNAMES:
        parts.append(f"@{ch_user}")
    elif not parts and mc.get("tme_links"):
        parts.append(mc["tme_links"][0])
    elif not parts and mc.get("domains"):
        parts.append(mc["domains"][0])

    return " | ".join(parts)


def collect_allowed_contacts(selected_sources: list[dict]) -> dict:
    phone_keys = set()
    usernames = set(SYSTEM_USERNAMES)
    for src in selected_sources:
        for grp in (src.get("contacts", {}), src.get("channel_contacts", {})):
            for p in grp.get("phones", []):
                phone_keys.add(normalize_phone_key(p))
            for u in grp.get("usernames", []):
                usernames.add(u.lower())
        ch_u = (src.get("channel_username") or "").lower().strip()
        if ch_u:
            usernames.add(ch_u)
    return {"phone_keys": phone_keys, "usernames": usernames}


def sanitize_unauthorized_contacts(text: str, allowed: dict) -> str:
    out = text or ""
    allowed_phones = allowed.get("phone_keys", set())
    allowed_users = allowed.get("usernames", set())

    def _check_phone(m: re.Match) -> str:
        raw = m.group(1) if m.lastindex else m.group(0)
        key = normalize_phone_key(raw)
        if key in allowed_phones:
            return m.group(0)
        print(f"Kontakt filtri: ruxsat etilmagan raqam olib tashlandi -> {raw}")
        return ""

    for pat in PHONE_PATTERNS:
        out = pat.sub(_check_phone, out)

    def _check_user(m: re.Match) -> str:
        uname = m.group(1).lower()
        if uname in allowed_users:
            return m.group(0)
        print(f"Kontakt filtri: ruxsat etilmagan username olib tashlandi -> @{uname}")
        return ""

    out = USERNAME_REGEX.sub(_check_user, out)
    out = re.sub(r"\(\s*\)|\[\s*\]", "", out)
    out = re.sub(r"[ \t]{2,}", " ", out)
    out = re.sub(r" ?\| ?\n", "\n", out)
    out = re.sub(r"\n{3,}", "\n\n", out)
    return out.strip()


def validate_image_file(path: str) -> bool:
    if not path or not os.path.exists(path):
        return False
    try:
        if os.path.getsize(path) < 8_000 or os.path.getsize(path) > 9_000_000:
            return False
        with Image.open(path) as img:
            w, h = img.size
            if w < 300 or h < 200:
                return False
            return max(w / h, h / w) <= 4.0
    except Exception:
        return False


def parse_private_ids(raw: str) -> set[int]:
    ids = set()
    for part in raw.split(","):
        clean = part.strip()
        if not clean:
            continue
        try:
            num = int(clean)
            if num > 0:
                num = int(f"-100{num}")
            ids.add(num)
        except ValueError:
            continue
    return ids


async def _fetch_private_async(target_ids: set[int], hours: int = 72) -> list[dict]:
    per_channel = []
    matched = 0
    now_utc = datetime.now(timezone.utc)
    os.makedirs(PHOTO_DIR, exist_ok=True)
    client = TelegramClient(StringSession(TG_SESSION), int(TG_API_ID), TG_API_HASH)
    try:
        await client.connect()
        if not await client.is_user_authorized():
            print("Ogohlantirish: TG_SESSION yaroqsiz yoki muddati tugagan.")
            return []

        dialogs = await client.get_dialogs(limit=300)
        for dialog in dialogs:
            if dialog.id not in target_ids:
                continue
            matched += 1
            entity = dialog.entity
            ch_title = dialog.title or f"Kanal_{dialog.id}"
            ch_username = getattr(entity, "username", None) or ""
            ch_about = ""
            try:
                if hasattr(entity, "megagroup") or getattr(entity, "broadcast", False):
                    full = await client(GetFullChannelRequest(channel=entity))
                    ch_about = (full.full_chat.about or "").strip()
            except Exception:
                ch_about = ""
            ch_contacts = extract_contacts(ch_about)
            if ch_username and ch_username.lower() not in ch_contacts["usernames"]:
                ch_contacts["usernames"].append(ch_username.lower())

            ch_posts = []
            async for msg in client.iter_messages(entity, limit=8):
                if not msg.message:
                    continue
                msg_dt = msg.date if msg.date.tzinfo else msg.date.replace(tzinfo=timezone.utc)
                age_h = (now_utc - msg_dt).total_seconds() / 3600.0
                if age_h > hours:
                    continue
                txt = re.sub(r"\n{3,}", "\n\n", msg.message).strip()
                if len(txt) < 80 or contains_blocked(txt):
                    continue

                photo_path = None
                if getattr(msg, "photo", None):
                    target_path = os.path.join(PHOTO_DIR, f"p_{abs(dialog.id)}_{msg.id}.jpg")
                    try:
                        saved = await client.download_media(msg.photo, file=target_path)
                        if saved and validate_image_file(saved):
                            photo_path = saved
                        elif saved and os.path.exists(saved):
                            os.remove(saved)
                    except Exception:
                        photo_path = None

                ch_posts.append({
                    "origin": "userbot",
                    "channel_title": ch_title,
                    "channel_username": ch_username,
                    "date": msg_dt.strftime("%Y-%m-%d %H:%M UTC"),
                    "age_hours": round(age_h, 1),
                    "text": txt[:950],
                    "contacts": extract_contacts(txt),
                    "channel_contacts": ch_contacts,
                    "photo_path": photo_path,
                    "post_link": f"https://t.me/{ch_username}/{msg.id}" if ch_username else "",
                })
                if len(ch_posts) >= 2:
                    break

            if ch_posts:
                per_channel.append(ch_posts)
    except Exception as e:
        print("Userbot kanallarni o'qishda xatolik:", e)
    finally:
        await client.disconnect()

    print(f"Topilgan kanallar: {matched}/{len(target_ids)}")
    results = []
    for idx in range(2):
        for ch_posts in per_channel:
            if idx < len(ch_posts):
                item = ch_posts[idx]
                item["id"] = f"P{len(results) + 1}"
                results.append(item)
                if len(results) >= 24:
                    return results
    return results


def gather_private_tg(hours: int = 72) -> list[dict]:
    if not (TG_API_ID.isdigit() and TG_API_HASH and TG_SESSION and PRIVATE_CHANNELS_RAW):
        print("Ogohlantirish: Userbot kalitlaridan biri bo'sh yoki noto'g'ri.")
        return []
    target_ids = parse_private_ids(PRIVATE_CHANNELS_RAW)
    if not target_ids:
        return []
    posts = asyncio.run(_fetch_private_async(target_ids, hours))
    print(f"Userbot kanallardan {len(posts)} ta post olindi (rasmli: {sum(1 for p in posts if p['photo_path'])}).")
    return posts


def _download_web_photo(url: str, name_tag: str) -> str | None:
    if not url or not url.startswith("http"):
        return None
    os.makedirs(PHOTO_DIR, exist_ok=True)
    path = os.path.join(PHOTO_DIR, f"w_{name_tag}.jpg")
    try:
        r = requests.get(url, headers=HEADERS, timeout=12)
        if r.status_code != 200 or len(r.content) < 8_000 or len(r.content) > 8_000_000:
            return None
        with open(path, "wb") as f:
            f.write(r.content)
        if validate_image_file(path):
            return path
        os.remove(path)
    except Exception:
        if os.path.exists(path):
            os.remove(path)
    return None


def fetch_public_channel(username: str, hours: int = 72) -> list[dict]:
    posts = []
    now_utc = datetime.now(timezone.utc)
    try:
        r = requests.get(f"https://t.me/s/{username}", headers=HEADERS, timeout=12)
        if r.status_code != 200:
            return []
        soup = BeautifulSoup(r.text, "html.parser")
        info_div = soup.select_one(".tgme_channel_info_description")
        ch_about = info_div.get_text(" ", strip=True) if info_div else ""
        ch_contacts = extract_contacts(ch_about)
        if username.lower() not in ch_contacts["usernames"]:
            ch_contacts["usernames"].append(username.lower())

        for w in reversed(soup.select(".tgme_widget_message_wrap")[-4:]):
            has_doc = w.select_one(".tgme_widget_message_document") is not None
            t_tag = w.select_one("time[datetime]")
            msg_dt_str, age_h = "", 24.0
            if t_tag and t_tag.has_attr("datetime"):
                try:
                    dt = datetime.fromisoformat(t_tag["datetime"])
                    if dt.tzinfo is None:
                        dt = dt.replace(tzinfo=timezone.utc)
                    age_h = (now_utc - dt).total_seconds() / 3600.0
                    if age_h > hours:
                        continue
                    msg_dt_str = dt.strftime("%Y-%m-%d %H:%M UTC")
                except ValueError:
                    pass
            div = w.select_one(".tgme_widget_message_text")
            if not div:
                continue
            for br in div.find_all("br"):
                br.replace_with("\n")
            txt = re.sub(r"\n{3,}", "\n\n", div.get_text()).strip()
            if has_doc and len(txt) < 350:
                continue
            if len(txt) < 85 or contains_blocked(txt):
                continue

            photo_path = None
            p_wrap = w.select_one(".tgme_widget_message_photo_wrap")
            if p_wrap and p_wrap.has_attr("style"):
                m_url = re.search(r"url\(['\"]?(https?://[^'\")]+)['\"]?\)", p_wrap["style"])
                if m_url:
                    msg_link_tag = w.select_one("a.tgme_widget_message_date")
                    msg_num = re.search(r"/(\d+)$", msg_link_tag["href"]) if msg_link_tag and msg_link_tag.has_attr("href") else None
                    tag = f"{username}_{msg_num.group(1) if msg_num else len(posts)}"
                    photo_path = _download_web_photo(m_url.group(1), tag)

            posts.append({
                "origin": "public_web",
                "channel_title": f"@{username}",
                "channel_username": username,
                "date": msg_dt_str,
                "age_hours": round(age_h, 1),
                "text": txt[:900],
                "contacts": extract_contacts(txt),
                "channel_contacts": ch_contacts,
                "photo_path": photo_path,
                "post_link": f"https://t.me/{username}",
            })
            if len(posts) >= 1:
                break
    except Exception:
        return []
    return posts


def gather_public_tg(mode: str) -> list[dict]:
    channels = TOUR_CHANNELS if mode == "tours" else VISA_CHANNELS
    items = []
    with ThreadPoolExecutor(max_workers=8) as ex:
        futs = [ex.submit(fetch_public_channel, c, 72) for c in channels]
        for f in as_completed(futs):
            items.extend(f.result())
    results = items[:16]
    for i, item in enumerate(results, start=1):
        item["id"] = f"W{i}"
    print(f"Ochiq web kanallardan {len(results)} ta post olindi (rasmli: {sum(1 for p in results if p['photo_path'])}).")
    return results


def format_sources_for_prompt(sources: list[dict]) -> str:
    if not sources:
        return "Bo'sh"
    blocks = []
    for s in sources:
        c_str = format_verified_contact(s) or "Kontakt topilmadi"
        has_ph = "BOR" if s.get("photo_path") else "YO'Q"
        blocks.append(
            f"[{s['id']}] ({s['channel_title']} | {s.get('date', '')} | Rasm: {has_ph} | Tasdiqlangan kontakt: {c_str})\n"
            f"{s['text']}"
        )
    return "\n---\n".join(blocks)


def load_history() -> list[dict]:
    if os.path.exists(HISTORY_FILE):
        try:
            with open(HISTORY_FILE, "r", encoding="utf-8") as f:
                raw = json.load(f)
            if isinstance(raw, list):
                norm = []
                for item in raw:
                    if isinstance(item, dict):
                        norm.append(item)
                    elif isinstance(item, str):
                        norm.append({"topic": item, "category": "legacy", "mode": "unknown", "date": ""})
                return norm
        except Exception:
            pass
    return []


def save_history(history: list[dict], topic: str, category: str, mode: str) -> None:
    entry = {"topic": topic, "category": category, "mode": mode, "date": today_uz_str()}
    with open(HISTORY_FILE, "w", encoding="utf-8") as f:
        json.dump(([entry] + history)[:40], f, ensure_ascii=False, indent=2)


def get_ordered_edu_rubrics(history: list[dict]) -> list[str]:
    visa_hist = [h for h in history if h.get("mode") in ("visa", "unknown")]
    last_seen = {}
    for idx, h in enumerate(visa_hist):
        cat = h.get("category")
        if cat in EDU_RUBRIC_KEYS and cat not in last_seen:
            last_seen[cat] = idx
    return sorted(EDU_RUBRIC_KEYS, key=lambda k: -last_seen.get(k, 999))


def choose_visa_rubric(history: list[dict], all_sources: list[dict]) -> str:
    visa_hist = [h for h in history if h.get("mode") in ("visa", "unknown")]
    recent_cats = [h.get("category") for h in visa_hist[:4]]
    has_fresh_visa_news = any(
        s.get("age_hours", 99) <= 48
        and VISA_SCOPE_REGEX.search(s.get("text", ""))
        and NEWS_KEYWORDS_REGEX.search(s.get("text", ""))
        for s in all_sources
    )
    if has_fresh_visa_news and (not recent_cats or recent_cats[0] != "news_updates"):
        return "news_updates"
    return get_ordered_edu_rubrics(history)[0]


def get_gemini_models() -> list[str]:
    preferred = [
        "models/gemini-helium",
        "models/gemini-3.5-flash-lite",
        "models/gemini-3.6-flash",
        "models/gemini-3.8-flash",
        "models/gemini-3-flash",
        "models/gemini-flash-latest",
    ]
    try:
        r = requests.get(f"https://generativelanguage.googleapis.com/v1beta/models?key={GEMINI_API_KEY}", timeout=15)
        if r.ok:
            dyn = [
                m["name"] for m in r.json().get("models", [])
                if "generateContent" in m.get("supportedGenerationMethods", [])
                and any(k in m["name"].lower() for k in ("helium", "3.5-flash", "3.6-flash", "3.8-flash", "3-flash", "flash", "neon"))
                and not any(x in m["name"].lower() for x in (
                    "2.0", "2.5-flash", "2.5-pro", "image", "tts", "audio",
                    "embedding", "computer", "live", "transcribe", "robotics", "veo", "lyria"
                ))
            ]
            dyn.sort(key=lambda n: (
                "helium" not in n.lower(),
                "3.5-flash-lite" not in n.lower(),
                "lite" in n.lower(),
                "preview" in n.lower(),
            ))
            return list(dict.fromkeys(dyn + preferred))
    except Exception:
        pass
    return preferred


def parse_json(raw: str) -> dict:
    s = re.sub(r"^```(?:json)?\s*|\s*```$", "", (raw or "").strip())
    a, b = s.find("{"), s.rfind("}")
    return json.loads(s[a:b + 1] if a != -1 and b != -1 else s)


def call_gemini_text(prompt: str, use_search: bool = False) -> str:
    global SEARCH_QUOTA_EXHAUSTED
    payload = {"contents": [{"parts": [{"text": prompt}]}]}
    if use_search:
        payload["tools"] = [{"google_search": {}}]

    errs = []
    saw_429 = False
    for m in get_gemini_models()[:5]:
        try:
            r = requests.post(
                f"https://generativelanguage.googleapis.com/v1beta/{m}:generateContent?key={GEMINI_API_KEY}",
                json=payload,
                timeout=120,
            )
            if r.status_code in (400, 404, 429, 500, 503):
                if r.status_code == 429:
                    saw_429 = True
                short_err = re.sub(r"\s+", " ", r.text)[:110]
                errs.append(f"{m}:{r.status_code} ({short_err})")
                continue
            r.raise_for_status()
            parts = r.json()["candidates"][0]["content"].get("parts", [])
            txt = "\n".join(p.get("text", "") for p in parts if "text" in p).strip()
            if txt:
                print(f"Gemini ishladi ({'search' if use_search else 'text'}): {m}")
                return txt
        except Exception as e:
            errs.append(f"{m}:{e}")

    if use_search and saw_429:
        SEARCH_QUOTA_EXHAUSTED = True
    raise RuntimeError(" | ".join(errs) if errs else "Gemini javob bermadi")


def call_gemini_json(prompt: str) -> dict:
    payload = {
        "contents": [{"parts": [{"text": prompt}]}],
        "generationConfig": {"responseMimeType": "application/json"},
    }
    errs = []
    for m in get_gemini_models()[:5]:
        try:
            r = requests.post(
                f"https://generativelanguage.googleapis.com/v1beta/{m}:generateContent?key={GEMINI_API_KEY}",
                json=payload,
                timeout=120,
            )
            if r.status_code in (400, 404, 429, 500, 503):
                short_err = re.sub(r"\s+", " ", r.text)[:110]
                errs.append(f"{m}:{r.status_code} ({short_err})")
                continue
            r.raise_for_status()
            txt = r.json()["candidates"][0]["content"]["parts"][0]["text"]
            print("Gemini JSON ishladi:", m)
            return parse_json(txt)
        except Exception as e:
            errs.append(f"{m}:{e}")
    raise RuntimeError(" | ".join(errs) if errs else "Gemini JSON javob bermadi")


def call_groq_json(prompt: str) -> dict:
    if not GROQ_API_KEY:
        raise RuntimeError("GROQ_API_KEY yo'q.")
    headers = {"Authorization": f"Bearer {GROQ_API_KEY}", "Content-Type": "application/json"}
    payload = {
        "model": "openai/gpt-oss-120b",
        "messages": [{"role": "user", "content": prompt}],
        "reasoning_effort": "low",
        "max_tokens": 2500,
        "response_format": {"type": "json_object"},
    }
    r = requests.post("https://api.groq.com/openai/v1/chat/completions", headers=headers, json=payload, timeout=90)
    if not r.ok:
        raise RuntimeError(f"Groq xatosi: {r.status_code} - {r.text[:200]}")
    print("Groq zaxira ishladi: openai/gpt-oss-120b")
    return parse_json(r.json()["choices"][0]["message"]["content"])


def google_search_context(mode: str, rubric: str = "") -> str:
    today = today_uz_str()
    if mode == "tours":
        q = (
            f"Bugungi sana: {today}. Google Search orqali O'zbekistondagi turoperator va turagentliklarning "
            f"(Asialuxe Travel, Fun&Sun Uzbekistan, EasyBooking, Mashhur Travel, Saf Travel) eng dolzarb "
            f"dam olish turlarini (davlat, kunlar soni, mehmonxona, narx) qidir. Faqat hozirgi dolzarb takliflarni yoz. "
            f"Umra/Haj kerak emas. Telefon raqamlarini o'zingdan o'ylab topma."
        )
    else:
        hint = VISA_RUBRICS[rubric]["search_hint"]
        q = (
            f"Bugungi sana: {today}. Google Search orqali quyidagi mavzu bo'yicha O'zbekiston fuqarolari uchun "
            f"ENG SO'NGGI va TASDIQLANGAN rasmiy ma'lumotlarni yig':\n{hint}\n"
            f"Alohida tekshir: O'zbekistonda UK vizasi hozir VFS Global orqali olinadimi (TLScontact emas)? "
            f"DV-2027 ro'yxatga olish rasman ochilganmi yoki pauzadami? Shengen viza to'lovi qancha?"
        )
    try:
        txt = call_gemini_text(q, use_search=True)
        if len(txt) > 120 and not contains_blocked(txt):
            return txt[:3200]
    except Exception as e:
        print("Google Search o'tkazib yuborildi:", e)
    return ""


def build_prompt(mode: str, rubric: str, priv: list[dict], pub: list[dict], g_res: str, history: list[dict], warn: str = "") -> str:
    today = today_uz_str()
    hist_txt = "\n".join(f"- [{h.get('category', '')}] {h.get('topic', '')}" for h in history[:18]) or "Yo'q"
    priv_txt = format_sources_for_prompt(priv)
    pub_txt = format_sources_for_prompt(pub)
    g_txt = g_res or "Bo'sh"

    if mode == "tours":
        return f"""Sen @yordammarkaz kanalining tajribali muharririsan. Bugungi sana: {today}.
ERTALABKI "GORYACHIY TURLAR" postini tayyorla. {warn}

QAT'IY QOIDALAR:
1. Faqat haqiqiy, hozirgi dolzarb dam olish turlarini ol. Umra, Haj, ziyorat va ish vakansiyalarini QO'SHMA!
2. 5 tagacha tur tanla (har biri BOSHQA-BOSHQA kanal/agentlikdan bo'lsin).
3. Har bir tur uchun "source_id" ni (masalan "P1", "W2") aniq ko'rsat! Google'dan bo'lsa "source_id": "".
4. HECH QANDAY telefon raqam yoki @username YOZMA! Kontaktlarni Python o'sha "source_id" dan avtomatik qo'shadi!
5. "headline_top", "headline_accent", "subtitle" qisqa va professional bo'lsin.
6. Agar bugun manbalarda tayinli tur bo'lmasa, "should_publish": false va "skip_reason" qaytar.
7. Takrorlama:
{hist_txt}

FAQAT JSON qaytar:
{{
  "should_publish": true,
  "skip_reason": "",
  "topic_summary": "qisqa mavzu",
  "headline_top": "BUGUNGI QAYNOQ",
  "headline_accent": "Turlar to'plami",
  "subtitle": "TEKSHIRILGAN SAYOHAT TAKLIFLARI",
  "tours": [
    {{
      "source_id": "P1",
      "country": "MISR",
      "city_hotel": "Sharm el-Sheikh, 7 kun, 5★ All Inclusive",
      "price": "$420 dan",
      "operator": "Asialuxe Travel",
      "image_query": "Sharm el Sheikh resort Egypt"
    }}
  ],
  "intro_line": "1 jumlalik qiziqarli kirish (telefon/username yozma!)"
}}

USERBOT KANALLAR (USTUVOR):
{priv_txt}

OCHIQ KANALLAR:
{pub_txt}

GOOGLE QIDIRUV (qo'shimcha):
{g_txt}"""

    r_info = VISA_RUBRICS[rubric]
    if rubric == "news_updates":
        search_note = (
            "DIQQAT: Google Search hozir mavjud emas (429). Faqat Telegram manbalarda aniq sana va rasmiy tafsiloti bor "
            "muhim viza yangiligi bo'lsa yoz; aks holda should_publish=false va skip_reason qaytar."
            if not g_res
            else "Manbalar va Google Search ma'lumotlariga tayanib, faqat tasdiqlangan yangilikni yoz."
        )
    else:
        search_note = (
            "Bu DOIMIY FOYDALI AMALIY RUBRIKA: Telegram manbalardagi ma'lumotlardan ilhomlanib, "
            "o'quvchiga haqiqatda foyda beradigan, aniq va strukturalangan post tayyorla (should_publish: true)."
        )

    return f"""Sen @yordammarkaz kanalining professional viza eksperti va muharririsan. Bugungi sana: {today}.
Bugungi rubrika: {r_info['badge']} — {r_info['title']}. {warn}

VAZIFA: {r_info['guide']}
{search_note}

QAT'IY QOIDALAR:
1. ESKI MA'LUMOT TAQIQLANADI! Masalan, Buyuk Britaniya (UK) vizasi O'zbekistonda HOZIR **VFS Global** orqali rasmiylashtiriladi (TLScontact EMAS — faqat Fransiya kabi ayrim Shengen davlatlari TLScontact'da!). DV-2027 ro'yxatga olish rasman ochilmagan bo'lsa "ochildi" dema!
2. Manbalardan birortasiga tayanib yozsang, "source_id" ni (masalan "P2" yoki "W1") ko'rsat va agar o'sha postning rasmi (Rasm: BOR) mavzuga TO'G'RI kelsa va chiroyli bo'lsa "use_source_photo": true qil (begona/reklama rasmni qo'shma!).
3. BEGONA TELEFON RAQAM VA @USERNAME YOZMA! Faqat tanlangan "source_id" dagi kontakt yoki rasmiy portal (gov.uk, vfsglobal.com, travel.state.gov, my.gov.uz) nomini yozishing mumkin.
4. Yetakchi viza agentliklari uslubida yoz: kuchli sarlavha (hook), aniq punktlar ("•"), foydali xulosa yoki saqlab qo'yishga chaqiriq.
5. Ish vakansiyalari, ishchi vizalari, Umra/Haj haqida yozma ("rasmiy ish haqi", "ish joyidan ma'lumotnoma" mavzularini bemalol yorit!).
6. "post_text" uzunligi 650–860 belgi bo'lsin (880 dan oshmasin!), sof o'zbek tilida, faqat <b> va <i> teglari bilan (barcha teglarni yop!). Kanal havolasini oxiriga qo'shma (Python qo'shadi).
7. Takrorlama:
{hist_txt}

FAQAT JSON qaytar:
{{
  "should_publish": true,
  "skip_reason": "",
  "category": "{rubric}",
  "source_id": "",
  "use_source_photo": false,
  "topic_summary": "mavzuning qisqa nomi",
  "badge": "{r_info['badge']}",
  "country_name": "UMUMIY QO'LLANMA yoki DAVLAT NOMI",
  "country_code": "GLOBE",
  "landmark_query": "Passport boarding pass travel desk",
  "headline": "Qisqa kuchli sarlavha (6 so'zgacha)",
  "cards": [
    {{"title": "1-nuqta", "detail": "Aniq fakt (8 so'zgacha)"}},
    {{"title": "2-nuqta", "detail": "Aniq fakt (8 so'zgacha)"}},
    {{"title": "3-nuqta", "detail": "Aniq fakt (8 so'zgacha)"}}
  ],
  "post_text": "650-860 belgilik HTML matn"
}}
(country_code qiymatlari: USA, EU, UK, JAPAN, BRAZIL, TURKEY, KOREA, CANADA, UAE yoki GLOBE)

USERBOT KANALLAR (USTUVOR):
{priv_txt}

OCHIQ KANALLAR:
{pub_txt}

GOOGLE QIDIRUV:
{g_txt}"""


def verify_and_fix_visa_post(draft: dict) -> dict:
    if SEARCH_QUOTA_EXHAUSTED:
        print("Fakt-tekshiruv (Google Search): kvota tugagan (429), ichki tekshiruvlar qo'llanadi.")
        return draft

    today = today_uz_str()
    prompt = f"""Bugungi sana: {today}. Sen qat'iy fakt-chek muharririsan.
Google Search orqali quyidagi viza postidagi BARCHA faktlarni (viza markazi nomi, to'lovlar, muddatlar,
DV-2027/Green Card holati, UK = VFS Global ekanligi, Shengen €90/EES/ETIAS va boshqa qoidalar) tekshir!

Qoralama:
- Sarlavha: {draft.get('headline', '')}
- Mavzu: {draft.get('topic_summary', '')}
- Kartalar: {json.dumps(draft.get('cards', []), ensure_ascii=False)}
- Matn: {draft.get('post_text', '')}

Vazifang:
1. Agar hammasi dolzarb va to'g'ri bo'lsa -> verdict: "PASS"
2. Agar biror fakt eskirgan yoki xato bo'lsa -> verdict: "FIX" va tuzatilgan variantlarni ber.
3. Agar postning asosiy g'oyasi butunlay yolg'on yoki eskirgan bo'lsa -> verdict: "SKIP".

FAQAT JSON qaytar:
{{
  "verdict": "PASS",
  "issues": [],
  "corrected_headline": "",
  "corrected_cards": [],
  "corrected_post_text": ""
}}"""
    try:
        raw = call_gemini_text(prompt, use_search=True)
        res = parse_json(raw)
        verdict = str(res.get("verdict", "PASS")).upper().strip()
        issues = res.get("issues", [])
        print(f"Fakt-tekshiruv natijasi: {verdict} | Topilgan kamchiliklar: {issues}")
        if verdict == "SKIP":
            draft["should_publish"] = False
            draft["skip_reason"] = "; ".join(str(x) for x in issues) or "Fakt-tekshiruvdan o'tmadi"
        elif verdict == "FIX":
            if res.get("corrected_post_text"):
                draft["post_text"] = res["corrected_post_text"]
            if res.get("corrected_headline"):
                draft["headline"] = res["corrected_headline"]
            if isinstance(res.get("corrected_cards"), list) and len(res["corrected_cards"]) >= 2:
                draft["cards"] = res["corrected_cards"][:3]
    except Exception as e:
        print("Fakt-tekshiruv ogohlantirish (o'tkazib yuborildi):", e)
    return draft


def balance_telegram_html(text: str) -> str:
    txt = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", text or "")
    txt = re.sub(r"<br\s*/?>|</?p>", "\n", txt, flags=re.IGNORECASE)
    txt = re.sub(r"<li[^>]*>", "\n• ", txt, flags=re.IGNORECASE)
    txt = re.sub(r"</li>", "", txt, flags=re.IGNORECASE)
    soup = BeautifulSoup(txt, "html.parser")
    allowed = {"b", "i", "u", "s", "a", "code", "pre"}
    for tag in list(soup.find_all(True)):
        if tag.name not in allowed:
            tag.unwrap()
    return re.sub(r"\n{3,}", "\n\n", str(soup)).strip()


def trim_caption_html(body: str, max_len: int) -> str:
    clean = balance_telegram_html(body)
    if len(clean) <= max_len:
        return clean
    lines = clean.split("\n")
    acc = ""
    for ln in lines:
        cand = (acc + "\n" + ln).strip() if acc else ln
        if len(cand) <= max_len:
            acc = cand
        else:
            break
    if len(acc) < 250:
        acc = clean[:max_len].rsplit(" ", 1)[0] + "..."
    return balance_telegram_html(acc)


def build_tours_caption(res: dict, sources_map: dict) -> tuple[str, list[dict]]:
    tours = res.get("tours", [])[:5]
    intro = balance_telegram_html(res.get("intro_line", "Bugungi eng qulay dam olish yo'nalishlari to'plami:"))
    intro = sanitize_unauthorized_contacts(intro, {"phone_keys": set(), "usernames": SYSTEM_USERNAMES})

    lines = ["<b>BUGUNGI QAYNOQ TURLAR</b>", f"<i>{intro}</i>", ""]
    selected_sources = []
    for idx, t in enumerate(tours, start=1):
        src_id = str(t.get("source_id", "")).strip()
        src = sources_map.get(src_id)
        if src:
            selected_sources.append(src)
        country = str(t.get("country", "")).strip().upper()
        detail = str(t.get("city_hotel", "")).strip()
        price = str(t.get("price", "")).strip()
        operator = str(t.get("operator", "")).strip() or (src["channel_title"] if src else "")

        contact = format_verified_contact(src) if src else ""
        line = f"{idx}. <b>{country}</b> — {detail} | <b>{price}</b>"
        if operator or contact:
            meta = " • ".join(x for x in (operator, contact) if x)
            line += f"\n   {meta}"
        lines.append(line)

    return "\n".join(lines), selected_sources


def _load_font(size: int, bold: bool = False) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    candidates = [
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf" if bold else "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf" if bold else "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
    ]
    for path in candidates:
        if os.path.exists(path):
            try:
                return ImageFont.truetype(path, size)
            except Exception:
                continue
    return ImageFont.load_default()


def _ascii_safe_label(text: str) -> str:
    rep = {"o‘": "o'", "o’": "o'", "g‘": "g'", "g’": "g'", "‘": "'", "’": "'", "—": "-", "•": "|"}
    out = text or ""
    for k, v in rep.items():
        out = out.replace(k, v)
    return re.sub(r"[^\x20-\x7E\u00C0-\u024F\u0400-\u04FF]", "", out).strip()


def brand_source_image(src_path: str, out_path: str, badge_text: str, source_label: str = "") -> str:
    with Image.open(src_path) as raw:
        img = ImageOps.exif_transpose(raw).convert("RGB")

    canvas_w = 1080
    pad = 32
    header_h = 74
    footer_h = 62
    max_img_h = 1120

    scale = min((canvas_w - 2 * pad) / img.width, max_img_h / img.height)
    new_w = max(1, int(img.width * scale))
    new_h = max(1, int(img.height * scale))
    resized = img.resize((new_w, new_h), Image.Resampling.LANCZOS)

    inner_h = new_h + 2 * 12
    canvas_h = header_h + inner_h + footer_h
    canvas = Image.new("RGB", (canvas_w, canvas_h), (15, 23, 42))
    draw = ImageDraw.Draw(canvas)

    paste_x = (canvas_w - new_w) // 2
    paste_y = header_h + 12
    draw.rounded_rectangle(
        [paste_x - 8, paste_y - 8, paste_x + new_w + 8, paste_y + new_h + 8],
        radius=16,
        fill=(30, 41, 59),
    )
    canvas.paste(resized, (paste_x, paste_y))

    f_brand = _load_font(26, bold=True)
    f_badge = _load_font(22, bold=True)
    f_foot = _load_font(20, bold=False)

    draw.text((pad, 22), "@yordammarkaz", font=f_brand, fill=(248, 250, 252))
    badge = _ascii_safe_label(badge_text).upper() or "YANGILIK"
    bw = int(draw.textlength(badge, font=f_badge)) + 34
    bx1 = canvas_w - pad - bw
    draw.rounded_rectangle([bx1, 18, canvas_w - pad, 56], radius=18, fill=(14, 165, 233))
    draw.text((bx1 + 17, 24), badge, font=f_badge, fill=(255, 255, 255))

    foot_left = _ascii_safe_label(source_label) if source_label else f"Sana: {today_uz_str()}"
    max_foot_w = canvas_w - 2 * pad - 240
    while foot_left and draw.textlength(foot_left, font=f_foot) > max_foot_w:
        foot_left = foot_left[:-4] + "..."
    draw.text((pad, canvas_h - 42), foot_left, font=f_foot, fill=(148, 163, 184))

    foot_right = "t.me/yordammarkaz"
    rw = int(draw.textlength(foot_right, font=f_foot))
    draw.text((canvas_w - pad - rw, canvas_h - 42), foot_right, font=f_foot, fill=(56, 189, 248))

    canvas.save(out_path, format="JPEG", quality=92, optimize=True)
    return out_path


def send_photo_post(path: str, body: str) -> None:
    footer = f'\n\n👉 <a href="{CHANNEL_LINK}">@yordammarkaz</a>'
    caption = trim_caption_html(body, 990 - len(footer)) + footer
    url = f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/sendPhoto"
    with open(path, "rb") as ph:
        r = requests.post(
            url,
            data={"chat_id": TARGET_CHANNEL, "caption": caption, "parse_mode": "HTML"},
            files={"photo": ph},
            timeout=35,
        )
    if not r.ok and r.status_code == 400 and "can't parse entities" in r.text:
        plain = re.sub(r"<[^>]+>", "", trim_caption_html(body, 990 - len(footer)))
        with open(path, "rb") as ph:
            r = requests.post(
                url,
                data={"chat_id": TARGET_CHANNEL, "caption": plain + footer, "parse_mode": "HTML"},
                files={"photo": ph},
                timeout=35,
            )
    if not r.ok:
        raise RuntimeError(f"Telegram sendPhoto xatosi: {r.status_code} - {r.text}")


def send_media_group_post(paths: list[str], body: str) -> bool:
    footer = f'\n\n👉 <a href="{CHANNEL_LINK}">@yordammarkaz</a>'
    caption = trim_caption_html(body, 990 - len(footer)) + footer
    url = f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/sendMediaGroup"

    def _attempt(cap: str) -> requests.Response:
        media = []
        with ExitStack() as stack:
            files = {}
            for i, p in enumerate(paths[:10]):
                key = f"photo{i}"
                files[key] = stack.enter_context(open(p, "rb"))
                item = {"type": "photo", "media": f"attach://{key}"}
                if i == 0:
                    item["caption"] = cap
                    item["parse_mode"] = "HTML"
                media.append(item)
            return requests.post(
                url,
                data={"chat_id": TARGET_CHANNEL, "media": json.dumps(media, ensure_ascii=False)},
                files=files,
                timeout=60,
            )

    r = _attempt(caption)
    if not r.ok and r.status_code == 400 and "can't parse entities" in r.text:
        plain = re.sub(r"<[^>]+>", "", trim_caption_html(body, 990 - len(footer)))
        r = _attempt(plain + footer)
    if not r.ok:
        print(f"sendMediaGroup xatosi (fallback poster ishlaydi): {r.status_code} - {r.text[:200]}")
        return False
    return True


def generate_json(prompt: str) -> dict:
    try:
        return call_gemini_json(prompt)
    except Exception as e:
        print("Gemini xatosi, Groq ishga tushmoqda:", e)
        return call_groq_json(prompt)


def cleanup_temp_photos() -> None:
    if os.path.isdir(PHOTO_DIR):
        shutil.rmtree(PHOTO_DIR, ignore_errors=True)


def main():
    cleanup_temp_photos()
    try:
        mode = determine_mode()
        print(f"Rejim: {mode} | Sana: {today_uz_str()}")

        priv = gather_private_tg(hours=72)
        pub = gather_public_tg(mode)
        all_sources = priv + pub
        sources_map = {s["id"]: s for s in all_sources}
        history = load_history()

        if mode == "tours":
            g_res = google_search_context(mode)
            if not all_sources and not g_res:
                print("Bugun manbalardan yangi ma'lumot olinmadi — post qilinmaydi.")
                return

            warn = ""
            res = None
            for _ in range(2):
                prompt = build_prompt(mode, "", priv, pub, g_res, history, warn)
                cand = generate_json(prompt)
                if cand.get("should_publish") is False:
                    print(f"AI qarori (tours): o'tkazib yuborildi — {cand.get('skip_reason', '')}")
                    return
                if contains_blocked(json.dumps(cand, ensure_ascii=False)):
                    warn = "DIQQAT: Taqiqlangan mavzu uchradi, boshqa sof dam olish turini tanla!"
                    continue
                res = cand
                break

            if not res or not res.get("tours"):
                print("Turlar ro'yxati bo'sh — post qilinmaydi.")
                return

            body, _ = build_tours_caption(res, sources_map)
            framed_paths = []
            tours_list = res.get("tours", [])[:5]
            for idx, t in enumerate(tours_list, start=1):
                src = sources_map.get(str(t.get("source_id", "")).strip())
                if src and src.get("photo_path") and os.path.exists(src["photo_path"]):
                    out_p = os.path.join(PHOTO_DIR, f"framed_tour_{idx}.jpg")
                    label = f"{t.get('operator', '')} | {t.get('price', '')}".strip(" |")
                    brand_source_image(src["photo_path"], out_p, f"{idx}/{len(tours_list)} • {t.get('country', 'TUR')}", label)
                    framed_paths.append(out_p)

            sent = False
            if len(framed_paths) >= 2:
                sent = send_media_group_post(framed_paths, body)
            if not sent:
                render_tours_poster(res, IMAGE_PATH)
                send_photo_post(IMAGE_PATH, body)

            save_history(history, res.get("topic_summary", "tours"), "tours", "tours")
            print(f"Muvaffaqiyatli yuklandi (tours | albom rasmlar: {len(framed_paths)}): {res.get('topic_summary')}")
            return

        # VISA rejimi: asosiy rubrika + yangilik bo'lmasa avtomatik foydali rubrikaga o'tish
        primary_rubric = choose_visa_rubric(history, all_sources)
        rubric_queue = [primary_rubric] + [k for k in get_ordered_edu_rubrics(history) if k != primary_rubric][:2]
        print(f"Tanlangan viza rubrikasi: {primary_rubric} ({VISA_RUBRICS[primary_rubric]['title']})")

        g_res = google_search_context("visa", primary_rubric)
        if not all_sources and not g_res:
            print("Bugun manbalardan yangi ma'lumot olinmadi — post qilinmaydi.")
            return

        published = False
        for cur_rubric in rubric_queue:
            if cur_rubric != primary_rubric:
                print(f"Zaxira foydali rubrikaga o'tildi: {cur_rubric} ({VISA_RUBRICS[cur_rubric]['title']})")

            warn = ""
            res = None
            for _ in range(2):
                prompt = build_prompt("visa", cur_rubric, priv, pub, g_res, history, warn)
                cand = generate_json(prompt)
                if cand.get("should_publish") is False:
                    reason = cand.get("skip_reason", "") or "sabab ko'rsatilmagan"
                    print(f"AI qarori ({cur_rubric}): o'tkazib yuborildi — {reason}")
                    res = None
                    break
                if contains_blocked(json.dumps(cand, ensure_ascii=False)):
                    warn = "DIQQAT: Taqiqlangan mavzu (ish vakansiyasi/ishchi viza/Umra/Haj) uchradi, boshqa sof mavzu tanla!"
                    continue
                res = cand
                break

            if not res:
                continue

            res = verify_and_fix_visa_post(res)
            if res.get("should_publish") is False:
                print(f"Post bekor qilindi (fakt-tekshiruv, {cur_rubric}): {res.get('skip_reason', '')}")
                continue

            post_text = res.get("post_text", "")
            if contains_blocked(post_text):
                print(f"Tuzatilgan matnda taqiqlangan mavzu uchradi ({cur_rubric}) — keyingisiga o'tildi.")
                continue
            if has_outdated_uk_tls(post_text):
                print(f"Eskirgan ma'lumot aniqlandi (UK/TLScontact, {cur_rubric}) — keyingisiga o'tildi.")
                continue

            src = sources_map.get(str(res.get("source_id", "")).strip())
            allowed = collect_allowed_contacts([src] if src else [])
            clean_body = sanitize_unauthorized_contacts(post_text, allowed)

            use_src_img = bool(res.get("use_source_photo")) and src and src.get("photo_path") and os.path.exists(src["photo_path"])
            if use_src_img:
                badge = res.get("badge") or VISA_RUBRICS[cur_rubric]["badge"]
                src_label = f"Manba: @{src['channel_username']}" if src.get("channel_username") else f"Sana: {today_uz_str()}"
                framed_p = os.path.join(PHOTO_DIR, "framed_visa.jpg")
                brand_source_image(src["photo_path"], framed_p, badge, src_label)
                send_photo_post(framed_p, clean_body)
                print("Asl kanal rasmi @yordammarkaz ramkasida yuborildi.")
            else:
                render_visa_poster(res, IMAGE_PATH)
                send_photo_post(IMAGE_PATH, clean_body)
                print("poster.py orqali yangi infografika poster yuborildi.")

            save_history(history, res.get("topic_summary", "visa"), cur_rubric, "visa")
            print(f"Muvaffaqiyatli yuklandi (visa | {cur_rubric}): {res.get('topic_summary')}")
            published = True
            break

        if not published:
            print("Mos viza posti tayyorlab bo'lmadi — kanalga yuborilmadi.")
    finally:
        cleanup_temp_photos()


if __name__ == "__main__":
    main()
