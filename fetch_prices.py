#!/usr/bin/env python3
"""Fetch real market prices (Gold, Dragon Fruit, Rice/Paddy) using only Python stdlib."""
from __future__ import annotations

import datetime as dt
import html
import json
import os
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


# ---------------- GOLD ----------------
def fetch_vang_today() -> tuple[list[dict[str, Any]], dict[str, Any]]:
    url = "https://www.vang.today/api/prices"
    raw = json.loads(http_get(url))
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
            change_text = (
                f"{sign}{chg_sell:.2f}" if curr == "USD" else f"{sign}{fmt_vnd(chg_sell)}"
            )
        items.append(
            {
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
            }
        )
    meta = {
        "id": "vang_today",
        "name": "vang.today",
        "url": "https://www.vang.today/",
        "count": len(items),
        "status": "ok",
        "updated": f"{date_str} {time_str}".strip(),
    }
    return items, meta


def fetch_pnj() -> tuple[list[dict[str, Any]], dict[str, Any]]:
    url = "https://edge-api.pnj.io/ecom-frontend/v1/get-gold-price?zone=11"
    raw = json.loads(http_get(url))
    updated = raw.get("updateDate", "")
    items: list[dict[str, Any]] = []
    for row in raw.get("data") or []:
        buy_raw = row.get("giamua")
        sell_raw = row.get("giaban")
        # PNJ returns 1.000đ/chỉ => ×10.000 = đ/lượng
        buy = int(buy_raw * 10000) if isinstance(buy_raw, (int, float)) else None
        sell = int(sell_raw * 10000) if isinstance(sell_raw, (int, float)) else None
        items.append(
            {
                "name": row.get("tensp") or row.get("masp") or "Vàng PNJ",
                "group": "PNJ TP.HCM / Miền Nam",
                "buy": buy,
                "sell": sell,
                "price_text": f"Mua {fmt_vnd(buy)} · Bán {fmt_vnd(sell)}",
                "unit": "đ/lượng",
                "change": "",
                "source_id": "pnj",
                "source_name": "PNJ",
                "source_url": "https://www.pnj.com.vn/blog/gia-vang/",
                "updated": updated,
            }
        )
    return items, {
        "id": "pnj",
        "name": "PNJ",
        "url": "https://www.pnj.com.vn/blog/gia-vang/",
        "count": len(items),
        "status": "ok",
        "updated": updated,
    }


def fetch_mihong() -> tuple[list[dict[str, Any]], dict[str, Any]]:
    url = "https://api.mihong.vn/v1/gold-prices?market=domestic"
    raw = json.loads(http_get(url))
    items: list[dict[str, Any]] = []
    updated = ""
    name_map = {
        "SJC": "Vàng SJC (Mi Hồng)",
        "999": "Vàng 999 (Mi Hồng)",
        "985": "Vàng 985 (Mi Hồng)",
        "980": "Vàng 980 (Mi Hồng)",
        "950": "Vàng 950 (Mi Hồng)",
        "750": "Vàng 750 / 18K (Mi Hồng)",
        "680": "Vàng 680 (Mi Hồng)",
        "610": "Vàng 610 / 14K (Mi Hồng)",
        "585": "Vàng 585 (Mi Hồng)",
        "416": "Vàng 416 / 10K (Mi Hồng)",
    }
    for row in raw if isinstance(raw, list) else []:
        code = str(row.get("code") or "")
        # Mi Hồng returns đ/chỉ => ×10 = đ/lượng
        buy_raw = row.get("buyingPrice")
        sell_raw = row.get("sellingPrice")
        buy = int(buy_raw * 10) if isinstance(buy_raw, (int, float)) else None
        sell = int(sell_raw * 10) if isinstance(sell_raw, (int, float)) else None
        chg_raw = row.get("sellChange")
        change_text = ""
        if isinstance(chg_raw, (int, float)) and chg_raw != 0:
            chg = int(chg_raw * 10)
            change_text = f"{'+' if chg > 0 else ''}{fmt_vnd(chg)}"
        dt_str = row.get("dateTime") or ""
        if dt_str and not updated:
            updated = dt_str
        items.append(
            {
                "name": name_map.get(code, f"Vàng {code} (Mi Hồng)"),
                "group": "Mi Hồng TP.HCM",
                "buy": buy,
                "sell": sell,
                "price_text": f"Mua {fmt_vnd(buy)} · Bán {fmt_vnd(sell)}",
                "unit": "đ/lượng",
                "change": change_text,
                "source_id": "mihong",
                "source_name": "Mi Hồng",
                "source_url": "https://mihong.vn/vi/gia-vang-trong-nuoc",
                "updated": dt_str,
            }
        )
    return items, {
        "id": "mihong",
        "name": "Mi Hồng",
        "url": "https://mihong.vn/vi/gia-vang-trong-nuoc",
        "count": len(items),
        "status": "ok",
        "updated": updated,
    }


