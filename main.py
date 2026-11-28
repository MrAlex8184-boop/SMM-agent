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

BLOCKED_REGEX = re.compile(
    r"\b(vakansiya\w*|ish\s+o['‘]rin\w*|ishchi\s+kerak|xodim\s+kerak|"
    r"oylik\s+maosh\w*|xususiy\s+bandlik\w*|xba|mavsumiy\s+ish\w*|"
    r"eps[\s-]?topik|ishga\s+taklif|zavodga|fabrikaga|qurilishga|"
    r"issiqxonaga|fermaga|qadoqlash\w*|haydovchi\s+kerak|oshpaz\s+kerak|"
    r"ishchi\s+viza\w*|ish\s+viza\w*|ishga\s+joylash\w*|"
    r"umra\w*|haj|xaj|hajga|xajga|ziyorat\s+tur\w*|makka\w*|madina\w*|ehrom\w*)\b",
    flags=re.IGNORECASE,
)

HEADERS = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/126.0.0.0"}
WIKI_HEADERS = {"User-Agent": "YordamMarkazBot/1.0 (https://t.me/yordammarkaz)"}


def determine_mode() -> str:
    if POST_MODE_INPUT in ("tours", "visa"):
        return POST_MODE_INPUT
    hour = datetime.now(timezone(timedelta(hours=5))).hour
    return "tours" if hour < 12 else "visa"


def contains_blocked(text: str) -> bool:
    return bool(BLOCKED_REGEX.search(text or ""))


def fetch_channel(username: str, mode: str, hours: int = 48) -> list[str]:
    posts = []
    now_utc = datetime.now(timezone.utc)
    try:
        r = requests.get(f"https://t.me/s/{username}", headers=HEADERS, timeout=12)
        if r.status_code != 200:
            return []
        soup = BeautifulSoup(r.text, "html.parser")
        for w in soup.select(".tgme_widget_message_wrap")[-5:]:
            has_doc = w.select_one(".tgme_widget_message_document") is not None
            t_tag = w.select_one("time[datetime]")
            if t_tag and t_tag.has_attr("datetime"):
                try:
                    dt = datetime.fromisoformat(t_tag["datetime"])
                    if (now_utc - dt).total_seconds() > hours * 3600:
                        continue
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
            if len(txt) >= 85 and not contains_blocked(txt):
                posts.append(f"[@{username}]: {txt[:950]}")
    except Exception:
        return []
    return posts


def gather_tg(mode: str) -> list[str]:
    channels = TOUR_CHANNELS if mode == "tours" else VISA_CHANNELS
    items = []
    with ThreadPoolExecutor(max_workers=8) as ex:
        futs = [ex.submit(fetch_channel, c, mode, 48) for c in channels]
        for f in as_completed(futs):
            items.extend(f.result())
    if len(items) < 6:
        with ThreadPoolExecutor(max_workers=8) as ex:
            futs = [ex.submit(fetch_channel, c, mode, 120) for c in channels]
            for f in as_completed(futs):
                items.extend(f.result())
    return items[:28]


def load_history() -> list[str]:
    if os.path.exists(HISTORY_FILE):
        try:
            with open(HISTORY_FILE, "r", encoding="utf-8") as f:
                d = json.load(f)
                return d if isinstance(d, list) else []
        except Exception:
            pass
    return []


def save_history(history: list[str], topic: str) -> None:
    with open(HISTORY_FILE, "w", encoding="utf-8") as f:
        json.dump(([topic] + history)[:30], f, ensure_ascii=False, indent=2)


def get_gemini_models() -> list[str]:
    fallback = ["models/gemini-2.5-flash", "models/gemini-flash-latest", "models/gemini-3-flash-preview"]
    try:
        r = requests.get(f"https://generativelanguage.googleapis.com/v1beta/models?key={GEMINI_API_KEY}", timeout=15)
        if r.ok:
            dyn = [
                m["name"] for m in r.json().get("models", [])
                if "generateContent" in m.get("supportedGenerationMethods", [])
                and ("flash" in m["name"].lower() or "pro" in m["name"].lower())
                and not any(x in m["name"].lower() for x in ["image", "tts", "audio", "embedding", "computer"])
            ]
            dyn.sort(key=lambda n: ("lite" in n.lower(), "pro" in n.lower(), "preview" in n.lower()))
            return list(dict.fromkeys(dyn + fallback))
    except Exception:
        pass
    return fallback


