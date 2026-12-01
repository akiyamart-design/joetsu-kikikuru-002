import os, json, hashlib, re, requests, gspread
from datetime import datetime, timezone, timedelta
from google.oauth2.service_account import Credentials

JST = timezone(timedelta(hours=+9), 'JST')
WEEKDAYS = ["月", "火", "水", "木", "金", "土", "日"]
TARGET_CITIES = {"1522200": "上越市", "1521700": "妙高市", "1521600": "糸魚川市"}
JMA_HOST = "https://" + "www." + "jma.go.jp"
JOETSU_HOST = "https://" + "www." + "city.joetsu.niigata.jp"

WATCH_SITES = [
    {"sheet": "上越市雨の情報", "urls": [JOETSU_HOST + "/site/raininfo/"], "mode": "rain"},
    {"sheet": "上越市安全メール", "urls": [
        JOETSU_HOST + "/rss/10.xml",
        JOETSU_HOST + "/soshiki/shiminanzen/",
        "https://" + "anzen.m47.jp/sp/p15/m408/",
        "https://" + "anzen.m47.jp/p15/m408/"
    ], "mode": "mail"},
]
WARNING_URLS = [JMA_HOST + "/bosai/warning/data/r8/150000.json", JMA_HOST + "/bosai/warning/data/warning/150000.json"]
FLOOD_URLS = [JMA_HOST + "/bosai/flood/data/r8/flood_xml.json", JMA_HOST + "/bosai/flood/data/flood_xml.json"]
LEVEL_LABEL = {5: "レベル5", 4: "レベル4", 3: "レベル3", 2: "レベル2", 1: "レベル1"}
WARNING_CODES = {
    "33": ("レベル５大雨特別警報", 5, "inundation"), "39": ("レベル５土砂災害特別警報", 5, "land"), "38": ("レベル５高潮特別警報", 5, "other"),
    "32": ("暴風雪特別警報", 5, "wind_wave"), "35": ("暴風特別警報", 5, "wind_wave"), "36": ("大雪特別警報", 5, "other"), "37": ("波浪特別警報", 5, "wind_wave"),
    "43": ("レベル４大雨危険警報", 4, "inundation"), "49": ("レベル４土砂災害危険警報", 4, "land"), "48": ("レベル４高潮危険警報", 4, "other"),
    "03": ("レベル３大雨警報", 3, "inundation"), "09": ("レベル３土砂災害警報", 3, "land"), "08": ("レベル３高潮警報", 3, "other"),
    "02": ("暴風雪警報", 3, "wind_wave"), "05": ("暴風警報", 3, "wind_wave"), "06": ("大雪警報", 3, "other"), "07": ("波浪警報", 3, "wind_wave"),
    "10": ("レベル２大雨注意報", 2, "inundation"), "29": ("レベル２土砂災害注意報", 2, "land"), "19": ("レベル２高潮注意報", 2, "other"),
    "12": ("大雪注意報", 2, "other"), "13": ("風雪注意報", 2, "wind_wave"), "14": ("雷注意報", 2, "other"), "15": ("強風注意報", 2, "wind_wave"),
    "16": ("波浪注意報", 2, "wind_wave"), "17": ("融雪注意報", 2, "other"), "20": ("濃霧注意報", 2, "other"), "21": ("乾燥注意報", 2, "other"),
    "22": ("なだれ注意報", 2, "other"), "23": ("低温注意報", 2, "other"), "24": ("霜注意報", 2, "other"), "25": ("着氷注意報", 2, "other"), "26": ("着雪注意報", 2, "other"),
}

def fmt_dt(dt): return dt.strftime(f"%Y-%m-%d %H:%M:%S ({WEEKDAYS[dt.weekday()]})")
def parse_iso(s):
    try: return fmt_dt(datetime.fromisoformat(s).astimezone(JST)) if s else ""
    except Exception: return s
def pick(seq, idx, default=""):
    for i, v in enumerate(seq):
        if i == idx: return v
    return default
def strip_tags(h):
    s = re.sub(r"<script[\s\S]*?</script>|<style[\s\S]*?</style>", "", h, flags=re.IGNORECASE)
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", s)).strip()
def fetch_json(urls):
    for url in urls:
        try:
            r = requests.get(url, headers={"User-Agent": "Mozilla/5.0"}, timeout=15, allow_redirects=False)
            if r.status_code == 200 and r.text.strip(): return r.json()
        except Exception: pass
    return None

