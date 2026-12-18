import os, json, hashlib, re, requests, gspread
from datetime import datetime, timezone, timedelta
from google.oauth2.service_account import Credentials

JST = timezone(timedelta(hours=+9), 'JST')
WEEKDAYS = ["月", "火", "水", "木", "金", "土", "日"]
CITIES = {"1522200": "上越市", "1521700": "妙高市", "1521600": "糸魚川市", "1522600": "南魚沼市"}
JMA, JOETSU, MINAMI, G_API = "https://" + "www." + "jma.go.jp", "https://" + "www." + "city.joetsu.niigata.jp", "https://" + "www." + "city.minamiuonuma.niigata.jp", "https://" + "www." + "googleapis.com"
SITES = [("上越市雨の情報", [f"{JOETSU}/site/raininfo/"], "rain"), ("上越市安全メール", [f"{JOETSU}/rss/10.xml", f"{JOETSU}/soshiki/shiminanzen/"], "mail"), ("南魚沼市防災情報", [f"{MINAMI}/bousaianzen/"], "minami")]
W_URLS, F_URLS = [f"{JMA}/bosai/warning/data/r8/150000.json", f"{JMA}/bosai/warning/data/warning/150000.json"], [f"{JMA}/bosai/flood/data/r8/flood_xml.json", f"{JMA}/bosai/flood/data/flood_xml.json"]
LV_TXT, KIKI_MAP = {5: "レベル5", 4: "レベル4", 3: "レベル3", 2: "レベル2", 1: "レベル1"}, {"5": 5, "4": 4, "3": 3, "2": 2, "1": 1, "0": 1, "black": 5, "purple": 4, "red": 3, "yellow": 2}
W_CODES = {"33": ("大雨特別警報", 5, "inundation"), "39": ("土砂災害特別警報", 5, "land"), "38": ("高潮特別警報", 5, "other"), "32": ("暴風雪特別警報", 5, "wind_wave"), "35": ("暴風特別警報", 5, "wind_wave"), "36": ("大雪特別警報", 5, "other"), "37": ("波浪特別警報", 5, "wind_wave"), "43": ("大雨危険警報", 4, "inundation"), "49": ("土砂災害危険警報", 4, "land"), "48": ("高潮危険警報", 4, "other"), "03": ("大雨警報", 3, "inundation"), "09": ("土砂災害警報", 3, "land"), "08": ("高潮警報", 3, "other"), "02": ("暴風雪警報", 3, "wind_wave"), "05": ("暴風警報", 3, "wind_wave"), "06": ("大雪警報", 3, "other"), "07": ("波浪警報", 3, "wind_wave"), "10": ("大雨注意報", 2, "inundation"), "29": ("土砂災害注意報", 2, "land"), "19": ("高潮注意報", 2, "other"), "12": ("大雪注意報", 2, "other"), "13": ("風雪注意報", 2, "wind_wave"), "14": ("雷注意報", 2, "other"), "15": ("強風注意報", 2, "wind_wave"), "16": ("波浪注意報", 2, "wind_wave"), "17": ("融雪注意報", 2, "other"), "20": ("濃霧注意報", 2, "other"), "21": ("乾燥注意報", 2, "other"), "22": ("なだれ注意報", 2, "other"), "23": ("低温注意報", 2, "other"), "24": ("霜注意報", 2, "other"), "25": ("着氷注意報", 2, "other"), "26": ("着雪注意報", 2, "other")}

def fmt(dt): return dt.strftime(f"%Y-%m-%d %H:%M:%S ({WEEKDAYS[dt.weekday()]})")
def iso(s):
    try: return fmt(datetime.fromisoformat(s).astimezone(JST)) if s else ""
    except Exception: return s
def at(seq, idx): return next((v for i, v in enumerate(seq) if i == idx), "")
def clean(h): return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", re.sub(r"<(script|style)[\s\S]*?</\1>", "", h, flags=re.I))).strip()
def rgb(r, g, b): return {"red": r, "green": g, "blue": b}
def fetch_j(urls):
    for u in urls:
        try:
            r = requests.get(u, timeout=12)
            if r.status_code == 200 and r.text.strip(): return r.json()
        except Exception: pass
    return None