def google_search(mode: str) -> str:
    today = datetime.now(timezone(timedelta(hours=5))).strftime("%Y-%m-%d")
    if mode == "tours":
        q = (f"Bugun {today}. Google Search orqali O'zbekiston turoperatorlari (Fun&Sun, EasyBooking, "
             "Mashhur Travel, Saf Travel, Asialux, Kompas Tour) oxirgi qaynoq dam olish turlarini top "
             "(Misr, Dubay, Turkiya, Tailand, Vyetnam, Maldiv, Ozarbayjon, Gruziya). Umra va Hajni qidirma. "
             "Har bir tur uchun davlat, kunlar, mehmonxona, narx va agentlik telefoni/Telegramini yoz.")
    else:
        q = (f"Bugun {today}. Google Search orqali O'zbekiston fuqarolari uchun oxirgi turistik va biznes viza "
             "yangiliklarini top (Shengen, AQSH B1/B2, Green Card, Yaponiya, Braziliya, Turkiya, UK, Koreya, "
             "vizasiz davlatlar, TLScontact, VFS Global). Kerakli hujjat nomlari va to'lovlarni batafsil yoz.")
    payload = {"contents": [{"parts": [{"text": q}]}], "tools": [{"google_search": {}}], "generationConfig": {"temperature": 0.3}}
    for m in get_gemini_models()[:3]:
        try:
            r = requests.post(f"https://generativelanguage.googleapis.com/v1beta/{m}:generateContent?key={GEMINI_API_KEY}", json=payload, timeout=90)
            if r.ok:
                txt = "\n".join(p.get("text", "") for p in r.json()["candidates"][0]["content"]["parts"] if "text" in p).strip()
                if len(txt) > 120 and not contains_blocked(txt):
                    return txt
        except Exception:
            continue
    return ""


def build_prompt(mode: str, tg_news: list[str], g_res: str, history: list[str], warn: str = "") -> str:
    hist = "\n".join(f"- {h}" for h in history) if history else "Yo'q"
    tg_txt = "\n---\n".join(tg_news) if tg_news else "Bo'sh"
    g_txt = g_res if g_res else "Bo'sh"

    if mode == "tours":
        return f"""Sen @yordammarkaz kanali muharririsan. ERTALABKI "GORYACHIY TURLAR" postini tayyorla. {warn}
QOIDALAR:
1. Umra, Haj, ziyorat va ish vakansiyalari QAT'IYAN TAQIQLANGAN (hatto inkor shaklida ham yozma).
2. 4 yoki 5 ta eng arzon dam olish turini tanla. Har birida: davlat, kunlar/mehmonxona, narx va turagentlik telefon raqami yoki @username manzilini ko'rsat.
3. "post_text" uzunligi 700-900 belgi bo'lsin (910 dan oshmasin!), sof o'zbek tilida, faqat <b> va <i> teglari bilan. Kanal havolasini qo'shma.
4. Takrorlama: {hist}

FAQAT JSON qaytar:
{{"topic_summary":"mavzu","headline_top":"HAFTANING QAYNOQ","headline_accent":"TURLARI","subtitle":"YANGI SAYOHAT UFQLARI",
"tours":[{{"country":"MISR","price":"$420 dan","image_query":"Sharm el Sheikh resort Egypt"}},
{{"country":"DUBAY","price":"$390 dan","image_query":"Burj Al Arab Dubai beach"}},
{{"country":"TURKIYA","price":"$490 dan","image_query":"Cappadocia balloons Turkey"}},
{{"country":"TAILAND","price":"$650 dan","image_query":"Phuket beach Thailand"}},
{{"country":"OZARBAYJON","price":"$290 dan","image_query":"Flame Towers Baku"}}],
"post_text":"700-900 belgilik HTML matn"}}

GOOGLE: {g_txt}
TELEGRAM: {tg_txt}"""
    else:
        return f"""Sen @yordammarkaz kanali muharririsan. Kanal faqat TURISTIK va BIZNES vizalar bo'yicha ekspert ma'lumot beradi. {warn}
QOIDALAR:
1. Ish vakansiyalari, ishchi vizalari, Umra yoki Haj haqida umuman yozma (hatto inkor shaklida ham bu so'zlarni ishlatma!).
2. CHALA GAP YOZMA! Tanlangan viza bo'yicha kerakli HUJJATLARNING ANIQ NOMLARI, to'lov miqdori, qayerga topshirilishi va muhim shartlarini to'liq sanab o't.
3. "post_text" uzunligi 750-910 belgi bo'lsin (920 dan oshmasin!), sof o'zbek tilida, faqat <b> va <i> teglari bilan. Kanal havolasini qo'shma.
4. "country_code" (USA, EU, UK, JAPAN, BRAZIL, TURKEY, KOREA, CANADA, UAE yoki GLOBE) va "landmark_query" (inglizcha obida nomi) ni aniq yoz.
5. Takrorlama: {hist}

FAQAT JSON qaytar:
{{"topic_summary":"mavzu","badge":"TURISTIK VA BIZNES VIZA","country_name":"AQSH • B1/B2 VIZA","country_code":"USA",
"landmark_query":"Statue of Liberty New York","headline":"Qisqa sarlavha (6 so'zgacha)",
"cards":[{{"title":"1-qadam","detail":"Aniq fakt (8 so'zgacha)"}},{{"title":"2-qadam","detail":"Aniq fakt"}},{{"title":"3-qadam","detail":"Aniq fakt"}}],
"post_text":"750-910 belgilik batafsil HTML matn"}}

GOOGLE: {g_txt}
TELEGRAM: {tg_txt}"""


