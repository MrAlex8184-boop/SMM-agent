import os
import html
import base64
from datetime import datetime, timezone, timedelta
import requests
from playwright.sync_api import sync_playwright

WIKI_HEADERS = {"User-Agent": "YordamMarkazStudioBot/2.0 (https://t.me/yordammarkaz)"}

FALLBACK_PHOTOS = [
    "https://upload.wikimedia.org/wikipedia/commons/thumb/e/e3/Kheops-Pyramid.jpg/800px-Kheops-Pyramid.jpg",
    "https://upload.wikimedia.org/wikipedia/commons/thumb/c/cc/Dubai_Skylines_at_night_%28Pexels_3787839%29.jpg/800px-Dubai_Skylines_at_night_%28Pexels_3787839%29.jpg",
    "https://upload.wikimedia.org/wikipedia/commons/thumb/6/65/Cappadocia_balloons_2018.jpg/800px-Cappadocia_balloons_2018.jpg",
    "https://upload.wikimedia.org/wikipedia/commons/thumb/a/a3/Phuket_Island%2C_Thailand.jpg/800px-Phuket_Island%2C_Thailand.jpg",
    "https://upload.wikimedia.org/wikipedia/commons/thumb/1/1d/Flame_Towers_in_Baku_at_night.jpg/800px-Flame_Towers_in_Baku_at_night.jpg",
]


def _url_to_data_uri(url: str) -> str:
    r = requests.get(url, headers=WIKI_HEADERS, timeout=8)
    if r.ok and len(r.content) > 1500:
        ctype = r.headers.get("Content-Type", "image/jpeg").split(";")[0]
        b64 = base64.b64encode(r.content).decode("ascii")
        return f"data:{ctype};base64,{b64}"
    return ""


def fetch_image_data_uri(query: str, fallback_idx: int = 0) -> str:
    try:
        params = {
            "action": "query",
            "generator": "search",
            "gsrsearch": f"filetype:bitmap {query}",
            "gsrnamespace": 6,
            "gsrlimit": 6,
            "prop": "imageinfo",
            "iiprop": "url|size",
            "iiurlwidth": 850,
            "format": "json",
        }
        r = requests.get("https://commons.wikimedia.org/w/api.php", params=params, headers=WIKI_HEADERS, timeout=8)
        if r.ok:
            for page in r.json().get("query", {}).get("pages", {}).values():
                title = page.get("title", "").lower()
                if any(b in title for b in ["map", "flag", "logo", "coat", "diagram", "chart", "portrait", ".svg", ".tif"]):
                    continue
                infos = page.get("imageinfo", [])
                if infos and infos[0].get("width", 0) >= 600:
                    img_url = infos[0].get("thumburl") or infos[0].get("url")
                    if img_url:
                        uri = _url_to_data_uri(img_url)
                        if uri:
                            return uri
    except Exception:
        pass

    try:
        uri = _url_to_data_uri(FALLBACK_PHOTOS[fallback_idx % len(FALLBACK_PHOTOS)])
        if uri:
            return uri
    except Exception:
        pass

    svg = '<svg xmlns="http://www.w3.org/2000/svg" width="800" height="600"><defs><linearGradient id="g" x1="0" y1="0" x2="1" y2="1"><stop offset="0%" stop-color="#0284c7"/><stop offset="100%" stop-color="#0f172a"/></linearGradient></defs><rect width="800" height="600" fill="url(#g)"/></svg>'
    return "data:image/svg+xml;base64," + base64.b64encode(svg.encode("utf-8")).decode("ascii")