def get_data():
    w_data = fetch_json(WARNING_URLS)
    if w_data is None: raise RuntimeError("気象庁JSON取得失敗")
    f_data = fetch_json(FLOOD_URLS) or []
    w_reps, f_reps, res = (w_data if isinstance(w_data, list) else [w_data]), (f_data if isinstance(f_data, list) else [f_data]), {}
    for code in TARGET_CITIES:
        warns, max_lv, rep_t, c_lv = [], 1, "", {"land": 1, "inundation": 1, "flood": 1, "wind_wave": 1, "other": 1}
        for rep in w_reps:
            rt, items = rep.get("reportDatetime", ""), rep.get("warning", {}).get("class20Items", [])
            if not items and "areaTypes" in rep:
                for at in rep.get("areaTypes", []):
                    for a in at.get("areas", []):
                        if a.get("code") == code: items += [{"areaCode": code, "kinds": a.get("warnings", [])}]
            for it in items:
                if it.get("areaCode") == code:
                    rep_t = max(rep_t, rt)
                    for k in it.get("kinds", []):
                        st = k.get("status", "")
                        if st in ("発表", "継続"):
                            wn, lv, cat = WARNING_CODES.get(k.get("code", ""), ("不明", 2, "other"))
                            warns += [f"{wn}({st})"]; max_lv, c_lv[cat] = max(max_lv, lv), max(c_lv[cat], lv)
        for fr in f_reps:
            for it in fr.get("warning", {}).get("class20Items", []):
                if it.get("areaCode") == code:
                    for k in it.get("kinds", []):
                        if k.get("status") in ("発表", "継続"):
                            f_map = {"30": ("レベル５氾濫特別警報", 5), "40": ("レベル４氾濫危険警報", 4), "01": ("レベル３氾濫警報", 3), "20": ("レベル２氾濫注意報", 2), "21": ("レベル２氾濫注意報", 2), "22": ("レベル２氾濫注意報", 2)}
                            if k.get("code", "") in f_map:
                                wn, lv = f_map[k.get("code", "")]
                                warns += [wn]; max_lv, c_lv["flood"] = max(max_lv, lv), max(c_lv["flood"], lv)
        res[code] = {"max_lv": max_lv, "color": LEVEL_LABEL[max_lv], "rep_t": parse_iso(rep_t), "c": {k: LEVEL_LABEL[v] for k, v in c_lv.items()}, "text": "、".join(warns) if warns else "発表なし"}
    return res

def rank_of(txt):
    for k, v in [("5", 5), ("黒", 5), ("4", 4), ("紫", 4), ("3", 3), ("赤", 3), ("2", 2), ("黄", 2)]:
        if k in txt: return v
    return 1

def rgb_dict(r, g, b): return {"red": r, "green": g, "blue": b}

def cell_style(col, val):
    plain = {"backgroundColor": rgb_dict(1.0, 1.0, 1.0), "textFormat": {"foregroundColor": rgb_dict(0.0, 0.0, 0.0), "bold": False}}
    if col in ("A", "B", "K"): return plain
    styles = {
        "レベル5": (rgb_dict(0.12, 0.12, 0.15), rgb_dict(1.0, 1.0, 1.0)),
        "レベル4": (rgb_dict(0.65, 0.15, 0.65), rgb_dict(1.0, 1.0, 1.0)),
        "レベル3": (rgb_dict(0.92, 0.20, 0.18), rgb_dict(1.0, 1.0, 1.0)),
        "レベル2": (rgb_dict(1.0, 0.93, 0.25), rgb_dict(0.1, 0.1, 0.1)),
        "▲": (rgb_dict(1.0, 0.85, 0.70), rgb_dict(0.7, 0.1, 0.0)),
        "▼": (rgb_dict(0.82, 0.93, 1.0), rgb_dict(0.0, 0.3, 0.6)),
    }
    for k, (bg, fg) in styles.items():
        if k in val: return {"backgroundColor": bg, "textFormat": {"foregroundColor": fg, "bold": True}}
    return plain

def insert_banner(ws, new_row, cols_end, prev_date, today_str, row_style=None):
    if prev_date and prev_date != today_str:
        d_obj = datetime.strptime(prev_date, "%Y-%m-%d")
        ws.insert_row([d_obj.strftime(f"━━ %Y-%m-%d ({WEEKDAYS[d_obj.weekday()]}) ━━")] + [""]*(len(new_row)-1), index=3, value_input_option="USER_ENTERED")
        ws.format(f"A3:{cols_end}3", {"backgroundColor": rgb_dict(0.90, 0.92, 0.95), "textFormat": {"foregroundColor": rgb_dict(0.0, 0.0, 0.0), "bold": True}})
    ws.insert_row(new_row, index=3, value_input_option="USER_ENTERED")
    if row_style: ws.format(f"A3:{cols_end}3", row_style)

def update_city(ss, code, city, info, now_str, today_str):
    try: ws = ss.worksheet(city)
    except gspread.WorksheetNotFound:
        ws = ss.add_worksheet(title=city, rows=1000, cols=15)
        ws.update(values=[[city] + [""]*10, ["取得日時(曜日)", "発表日時(曜日)", "前回最大Lv", "今回最大Lv", "変動", "土砂Lv", "浸水Lv", "洪水Lv", "風・波Lv", "その他Lv", "発表内容詳細"]], range_name="A1:K2")
    rows = ws.get_all_values()
    last = next((r for r in rows[2:] if pick(r, 0) and not pick(r, 0).startswith("━━")), None)
    prev_date, prev_col = (pick(last, 0)[:10], pick(last, 3)) if (last and len(last) >= 4) else ("", "初回取得")
    diff = ("▲ 警戒上昇" if info["max_lv"] > rank_of(prev_col) else ("▼ 警戒低下" if info["max_lv"] < rank_of(prev_col) else "変動なし")) if prev_date else "-"
    c = info["c"]
    new_row = [now_str, info["rep_t"], prev_col, info["color"], diff, c["land"], c["inundation"], c["flood"], c["wind_wave"], c["other"], info["text"]]
    insert_banner(ws, new_row, "K", prev_date, today_str)
    ws.batch_format([{"range": f"{col}3", "format": cell_style(col, val)} for col, val in zip(["A","B","C","D","E","F","G","H","I","J","K"], new_row)])
    print(f"[{city}] 完了")