def parse_json(raw: str) -> dict:
    s = re.sub(r"^```(?:json)?\s*|\s*```$", "", raw.strip())
    a, b = s.find("{"), s.rfind("}")
    return json.loads(s[a:b + 1] if a != -1 and b != -1 else s)


def call_gemini(prompt: str) -> dict:
    payload = {"contents": [{"parts": [{"text": prompt}]}], "generationConfig": {"temperature": 0.35, "responseMimeType": "application/json"}}
    err = None
    for m in get_gemini_models():
        try:
            r = requests.post(f"https://generativelanguage.googleapis.com/v1beta/{m}:generateContent?key={GEMINI_API_KEY}", json=payload, timeout=120)
            if r.status_code in (400, 404, 429, 500, 503):
                err = f"{m}: {r.status_code}"
                continue
            r.raise_for_status()
            print("Gemini ishladi:", m)
            return parse_json(r.json()["candidates"][0]["content"]["parts"][0]["text"])
        except Exception as e:
            err = f"{m}: {e}"
    raise RuntimeError(f"Gemini xatosi: {err}")


def call_groq(prompt: str) -> dict:
    if not GROQ_API_KEY:
        raise RuntimeError("GROQ_API_KEY yo'q.")
    headers = {"Authorization": f"Bearer {GROQ_API_KEY}", "Content-Type": "application/json"}
    err = None
    for m in ["llama-3.3-70b-versatile", "openai/gpt-oss-120b", "qwen/qwen3-32b"]:
        payload = {"model": m, "messages": [{"role": "user", "content": prompt}], "temperature": 0.35, "response_format": {"type": "json_object"}}
        try:
            r = requests.post("https://api.groq.com/openai/v1/chat/completions", headers=headers, json=payload, timeout=90)
            if r.ok:
                print("Groq zaxira ishladi:", m)
                return parse_json(r.json()["choices"][0]["message"]["content"])
            err = f"{m}: {r.status_code}"
        except Exception as e:
            err = f"{m}: {e}"
    raise RuntimeError(f"Groq xatosi: {err}")


def load_font(size: int, bold: bool = False) -> ImageFont.FreeTypeFont:
    paths = ["/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"] if bold else ["/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"]
    for p in paths:
        if os.path.exists(p):
            return ImageFont.truetype(p, size)
    return ImageFont.load_default()