def get_kikikuru():
    res, t_n3 = {c: {"k_land": 1, "k_inun": 1, "k_flood": 1} for c in CITIES}, fetch_j([f"{JMA}/bosai/jmatile/data/nowc/targetTimes_N3.json"]) or []
    bt = at(t_n3, 0).get("basetime", "") if isinstance(t_n3, list) and at(t_n3, 0) else ""
    vt = at(t_n3, 0).get("validtime", bt) if isinstance(t_n3, list) and at(t_n3, 0) else ""
    for key, prod in [("k_land", "land"), ("k_inun", "inun"), ("k_flood", "flood")]:
        d = fetch_j(([f"{JMA}/bosai/jmatile/data/nowc/{bt}/none/{vt}/surf/{prod}/area/150000.json"] if bt else []) + [f"{JMA}/bosai/{prod}/data/r8/150000.json", f"{JMA}/bosai/{prod}/data/150000.json"])
        if not d: continue
        for code in CITIES:
            m = re.search(rf'"{code}"[^}}]*?"(?:level|risk|maxLevel|status|val)"\s*:\s*"?([0-5]|black|purple|red|yellow)"?', json.dumps(d))
            if m: res[code][key] = KIKI_MAP.get(m.group(1), 1)
    return res

def get_jma():
    w = fetch_j(W_URLS)
    if not w: raise RuntimeError("JMA Error")
    f, kiki, out = fetch_j(F_URLS) or [], get_kikikuru(), {}
    for code in CITIES:
        ws, rw, mlv, rt, clv = [], [], 1, "", {"land": 1, "inundation": 1, "flood": 1, "wind_wave": 1, "other": 1}
        for rep in (w if isinstance(w, list) else [w]):
            items = rep.get("warning", {}).get("class20Items", []) or [{"areaCode": code, "kinds": a.get("warnings", [])} for x in rep.get("areaTypes", []) for a in x.get("areas", []) if a.get("code") == code]
            for it in [x for x in items if x.get("areaCode") == code]:
                rt = max(rt, rep.get("reportDatetime", ""))
                for k in [x for x in it.get("kinds", []) if x.get("status") in ("発表", "継続")]:
                    cd, st = k.get("code", ""), k.get("status", "")
                    wn, lv, cat = W_CODES.get(cd, ("不明", 2, "other"))
                    ws.append(f"レベル{lv}{wn}({st})"); mlv, clv[cat] = max(mlv, lv), max(clv[cat], lv)
                    if cd in ("33", "43", "03", "10"): rw.append(f"レベル{lv} {wn}({st})")
        for rep in (f if isinstance(f, list) else [f]):
            for it in [x for x in rep.get("warning", {}).get("class20Items", []) if x.get("areaCode") == code]:
                for k in [x for x in it.get("kinds", []) if x.get("status") in ("発表", "継続") and x.get("code") in ("30","40","01","20","21","22")]:
                    wn, lv = {"30":("レベル5氾濫特別警報",5),"40":("レベル4氾濫危険警報",4),"01":("レベル3氾濫警報",3)}.get(k["code"], ("レベル2氾濫注意報",2))
                    ws.append(wn); mlv, clv["flood"] = max(mlv, lv), max(clv["flood"], lv)
        kk = kiki[code]; clv.update(kk); mlv = max(mlv, kk["k_land"], kk["k_inun"], kk["k_flood"])
        out[code] = (mlv, LV_TXT[mlv], iso(rt), "、".join(rw) or "発表なし", {k: LV_TXT[v] for k, v in clv.items()}, "、".join(ws) or "発表なし")
    return out

def style_of(col, val):
    base = {"backgroundColor": rgb(1, 1, 1), "textFormat": {"foregroundColor": rgb(0, 0, 0), "bold": False}}
    if col in ("A", "B", "O"): return base
    m = {"レベル5":(rgb(0.12,0.12,0.15),rgb(1,1,1)), "レベル4":(rgb(0.65,0.15,0.65),rgb(1,1,1)), "レベル3":(rgb(0.92,0.2,0.18),rgb(1,1,1)), "レベル2":(rgb(1,0.93,0.25),rgb(0.1,0.1,0.1)), "▲":(rgb(1,0.85,0.7),rgb(0.7,0.1,0)), "▼":(rgb(0.82,0.93,1),rgb(0,0.3,0.6))}
    return next(({"backgroundColor": bg, "textFormat": {"foregroundColor": fg, "bold": True}} for k, (bg, fg) in m.items() if k in val), base)

def get_ws(ss, title, hdrs, cols):
    try: ws = ss.worksheet(title)
    except gspread.WorksheetNotFound: ws = ss.add_worksheet(title=title, rows=1000, cols=cols)
    end_c = chr(64 + len(hdrs))
    ws.update(values=[[title]+[""]*(len(hdrs)-1), hdrs], range_name=f"A1:{end_c}2")
    ws.format("A1", {"textFormat": {"fontSize": 13, "bold": True}})
    ws.format(f"A2:{end_c}2", {"backgroundColor": rgb(0.16, 0.25, 0.40), "textFormat": {"foregroundColor": rgb(1, 1, 1), "bold": True}})
    return ws