def get_flag_svg(code: str) -> str:
    c = (code or "").upper()
    if "USA" in c or "AQSH" in c:
        return '<svg viewBox="0 0 60 40"><rect width="60" height="40" fill="#fff"/><g fill="#d92d20"><rect y="0" width="60" height="5.7"/><rect y="11.4" width="60" height="5.7"/><rect y="22.8" width="60" height="5.7"/><rect y="34.2" width="60" height="5.8"/></g><rect width="26" height="22" fill="#1d4ed8"/></svg>'
    if "EU" in c or "SHENGEN" in c or "YEVROPA" in c:
        return '<svg viewBox="0 0 60 40"><rect width="60" height="40" fill="#1e3a8a"/><circle cx="30" cy="20" r="11" fill="none" stroke="#facc15" stroke-width="2.5" stroke-dasharray="2 3.8"/></svg>'
    if "JAPAN" in c or "YAPON" in c:
        return '<svg viewBox="0 0 60 40"><rect width="60" height="40" fill="#fff"/><circle cx="30" cy="20" r="10" fill="#dc2626"/></svg>'
    if "TURK" in c:
        return '<svg viewBox="0 0 60 40"><rect width="60" height="40" fill="#e11d48"/><circle cx="25" cy="20" r="9" fill="#fff"/><circle cx="28" cy="20" r="7.2" fill="#e11d48"/><polygon points="36,20 41,22 39,17 43,20 38,23" fill="#fff"/></svg>'
    if "UK" in c or "BRIT" in c or "ANGL" in c:
        return '<svg viewBox="0 0 60 40"><rect width="60" height="40" fill="#1e3a8a"/><path d="M0,0 L60,40 M60,0 L0,40" stroke="#fff" stroke-width="7"/><path d="M0,0 L60,40 M60,0 L0,40" stroke="#dc2626" stroke-width="3"/><path d="M30,0 V40 M0,20 H60" stroke="#fff" stroke-width="10"/><path d="M30,0 V40 M0,20 H60" stroke="#dc2626" stroke-width="6"/></svg>'
    if "BRAZ" in c:
        return '<svg viewBox="0 0 60 40"><rect width="60" height="40" fill="#16a34a"/><polygon points="30,4 54,20 30,36 6,20" fill="#facc15"/><circle cx="30" cy="20" r="8" fill="#1e3a8a"/></svg>'
    if "KOREA" in c or "KOREYA" in c:
        return '<svg viewBox="0 0 60 40"><rect width="60" height="40" fill="#fff"/><circle cx="30" cy="20" r="10" fill="#dc2626"/><path d="M20,20 A10,10 0 0,0 40,20 Z" fill="#1d4ed8"/></svg>'
    if "CANAD" in c or "KANAD" in c:
        return '<svg viewBox="0 0 60 40"><rect width="60" height="40" fill="#dc2626"/><rect x="15" width="30" height="40" fill="#fff"/><circle cx="30" cy="20" r="7" fill="#dc2626"/></svg>'
    if "UAE" in c or "BAA" in c or "DUBAY" in c:
        return '<svg viewBox="0 0 60 40"><rect width="60" height="13.3" fill="#16a34a"/><rect y="13.3" width="60" height="13.4" fill="#fff"/><rect y="26.7" width="60" height="13.3" fill="#0f172a"/><rect width="16" height="40" fill="#dc2626"/></svg>'
    return '<svg viewBox="0 0 60 40"><rect width="60" height="40" fill="#0284c7"/><circle cx="30" cy="20" r="11" fill="none" stroke="#fff" stroke-width="2"/><ellipse cx="30" cy="20" rx="5" ry="11" fill="none" stroke="#fff" stroke-width="1.8"/><line x1="19" y1="20" x2="41" y2="20" stroke="#fff" stroke-width="1.8"/></svg>'


def render_html_to_png(html_code: str, output_path: str) -> None:
    tmp_html = os.path.abspath("temp_poster.html")
    with open(tmp_html, "w", encoding="utf-8") as f:
        f.write(html_code)
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page(viewport={"width": 1080, "height": 1080}, device_scale_factor=1)
        page.goto(f"file://{tmp_html}", wait_until="domcontentloaded", timeout=15000)
        page.wait_for_timeout(1800)
        page.screenshot(path=output_path, clip={"x": 0, "y": 0, "width": 1080, "height": 1080})
        browser.close()


