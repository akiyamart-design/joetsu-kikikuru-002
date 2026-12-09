import os, json, hashlib, re, requests, gspread
from datetime import datetime, timezone, timedelta
from google.oauth2.service_account import Credentials

JST = timezone(timedelta(hours=+9), 'JST')
WEEKDAYS = ["月", "火", "水", "木", "金", "土", "日"]

CITIES = {
    "1522200": "上越市",
    "1521600": "糸魚川市",
    "1521700": "妙高市",
    "1522600": "南魚沼市"
}

JMA = "https://" + "www." + "jma.go.jp"
JOETSU = "https://" + "www." + "city.joetsu.niigata.jp"
MINAMI = "https://www.city.minamiuonuma.niigata.jp"
G_API = "https://" + "www." + "googleapis.com"

SITES = [
(
 "上越市雨の情報",
 [JOETSU + "/site/raininfo/"],
 "rain"
),

(
 "上越市安全メール",
 [
  JOETSU + "/rss/10.xml",
  JOETSU + "/soshiki/shiminanzen/"
 ],
 "mail"
),

(
 "南魚沼市（防災情報）",
 [
  MINAMI + "/bousaianzen/oshirase/"
 ],
 "minami"
),
]

W_URLS = [
 JMA + "/bosai/warning/data/r8/150000.json",
 JMA + "/bosai/warning/data/warning/150000.json"
]

F_URLS = [
 JMA + "/bosai/flood/data/r8/flood_xml.json",
 JMA + "/bosai/flood/data/flood_xml.json"
]

LV_TXT = {
 5: "レベル5",
 4: "レベル4",
 3: "レベル3",
 2: "レベル2",
 1: "レベル1"
}

W_CODES = {
 "33": ("レベル５大雨特別警報", 5, "inundation"),
 "39": ("レベル５土砂災害特別警報", 5, "land"),
 "38": ("レベル５高潮特別警報", 5, "other"),
 "32": ("暴風雪特別警報", 5, "wind_wave"),
 "35": ("暴風特別警報", 5, "wind_wave"),
 "36": ("大雪特別警報", 5, "other"),
 "37": ("波浪特別警報", 5, "wind_wave"),
 "43": ("レベル４大雨危険警報", 4, "inundation"),
 "49": ("レベル４土砂災害危険警報", 4, "land"),
 "48": ("レベル４高潮危険警報", 4, "other"),
 "03": ("レベル３大雨警報", 3, "inundation"),
 "09": ("レベル３土砂災害警報", 3, "land"),
 "08": ("レベル３高潮警報", 3, "other"),
 "02": ("暴風雪警報", 3, "wind_wave"),
 "05": ("暴風警報", 3, "wind_wave"),
 "06": ("大雪警報", 3, "other"),
 "07": ("波浪警報", 3, "wind_wave"),
 "10": ("レベル２大雨注意報", 2, "inundation"),
 "29": ("レベル２土砂災害注意報", 2, "land"),
 "19": ("レベル２高潮注意報", 2, "other"),
 "12": ("大雪注意報", 2, "other"),
 "13": ("風雪注意報", 2, "wind_wave"),
 "14": ("雷注意報", 2, "other"),
 "15": ("強風注意報", 2, "wind_wave"),
 "16": ("波浪注意報", 2, "wind_wave"),
 "17": ("融雪注意報", 2, "other"),
 "20": ("濃霧注意報", 2, "other"),
 "21": ("乾燥注意報", 2, "other"),
 "22": ("なだれ注意報", 2, "other"),
 "23": ("低温注意報", 2, "other"),
 "24": ("霜注意報", 2, "other"),
 "25": ("着氷注意報", 2, "other"),
 "26": ("着雪注意報", 2, "other")
}

def fmt(dt):
    return dt.strftime(
elif mode == "minami":

    items = re.findall(
        r'<a[^>]+href="([^"]+)"[^>]*>(.*?)</a>',
        h,
        re.I | re.S
    )

    target_title = ""
    target_url = ""

    for href, text in items:

        text = clean(text)

        if any(k in text for k in [
            "防災","避難","災害","大雨",
            "洪水","土砂","警報",
            "注意報","台風","地震",
            "大雪","積雪","気象"
        ]):

            target_title = text

            if href.startswith("http"):
                target_url = href
            elif href.startswith("/"):
                target_url = MINAMI + href
            else:
                target_url = MINAMI + "/" + href

            break

    if target_title:

        head = target_title
        body = "南魚沼市防災情報が更新されました"
        u = target_url

    else:

        head = "防災情報一覧"
        body = clean(h)[:450]
