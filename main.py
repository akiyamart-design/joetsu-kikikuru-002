import requests
from bs4 import BeautifulSoup
import pandas as pd
from openpyxl import load_workbook
from datetime import datetime

# JMAのURLとサイト定義
SITES = [
    ("上越市雨の情報", [JOETSU + "/site/raininfo/"], "rain"),
    ("上越市安全メール", [JOETSU + "/rss/10.xml", JOETSU + "/soshiki/shiminanzen/"], "mail"),
]

W_URLS = [JMA + "/bosai/warning/data/r8/150000.json", JMA + "/bosai/warning/data/warning/150000.json"]
F_URLS = [JMA + "/bosai/flood/data/r8/flood_xml.json", JMA + "/bosai/flood/data/flood_xml.json"]

LV_TXT = {5: "レベル5", 4: "レベル4", 3: "レベル3", 2: "レベル2", 1: "レベル1"}
W_CODES = {
    "33": ("レベル５大雨特別警報", 5, "inundation"), "39": ("レベル５土砂災害特別警報", 5, "land"), "38": ("レベル５高潮特別警報", 5, "other"),
    "32": ("暴風雪特別警報", 5, "wind_wave"), "35": ("暴風特別警報", 5, "wind_wave"), "36": ("大雪特別警報", 5, "other"), "37": ("波浪特別警報", 5, "wind_wave"),
    "43": ("レベル４大雨危険警報", 4, "inundation"), "49": ("レベル４土砂災害危険警報", 4, "land"), "48": ("レベル４高潮危険警報", 4, "other"),
}

# 南魚沼市のURLとサイト定義
SITES.append(("南魚沼市安全メール", [MINAMIUONUMA + "/soshiki/shiminanzen/"], "mail"))
CITIES = {"16": ("波浪注意報", 2, "wind_wave"), "17": ("融雪注意報", 2, "other"), "20": ("濃霧注意報", 2, "other"), "21": ("乾燥注意報", 2, "other"),
          "22": ("なだれ注意報", 2, "other"), "23": ("低温注意報", 2, "other"), "24": ("霜注意報", 2, "other"), "25": ("着氷注意報", 2, "other"), "26": ("着雪注意報", 2, "other"),
          }

# 処理関数
def get_ws(ss, city, headers, row_offset):
    sheet = ss.add_worksheet(title=city)
    for i, header in enumerate(headers, start=1):
        sheet.cell(row=row_offset, column=i).value = header
    return sheet

def add_row(ws, row, color_code, p_date, today_s):
    ws.append(row)
    if p_date:
        cell = ws.cell(row=ws.max_row, column=1)
        cell.fill = {'type': 'pattern', 'patternType': 'solid', 'fgColor': color_code}

def style_of(col, value):
    return {"numberFormat": "@", "bold": True}  # 簡単なフォーマット

# 主処理
def main():
    ss = load_workbook('book.xlsx')
    
    for code, city in CITIES.items():
        mlv, col_txt, rep_t, c, txt = jma[code]
        ws = get_ws(ss, city, ["取得日時(曜日)","発表日時(曜日)","前回最大Lv","今回最大Lv","変動","土砂Lv","浸水Lv","洪水Lv","風・波Lv","その他Lv","発表内容詳細"], 15)
        
        # JMAのデータ取得
        for url in W_URLS + F_URLS:
            response = requests.get(url)
            data = response.json()
            
        last = next((r for r in ws.get_all_values()[2:] if at(r, 0) and not at(r, 0).startswith("━━")), [])
        p_date, p_col = (at(last, 0)[:10], at(last, 3)) if len(last) >= 4 else ("", "初回取得")
        p_lv = next((v for k, v in [("5",5),("4",4),("3",3),("2",2)] if k in p_col), 1)
        
        diff = ("▲ 警戒上昇" if mlv > p_lv else ("▼ 警戒低下" if mlv < p_lv else "変動なし")) if p_date else "-"
        row = [now_s, rep_t, p_col, col_txt, diff, c["land"], c["inundation"], c["flood"], c["wind_wave"], c["other"], txt]
        
        add_row(ws, row, "K", p_date, today_s)
        ws.batch_format([{"range": f"{col}3", "format": style_of(col, v)} for col, v in zip("ABCDEFGHIJK", row)])
    
    # 南魚沼市の防災情報サイトの更新をチェック
    minami_uonuma_url = MINAMIUONUMA + "/soshiki/shiminanzen/"
    response = requests.get(minami_uonuma_url)
    soup = BeautifulSoup(response.text, 'html.parser')
    latest_info = soup.find('div', class_='info_latest')
    
    if latest_info:
        minami_uonuma_ws = get_ws(ss, "南魚沼市安全メール", ["最新情報"], 15)
        add_row(minami_uonuma_ws, [latest_info.text], "K", "", "")
        minami_uonuma_ws.batch_format([{"range": f"A3", "format": style_of("A", latest_info.text)}])
    
    ss.save('book_updated.xlsx')

if __name__ == "__main__":
    main()