def render_tours_poster(data: dict, output_path: str) -> None:
    tours = data.get("tours", [])[:5]
    if not tours:
        tours = [{"country": "MISR", "price": "$420 dan", "operator": "Asialuxe", "image_query": "Sharm el Sheikh resort"}]

    cards_html = ""
    for i, t in enumerate(tours):
        img_uri = fetch_image_data_uri(t.get("image_query", t.get("country", "beach resort")), i)
        country = html.escape(str(t.get("country", "SAYOHAT")).upper()[:15])
        price = html.escape(str(t.get("price", ""))[:15])
        op = html.escape(str(t.get("operator", ""))[:18])
        span_cls = "wide" if (len(tours) == 5 and i >= 3) else ""
        cards_html += f"""
        <div class="card {span_cls}">
            <div class="photo-wrap">
                <img src="{img_uri}" />
                <div class="op-tag">{op}</div>
            </div>
            <div class="card-footer">
                <div class="loc">
                    <svg class="pin" viewBox="0 0 24 24"><path fill="#ea580c" d="M12 2C8.13 2 5 5.13 5 9c0 5.25 7 13 7 13s7-7.75 7-13c0-3.87-3.13-7-7-7zm0 9.5a2.5 2.5 0 0 1 0-5 2.5 2.5 0 0 1 0 5z"/></svg>
                    <span>{country}</span>
                </div>
                <div class="price-pill">{price}</div>
            </div>
        </div>"""

    bg_sky = fetch_image_data_uri("tropical ocean island aerial turquoise water", 1)
    h_top = html.escape(str(data.get("headline_top", "BUGUNGI QAYNOQ")).upper())
    h_acc = html.escape(str(data.get("headline_accent", "Turlar to'plami")))
    sub = html.escape(str(data.get("subtitle", "YANGI SAYOHAT UFQLARI")).upper())
    today = datetime.now(timezone(timedelta(hours=5))).strftime("%d.%m.%Y")

    html_doc = f"""<!DOCTYPE html>
<html><head><meta charset="utf-8">
<link href="https://fonts.googleapis.com/css2?family=Montserrat:wght@600;700;800;900&family=Pacifico&display=swap" rel="stylesheet">
<style>
* {{ box-sizing: border-box; margin: 0; padding: 0; }}
body {{
    width: 1080px; height: 1080px; overflow: hidden;
    font-family: 'Montserrat', 'DejaVu Sans', sans-serif;
    background: linear-gradient(180deg, #bae6fd 0%, #e0f2fe 45%, #f8fafc 100%);
    position: relative; padding: 36px 42px 26px;
    display: flex; flex-direction: column; justify-content: space-between;
}}
.sky-bg {{
    position: absolute; top: 0; left: 0; width: 1080px; height: 420px;
    background-image: url('{bg_sky}'); background-size: cover; background-position: center;
    opacity: 0.24; mask-image: linear-gradient(to bottom, rgba(0,0,0,1) 30%, rgba(0,0,0,0) 100%);
    -webkit-mask-image: linear-gradient(to bottom, rgba(0,0,0,1) 30%, rgba(0,0,0,0) 100%);
}}
.plane-svg {{ position: absolute; top: 34px; right: 54px; width: 190px; opacity: 0.9; }}
.header {{ position: relative; z-index: 2; text-align: center; margin-top: 4px; }}
.h-top {{ font-size: 54px; font-weight: 900; color: #0c3b66; letter-spacing: 1px; line-height: 1.05; text-shadow: 0 2px 10px rgba(255,255,255,0.8); }}
.h-acc {{ font-family: 'Pacifico', cursive; font-size: 56px; color: #ea580c; line-height: 1.15; margin-top: -4px; text-shadow: 0 3px 12px rgba(255,255,255,0.9); }}
.sub-row {{ display: flex; align-items: center; justify-content: center; gap: 14px; margin-top: 8px; }}
.sub-line {{ width: 65px; height: 2.5px; background: #0369a1; border-radius: 2px; }}
.sub-txt {{ font-size: 16px; font-weight: 800; color: #0369a1; letter-spacing: 3.5px; }}
.grid {{
    position: relative; z-index: 2;
    display: grid; grid-template-columns: repeat(6, 1fr); gap: 18px;
    height: 755px; margin-top: 14px;
}}
.card {{
    grid-column: span 2; background: #ffffff; border-radius: 22px; padding: 10px;
    box-shadow: 0 14px 30px rgba(12, 59, 102, 0.14);
    display: flex; flex-direction: column; justify-content: space-between;
    border: 2px solid rgba(255,255,255,0.95);
}}
.card.wide {{ grid-column: span 3; }}
.photo-wrap {{ position: relative; width: 100%; height: calc(100% - 52px); border-radius: 15px; overflow: hidden; }}
.photo-wrap img {{ width: 100%; height: 100%; object-fit: cover; }}
.op-tag {{
    position: absolute; top: 10px; left: 10px;
    background: rgba(15, 23, 42, 0.76);
    color: #fff; font-size: 13px; font-weight: 700; padding: 5px 11px; border-radius: 20px;
}}
.card-footer {{ height: 44px; display: flex; align-items: center; justify-content: space-between; padding: 4px 4px 0; }}
.loc {{ display: flex; align-items: center; gap: 5px; font-size: 19px; font-weight: 900; color: #0f172a; }}
.pin {{ width: 21px; height: 21px; flex-shrink: 0; }}
.price-pill {{
    background: linear-gradient(135deg, #0284c7, #0369a1); color: #fff;
    font-size: 15px; font-weight: 800; padding: 6px 12px; border-radius: 20px;
    box-shadow: 0 4px 10px rgba(2, 132, 199, 0.3);
}}
.footer {{
    position: relative; z-index: 2; display: flex; justify-content: space-between; align-items: center;
    padding-top: 8px; border-top: 1.5px solid rgba(12, 59, 102, 0.15);
    font-size: 18px; font-weight: 800; color: #0c3b66;
}}
.footer span.dt {{ font-weight: 600; color: #475569; font-size: 16px; }}
</style></head>
<body>
<div class="sky-bg"></div>
<svg class="plane-svg" viewBox="0 0 200 110">
    <path d="M10,95 Q85,85 155,32" fill="none" stroke="#0369a1" stroke-width="3" stroke-dasharray="7 6"/>
    <path fill="#0c3b66" d="M188,12 L148,26 L162,33 L157,46 L168,37 L180,44 Z"/>
</svg>
<div class="header">
    <div class="h-top">{h_top}</div>
    <div class="h-acc">{h_acc}</div>
    <div class="sub-row"><div class="sub-line"></div><div class="sub-txt">{sub}</div><div class="sub-line"></div></div>
</div>
<div class="grid">{cards_html}</div>
<div class="footer">
    <div>@yordammarkaz &nbsp;•&nbsp; Barcha operatorlarning qaynoq turlari</div>
    <span class="dt">{today}</span>
</div>
</body></html>"""
    render_html_to_png(html_doc, output_path)