# ---------------- DRAGON FRUIT ----------------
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
        group = "Thanh long"
        for r in rows:
            joined = " ".join(r).lower()
            if len(r) == 1 and "bảng giá" in joined:
                txt = r[0].replace("BẢNG GIÁ ", "").strip().title()
                if "ruột trắng" in joined:
                    group = "Ruột trắng"
                elif "ruột đỏ" in joined:
                    group = "Ruột đỏ"
                else:
                    group = txt
                continue
            if "loại hàng" in joined or "giá cũ" in joined or "vùng" in joined and "giá" in joined:
                continue
            if len(r) >= 3:
                name = r[0]
                price = r[2] if len(r) >= 4 else r[1]
                change = r[3] if len(r) >= 4 else (r[2] if len(r) == 3 and ("▲" in r[2] or "▼" in r[2] or "%" in r[2]) else "")
                if not name or not re.search(r"\d", price):
                    continue
                if "ruột đỏ" in name.lower():
                    item_group = "Ruột đỏ"
                elif "ruột trắng" in name.lower():
                    item_group = "Ruột trắng"
                else:
                    item_group = group
                items.append(
                    {
                        "name": name,
                        "group": item_group,
                        "price_text": price,
                        "unit": "đ/kg",
                        "change": change,
                        "source_id": "bgns_dragon",
                        "source_name": "Bảng Giá Nông Sản",
                        "source_url": url,
                        "updated": updated,
                    }
                )
    return items, {
        "id": "bgns_dragon",
        "name": "Bảng Giá Nông Sản",
        "url": url,
        "count": len(items),
        "status": "ok" if items else "empty",
        "updated": updated,
    }