def parse_site_content(url, html, mode):
    if mode == "mail":
        if url.endswith(".xml"):
            it = re.search(r"<item[\s\S]*?</item>", html)
            if not it: return None
            t_m = re.search(r"<title>([\s\S]*?)</title>", it.group(0))
            d_m = re.search(r"<dc:date>([\s\S]*?)</dc:date>|<pubDate>([\s\S]*?)</pubDate>", it.group(0))
            b_m = re.search(r"<description>([\s\S]*?)</description>", it.group(0))
            title = strip_tags(t_m.group(1)) if t_m else "上越市新着・安全情報"
            dt_s = strip_tags(d_m.group(1) or d_m.group(2)) if d_m else ""
            body = strip_tags(b_m.group(1))[:400] if b_m else title
            return (f"{title} [{dt_s}]" if dt_s else title), body, url
        elif "anzen.m47.jp" in url:
            sec = re.search(r"上越市安全メール\s*の最新[\s\S]*?(<li[\s\S]*?</li>)", html)
            if not sec: return None
            txt = strip_tags(sec.group(1))
            dt_m = re.search(r"(\[\d{4}/\d{2}/\d{2}\s+\d{2}:\d{2}:\d{2}\])", txt)
            idx = (txt.find(dt_m.group(1)) + len(dt_m.group(1))) if dt_m else min(50, len(txt))
            return txt[:idx].strip(), txt[idx:].strip(), url
        else:
            sec = re.search(r"新着情報[\s\S]*?(<li[\s\S]*?</li>)", html)
            if not sec: return None
            txt = strip_tags(sec.group(1))
            return txt[:80], txt, url
    else:
        dm = re.search(r"(掲載日：\d{4}年\d{1,2}月\d{1,2}日更新)", html)
        em = re.search(r"緊急情報[\s\S]*?(?=市内の通行止め情報|メールとSNSによる情報配信)", html)
        head = dm.group(1) if dm else "大雨情報ページ"
        body = strip_tags(em.group(0))[:450] if em else strip_tags(html)[:400]
        return head, body, url

def check_sites(ss, now_str, today_str):
    hdrs = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/120.0.0.0 Safari/537.36"}
    for site in WATCH_SITES:
        t_name, urls, mode = site["sheet"], site["urls"], site["mode"]
        try: ws = ss.worksheet(t_name)
        except gspread.WorksheetNotFound:
ws = ss.add_worksheet(title=t_name, rows=1000, cols=8)
ws.update(values=[[t_name, "", "", "", ""], ["検知日時(曜日)", "見出し・配信日時", "更新内容抜粋", "対象URL", "識別ハッシュ"]], range_name="A1:E2")
ws.format("A1:E2", {"textFormat": {"bold": True}})
parsed = None
for u in urls:
try:
r = requests.get(u, headers=hdrs, timeout=15)
if r.status_code == 200 and "403 Forbidden" not in r.text:
r.encoding = r.apparent_encoding
parsed = parse_site_content(u, r.text, mode)
if parsed: break
except Exception: pass
if not parsed:
print(f"[{t_name}] 有効データ未取得のためスキップ"); continue
head, body, used_url = parsed
c_hash = hashlib.sha256((head + "|" + body).encode("utf-8")).hexdigest()[:16]
rows = ws.get_all_values()
last = next((row for row in rows[2:] if pick(row, 0) and not pick(row, 0).startswith("━━")), None)
if c_hash != (pick(last, 4) if last else ""):
insert_banner(ws, [now_str, head, body, used_url, c_hash], "E", pick(last, 0)[:10] if last else "", today_str, {"backgroundColor": rgb_dict(1.0, 0.97, 0.88), "textFormat": {"bold": False}})
print(f"[{t_name}] 更新追記完了")
data = get_data()
g_host = "https://" + "www." + "googleapis.com"
creds = Credentials.from_service_account_info(json.loads(os.environ["GCP_SERVICE_ACCOUNT_JSON"]), scopes=[g_host + "/auth/spreadsheets", g_host + "/auth/drive"])
ss = gspread.authorize(creds).open_by_key(os.environ["SPREADSHEET_ID"])
now = datetime.now(JST); now_str, today_str = fmt_dt(now), now.strftime("%Y-%m-%d")
[update_city(ss, code, city, data[code], now_str, today_str) for code, city in TARGET_CITIES.items()]
check_sites(ss, now_str, today_str)