def render_visa_poster(data: dict, output_path: str) -> None:
    landmark_uri = fetch_image_data_uri(data.get("landmark_query", "famous world landmark sunset"), 2)
    flag_svg = get_flag_svg(data.get("country_code", "GLOBE"))
    country_name = html.escape(str(data.get("country_name", "XALQARO VIZA")).upper()[:34])
    headline = html.escape(str(data.get("headline", "Viza olish bo'yicha qo'llanma")))
    badge = html.escape(str(data.get("badge", "TURISTIK VA BIZNES VIZA")).upper()[:30])
    today = datetime.now(timezone(timedelta(hours=5))).strftime("%d.%m.%Y")

    cards = data.get("cards", [])[:3]
    cards_html = ""
    for idx, c in enumerate(cards):
        ct = html.escape(str(c.get("title", "Muhim talab")))
        cd = html.escape(str(c.get("detail", "")))
        cards_html += f"""
        <div class="v-card">
            <div class="num-badge">0{idx + 1}</div>
            <div class="c-title">{ct}</div>
            <div class="c-bar"></div>
            <div class="c-desc">{cd}</div>
        </div>"""

    html_doc = f"""<!DOCTYPE html>
<html><head><meta charset="utf-8">
<link href="https://fonts.googleapis.com/css2?family=Montserrat:wght@500;600;700;800;900&display=swap" rel="stylesheet">
<style>
* {{ box-sizing: border-box; margin: 0; padding: 0; }}
body {{
    width: 1080px; height: 1080px; overflow: hidden;
    font-family: 'Montserrat', 'DejaVu Sans', sans-serif; background: #0f172a; position: relative;
}}
.hero {{
    position: relative; width: 1080px; height: 530px; padding: 48px 54px;
    background: linear-gradient(105deg, rgba(11,19,38,0.96) 0%, rgba(15,23,42,0.82) 52%, rgba(15,23,42,0.28) 100%),
                url('{landmark_uri}') center/cover no-repeat;
    display: flex; flex-direction: column; justify-content: space-between;
}}
.top-meta {{ display: flex; align-items: center; gap: 16px; }}
.flag-box {{ width: 64px; height: 42px; border-radius: 8px; overflow: hidden; box-shadow: 0 6px 16px rgba(0,0,0,0.4); flex-shrink: 0; }}
.flag-box svg {{ width: 100%; height: 100%; display: block; }}
.c-tag {{ font-size: 22px; font-weight: 800; color: #facc15; letter-spacing: 1.5px; text-shadow: 0 2px 8px rgba(0,0,0,0.6); }}
.title {{ font-size: 46px; font-weight: 900; color: #ffffff; line-height: 1.15; max-width: 720px; text-shadow: 0 4px 18px rgba(0,0,0,0.65); }}
.badge {{
    align-self: flex-start; background: linear-gradient(135deg, #0ea5e9, #0284c7);
    color: #fff; font-size: 17px; font-weight: 800; padding: 11px 22px; border-radius: 30px;
    letter-spacing: 1px; box-shadow: 0 8px 20px rgba(14, 165, 233, 0.4); margin-bottom: 24px;
}}
.bottom-sheet {{
    position: absolute; top: 492px; left: 0; width: 1080px; height: 588px;
    background: #f1f5f9; border-radius: 34px 34px 0 0; padding: 38px 54px 28px;
    display: flex; flex-direction: column; justify-content: space-between;
}}
.cards-row {{ display: grid; grid-template-columns: repeat(3, 1fr); gap: 22px; height: 445px; }}
.v-card {{
    background: #ffffff; border-radius: 24px; padding: 28px 24px;
    box-shadow: 0 12px 28px rgba(15, 23, 42, 0.08);
    border: 1px solid rgba(226, 232, 240, 0.9);
    display: flex; flex-direction: column;
}}
.num-badge {{
    width: 52px; height: 52px; border-radius: 16px; background: #0f172a; color: #38bdf8;
    font-size: 22px; font-weight: 900; display: flex; align-items: center; justify-content: center;
    margin-bottom: 20px;
}}
.c-title {{ font-size: 24px; font-weight: 800; color: #0f172a; line-height: 1.25; }}
.c-bar {{ width: 52px; height: 4px; background: #0ea5e9; border-radius: 2px; margin: 14px 0 16px; }}
.c-desc {{ font-size: 20px; font-weight: 500; color: #475569; line-height: 1.45; }}
.footer {{
    display: flex; justify-content: space-between; align-items: center;
    padding-top: 12px; border-top: 1.5px solid #cbd5e1;
    font-size: 19px; font-weight: 800; color: #0f172a;
}}
.footer span {{ font-size: 16px; font-weight: 600; color: #64748b; }}
</style></head>
<body>
<div class="hero">
    <div class="top-meta"><div class="flag-box">{flag_svg}</div><div class="c-tag">{country_name}</div></div>
    <div class="title">{headline}</div>
    <div class="badge">{badge}</div>
</div>
<div class="bottom-sheet">
    <div class="cards-row">{cards_html}</div>
    <div class="footer"><div>@yordammarkaz</div><span>Turizm va biznes viza markazi &nbsp;•&nbsp; {today}</span></div>
</div>
</body></html>"""
    render_html_to_png(html_doc, output_path)
