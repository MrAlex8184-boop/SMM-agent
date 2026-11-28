import os
import re
import json
from datetime import datetime, timezone, timedelta
from concurrent.futures import ThreadPoolExecutor, as_completed

import requests
from bs4 import BeautifulSoup
from poster import render_tours_poster, render_visa_poster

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
    "asialuxetravel", "funsun_uzb", "easybookinguz", "mashhurtravel",
    "saftravel", "visatouruz", "engarzonbiletchi", "kompastouruz",
    "uzbektourismofficial", "SamarkandTourism_Official"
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


def determine_mode() -> str:
    if POST_MODE_INPUT in ("tours", "visa"):
        return POST_MODE_INPUT
    hour = datetime.now(timezone(timedelta(hours=5))).hour
    return "tours" if hour < 12 else "visa"


def contains_blocked(text: str) -> bool:
    return bool(BLOCKED_REGEX.search(text or ""))


def fetch_channel(username: str, mode: str, hours: int = 72) -> list[str]:
    posts = []
    now_utc = datetime.now(timezone.utc)
    try:
        r = requests.get(f"https://t.me/s/{username}", headers=HEADERS, timeout=12)
        if r.status_code != 200:
            return []
        soup = BeautifulSoup(r.text, "html.parser")
        for w in soup.select(".tgme_widget_message_wrap")[-3:]:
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
                posts.append(f"[@{username}]: {txt[:900]}")
                if len(posts) >= 2:
                    break
    except Exception:
        return []
    return posts


def gather_tg(mode: str) -> list[str]:
    channels = TOUR_CHANNELS if mode == "tours" else VISA_CHANNELS
    items = []
    with ThreadPoolExecutor(max_workers=8) as ex:
        futs = [ex.submit(fetch_channel, c, mode, 72) for c in channels]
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
        q = (
            f"Bugungi sana: {today}. Google Search orqali O'zbekistondagi 5 ta yirik turoperator va turagentlikning "
            f"har biridan kamida 1 tadan eng dolzarb qaynoq dam olish turini (narxi, kunlar soni, mehmonxona va "
            f"bog'lanish uchun rasmiy sayti, Telegram @username yoki telefon raqami bilan) top:\n"
            f"1) Asialuxe Travel (asialuxe.uz / Telegram)\n"
            f"2) Fun&Sun Uzbekistan (funsun.uz / Telegram)\n"
            f"3) EasyBooking (easybooking.uz / Telegram)\n"
            f"4) Mashhur Travel (Toshkent)\n"
            f"5) Saf Travel (Buxoro / O'zbekiston)\n"
            f"Umra va Haj turlarini qidirma! Faqat dengiz bo'yi va sayohat turlari (Misr, Dubay, Turkiya, Tailand, Vyetnam, Maldiv, Gruziya, Boku)."
        )
    else:
        q = (
            f"Bugungi sana: {today}. Google Search orqali O'zbekiston fuqarolari uchun eng so'nggi turistik va biznes viza "
            f"yangiliklarini qidir (Shengen, AQSH B1/B2, Green Card, Yaponiya, Braziliya, Turkiya, UK, Janubiy Koreya, "
            f"vizasiz rejim, TLScontact, VFS Global). Kerakli hujjat nomlari, konsullik to'lovi va muddatlarini batafsil yoz."
        )
    payload = {"contents": [{"parts": [{"text": q}]}], "tools": [{"google_search": {}}], "generationConfig": {"temperature": 0.3}}
    for m in get_gemini_models()[:3]:
        try:
            r = requests.post(f"https://generativelanguage.googleapis.com/v1beta/{m}:generateContent?key={GEMINI_API_KEY}", json=payload, timeout=90)
            if r.ok:
                txt = "\n".join(p.get("text", "") for p in r.json()["candidates"][0]["content"]["parts"] if "text" in p).strip()
                if len(txt) > 120 and not contains_blocked(txt):
                    print("Google Search muvaffaqiyatli:", m)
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
QAT'IY QOIDALAR:
1. 5 ta tur tanla va HAR BIR TUR BOSHQA-BOSHQA OPERATOR/AGENTLIKDAN bo'lsin (masalan: Asialuxe, Fun&Sun, EasyBooking, Mashhur Travel, Saf Travel yoki Visatour). Bitta agentlikning raqami yoki username'ini 2 marta yozish QAT'IYAN TAQIQLANGAN!
2. Har bir turda: davlat/shahar, kunlar soni/mehmonxona, narx va o'sha operatorning telefon raqami, sayti yoki @username kontaktini ko'rsat.
3. Umra, Haj, ziyorat va ish vakansiyalari haqida umuman yozma (hatto inkor shaklida ham!).
4. "post_text" uzunligi 680-850 belgi bo'lsin (860 dan oshmasin!), sof o'zbek tilida, faqat <b> va <i> teglari bilan (ochilgan har bir tegni albatta yop!). Kanal havolasini qo'shma.
5. Takrorlama: {hist}