def fetch_photo(query: str, w: int, h: int, seed: int = 0) -> Image.Image:
    try:
        params = {"action": "query", "generator": "search", "gsrsearch": f"filetype:bitmap {query}", "gsrnamespace": 6,
                  "gsrlimit": 5, "prop": "imageinfo", "iiprop": "url", "iiurlwidth": 800, "format": "json"}
        r = requests.get("https://commons.wikimedia.org/w/api.php", params=params, headers=WIKI_HEADERS, timeout=12)
        if r.ok:
            for page in r.json().get("query", {}).get("pages", {}).values():
                if any(k in page.get("title", "").lower() for k in ["map", "flag", "logo", "coat", ".svg"]):
                    continue
                infos = page.get("imageinfo", [])
                if infos:
                    ir = requests.get(infos[0].get("thumburl") or infos[0].get("url"), headers=WIKI_HEADERS, timeout=12)
                    if ir.ok:
                        im = Image.open(io.BytesIO(ir.content)).convert("RGB")
                        sw, sh = im.size
                        if sw / sh > w / h:
                            nw = int(sh * w / h)
                            im = im.crop(((sw - nw) // 2, 0, (sw + nw) // 2, sh))
                        else:
                            nh = int(sw * h / w)
                            im = im.crop((0, (sh - nh) // 2, sw, (sh + nh) // 2))
                        return im.resize((w, h), Image.Resampling.LANCZOS)
    except Exception:
        pass
    cols = [((14, 116, 144), (56, 189, 248)), ((194, 65, 12), (251, 146, 60)), ((29, 78, 216), (96, 165, 250))]
    c1, c2 = cols[seed % len(cols)]
    fb = Image.new("RGB", (w, h), c1)
    d = ImageDraw.Draw(fb)
    for y in range(h):
        t = y / h
        d.line([(0, y), (w, y)], fill=(int(c1[0] + (c2[0] - c1[0]) * t), int(c1[1] + (c2[1] - c1[1]) * t), int(c1[2] + (c2[2] - c1[2]) * t)))
    return fb


def round_corners(im: Image.Image, r: int) -> Image.Image:
    mask = Image.new("L", im.size, 0)
    ImageDraw.Draw(mask).rounded_rectangle([(0, 0), im.size], radius=r, fill=255)
    out = im.convert("RGBA")
    out.putalpha(mask)
    return out


def draw_flag(canvas: Image.Image, code: str, x: int, y: int, w: int = 68, h: int = 46):
    fl = Image.new("RGB", (w, h), (255, 255, 255))
    d = ImageDraw.Draw(fl)
    c = (code or "").upper()
    cx, cy = w // 2, h // 2
    if "USA" in c or "AQSH" in c:
        for i in range(0, 7, 2):
            d.rectangle([0, i * h // 7, w, (i + 1) * h // 7], fill=(220, 38, 38))
        d.rectangle([0, 0, int(w * 0.46), int(h * 0.56)], fill=(30, 58, 138))
    elif "EU" in c or "SHENGEN" in c:
        d.rectangle([0, 0, w, h], fill=(29, 78, 216))
        d.ellipse([cx - 12, cy - 12, cx + 12, cy + 12], outline=(250, 204, 21), width=3)
    elif "JAPAN" in c or "YAPON" in c:
        d.ellipse([cx - 11, cy - 11, cx + 11, cy + 11], fill=(220, 38, 38))
    elif "TURK" in c:
        d.rectangle([0, 0, w, h], fill=(225, 29, 72))
        d.ellipse([14, 10, 36, 34], fill=(255, 255, 255))
        d.ellipse([19, 12, 38, 32], fill=(225, 29, 72))
    elif "BRAZ" in c:
        d.rectangle([0, 0, w, h], fill=(22, 163, 74))
        d.polygon([(cx, 5), (w - 6, cy), (cx, h - 5), (6, cy)], fill=(250, 204, 21))
        d.ellipse([cx - 9, cy - 9, cx + 9, cy + 9], fill=(30, 58, 138))
    elif "KOREA" in c or "KOREYA" in c:
        d.ellipse([cx - 11, cy - 11, cx + 11, cy + 11], fill=(220, 38, 38))
        d.pieslice([cx - 11, cy - 11, cx + 11, cy + 11], 0, 180, fill=(29, 78, 216))
    else:
        d.rectangle([0, 0, w, h], fill=(14, 116, 144))
        d.ellipse([cx - 13, cy - 13, cx + 13, cy + 13], outline=(255, 255, 255), width=2)
    rc = round_corners(fl, 8)
    canvas.paste(rc, (x, y), rc)


def make_tours_poster(data: dict, path: str) -> None:
    W, H = 1080, 1080
    cv = Image.new("RGBA", (W, H), (225, 242, 254, 255))
    d = ImageDraw.Draw(cv)
    for y in range(H):
        t = y / H
        d.line([(0, y), (W, y)], fill=(int(175 + 67 * t), int(224 + 25 * t), 255, 255))

    f1, f2, f3 = load_font(54, True), load_font(58, True), load_font(22, True)
    fc, fp, ff = load_font(25, True), load_font(21, True), load_font(25, True)

    t1 = data.get("headline_top", "HAFTANING QAYNOQ").upper()
    t2 = data.get("headline_accent", "TURLARI").upper()
    sub = data.get("subtitle", "YANGI SAYOHAT UFQLARI").upper()

    d.text(((W - d.textbbox((0, 0), t1, font=f1)[2]) // 2, 46), t1, font=f1, fill=(12, 52, 88))
    d.text(((W - d.textbbox((0, 0), t2, font=f2)[2]) // 2, 110), t2, font=f2, fill=(234, 88, 12))
    d.text(((W - d.textbbox((0, 0), sub, font=f3)[2]) // 2, 184), sub, font=f3, fill=(12, 74, 110))

    tours = data.get("tours", [])[:5] or [{"country": "SAYOHAT", "price": "Qulay narx", "image_query": "beach resort"}]
    rows = [tours[:3], tours[3:5]] if len(tours) == 5 else ([tours[:2], tours[2:4]] if len(tours) == 4 else [tours])
    margin, gap, top, bot = 48, 22, 232, 985
    rh = (bot - top - gap * (len(rows) - 1)) // len(rows)

    idx = 0
    for ri, r_items in enumerate(rows):
        cw = (W - 2 * margin - gap * (len(r_items) - 1)) // len(r_items)
        cy = top + ri * (rh + gap)
        for ci, item in enumerate(r_items):
            cx = margin + ci * (cw + gap)
            d.rounded_rectangle([cx, cy, cx + cw, cy + rh], radius=24, fill=(255, 255, 255, 255))
            pw, ph = cw - 24, rh - 86
            ph_im = round_corners(fetch_photo(item.get("image_query", item.get("country", "travel")), pw, ph, idx), 16)
            cv.paste(ph_im, (cx + 12, cy + 12), ph_im)
            d = ImageDraw.Draw(cv)

            by = cy + 24 + ph
            d.ellipse((cx + 20, by + 5, cx + 36, by + 21), fill=(234, 88, 12))
            d.text((cx + 44, by + 2), item.get("country", "TUR").upper()[:13], font=fc, fill=(15, 23, 42))
            pr = item.get("price", "")[:14]
            if pr:
                pw_b = d.textbbox((0, 0), pr, font=fp)[2] + 20
                px = cx + cw - 12 - pw_b
                d.rounded_rectangle([px, by, px + pw_b, by + 32], radius=16, fill=(14, 116, 144))
                d.text((px + 10, by + 4), pr, font=fp, fill=(255, 255, 255))
            idx += 1

    dt_s = datetime.now(timezone(timedelta(hours=5))).strftime("%d.%m.%Y")
    d.text((margin, 1012), f"@yordammarkaz  •  Goryachiy turlar  •  {dt_s}", font=ff, fill=(12, 52, 88))
    cv.convert("RGB").save(path, "PNG", optimize=True)


def make_visa_poster(data: dict, path: str) -> None:
    W, H = 1080, 1080
    cv = Image.new("RGBA", (W, H), (15, 23, 42, 255))
    hero = fetch_photo(data.get("landmark_query", "world landmark"), 680, 560, 2).convert("RGBA")
    mask = Image.new("L", (680, 560), 255)
    md = ImageDraw.Draw(mask)
    for x in range(680):
        md.line([(x, 0), (x, 560)], fill=int(255 * min(1.0, max(0.0, (x - 40) / 360))))
    hero.putalpha(mask)
    cv.paste(hero, (400, 0), hero)

    d = ImageDraw.Draw(cv)
    d.rounded_rectangle([0, 470, W, H], radius=36, fill=(241, 245, 249, 255))
    margin = 60
    draw_flag(cv, data.get("country_code", "GLOBE"), margin, 58)
    d = ImageDraw.Draw(cv)

    fc, fb, ft = load_font(26, True), load_font(22, True), load_font(46, True)
    fn, fct, fcd, fbr = load_font(26, True), load_font(27, True), load_font(23, False), load_font(26, True)

    d.text((margin + 84, 67), data.get("country_name", "VIZA YANGILIGI").upper()[:32], font=fc, fill=(250, 204, 21))
    hy = 135
    for line in textwrap.wrap(data.get("headline", "Viza qo'llanmasi"), width=22)[:3]:
        d.text((margin, hy), line, font=ft, fill=(255, 255, 255))
        hy += 60

    b_txt = data.get("badge", "TURISTIK VA BIZNES VIZA").upper()[:28]
    bw = d.textbbox((0, 0), b_txt, font=fb)[2] + 40
    d.rounded_rectangle([margin, 365, margin + bw, 413], radius=24, fill=(14, 165, 233))
    d.text((margin + 20, 376), b_txt, font=fb, fill=(255, 255, 255))

    cards = data.get("cards", [])[:3]
    gap = 22
    cw = (W - 2 * margin - 2 * gap) // 3
    for i, c in enumerate(cards):
        cx = margin + i * (cw + gap)
        d.rounded_rectangle([cx, 515, cx + cw, 945], radius=24, fill=(255, 255, 255, 255))
        d.rounded_rectangle([cx + 24, 541, cx + 76, 593], radius=16, fill=(15, 23, 42))
        d.text((cx + 35, 552), f"0{i + 1}", font=fn, fill=(56, 189, 248))
        ty = 616
        for tl in textwrap.wrap(c.get("title", "Talab"), width=16)[:2]:
            d.text((cx + 24, ty), tl, font=fct, fill=(15, 23, 42))
            ty += 35
        d.line([(cx + 24, ty + 8), (cx + 84, ty + 8)], fill=(14, 165, 233), width=4)
        dy = ty + 24
        for dl in textwrap.wrap(c.get("detail", ""), width=20)[:4]:
            d.text((cx + 24, dy), dl, font=fcd, fill=(71, 85, 105))
            dy += 31

    dt_s = datetime.now(timezone(timedelta(hours=5))).strftime("%d.%m.%Y")
    d.text((margin, 995), f"@yordammarkaz  •  Turizm va biznes viza markazi  •  {dt_s}", font=fbr, fill=(15, 23, 42))
    cv.convert("RGB").save(path, "PNG", optimize=True)


def clean_html(text: str) -> str:
    text = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", text)
    text = re.sub(r"<br\s*/?>|</?p>", "\n", text, flags=re.IGNORECASE)
    text = re.sub(r"<(?!/?(b|i|u|s|a|code|pre)\b)[^>]+>", "", text)
    return re.sub(r"\n{3,}", "\n\n", text).strip()


def send_post(path: str, text: str) -> None:
    body = clean_html(text)
    footer = f'\n\n👉 <a href="{CHANNEL_LINK}">@yordammarkaz</a>'
    if len(body) > 995 - len(footer):
        body = body[: 995 - len(footer)].rsplit(" ", 1)[0] + "..."
    with open(path, "rb") as ph:
        r = requests.post(
            f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/sendPhoto",
            data={"chat_id": TARGET_CHANNEL, "caption": body + footer, "parse_mode": "HTML"},
            files={"photo": ph},
            timeout=30,
        )
    if not r.ok:
        raise RuntimeError(f"Telegram xatosi: {r.status_code} - {r.text}")


def generate_clean(mode: str, tg_news: list[str], g_res: str, history: list[str]) -> dict:
    warn = ""
    for _ in range(2):
        pr = build_prompt(mode, tg_news, g_res, history, warn)
        try:
            res = call_gemini(pr)
        except Exception as e:
            print("Gemini xatosi, Groq ishga tushmoqda:", e)
            res = call_groq(pr)
        if not contains_blocked(res.get("post_text", "")):
            return res
        warn = "DIQQAT: Taqiqlangan mavzu uchradi, boshqa sof turistik/biznes mavzu tanla!"
    raise RuntimeError("Mos mavzu topilmadi.")


def main():
    mode = determine_mode()
    print("Rejim:", mode)
    tg_news = gather_tg(mode)
    g_res = google_search(mode)
    if not tg_news and not g_res:
        raise RuntimeError("Manbalardan ma'lumot olinmadi.")
    history = load_history()
    res = generate_clean(mode, tg_news, g_res, history)
    (make_tours_poster if mode == "tours" else make_visa_poster)(res, IMAGE_PATH)
    send_post(IMAGE_PATH, res["post_text"])
    save_history(history, res.get("topic_summary", "post"))
    print("Muvaffaqiyatli yuklandi:", res.get("topic_summary"))


if __name__ == "__main__":
    main()