def add_row(ws, row, end_c, p_date, today, r_style=None):
    if p_date and p_date != today:
        d = datetime.strptime(p_date, "%Y-%m-%d")
        ws.insert_row([d.strftime(f"━━ %Y-%m-%d ({WEEKDAYS[d.weekday()]}) ━━")]+[""]*(len(row)-1), index=3, value_input_option="USER_ENTERED")
        ws.format(f"A3:{end_c}3", {"backgroundColor": rgb(0.9,0.92,0.95), "textFormat": {"foregroundColor": rgb(0,0,0), "bold": True}})
    ws.insert_row(row, index=3, value_input_option="USER_ENTERED")
    if r_style: ws.format(f"A3:{end_c}3", r_style)

ss = gspread.authorize(Credentials.from_service_account_info(json.loads(os.environ["GCP_SERVICE_ACCOUNT_JSON"]), scopes=[f"{G_API}/auth/spreadsheets", f"{G_API}/auth/drive"])).open_by_key(os.environ["SPREADSHEET_ID"])
now = datetime.now(JST); now_s, today_s, jma = fmt(now), now.strftime("%Y-%m-%d"), get_jma()

for code, city in CITIES.items():
    mlv, col_txt, rep_t, rain_w, c, txt = jma[code]
    ws = get_ws(ss, city, ["取得日時(曜日)","発表日時(曜日)","前回最大Lv","今回最大Lv","変動","大雨警報・注意報","土砂Lv","浸水Lv","洪水Lv","風・波Lv","その他Lv","キキクル土砂","キキクル浸水","キキクル洪水","発表内容詳細"], 16)
    last = next((r for r in ws.get_all_values()[2:] if at(r, 0) and not at(r, 0).startswith("━━")), [])
    p_date, p_col = (at(last, 0)[:10], at(last, 3)) if len(last) >= 4 else ("", "初回取得")
    diff = ("▲ 警戒上昇" if mlv > next((v for k, v in [("5",5),("4",4),("3",3),("2",2)] if k in p_col), 1) else ("▼ 警戒低下" if mlv < next((v for k, v in [("5",5),("4",4),("3",3),("2",2)] if k in p_col), 1) else "変動なし")) if p_date else "-"
    row = [now_s, rep_t, p_col, col_txt, diff, rain_w, c["land"], c["inundation"], c["flood"], c["wind_wave"], c["other"], c["k_land"], c["k_inun"], c["k_flood"], txt]
    add_row(ws, row, "O", p_date, today_s)
    ws.batch_format([{"range": f"{col}3", "format": style_of(col, v)} for col, v in zip("ABCDEFGHIJKLMNO", row)])

for title, urls, mode in SITES:
    ws = get_ws(ss, title, ["検知日時(曜日)","見出し・配信日時","更新内容抜粋","対象URL","識別ハッシュ"], 8)
    for u in urls:
        r = requests.get(u, headers={"User-Agent": "Mozilla/5.0"}, timeout=15)
        if r.status_code != 200 or "403 Forbidden" in r.text: continue
        r.encoding = r.apparent_encoding; h = r.text
        if mode == "mail" and u.endswith(".xml") and "<item" in h:
            it = re.search(r"<item[\s\S]*?</item>", h).group(0)
            head, body = clean(re.search(r"<title>([\s\S]*?)</title>", it).group(1)), clean(re.search(r"<description>([\s\S]*?)</description>", it).group(1))[:400]
        elif mode == "mail" and "<li" in h:
            body = clean(re.search(r"新着情報[\s\S]*?(<li[\s\S]*?</li>)", h).group(1)); head = body[:80]
        elif mode == "minami":
            sec = re.search(r"お知らせ[\s\S]*?(?=いざという時に|防災に関する情報)", h)
            body = clean(sec.group(0) if sec else h)[:450]; head = body[:80] or "南魚沼市防災・安全"
        else:
            dm = re.search(r"(掲載日：\d{4}年\d{1,2}月\d{1,2}日更新)", h)
            em = re.search(r"緊急情報[\s\S]*?(?=市内の通行止め情報|メールとSNSによる情報配信)", h)
            head, body = (dm.group(1) if dm else "大雨情報ページ"), clean(em.group(0) if em else h)[:450]
        c_hash = hashlib.sha256((head + "|" + body).encode()).hexdigest()[:16]
        last = next((x for x in ws.get_all_values()[2:] if at(x, 0) and not at(x, 0).startswith("━━")), [])
        if c_hash != at(last, 4):
            add_row(ws, [now_s, head, body, u, c_hash], "E", at(last, 0)[:10] if last else "", today_s, {"backgroundColor": rgb(1, 0.97, 0.88), "textFormat": {"foregroundColor": rgb(0, 0, 0), "bold": False}})
        break
