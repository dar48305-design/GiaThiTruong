#!/usr/bin/env python3
"""Fetch real market prices (Gold, Farm-gate Dragon Fruit, Farm-gate Rice/Paddy) using only stdlib."""
from __future__ import annotations

import datetime as dt
import html
import json
import re
import ssl
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent
DOCS_DIR = ROOT / "docs"
DATA_PATH = DOCS_DIR / "data.json"
UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
)
VN_TZ = dt.timezone(dt.timedelta(hours=7))
SSL_CTX = ssl.create_default_context()
SSL_CTX.check_hostname = False
SSL_CTX.verify_mode = ssl.CERT_NONE


def http_get(url: str, timeout: int = 18, retries: int = 2) -> str:
    last_err: Exception | None = None
    for attempt in range(retries + 1):
        try:
            req = urllib.request.Request(
                url,
                headers={
                    "User-Agent": UA,
                    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,application/json;q=0.8,*/*;q=0.7",
                    "Accept-Language": "vi-VN,vi;q=0.9,en;q=0.8",
                },
            )
            with urllib.request.urlopen(req, timeout=timeout, context=SSL_CTX) as resp:
                return resp.read().decode("utf-8", "replace")
        except urllib.error.HTTPError as e:
            last_err = e
            if e.code == 429 and attempt < retries:
                time.sleep(6 * (attempt + 1))
                continue
            raise
        except Exception as e:
            last_err = e
            if attempt < retries:
                time.sleep(2 * (attempt + 1))
                continue
            raise
    assert last_err is not None
    raise last_err


def clean_text(raw: str) -> str:
    txt = re.sub(r"<br\s*/?>", " ", raw, flags=re.I)
    txt = re.sub(r"<[^>]+>", "", txt)
    txt = html.unescape(txt)
    txt = txt.replace("\xa0", " ")
    return re.sub(r"\s+", " ", txt).strip()


def parse_table_rows(table_html: str) -> list[list[str]]:
    rows: list[list[str]] = []
    for tr in re.findall(r"<tr[^>]*>(.*?)</tr>", table_html, flags=re.S | re.I):
        cells = re.findall(r"<t[hd][^>]*>(.*?)</t[hd]>", tr, flags=re.S | re.I)
        vals = [clean_text(c) for c in cells]
        if any(vals):
            rows.append(vals)
    return rows


def strip_cdata(s: str) -> str:
    return re.sub(r"^\s*<!\[CDATA\[|\]\]>\s*$", "", s.strip()).strip()


def fmt_vnd(val: float | int | None) -> str:
    if val is None:
        return "—"
    return f"{int(round(val)):,}".replace(",", ".")


# ---------------- SPEECH HELPERS (MIỀN TÂY, ZERO SYMBOLS/ACRONYMS) ----------------
_DIGITS = ["không", "một", "hai", "ba", "bốn", "năm", "sáu", "bảy", "tám", "chín"]


def num_to_vi(n: int) -> str:
    """Convert non-negative integer (< 1 billion) to natural Southern Vietnamese words."""
    if n < 0:
        return "âm " + num_to_vi(-n)
    if n == 0:
        return "không"
    if n < 10:
        return _DIGITS[n]
    if n < 20:
        if n == 10:
            return "mười"
        if n == 15:
            return "mười lăm"
        return "mười " + _DIGITS[n % 10]
    if n < 100:
        t, u = divmod(n, 10)
        head = _DIGITS[t] + " mươi"
        if u == 0:
            return head
        if u == 1:
            return head + " mốt"
        if u == 4:
            return head + " tư"
        if u == 5:
            return head + " lăm"
        return head + " " + _DIGITS[u]
    if n < 1000:
        h, rem = divmod(n, 100)
        head = _DIGITS[h] + " trăm"
        if rem == 0:
            return head
        if rem < 10:
            return head + " lẻ " + _DIGITS[rem]
        return head + " " + num_to_vi(rem)
    if n < 1_000_000:
        th, rem = divmod(n, 1000)
        head = num_to_vi(th) + " nghìn"
        if rem == 0:
            return head
        if rem < 10:
            return head + " không trăm lẻ " + _DIGITS[rem]
        if rem < 100:
            return head + " không trăm " + num_to_vi(rem)
        return head + " " + num_to_vi(rem)
    m, rem = divmod(n, 1_000_000)
    head = num_to_vi(m) + " triệu"
    if rem == 0:
        return head
    if rem % 100000 == 0:
        return head + " " + num_to_vi(rem // 1000) + " nghìn"
    return head + " " + num_to_vi(rem)


def vnd_million_spoken(vnd: int | float) -> str:
    """e.g. 131700000 -> 'một trăm ba mươi mốt triệu bảy trăm nghìn'."""
    val = int(round(vnd / 100_000) * 100_000)
    tr, rem = divmod(val, 1_000_000)
    if rem == 0:
        return f"{num_to_vi(tr)} triệu"
    ng = rem // 1000
    return f"{num_to_vi(tr)} triệu {num_to_vi(ng)} nghìn"


def price_range_spoken(raw: str) -> str:
    """Turn '10-11-12.000đ/kg' or '6.900 – 7.100' into natural Vietnamese spoken words."""
    s = str(raw or "")
    s = re.sub(r"(?:vn)?đ\s*/\s*(?:kg|kí|ký)|đồng\s*/\s*(?:kg|kí|ký)", "", s, flags=re.I)
    s = s.replace("–", "-").replace("—", "-").replace("~", "-")
    nums = [n.strip() for n in re.findall(r"\d+(?:\.\d{3})*", s)]
    if not nums:
        return s.strip()
    parsed: list[int] = []
    last_has_k = "." in nums[-1] and len(nums[-1].split(".")[-1]) == 3
    for tok in nums:
        clean_tok = tok.replace(".", "")
        if not clean_tok.isdigit():
            continue
        v = int(clean_tok)
        if v < 100 and last_has_k:
            v *= 1000
        parsed.append(v)
    if not parsed:
        return s.strip()
    lo, hi = min(parsed), max(parsed)
    if lo == hi:
        return num_to_vi(lo)
    return f"từ {num_to_vi(lo)} đến {num_to_vi(hi)}"


def _int_to_vi_safe(tok: str) -> str:
    clean = re.sub(r"[.,]", "", tok)
    if clean.isdigit() and len(clean) <= 10:
        return num_to_vi(int(clean))
    return tok


def normalize_for_speech(text: str) -> str:
    """Guarantee spoken output has natural Vietnamese numbers/prices and no acronyms or symbols."""
    s = str(text or "")
    # Shorthand or full ranges like "10-11-12.000 đ/kg" or "7.000 – 7.150 đ/kg"
    s = re.sub(
        r"(?<![\d.])(\d{1,3}(?:\.\d{3})*(?:\s*[-–—~]\s*\d{1,3}(?:\.\d{3})*)+)\s*(?:vn)?đ(?:ồng)?\s*/\s*(?:kg|kí|ký)",
        lambda m: f"{price_range_spoken(m.group(1))} đồng một kí",
        s,
        flags=re.I,
    )
    # Price + unit like "1000 đ/ kí", "1.000đ/kg", "20.000 đồng/kg", "2-3k/kg"
    s = re.sub(
        r"(\d+)\s*[-–—~]\s*(\d+)\s*k\s*/\s*(?:kg|kí|ký)",
        lambda m: f"từ {num_to_vi(int(m.group(1)))} đến {num_to_vi(int(m.group(2)))} nghìn đồng một kí",
        s,
        flags=re.I,
    )
    s = re.sub(
        r"(\d+)\s*[-–—~]\s*(\d+)\s*k\b",
        lambda m: f"từ {num_to_vi(int(m.group(1)))} đến {num_to_vi(int(m.group(2)))} nghìn",
        s,
        flags=re.I,
    )
    s = re.sub(
        r"(\d+(?:\.\d{3})*)\s*(?:vn)?đ(?:ồng)?\s*/\s*(?:kg|kí|ký)",
        lambda m: f"{_int_to_vi_safe(m.group(1))} đồng một kí",
        s,
        flags=re.I,
    )
    s = re.sub(
        r"(\d+(?:\.\d{3})*)\s*(?:vn)?đ(?:ồng)?\s*/\s*lượng",
        lambda m: f"{_int_to_vi_safe(m.group(1))} đồng một lượng",
        s,
        flags=re.I,
    )
    s = re.sub(
        r"(\d+(?:\.\d{3})*)\s*đồng\b",
        lambda m: f"{_int_to_vi_safe(m.group(1))} đồng",
        s,
        flags=re.I,
    )

    replacements = [
        (r"\bTP\.\s*HCM\b", "thành phố Hồ Chí Minh"),
        (r"\bĐBSCL\b", "đồng bằng sông Cửu Long"),
        (r"\bNN\s*&\s*MT\b", "nông nghiệp và môi trường"),
        (r"\bSJC\b", "ét gi xi"),
        (r"\bPNJ\b", "pi en gi"),
        (r"\bDOJI\b", "đô gi"),
        (r"\bVFA\b", "hiệp hội lương thực Việt Nam"),
        (r"\bXAU\s*/\s*USD\b", "vàng thế giới"),
        (r"\bUSD\s*/\s*tấn\b", "đô la Mỹ một tấn"),
        (r"\bUSD\s*/\s*oz\b", "đô la Mỹ một ao"),
        (r"\bUSD\b", "đô la Mỹ"),
        (r"\bOM\s*5451\b", "ô em năm bốn năm một"),
        (r"\bOM\s*18\b", "ô em mười tám"),
        (r"\bOM\s*380\b", "ô em ba tám mươi"),
        (r"\bIR\s*50404\b", "i rờ năm không bốn không bốn"),
        (r"\bIR\s*5451\b", "i rờ năm bốn năm một"),
        (r"\bIR\s*504\b", "i rờ năm linh bốn"),
        (r"\bST\s*25\b", "ét tê hai lăm"),
        (r"\bST\s*24\b", "ét tê hai tư"),
        (r"\bDS\s*1\b", "đề ét một"),
        (r"\b24K\b", "hai mươi bốn ca"),
        (r"\b18K\b", "mười tám ca"),
        (r"\b14K\b", "mười bốn ca"),
        (r"\b10K\b", "mười ca"),
        (r"999\.9|9999", "bốn số chín"),
        (r"(?:vn)?đ(?:ồng)?\s*/\s*(?:kg|kí|ký)", " đồng một kí "),
        (r"(?:vn)?đ(?:ồng)?\s*/\s*lượng", " đồng một lượng "),
        (r"\bkg\b", "kí"),
        (r"\bký\b", "kí"),
        (r"\bngàn\b", "nghìn"),
        (r"\bBQ\b", "bình quân"),
        (r"\bXK\b", "xuất khẩu"),
        (r"\bĐVT\b", "đơn vị tính"),
        (r"\bQL\s*(\d+)", r"quốc lộ \1"),
        (r"\bKP\s*(\d+)", r"khu phố \1"),
        (r"%", " phần trăm "),
        (r"(\d{1,2})\s*:\s*(\d{2})", r"\1 giờ \2"),
        (r"(\d{1,2})\s*/\s*(\d{1,2})\s*/\s*(\d{4})", r"ngày \1 tháng \2 năm \3"),
        (r"(\d{1,2})\s*/\s*(\d{1,2})", r"ngày \1 tháng \2"),
        (r"\s*[-–—~]\s*", " đến "),
        (r"\s*/\s*", " "),
        (r"[▲▼➖•·|()\[\]{}\"'`<>]", " "),
        (r"\s*&\s*", " và "),
        (r"\s*:\s*", ", "),
        (r"\s*;\s*", ", "),
    ]
    for pat, rep in replacements:
        s = re.sub(pat, rep, s, flags=re.I)

    # Convert remaining thousand-separated numbers (e.g. 131.700.000, 7.150) to Vietnamese words
    s = re.sub(r"\b\d{1,3}(?:\.\d{3})+\b", lambda m: _int_to_vi_safe(m.group(0)), s)
    s = re.sub(r"\s+([,.])", r"\1", s)
    s = re.sub(r"([,.]){2,}", r"\1", s)
    return re.sub(r"\s+", " ", s).strip()


# ---------------- GOLD ----------------
def fetch_vang_today() -> tuple[list[dict[str, Any]], dict[str, Any]]:
    raw = json.loads(http_get("https://www.vang.today/api/prices"))
    items: list[dict[str, Any]] = []
    date_str = raw.get("date", "")
    time_str = raw.get("time", "")
    for code, info in (raw.get("prices") or {}).items():
        if not isinstance(info, dict):
            continue
        curr = info.get("currency", "VND")
        unit = "USD/oz" if curr == "USD" else "đ/lượng"
        buy = info.get("buy")
        sell = info.get("sell")
        chg_sell = info.get("change_sell")
        change_text = ""
        if isinstance(chg_sell, (int, float)) and chg_sell != 0:
            sign = "+" if chg_sell > 0 else ""
            change_text = f"{sign}{chg_sell:.2f}" if curr == "USD" else f"{sign}{fmt_vnd(chg_sell)}"
        items.append({
            "name": info.get("name") or code,
            "group": "Thế giới" if curr == "USD" else "Trong nước",
            "buy": buy,
            "sell": sell,
            "price_text": (
                f"{buy:,.2f} / {sell:,.2f} USD/oz"
                if curr == "USD" and isinstance(buy, (int, float)) and isinstance(sell, (int, float))
                else f"Mua {fmt_vnd(buy)} · Bán {fmt_vnd(sell)}"
            ),
            "unit": unit,
            "change": change_text,
            "source_id": "vang_today",
            "source_name": "vang.today",
            "source_url": "https://www.vang.today/",
            "updated": f"{date_str} {time_str}".strip(),
        })
    return items, {
        "id": "vang_today", "name": "vang.today", "url": "https://www.vang.today/",
        "count": len(items), "status": "ok", "updated": f"{date_str} {time_str}".strip(),
    }


def fetch_pnj() -> tuple[list[dict[str, Any]], dict[str, Any]]:
    raw = json.loads(http_get("https://edge-api.pnj.io/ecom-frontend/v1/get-gold-price?zone=11"))
    updated = raw.get("updateDate", "")
    items: list[dict[str, Any]] = []
    for row in raw.get("data") or []:
        buy_raw, sell_raw = row.get("giamua"), row.get("giaban")
        buy = int(buy_raw * 10000) if isinstance(buy_raw, (int, float)) else None
        sell = int(sell_raw * 10000) if isinstance(sell_raw, (int, float)) else None
        items.append({
            "name": row.get("tensp") or row.get("masp") or "Vàng PNJ",
            "group": "PNJ Miền Nam",
            "buy": buy, "sell": sell,
            "price_text": f"Mua {fmt_vnd(buy)} · Bán {fmt_vnd(sell)}",
            "unit": "đ/lượng", "change": "",
            "source_id": "pnj", "source_name": "PNJ",
            "source_url": "https://www.pnj.com.vn/blog/gia-vang/", "updated": updated,
        })
    return items, {
        "id": "pnj", "name": "PNJ", "url": "https://www.pnj.com.vn/blog/gia-vang/",
        "count": len(items), "status": "ok", "updated": updated,
    }


def fetch_mihong() -> tuple[list[dict[str, Any]], dict[str, Any]]:
    raw = json.loads(http_get("https://api.mihong.vn/v1/gold-prices?market=domestic"))
    items: list[dict[str, Any]] = []
    updated = ""
    name_map = {
        "SJC": "Vàng SJC (Mi Hồng)", "999": "Vàng 999 (Mi Hồng)", "985": "Vàng 985 (Mi Hồng)",
        "980": "Vàng 980 (Mi Hồng)", "950": "Vàng 950 (Mi Hồng)", "750": "Vàng 750 / 18K (Mi Hồng)",
        "680": "Vàng 680 (Mi Hồng)", "610": "Vàng 610 / 14K (Mi Hồng)",
        "585": "Vàng 585 (Mi Hồng)", "416": "Vàng 416 / 10K (Mi Hồng)",
    }
    for row in raw if isinstance(raw, list) else []:
        code = str(row.get("code") or "")
        buy_raw, sell_raw = row.get("buyingPrice"), row.get("sellingPrice")
        buy = int(buy_raw * 10) if isinstance(buy_raw, (int, float)) else None
        sell = int(sell_raw * 10) if isinstance(sell_raw, (int, float)) else None
        chg_raw = row.get("sellChange")
        change_text = f"{'+' if chg_raw > 0 else ''}{fmt_vnd(int(chg_raw * 10))}" if isinstance(chg_raw, (int, float)) and chg_raw != 0 else ""
        dt_str = row.get("dateTime") or ""
        if dt_str and not updated:
            updated = dt_str
        items.append({
            "name": name_map.get(code, f"Vàng {code} (Mi Hồng)"),
            "group": "Mi Hồng TP.HCM",
            "buy": buy, "sell": sell,
            "price_text": f"Mua {fmt_vnd(buy)} · Bán {fmt_vnd(sell)}",
            "unit": "đ/lượng", "change": change_text,
            "source_id": "mihong", "source_name": "Mi Hồng",
            "source_url": "https://mihong.vn/vi/gia-vang-trong-nuoc", "updated": dt_str,
        })
    return items, {
        "id": "mihong", "name": "Mi Hồng", "url": "https://mihong.vn/vi/gia-vang-trong-nuoc",
        "count": len(items), "status": "ok", "updated": updated,
    }


# ---------------- DRAGON FRUIT (FARM-GATE & TRADER PURCHASE ONLY) ----------------
def fetch_vnfood_dragon() -> tuple[list[dict[str, Any]], dict[str, Any]]:
    url = "https://vnfoodpharmco.com/gia-thanh-long-hom-nay/"
    page = http_get(url)
    title_m = re.search(r"<title>(.*?)</title>", page, flags=re.S | re.I)
    page_title = clean_text(title_m.group(1)) if title_m else ""
    date_m = re.search(r"(\d{1,2}/\d{1,2}/\d{4})", page_title)
    updated = date_m.group(1) if date_m else dt.datetime.now(VN_TZ).strftime("%d/%m/%Y")

    tables = re.findall(r"<table[^>]*>.*?</table>", page, flags=re.S | re.I)
    items: list[dict[str, Any]] = []
    # TBL0: Ruột trắng thu mua tại kho/vựa, TBL1: Ruột đỏ thu mua tại kho/vựa
    for idx, label in ((0, "Ruột trắng (tại vựa)"), (1, "Ruột đỏ (tại vựa)")):
        if idx >= len(tables):
            continue
        for r in parse_table_rows(tables[idx]):
            if len(r) < 3 or "chủng loại" in r[0].lower():
                continue
            grade, price_raw, region = r[0], r[1], r[2]
            price_clean = re.sub(r"\s*đ\s*/\s*kg", "", price_raw, flags=re.I).strip()
            items.append({
                "name": f"{'Ruột trắng' if idx == 0 else 'Ruột đỏ'} · {grade} ({region})",
                "group": label,
                "price_text": price_clean,
                "unit": "đ/kg",
                "change": "Tại vườn thấp hơn 2-3k",
                "channel": "vua",
                "region": region,
                "source_id": "vnfood_dragon",
                "source_name": "VNFood (Thu mua tại vựa)",
                "source_url": url,
                "updated": updated,
            })
    return items, {
        "id": "vnfood_dragon", "name": "VNFood (Thu mua tại vựa)", "url": url,
        "count": len(items), "status": "ok" if items else "empty", "updated": updated,
    }


def fetch_bgns_dragon() -> tuple[list[dict[str, Any]], dict[str, Any]]:
    url = "https://banggianongsan.com/gia-thanh-long/"
    page = http_get(url)
    title_m = re.search(r"<title>(.*?)</title>", page, flags=re.S | re.I)
    page_title = clean_text(title_m.group(1)) if title_m else ""
    date_m = re.search(r"(\d{1,2}/\d{1,2}/\d{4})", page_title)
    updated = date_m.group(1) if date_m else dt.datetime.now(VN_TZ).strftime("%d/%m/%Y")

    tables = re.findall(r"<table[^>]*>.*?</table>", page, flags=re.S | re.I)
    items: list[dict[str, Any]] = []
    for tb in tables:
        rows = parse_table_rows(tb)
        if not rows:
            continue
        hdr = " ".join(rows[0]).lower()
        # Table 3: Giá ruột đỏ / trắng TẠI VƯỜN theo vùng trồng
        if "vùng trồng" in hdr and "tại vườn" in hdr:
            for r in rows[1:]:
                if len(r) < 3:
                    continue
                region = r[0]
                red_p = re.sub(r"\s*đ\s*/\s*kg", "", r[1], flags=re.I).strip()
                white_p = re.sub(r"\s*đ\s*/\s*kg", "", r[2], flags=re.I).strip()
                if re.search(r"\d", red_p):
                    items.append({
                        "name": f"Ruột đỏ tại vườn · {region}",
                        "group": "Tại vườn theo vùng",
                        "price_text": red_p, "unit": "đ/kg", "change": "",
                        "channel": "vuon", "region": region,
                        "source_id": "bgns_dragon", "source_name": "Bảng Giá Nông Sản (Tại vườn)",
                        "source_url": url, "updated": updated,
                    })
                if re.search(r"\d", white_p):
                    items.append({
                        "name": f"Ruột trắng tại vườn · {region}",
                        "group": "Tại vườn theo vùng",
                        "price_text": white_p, "unit": "đ/kg", "change": "",
                        "channel": "vuon", "region": region,
                        "source_id": "bgns_dragon", "source_name": "Bảng Giá Nông Sản (Tại vườn)",
                        "source_url": url, "updated": updated,
                    })
            continue

        # Table 0 & 1: Thu mua vựa ruột trắng / ruột đỏ (BỎ QUA mẫu chợ!)
        if "bảng giá thanh long" in hdr:
            group = "Ruột đỏ (tại vựa)" if "ruột đỏ" in hdr else "Ruột trắng (tại vựa)"
            for r in rows[1:]:
                if len(r) < 4:
                    continue
                joined = " ".join(r).lower()
                if "loại hàng" in joined or "mẫu chợ" in joined or "siêu thị" in joined:
                    continue
                nm, price, chg = r[0], r[2], r[3]
                if not nm or not re.search(r"\d", price):
                    continue
                items.append({
                    "name": nm,
                    "group": group,
                    "price_text": price, "unit": "đ/kg",
                    "change": "" if "không đổi" in chg.lower() else chg,
                    "channel": "vua",
                    "source_id": "bgns_dragon", "source_name": "Bảng Giá Nông Sản (Tại vựa)",
                    "source_url": url, "updated": updated,
                })
    return items, {
        "id": "bgns_dragon", "name": "Bảng Giá Nông Sản (Tại vườn & vựa)", "url": url,
        "count": len(items), "status": "ok" if items else "empty", "updated": updated,
    }


# ---------------- RICE / PADDY (FARM-GATE AT FIELD FIRST) ----------------
def fetch_vietnga_rice() -> tuple[list[dict[str, Any]], dict[str, Any]]:
    url = "https://vietnga.vn/gia-lua-gao-hom-nay/"
    page = http_get(url)
    title_m = re.search(r"<table[^>]*>(.*?)</table>", page, flags=re.S | re.I)
    date_m = re.search(r"(\d{1,2}/\d{1,2}/\d{4})", page)
    updated = date_m.group(1) if date_m else dt.datetime.now(VN_TZ).strftime("%d/%m/%Y")

    tables = re.findall(r"<table[^>]*>.*?</table>", page, flags=re.S | re.I)
    items: list[dict[str, Any]] = []
    # Table 0: tổng hợp theo giống tại ruộng ĐBSCL
    if tables:
        rows = parse_table_rows(tables[0])
        for r in rows[1:]:
            if len(r) < 3 or "giống" in r[0].lower():
                continue
            variety = re.sub(r"\s*\d+\s*khu vực.*$", "", r[0], flags=re.I).strip()
            variety = re.sub(r"\s+Long An.*$", "", variety, flags=re.I).strip()
            price_val = r[1].strip()
            regions = r[2].strip()
            if not re.search(r"\d", price_val):
                continue
            items.append({
                "name": f"Lúa tươi {variety} (tại ruộng)",
                "group": "Lúa tươi tại ruộng",
                "price_text": price_val, "unit": "đ/kg",
                "change": regions[:42] + ("…" if len(regions) > 42 else ""),
                "source_id": "vietnga_rice", "source_name": "VietNga (Tại ruộng)",
                "source_url": url, "updated": updated,
            })

    # Remaining tables: chi tiết giao dịch thương lái từng tỉnh
    for tb in tables[1:]:
        rows = parse_table_rows(tb)
        if not rows:
            continue
        cap = rows[0][0]
        prov_m = re.search(r"Giá lúa tại\s+([^,]+)", cap, flags=re.I)
        prov = prov_m.group(1).strip() if prov_m else "ĐBSCL"
        for r in rows[1:]:
            if len(r) < 3 or r[0].lower() in ("giống", "giống lúa"):
                continue
            variety = r[0].strip()
            p_raw = r[1]
            note = r[2].strip()
            price_m = re.search(r"[\d.]+(?:\s*[–-]\s*[\d.]+)?", p_raw)
            if not price_m:
                continue
            chg = ""
            if "Tăng" in p_raw:
                cm = re.search(r"Tăng\s*[\d.]+", p_raw)
                chg = f"▲ +{cm.group(0).replace('Tăng', '').strip()}" if cm else "▲ Tăng"
            elif "Giảm" in p_raw:
                cm = re.search(r"Giảm\s*[\d.]+", p_raw)
                chg = f"▼ -{cm.group(0).replace('Giảm', '').strip()}" if cm else "▼ Giảm"
            items.append({
                "name": f"{variety} · {prov}",
                "group": "Giao dịch lái tại ruộng",
                "price_text": price_m.group(0), "unit": "đ/kg",
                "change": chg, "note": note,
                "source_id": "vietnga_rice", "source_name": "VietNga (Tại ruộng)",
                "source_url": url, "updated": updated,
            })

    return items, {
        "id": "vietnga_rice", "name": "VietNga (Lúa tươi tại ruộng)", "url": url,
        "count": len(items), "status": "ok" if items else "empty", "updated": updated,
    }


def fetch_vnb_rice() -> tuple[list[dict[str, Any]], dict[str, Any]]:
    rss = http_get("https://vietnambiz.vn/rss/hang-hoa.rss")
    article_url, article_title = "", ""
    for block in re.findall(r"<item>(.*?)</item>", rss, flags=re.S | re.I):
        tm = re.search(r"<title>(.*?)</title>", block, flags=re.S | re.I)
        lm = re.search(r"<link>(.*?)</link>", block, flags=re.S | re.I)
        if not tm or not lm:
            continue
        t = clean_text(strip_cdata(tm.group(1)))
        l = strip_cdata(lm.group(1))
        if "lúa gạo" in t.lower() or "gia-lua-gao" in l.lower():
            article_title, article_url = t, l
            break
    if not article_url:
        raise RuntimeError("Không tìm thấy bài giá lúa gạo trong RSS VietnamBiz")

    art = http_get(article_url)
    date_m = re.search(r"(\d{1,2}/\d{1,2})(?:/(\d{4}))?", article_title)
    updated = f"{date_m.group(1)}/{date_m.group(2) or dt.datetime.now(VN_TZ).year}" if date_m else dt.datetime.now(VN_TZ).strftime("%d/%m/%Y")

    items: list[dict[str, Any]] = []
    for tb in re.findall(r"<table[^>]*>.*?</table>", art, flags=re.S | re.I):
        for r in parse_table_rows(tb):
            if len(r) < 3 or any(k in r[0].lower() for k in ("chủng loại", "mặt hàng")):
                continue
            name = re.sub(r"^[-–•\s]+", "", r[0]).strip()
            unit_raw = r[1].strip() if len(r) >= 4 else "kg"
            price_val = r[2].strip() if len(r) >= 4 else r[1].strip()
            chg = r[3].strip() if len(r) >= 4 else r[2].strip()
            if chg in ("-", "–"):
                chg = ""
            if not name or not re.search(r"\d", price_val):
                continue
            grp = "Phụ phẩm" if any(k in name.lower() for k in ("tấm", "cám", "trấu")) else "Gạo nguyên liệu"
            items.append({
                "name": name, "group": grp, "price_text": price_val,
                "unit": f"đ/{unit_raw.lstrip('/')}" if "đ" not in unit_raw.lower() else unit_raw,
                "change": chg, "source_id": "vnb_rice",
                "source_name": "Sở NN&MT An Giang (qua VietnamBiz)",
                "source_url": article_url, "updated": updated,
            })

    paras = [clean_text(p) for p in re.findall(r"<p[^>]*>(.*?)</p>", art, flags=re.S | re.I)]
    paddy_pat = re.compile(
        r"giá (?:lúa )?(?:tươi )?([A-Za-z0-9À-ỹ\s\-]+?)\s+(?:dao động|ở mức|từ|đứng)\s*(?:ở mốc|ở mức|từ|trong khoảng)?\s*([\d.]+\s*[-–]\s*[\d.]+)\s*(?:đồng)?/kg",
        flags=re.I,
    )
    seen = {it["name"].lower() for it in items}
    for p in paras:
        if "lúa tươi" not in p.lower():
            continue
        for m in paddy_pat.finditer(p):
            nm = re.sub(r"^(?:lúa\s+)?(?:tươi\s+)?", "", m.group(1).strip(), flags=re.I)
            nm = f"Lúa tươi {nm}".strip()
            if len(nm) > 42 or nm.lower() in seen:
                continue
            seen.add(nm.lower())
            items.append({
                "name": nm, "group": "Lúa tươi tại ruộng",
                "price_text": m.group(2).strip(), "unit": "đ/kg", "change": "",
                "source_id": "vnb_rice", "source_name": "Sở NN&MT An Giang (qua VietnamBiz)",
                "source_url": article_url, "updated": updated,
            })
    return items, {
        "id": "vnb_rice", "name": "Sở NN&MT An Giang (qua VietnamBiz)",
        "url": article_url, "title": article_title,
        "count": len(items), "status": "ok" if items else "empty", "updated": updated,
    }


def fetch_vfa_rice() -> tuple[list[dict[str, Any]], dict[str, Any]]:
    home_url = "https://vietfood.org.vn/"
    page = http_get(home_url)
    tables = re.findall(r"<table[^>]*>.*?</table>", page, flags=re.S | re.I)
    items: list[dict[str, Any]] = []
    updated = dt.datetime.now(VN_TZ).strftime("%d/%m/%Y")
    for tb in tables[:2]:
        rows = parse_table_rows(tb)
        if not rows or not any(k in " ".join(rows[0]).lower() for k in ("usd", "xuất khẩu", "quốc gia")):
            continue
        country = ""
        for r in rows[1:]:
            if len(r) < 4:
                continue
            if r[0] and r[0].lower() in ("việt nam", "thái lan", "pakistan", "ấn độ", "myanmar"):
                country, rice_type, lo, hi = r[0], r[1], r[2], r[3]
                chg = r[4] if len(r) >= 5 else ""
            else:
                rice_type, lo, hi = r[0], r[1], r[2]
                chg = r[3] if len(r) >= 4 else ""
            if country.lower() != "việt nam" or not re.search(r"\d", lo):
                continue
            items.append({
                "name": f"Gạo XK Việt Nam · {rice_type}",
                "group": "Gạo xuất khẩu (VFA)",
                "price_text": f"{lo} – {hi}", "unit": "USD/tấn",
                "change": "" if chg in ("-", "–", "") else chg,
                "source_id": "vfa_rice", "source_name": "Hiệp hội Lương thực VN (VFA)",
                "source_url": home_url, "updated": updated,
            })
    return items, {
        "id": "vfa_rice", "name": "Hiệp hội Lương thực VN (VFA)", "url": home_url,
        "count": len(items), "status": "ok" if items else "empty", "updated": updated,
    }


def fetch_bgns_rice() -> tuple[list[dict[str, Any]], dict[str, Any]]:
    url = "https://banggianongsan.com/gia-lua-gao/"
    page = http_get(url, retries=2)
    title_m = re.search(r"<title>(.*?)</title>", page, flags=re.S | re.I)
    page_title = clean_text(title_m.group(1)) if title_m else ""
    date_m = re.search(r"(\d{1,2}/\d{1,2}/\d{4})", page_title)
    updated = date_m.group(1) if date_m else dt.datetime.now(VN_TZ).strftime("%d/%m/%Y")

    tables = re.findall(r"<table[^>]*>.*?</table>", page, flags=re.S | re.I)
    items: list[dict[str, Any]] = []
    for tb in tables:
        rows = parse_table_rows(tb)
        group = "Lúa gạo ĐBSCL"
        for r in rows:
            joined = " ".join(r).lower()
            if len(r) == 1 and any(k in joined for k in ("bảng giá", "giá lúa", "giá gạo")):
                group = r[0].title()
                continue
            if "loại" in joined and ("giá" in joined or "đvt" in joined):
                continue
            if len(r) >= 2 and r[0] and re.search(r"\d", r[2] if len(r) >= 4 else r[1]):
                items.append({
                    "name": r[0], "group": group,
                    "price_text": r[2] if len(r) >= 4 else r[1],
                    "unit": "đ/kg", "change": r[3] if len(r) >= 4 else "",
                    "source_id": "bgns_rice", "source_name": "Bảng Giá Nông Sản",
                    "source_url": url, "updated": updated,
                })
    return items, {
        "id": "bgns_rice", "name": "Bảng Giá Nông Sản (Lúa gạo)", "url": url,
        "count": len(items), "status": "ok" if items else "empty", "updated": updated,
    }


def load_previous() -> dict[str, Any]:
    if DATA_PATH.exists():
        try:
            return json.loads(DATA_PATH.read_text(encoding="utf-8"))
        except Exception:
            pass
    return {}


def keep_cached(prev: dict[str, Any], cat_key: str, source_id: str, err: str) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    old_items = [
        it for it in (prev.get("categories", {}).get(cat_key, {}).get("items") or [])
        if it.get("source_id") == source_id
    ]
    old_meta = next((s for s in (prev.get("sources") or []) if s.get("id") == source_id), {"id": source_id, "name": source_id, "url": ""})
    meta = dict(old_meta)
    meta["count"] = len(old_items)
    meta["status"] = "cached" if old_items else "error"
    meta["error"] = err
    return old_items, meta


def build_quick_summary(gold: list[dict], dragon: list[dict], rice: list[dict]) -> dict[str, Any]:
    sjc = next((g for g in gold if g.get("source_id") == "mihong" and "SJC" in g.get("name", "")), None)
    if not sjc:
        sjc = next((g for g in gold if "SJC" in g.get("name", "") and g.get("unit") == "đ/lượng" and g.get("sell")), None)
    nhan = next((g for g in gold if g.get("source_id") == "pnj" and "Nhẫn" in g.get("name", "") and g.get("sell")), None)

    w_mt = next((d for d in dragon if d.get("source_id") == "vnfood_dragon" and "Ruột trắng" in d.get("name", "") and "Miền Tây" in d.get("name", "") and "Đẹp" in d.get("name", "")), None)
    r_mt = next((d for d in dragon if d.get("source_id") == "vnfood_dragon" and "Ruột đỏ" in d.get("name", "") and "Miền Tây" in d.get("name", "") and "Loại 1" in d.get("name", "")), None)
    r_la = next((d for d in dragon if d.get("channel") == "vuon" and "Long An" in d.get("name", "") and "Ruột đỏ" in d.get("name", "")), None)

    om18 = next((r for r in rice if r.get("source_id") == "vietnga_rice" and r.get("group") == "Lúa tươi tại ruộng" and "OM18" in r.get("name", "")), None)
    st25 = next((r for r in rice if r.get("source_id") == "vietnga_rice" and "ST25" in r.get("name", "")), None)
    dt8 = next((r for r in rice if "Đài Thơm 8" in r.get("name", "") and "tươi" in r.get("name", "").lower()), None)
    exp5 = next((r for r in rice if "5% tấm" in r.get("name", "") and r.get("unit") == "USD/tấn"), None)

    return {
        "gold": {
            "sjc": f"SJC: mua {fmt_vnd(sjc['buy'])} · bán {fmt_vnd(sjc['sell'])}" if sjc and sjc.get("buy") else "",
            "nhan": f"Nhẫn PNJ: mua {fmt_vnd(nhan['buy'])} · bán {fmt_vnd(nhan['sell'])}" if nhan and nhan.get("buy") else "",
        },
        "dragon": {
            "white": f"Ruột trắng đẹp (vựa): {w_mt['price_text']} đ/kg" if w_mt else "",
            "red": f"Ruột đỏ loại 1 (vựa): {r_mt['price_text']} đ/kg" if r_mt else "",
            "note": f"Tại vườn Long An cũ: ruột đỏ {r_la['price_text']} đ/kg" if r_la else "Giá tại vườn thường thấp hơn vựa 2–3k/kg",
        },
        "rice": {
            "main": f"Lúa tươi OM18: {om18['price_text']} đ/kg" if om18 else (f"Lúa Đài Thơm 8: {dt8['price_text']} đ/kg" if dt8 else ""),
            "st25": f"ST25 lúa tôm: {st25['price_text']} đ/kg" if st25 else "",
            "export": f"Gạo XK 5% tấm: {exp5['price_text']} USD/tấn" if exp5 else "",
        },
    }


def build_mien_tay_bulletin(now: dt.datetime, gold: list[dict], dragon: list[dict], rice: list[dict]) -> str:
    buoi = "buổi sáng" if now.hour < 12 else ("buổi trưa" if now.hour < 14 else ("buổi chiều" if now.hour < 18 else "buổi tối"))
    parts = [
        f"Dạ, con chào cô chú và cả nhà nghen! Đây là bản tin giá cả {buoi}, ngày {num_to_vi(now.day)} tháng {num_to_vi(now.month)} năm {num_to_vi(now.year)}. Con điểm nhanh mấy tin chính cho cả nhà dễ nắm tình hình bữa nay."
    ]

    # Gold
    sjc = next((g for g in gold if g.get("source_id") == "mihong" and "SJC" in g.get("name", "")), None)
    if not sjc:
        sjc = next((g for g in gold if "SJC" in g.get("name", "") and g.get("unit") == "đ/lượng" and g.get("sell")), None)
    nhan = next((g for g in gold if g.get("source_id") == "pnj" and "Nhẫn" in g.get("name", "") and g.get("sell")), None)
    if sjc and sjc.get("buy") and sjc.get("sell"):
        parts.append(
            f"Trước hết là giá vàng. Vàng miếng ét gi xi bữa nay mua vô {vnd_million_spoken(sjc['buy'])}, bán ra {vnd_million_spoken(sjc['sell'])} đồng một lượng."
        )
    if nhan and nhan.get("buy") and nhan.get("sell"):
        parts.append(
            f"Còn vàng nhẫn trơn pi en gi thì mua vô {vnd_million_spoken(nhan['buy'])}, bán ra {vnd_million_spoken(nhan['sell'])} đồng một lượng."
        )

    # Dragon fruit (farm-gate / trader purchase at vựa)
    w_mt = next((d for d in dragon if d.get("source_id") == "vnfood_dragon" and "Ruột trắng" in d.get("name", "") and "Miền Tây" in d.get("name", "") and "Đẹp" in d.get("name", "")), None)
    w_san = next((d for d in dragon if d.get("source_id") == "vnfood_dragon" and "Ruột trắng" in d.get("name", "") and "Miền Tây" in d.get("name", "") and "Sàn" in d.get("name", "")), None)
    r_mt = next((d for d in dragon if d.get("source_id") == "vnfood_dragon" and "Ruột đỏ" in d.get("name", "") and "Miền Tây" in d.get("name", "") and "Loại 1" in d.get("name", "")), None)
    r_mt2 = next((d for d in dragon if d.get("source_id") == "vnfood_dragon" and "Ruột đỏ" in d.get("name", "") and "Miền Tây" in d.get("name", "") and "Loại 2" in d.get("name", "")), None)
    tl_sentences = []
    if w_mt:
        tl_sentences.append(f"ruột trắng hàng đẹp {price_range_spoken(w_mt['price_text'])} đồng một kí")
    if w_san:
        tl_sentences.append(f"hàng sàn {price_range_spoken(w_san['price_text'])} đồng một kí")
    if r_mt:
        tl_sentences.append(f"ruột đỏ loại một khoảng {price_range_spoken(r_mt['price_text'])} đồng một kí")
    if r_mt2:
        tl_sentences.append(f"loại hai khoảng {price_range_spoken(r_mt2['price_text'])} đồng một kí")
    if tl_sentences:
        parts.append(
            "Tới giá thanh long thương lái thu mua tại vựa ở miền Tây bữa nay: "
            + ", ".join(tl_sentences)
            + ". Cô chú lưu ý là giá lái vô tận vườn cân thường thấp hơn tại vựa khoảng hai tới ba nghìn đồng một kí nghen."
        )

    # Rice / Paddy (farm-gate at field)
    om18 = next((r for r in rice if r.get("source_id") == "vietnga_rice" and r.get("group") == "Lúa tươi tại ruộng" and "OM18" in r.get("name", "")), None)
    om5451 = next((r for r in rice if r.get("source_id") == "vietnga_rice" and r.get("group") == "Lúa tươi tại ruộng" and "OM5451" in r.get("name", "")), None)
    st25 = next((r for r in rice if r.get("source_id") == "vietnga_rice" and "ST25" in r.get("name", "")), None)
    rice_parts = []
    if om18:
        rice_parts.append(f"lúa ô em mười tám {price_range_spoken(om18['price_text'])} đồng một kí")
    if om5451:
        rice_parts.append(f"lúa ô em năm bốn năm một {price_range_spoken(om5451['price_text'])} đồng một kí")
    if st25:
        rice_parts.append(f"lúa thơm ét tê hai lăm lúa tôm {price_range_spoken(st25['price_text'])} đồng một kí")
    if rice_parts:
        parts.append(
            "Còn giá lúa tươi thương lái thu mua tại ruộng ở đồng bằng sông Cửu Long bữa nay: "
            + ", ".join(rice_parts)
            + "."
        )

    exp5 = next((r for r in rice if "5% tấm" in r.get("name", "") and r.get("unit") == "USD/tấn"), None)
    if exp5:
        parts.append(
            f"Giá gạo xuất khẩu năm phần trăm tấm của Việt Nam đang ở mức {price_range_spoken(exp5['price_text'])} đô la Mỹ một tấn."
        )

    parts.append("Dạ, bản tin bữa nay tới đây là hết rồi. Chúc cô chú với cả nhà mình nhiều sức khỏe và mọi chuyện hanh thông nghen!")
    return normalize_for_speech(" ".join(parts))


def fetch_default_cupdien_speech(now: dt.datetime) -> str:
    """Fetch default Tân An / Khánh Hậu outage summary for unified HoaiMyNeural voice."""
    url = "https://dar48305-design.github.io/Lichcupdientanan/data.json"
    try:
        raw = json.loads(http_get(url, timeout=12, retries=1))
        src = next((s for s in (raw.get("sources") or []) if s.get("id") == "tan-an"), None)
        items = (src or {}).get("items") or []
        today = now.date()
        upcoming = []
        for it in items:
            if "đã thực hiện" in str(it.get("status") or "").lower():
                continue
            area = str(it.get("area") or "")
            wards = it.get("wards") or {}
            if "khanh-hau" not in wards and "khánh hậu" not in area.lower():
                continue
            try:
                d = dt.date.fromisoformat(str(it.get("date") or ""))
            except Exception:
                continue
            diff = (d - today).days
            if 0 <= diff <= 5:
                upcoming.append((diff, d, it))
        upcoming.sort(key=lambda x: (x[0], str(x[2].get("time") or "")))
        if not upcoming:
            return normalize_for_speech("Lịch cúp điện tại Khánh Hậu, năm ngày tới hiện không có lịch cúp điện nào.")
        lines = []
        for diff, d, it in upcoming[:4]:
            when = "hôm nay" if diff == 0 else ("ngày mai" if diff == 1 else f"còn {num_to_vi(diff)} ngày nữa")
            t = re.findall(r"\d{1,2}:\d{2}", str(it.get("time") or ""))
            time_txt = f"từ {t[0]} đến {t[1]}" if len(t) >= 2 else (f"lúc {t[0]}" if t else "")
            area_short = re.sub(r"\s+tỉnh\s+tây\s+ninh.*$", "", str(it.get("area") or ""), flags=re.I)[:110]
            lines.append(f"{when}, ngày {num_to_vi(d.day)} tháng {num_to_vi(d.month)}, {time_txt}, khu vực {area_short}.")
        return normalize_for_speech(f"Lịch cúp điện tại Khánh Hậu có {num_to_vi(len(upcoming))} lịch sắp tới. " + " ".join(lines))
    except Exception as e:
        print(f"[WARN] cup_dien speech fetch failed: {e}")
        return ""


def build_card_summaries(now: dt.datetime, gold: list[dict], dragon: list[dict], rice: list[dict]) -> dict[str, str]:
    # Gold
    gold_parts = []
    sjc = next((g for g in gold if g.get("source_id") == "mihong" and "SJC" in g.get("name", "")), None)
    if not sjc:
        sjc = next((g for g in gold if "SJC" in g.get("name", "") and g.get("unit") == "đ/lượng" and g.get("sell")), None)
    nhan = next((g for g in gold if g.get("source_id") == "pnj" and "Nhẫn" in g.get("name", "") and g.get("sell")), None)
    if sjc and sjc.get("buy") and sjc.get("sell"):
        gold_parts.append(f"Vàng miếng ét gi xi mua vô {vnd_million_spoken(sjc['buy'])}, bán ra {vnd_million_spoken(sjc['sell'])} đồng một lượng.")
    if nhan and nhan.get("buy") and nhan.get("sell"):
        gold_parts.append(f"Vàng nhẫn pi en gi mua vô {vnd_million_spoken(nhan['buy'])}, bán ra {vnd_million_spoken(nhan['sell'])} đồng một lượng.")
    gold_text = normalize_for_speech("Tóm tắt giá vàng bữa nay. " + " ".join(gold_parts)) if gold_parts else ""

    # Dragon fruit
    tl_parts = []
    w_mt = next((d for d in dragon if d.get("source_id") == "vnfood_dragon" and "Ruột trắng" in d.get("name", "") and "Miền Tây" in d.get("name", "") and "Đẹp" in d.get("name", "")), None)
    r_mt = next((d for d in dragon if d.get("source_id") == "vnfood_dragon" and "Ruột đỏ" in d.get("name", "") and "Miền Tây" in d.get("name", "") and "Loại 1" in d.get("name", "")), None)
    r_la = next((d for d in dragon if d.get("channel") == "vuon" and "Long An" in d.get("name", "") and "Ruột đỏ" in d.get("name", "")), None)
    if w_mt:
        tl_parts.append(f"Ruột trắng hàng đẹp tại vựa {price_range_spoken(w_mt['price_text'])} đồng một kí.")
    if r_mt:
        tl_parts.append(f"Ruột đỏ loại một tại vựa {price_range_spoken(r_mt['price_text'])} đồng một kí.")
    if r_la:
        tl_parts.append(f"Tại vườn Long An cũ, ruột đỏ {price_range_spoken(r_la['price_text'])} đồng một kí.")
    dragon_text = normalize_for_speech("Tóm tắt giá thanh long thu mua bữa nay. " + " ".join(tl_parts)) if tl_parts else ""

    # Rice
    rice_parts = []
    om18 = next((r for r in rice if r.get("source_id") == "vietnga_rice" and r.get("group") == "Lúa tươi tại ruộng" and "OM18" in r.get("name", "")), None)
    st25 = next((r for r in rice if r.get("source_id") == "vietnga_rice" and "ST25" in r.get("name", "")), None)
    exp5 = next((r for r in rice if "5% tấm" in r.get("name", "") and r.get("unit") == "USD/tấn"), None)
    if om18:
        rice_parts.append(f"Lúa tươi ô em mười tám tại ruộng {price_range_spoken(om18['price_text'])} đồng một kí.")
    if st25:
        rice_parts.append(f"Lúa thơm ét tê hai lăm lúa tôm {price_range_spoken(st25['price_text'])} đồng một kí.")
    if exp5:
        rice_parts.append(f"Gạo xuất khẩu năm phần trăm tấm {price_range_spoken(exp5['price_text'])} đô la Mỹ một tấn.")
    rice_text = normalize_for_speech("Tóm tắt giá lúa gạo bữa nay. " + " ".join(rice_parts)) if rice_parts else ""

    cup_dien_text = fetch_default_cupdien_speech(now)
    return {
        "gold": gold_text,
        "dragon_fruit": dragon_text,
        "rice": rice_text,
        "cup_dien": cup_dien_text,
    }


def main() -> None:
    DOCS_DIR.mkdir(parents=True, exist_ok=True)
    prev = load_previous()
    now = dt.datetime.now(VN_TZ)

    sources_meta: list[dict[str, Any]] = []
    gold_items: list[dict[str, Any]] = []
    dragon_items: list[dict[str, Any]] = []
    rice_items: list[dict[str, Any]] = []

    jobs = [
        ("gold", "vang_today", fetch_vang_today, gold_items),
        ("gold", "pnj", fetch_pnj, gold_items),
        ("gold", "mihong", fetch_mihong, gold_items),
        ("dragon_fruit", "vnfood_dragon", fetch_vnfood_dragon, dragon_items),
        ("dragon_fruit", "bgns_dragon", fetch_bgns_dragon, dragon_items),
        ("rice", "vietnga_rice", fetch_vietnga_rice, rice_items),
        ("rice", "vnb_rice", fetch_vnb_rice, rice_items),
        ("rice", "vfa_rice", fetch_vfa_rice, rice_items),
        ("rice", "bgns_rice", fetch_bgns_rice, rice_items),
    ]

    for cat_key, sid, fn, bucket in jobs:
        if sid == "bgns_rice":
            time.sleep(5)
        try:
            its, meta = fn()
            if not its:
                raise RuntimeError("Không trích xuất được dòng dữ liệu nào")
            bucket.extend(its)
            sources_meta.append(meta)
            print(f"[OK] {sid}: {len(its)} mục")
        except Exception as e:
            print(f"[WARN] {sid}: {e}")
            old_its, meta = keep_cached(prev, cat_key, sid, str(e))
            bucket.extend(old_its)
            sources_meta.append(meta)

    bulletin_text = build_mien_tay_bulletin(now, gold_items, dragon_items, rice_items)
    quick_summary = build_quick_summary(gold_items, dragon_items, rice_items)
    card_summaries = build_card_summaries(now, gold_items, dragon_items, rice_items)

    payload = {
        "updated_at": now.isoformat(timespec="seconds"),
        "updated_display": now.strftime("%H:%M · %d/%m/%Y"),
        "date": now.strftime("%Y-%m-%d"),
        "total_items": len(gold_items) + len(dragon_items) + len(rice_items),
        "bulletin_text": bulletin_text,
        "quick_summary": quick_summary,
        "card_summaries": card_summaries,
        "audio_url": "./audio/bulletin.mp3",
        "audio_urls": {
            "bulletin": "./audio/bulletin.mp3",
            "gold": "./audio/gold.mp3",
            "dragon_fruit": "./audio/dragon_fruit.mp3",
            "rice": "./audio/rice.mp3",
            "cup_dien": "./audio/cup_dien.mp3",
        },
        "sources": sources_meta,
        "categories": {
            "gold": {
                "title": "Giá vàng",
                "unit_note": "Quy đổi chuẩn đ/lượng (riêng thế giới USD/oz)",
                "items": gold_items,
            },
            "dragon_fruit": {
                "title": "Giá thanh long",
                "unit_note": "Giá thương lái thu mua tại vựa & tại vườn (không phải giá bán chợ/siêu thị). Tại vườn thường thấp hơn vựa 2.000–3.000 đ/kg.",
                "items": dragon_items,
            },
            "rice": {
                "title": "Giá gạo & lúa gạo",
                "unit_note": "Ưu tiên giá lúa tươi thương lái thu mua tại ruộng ĐBSCL (đ/kg) & gạo xuất khẩu (USD/tấn).",
                "items": rice_items,
            },
        },
    }

    DATA_PATH.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Saved {DATA_PATH} ({payload['total_items']} items)")


if __name__ == "__main__":
    main()