FAQAT JSON qaytar:
{{"topic_summary":"mavzu","headline_top":"BUGUNGI QAYNOQ","headline_accent":"Turlar to'plami","subtitle":"ENG QULAY SAYOHAT TAKLIFLARI",
"tours":[
  {{"country":"MISR","price":"$420 dan","operator":"Asialuxe","image_query":"Sharm el Sheikh resort Egypt"}},
  {{"country":"DUBAY","price":"$390 dan","operator":"Fun&Sun","image_query":"Burj Al Arab Dubai beach"}},
  {{"country":"TURKIYA","price":"$490 dan","operator":"EasyBooking","image_query":"Cappadocia hot air balloons Turkey"}},
  {{"country":"TAILAND","price":"$650 dan","operator":"Mashhur Travel","image_query":"Phuket tropical beach Thailand"}},
  {{"country":"OZARBAYJON","price":"$290 dan","operator":"Saf Travel","image_query":"Flame Towers Baku Azerbaijan"}}
],
"post_text":"680-850 belgilik HTML matn"}}

GOOGLE QIDIRUV: {g_txt}
TELEGRAM KANALLAR: {tg_txt}"""
    else:
        return f"""Sen @yordammarkaz kanali muharririsan. Kanal faqat TURISTIK va BIZNES vizalar bo'yicha ekspert ma'lumot beradi. {warn}
QAT'IY QOIDALAR:
1. Ish vakansiyalari, ishchi vizalari, Umra yoki Haj haqida umuman yozma (hatto inkor shaklida ham bu so'zlarni ishlatma!).
2. CHALA GAP YOZMA! Tanlangan viza bo'yicha kerakli HUJJATLARNING ANIQ NOMLARI, to'lov miqdori, qayerga topshirilishi va muhim shartlarini aniq sanab o't.
3. "post_text" uzunligi 720-870 belgi bo'lsin (880 dan oshmasin!), sof o'zbek tilida, faqat <b> va <i> teglari bilan (ochilgan har bir tegni albatta yop!). Kanal havolasini qo'shma.
4. "country_code" (USA, EU, UK, JAPAN, BRAZIL, TURKEY, KOREA, CANADA, UAE yoki GLOBE) va "landmark_query" (inglizcha obida nomi) ni aniq yoz.
5. Takrorlama: {hist}

FAQAT JSON qaytar:
{{"topic_summary":"mavzu","badge":"TURISTIK VA BIZNES VIZA","country_name":"AQSH • B1/B2 VIZA","country_code":"USA",
"landmark_query":"Statue of Liberty New York","headline":"Qisqa sarlavha (6 so'zgacha)",
"cards":[{{"title":"1-qadam","detail":"Aniq fakt (8 so'zgacha)"}},{{"title":"2-qadam","detail":"Aniq fakt"}},{{"title":"3-qadam","detail":"Aniq fakt"}}],
"post_text":"720-870 belgilik batafsil HTML matn"}}

GOOGLE QIDIRUV: {g_txt}
TELEGRAM KANALLAR: {tg_txt}"""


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


def balance_telegram_html(text: str) -> str:
    text = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", text)
    text = re.sub(r"<br\s*/?>|</?p>", "\n", text, flags=re.IGNORECASE)
    soup = BeautifulSoup(text, "html.parser")
    allowed = {"b", "i", "u", "s", "a", "code", "pre"}
    for tag in list(soup.find_all(True)):
        if tag.name not in allowed:
            tag.unwrap()
    cleaned = str(soup)
    return re.sub(r"\n{3,}", "\n\n", cleaned).strip()


def send_post(path: str, text: str) -> None:
    body = balance_telegram_html(text)
    footer = f'\n\n👉 <a href="{CHANNEL_LINK}">@yordammarkaz</a>'
    max_len = 980 - len(footer)

    if len(body) > max_len:
        lines = body.split("\n")
        trimmed = ""
        for ln in lines:
            cand = (trimmed + "\n" + ln).strip() if trimmed else ln
            if len(cand) <= max_len:
                trimmed = cand
            else:
                break
        body = trimmed if len(trimmed) > 300 else body[:max_len].rsplit(" ", 1)[0] + "..."
        body = balance_telegram_html(body)

    url = f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/sendPhoto"
    with open(path, "rb") as ph:
        r = requests.post(
            url,
            data={"chat_id": TARGET_CHANNEL, "caption": body + footer, "parse_mode": "HTML"},
            files={"photo": ph},
            timeout=30,
        )

    if not r.ok and r.status_code == 400 and "can't parse entities" in r.text:
        plain_body = re.sub(r"<[^>]+>", "", body)
        with open(path, "rb") as ph:
            r = requests.post(
                url,
                data={"chat_id": TARGET_CHANNEL, "caption": plain_body + footer, "parse_mode": "HTML"},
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
    (render_tours_poster if mode == "tours" else render_visa_poster)(res, IMAGE_PATH)
    send_post(IMAGE_PATH, res["post_text"])
    save_history(history, res.get("topic_summary", "post"))
    print("Muvaffaqiyatli yuklandi:", res.get("topic_summary"))


if __name__ == "__main__":
    main()