# ---------------- RICE ----------------
def fetch_vnb_rice() -> tuple[list[dict[str, Any]], dict[str, Any]]:
    rss_url = "https://vietnambiz.vn/rss/hang-hoa.rss"
    rss = http_get(rss_url)
    article_url = ""
    article_title = ""
    for block in re.findall(r"<item>(.*?)</item>", rss, flags=re.S | re.I):
        tm = re.search(r"<title>(.*?)</title>", block, flags=re.S | re.I)
        lm = re.search(r"<link>(.*?)</link>", block, flags=re.S | re.I)
        if not tm or not lm:
            continue
        t = clean_text(strip_cdata(tm.group(1)))
        l = strip_cdata(lm.group(1))
        if "lúa gạo" in t.lower() or "gia-lua-gao" in l.lower():
            article_title = t
            article_url = l
            break

    if not article_url:
        raise RuntimeError("Không tìm thấy bài giá lúa gạo mới nhất trong RSS VietnamBiz")

    art = http_get(article_url)
    date_m = re.search(r"(\d{1,2}/\d{1,2})(?:/(\d{4}))?", article_title)
    if date_m:
        yr = date_m.group(2) or str(dt.datetime.now(VN_TZ).year)
        updated = f"{date_m.group(1)}/{yr}"
    else:
        updated = dt.datetime.now(VN_TZ).strftime("%d/%m/%Y")

    items: list[dict[str, Any]] = []
    # Table rows (gạo nguyên liệu / phụ phẩm)
    for tb in re.findall(r"<table[^>]*>.*?</table>", art, flags=re.S | re.I):
        for r in parse_table_rows(tb):
            if len(r) < 3:
                continue
            low0 = r[0].lower()
            if "chủng loại" in low0 or "mặt hàng" in low0:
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
            items.append(
                {
                    "name": name,
                    "group": grp,
                    "price_text": price_val,
                    "unit": f"đ/{unit_raw.lstrip('/')}" if "đ" not in unit_raw.lower() else unit_raw,
                    "change": chg,
                    "source_id": "vnb_rice",
                    "source_name": "Sở NN&MT An Giang (qua VietnamBiz)",
                    "source_url": article_url,
                    "updated": updated,
                }
            )

    # Fresh paddy sentences from article body
    paras = [
        clean_text(p)
        for p in re.findall(r"<p[^>]*>(.*?)</p>", art, flags=re.S | re.I)
    ]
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
            items.append(
                {
                    "name": nm,
                    "group": "Lúa tươi tại ruộng",
                    "price_text": m.group(2).strip(),
                    "unit": "đ/kg",
                    "change": "",
                    "source_id": "vnb_rice",
                    "source_name": "Sở NN&MT An Giang (qua VietnamBiz)",
                    "source_url": article_url,
                    "updated": updated,
                }
            )

    return items, {
        "id": "vnb_rice",
        "name": "Sở NN&MT An Giang (qua VietnamBiz)",
        "url": article_url,
        "title": article_title,
        "count": len(items),
        "status": "ok" if items else "empty",
        "updated": updated,
    }


def fetch_vfa_rice() -> tuple[list[dict[str, Any]], dict[str, Any]]:
    home_url = "https://vietfood.org.vn/"
    page = http_get(home_url)
    tables = re.findall(r"<table[^>]*>.*?</table>", page, flags=re.S | re.I)
    items: list[dict[str, Any]] = []
    updated = dt.datetime.now(VN_TZ).strftime("%d/%m/%Y")

    for tb in tables[:2]:
        rows = parse_table_rows(tb)
        if not rows:
            continue
        header = " ".join(rows[0]).lower()
        if "usd" in header or "xuất khẩu" in header or "quốc gia" in header:
            country = ""
            for r in rows[1:]:
                if len(r) < 4:
                    continue
                if r[0] and r[0].lower() in ("việt nam", "thái lan", "pakistan", "ấn độ", "myanmar"):
                    country = r[0]
                    rice_type, lo, hi = r[1], r[2], r[3]
                    chg = r[4] if len(r) >= 5 else ""
                else:
                    rice_type, lo, hi = r[0], r[1], r[2]
                    chg = r[3] if len(r) >= 4 else ""
                if country.lower() != "việt nam":
                    continue
                if not re.search(r"\d", lo):
                    continue
                chg_clean = "" if chg in ("-", "–", "") else chg
                items.append(
                    {
                        "name": f"Gạo XK Việt Nam · {rice_type}",
                        "group": "Gạo xuất khẩu (VFA)",
                        "price_text": f"{lo} – {hi}",
                        "unit": "USD/tấn",
                        "change": chg_clean,
                        "source_id": "vfa_rice",
                        "source_name": "Hiệp hội Lương thực VN (VFA)",
                        "source_url": home_url,
                        "updated": updated,
                    }
                )

    # Also grab latest domestic weekly report if linked
    try:
        nd_page = http_get("https://vietfood.org.vn/thi-truong/gia-noi-dia/")
        links = re.findall(
            r'href="(https://vietfood\.org\.vn/[^"]*gia-lua-gao-noi-dia[^"]*)"',
            nd_page,
        )
        if links:
            report_url = links[0]
            dm = re.search(r"(\d{2}-\d{2}-\d{4})", report_url)
            rep_date = dm.group(1).replace("-", "/") if dm else updated
            rep = http_get(report_url)
            rep_tables = re.findall(r"<table[^>]*>.*?</table>", rep, flags=re.S | re.I)
            for tb in rep_tables:
                rows = parse_table_rows(tb)
                if not rows:
                    continue
                if "giá bq" in " ".join(rows[0]).lower() or "loại hàng" in " ".join(rows[0]).lower():
                    for r in rows[1:]:
                        if len(r) < 3:
                            continue
                        nm = r[0]
                        if not nm or nm.lower().startswith("lúa tươi tại ruộng") or nm.lower().startswith("gạo nguyên liệu"):
                            continue
                        avg_val = r[-1]
                        max_val = r[-2]
                        if not re.search(r"\d", max_val):
                            continue
                        items.append(
                            {
                                "name": nm,
                                "group": "Báo cáo tuần ĐBSCL (VFA)",
                                "price_text": f"BQ {avg_val} · Cao nhất {max_val}" if re.search(r"\d", avg_val) else max_val,
                                "unit": "đ/kg",
                                "change": "",
                                "source_id": "vfa_rice",
                                "source_name": "Hiệp hội Lương thực VN (VFA)",
                                "source_url": report_url,
                                "updated": rep_date,
                            }
                        )
                    break
    except Exception:
        pass

    return items, {
        "id": "vfa_rice",
        "name": "Hiệp hội Lương thực VN (VFA)",
        "url": home_url,
        "count": len(items),
        "status": "ok" if items else "empty",
        "updated": updated,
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
            if len(r) == 1 and ("bảng giá" in joined or "giá lúa" in joined or "giá gạo" in joined):
                group = r[0].title()
                continue
            if "loại" in joined and ("giá" in joined or "đvt" in joined):
                continue
            if len(r) >= 2:
                nm = r[0]
                price = r[2] if len(r) >= 4 else r[1]
                chg = r[3] if len(r) >= 4 else ""
                if nm and re.search(r"\d", price):
                    items.append(
                        {
                            "name": nm,
                            "group": group,
                            "price_text": price,
                            "unit": "đ/kg",
                            "change": chg,
                            "source_id": "bgns_rice",
                            "source_name": "Bảng Giá Nông Sản",
                            "source_url": url,
                            "updated": updated,
                        }
                    )
    return items, {
        "id": "bgns_rice",
        "name": "Bảng Giá Nông Sản (Lúa gạo)",
        "url": url,
        "count": len(items),
        "status": "ok" if items else "empty",
        "updated": updated,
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
        it
        for it in (prev.get("categories", {}).get(cat_key, {}).get("items") or [])
        if it.get("source_id") == source_id
    ]
    old_meta = next(
        (s for s in (prev.get("sources") or []) if s.get("id") == source_id),
        {"id": source_id, "name": source_id, "url": ""},
    )
    meta = dict(old_meta)
    meta["count"] = len(old_items)
    meta["status"] = "cached" if old_items else "error"
    meta["error"] = err
    return old_items, meta


def build_bulletin(now: dt.datetime, gold: list[dict], dragon: list[dict], rice: list[dict]) -> str:
    buoi = "buổi sáng" if now.hour < 12 else ("buổi trưa" if now.hour < 14 else ("buổi chiều" if now.hour < 18 else "buổi tối"))
    parts = [
        f"Xin kính chào quý bà con và gia đình. Đây là bản tin giá cả thị trường {buoi} ngày {now.day} tháng {now.month} năm {now.year}."
    ]

    # Gold highlight
    sjc = next((g for g in gold if g.get("source_id") == "mihong" and "SJC" in g.get("name", "")), None)
    if not sjc:
        sjc = next((g for g in gold if "SJC" in g.get("name", "") and g.get("unit") == "đ/lượng" and g.get("sell")), None)
    nhan = next((g for g in gold if g.get("source_id") == "pnj" and "Nhẫn" in g.get("name", "") and g.get("sell")), None)
    if sjc and sjc.get("buy") and sjc.get("sell"):
        b_txt = f"{sjc['buy']/1_000_000:.1f}".replace(".", ",")
        s_txt = f"{sjc['sell']/1_000_000:.1f}".replace(".", ",")
        parts.append(
            f"Về giá vàng: vàng miếng SJC mua vào {b_txt} triệu, bán ra {s_txt} triệu đồng một lượng."
        )
    if nhan and nhan.get("buy") and nhan.get("sell"):
        b_txt = f"{nhan['buy']/1_000_000:.1f}".replace(".", ",")
        s_txt = f"{nhan['sell']/1_000_000:.1f}".replace(".", ",")
        parts.append(
            f"Vàng nhẫn trơn PNJ mua vào {b_txt} triệu, bán ra {s_txt} triệu đồng một lượng."
        )

    # Dragon fruit highlight
    white = next((d for d in dragon if d.get("group") == "Ruột trắng" and "mẫu chợ" in d.get("name", "").lower()), None)
    if not white:
        white = next((d for d in dragon if d.get("group") == "Ruột trắng"), None)
    red = next((d for d in dragon if d.get("group") == "Ruột đỏ"), None)
    if white:
        parts.append(
            f"Về giá thanh long: thanh long ruột trắng {white['name'].lower()} khoảng {white['price_text'].replace('-', 'đến').replace('–', 'đến')} đồng một ký."
        )
    if red:
        parts.append(
            f"Thanh long ruột đỏ {red['name'].lower()} khoảng {red['price_text'].replace('-', 'đến').replace('–', 'đến')} đồng một ký."
        )

    # Rice highlight
    paddy_items = [r for r in rice if r.get("group") == "Lúa tươi tại ruộng"][:3]
    if paddy_items:
        desc = "; ".join(
            f"{p['name']} {p['price_text'].replace('-', 'đến').replace('–', 'đến')} đồng"
            for p in paddy_items
        )
        parts.append(f"Về giá lúa gạo đồng bằng sông Cửu Long: {desc} một ký.")
    vfa_exp = next((r for r in rice if "5% tấm" in r.get("name", "") and r.get("unit") == "USD/tấn"), None)
    if vfa_exp:
        parts.append(
            f"Giá gạo xuất khẩu Việt Nam năm phần trăm tấm ở mức {vfa_exp['price_text'].replace('–', 'đến')} đô la Mỹ một tấn."
        )

    parts.append("Bản tin xin tạm dừng tại đây. Chúc gia đình một ngày nhiều sức khỏe và bình an.")
    return " ".join(parts)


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
        ("dragon_fruit", "bgns_dragon", fetch_bgns_dragon, dragon_items),
        ("rice", "vnb_rice", fetch_vnb_rice, rice_items),
        ("rice", "vfa_rice", fetch_vfa_rice, rice_items),
        ("rice", "bgns_rice", fetch_bgns_rice, rice_items),
    ]

    for idx, (cat_key, sid, fn, bucket) in enumerate(jobs):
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

    # Sort gold: SJC first inside each source already; keep order
    bulletin_text = build_bulletin(now, gold_items, dragon_items, rice_items)

    payload = {
        "updated_at": now.isoformat(timespec="seconds"),
        "updated_display": now.strftime("%H:%M · %d/%m/%Y"),
        "date": now.strftime("%Y-%m-%d"),
        "total_items": len(gold_items) + len(dragon_items) + len(rice_items),
        "bulletin_text": bulletin_text,
        "audio_url": "./audio/bulletin.mp3",
        "sources": sources_meta,
        "categories": {
            "gold": {
                "title": "Giá vàng",
                "unit_note": "Quy đổi chuẩn đ/lượng (riêng thế giới USD/oz)",
                "items": gold_items,
            },
            "dragon_fruit": {
                "title": "Giá thanh long",
                "unit_note": "Tham khảo tại vựa / vùng trồng (đ/kg)",
                "items": dragon_items,
            },
            "rice": {
                "title": "Giá gạo & lúa gạo",
                "unit_note": "Nội địa ĐBSCL (đ/kg) & xuất khẩu (USD/tấn)",
                "items": rice_items,
            },
        },
    }

    DATA_PATH.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Saved {DATA_PATH} ({payload['total_items']} items)")


if __name__ == "__main__":
    main()
