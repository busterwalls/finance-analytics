"""
Личный финансовый калькулятор — графическая версия (Tkinter)
------------------------------------------------------------
Запуск:  python finance_gui.py
Нужно:   Python 3 (tkinter входит в стандартную установку на Windows/macOS),
         matplotlib для гистограммы:  pip install matplotlib

Данные вводятся во вкладках и сохраняются в finance_data.json рядом с программой.
Суммы доходов и расходов — в месяц. Числа можно вводить с пробелами: 12 000 000
"""

import csv
import json
import math
import os
import queue
import random
import re
import statistics
import threading
import time
import tkinter as tk
import webbrowser
from urllib.parse import quote
from tkinter import ttk, messagebox

try:
    import matplotlib
    matplotlib.use("TkAgg")
    from matplotlib.figure import Figure
    from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg
    HAS_MPL = True
except ImportError:
    HAS_MPL = False

DATA_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "finance_data.json")

EMPTY = {
    "currency": "сум",
    "salary": 0, "pension": 0, "tax_on_invest": 0,
    "extra_income": [],   # {name, amount}
    "deposits": [],       # {name, amount, rate}
    "bonds": [],          # {name, amount, coupon}
    "stocks": [],         # {name, amount, dividend, growth}
    "expenses": [],       # {name, amount}
    "flat": {"price": 0, "saved": 0, "use_investments": True,
             "price_growth": 0, "savings_rate": 0},
    "businesses": [],     # {name, start, revenue, cogs, fixed, hours}
    "olx": {"category": "Квартиры — продажа", "city": "tashkent", "query": "",
            "url": "", "pages": 2, "usd_rate": 12500, "show_browser": False},
    "ideas": {"city": "tashkent", "pages": 2, "max_niches": 15, "own": ""},
}

# ============================ РАСЧЁТЫ ============================

def num(s):
    """'12 000 000' / '12,5' -> число. Пустая строка -> 0."""
    s = str(s).strip().replace(" ", "").replace(" ", "").replace(",", ".")
    if s == "":
        return 0
    v = float(s)
    return int(v) if v.is_integer() else v


def fmt(x, cur=""):
    s = f"{x:,.0f}".replace(",", " ")
    return f"{s} {cur}".strip()


def total(lst):
    return sum(i["amount"] for i in lst)


def invest_income(d):
    k = 1 - d["tax_on_invest"] / 100
    rows = []
    for x in d["deposits"]:
        rows.append((x["name"], x["amount"] * x["rate"] / 1200 * k))
    for x in d["bonds"]:
        rows.append((x["name"], x["amount"] * x["coupon"] / 1200 * k))
    for x in d["stocks"]:
        rows.append((x["name"] + " (дивиденды)", x["amount"] * x["dividend"] / 1200 * k))
    return rows


def capital(d):
    return total(d["deposits"]) + total(d["bonds"]) + total(d["stocks"])


def flat_plan(f, monthly, start):
    if f["price"] <= 0:
        return None, 0
    r, g = f["savings_rate"] / 1200, f["price_growth"] / 1200
    saved, price = start, f["price"]
    if saved >= price:
        return 0, price
    for m in range(1, 12 * 50 + 1):
        saved = saved * (1 + r) + monthly
        price *= 1 + g
        if saved >= price:
            return m, price
    return None, price


def business_model(b, free_cap):
    profit = b["revenue"] * (1 - b["cogs"] / 100) - b["fixed"]
    margin = profit / b["revenue"] * 100 if b["revenue"] else 0
    payback = b["start"] / profit if profit > 0 else math.inf
    per_hour = profit / (b["hours"] * 4.33) if b["hours"] else 0
    return {**b, "profit": profit, "margin": margin, "payback": payback,
            "per_hour": per_hour, "affordable": b["start"] <= free_cap}


def summary(d):
    passive_rows = invest_income(d)
    passive = sum(v for _, v in passive_rows)
    income = d["salary"] + d["pension"] + total(d["extra_income"]) + passive
    exp = total(d["expenses"])
    return passive_rows, passive, income, exp, income - exp


def advice(d, income, exp, delta, passive):
    c = d["currency"]
    tips = []
    if exp:
        top = max(d["expenses"], key=lambda x: x["amount"])
        tips.append(f"Крупнейшая статья — «{top['name']}» ({top['amount']/exp*100:.0f}%). "
                    f"Минус 15% по ней = +{fmt(top['amount']*0.15, c)} в месяц.")
        flex = ("кафе", "доставк", "развлеч", "подпис", "такси", "одежд", "ресторан")
        for x in d["expenses"]:
            s = x["amount"] / exp * 100
            if any(w in x["name"].lower() for w in flex) and s > 8:
                tips.append(f"«{x['name']}» = {s:.0f}% — гибкая статья, норма до 5–8%.")
        if any("кредит" in x["name"].lower() for x in d["expenses"]):
            tips.append("Гасите досрочно самые дорогие кредиты — их ставка выше ставки вклада.")
    if income:
        m = delta / income * 100
        if delta < 0:
            tips.append("Расходы больше доходов! Сначала сократите расходы, потом инвестируйте.")
        elif m < 20:
            tips.append(f"Маржа {m:.0f}% ниже рекомендуемых 20%.")
        if passive / income < 0.1:
            tips.append("Пассивный доход < 10% — направляйте часть дельты в облигации/вклады.")
    rates = [x["rate"] for x in d["deposits"]] + [d["flat"]["savings_rate"]]
    best = max(rates) if rates else 0
    for x in d["deposits"]:
        if x["rate"] < best:
            tips.append(f"{x['name']}: ставка {x['rate']}% ниже лучшей ({best}%) — переложите.")
    if exp and capital(d) < exp * 3:
        tips.append("Подушка меньше 3 месяцев расходов — сначала соберите её на вкладе.")
    tips += [
        "",
        "Как растить доп. доход:",
        " • монетизировать навык (фриланс, консультации, репетиторство) — почти без вложений;",
        " • поднять ЗП: курсы/сертификат + переговоры или смена работы;",
        " • сдавать неиспользуемое (комната, гараж, авто, инструмент);",
        " • реинвестировать купоны и дивиденды — сложный процент;",
        " • малый бизнес с окупаемостью < 12 мес в пределах свободного капитала.",
    ]
    return tips


def build_report(d):
    c = d["currency"]
    passive_rows, passive, income, exp, delta = summary(d)
    cap = capital(d)
    L = []
    w = 30
    L.append("ДОХОДЫ (в месяц)")
    L.append(f"  {'Зарплата':<{w}}{fmt(d['salary'], c):>20}")
    L.append(f"  {'Пенсия':<{w}}{fmt(d['pension'], c):>20}")
    for x in d["extra_income"]:
        L.append(f"  {x['name'][:w-1]:<{w}}{fmt(x['amount'], c):>20}")
    for n, v in passive_rows:
        L.append(f"  {n[:w-1]:<{w}}{fmt(v, c):>20}")
    L.append(f"  {'ИТОГО доходов':<{w}}{fmt(income, c):>20}")
    if income:
        L.append(f"  {'из них пассивные':<{w}}{fmt(passive, c):>20}  ({passive/income*100:.1f}%)")

    L.append("\nРАСХОДЫ (в месяц)")
    for x in sorted(d["expenses"], key=lambda x: -x["amount"]):
        L.append(f"  {x['name'][:w-1]:<{w}}{fmt(x['amount'], c):>20}  {x['amount']/exp*100:5.1f}%")
    L.append(f"  {'ИТОГО расходов':<{w}}{fmt(exp, c):>20}")

    L.append("\nИТОГ")
    L.append(f"  Дельта (доход − расход):  {fmt(delta, c)} в мес / {fmt(delta*12, c)} в год")
    L.append(f"  Маржа (норма сбережений): {delta/income*100 if income else 0:.1f}%")
    growth = sum(s["amount"] * s["growth"] / 100 for s in d["stocks"])
    L.append(f"  Капитал в инвестициях:    {fmt(cap, c)}")
    L.append(f"  Ожидаемый рост акций:     {fmt(growth, c)} в год")
    if exp:
        L.append(f"  Подушка безопасности:     {cap/exp:.1f} мес. расходов")

    f = d["flat"]
    if f["price"] > 0:
        start = f["saved"] + (cap if f["use_investments"] else 0)
        monthly = delta - passive if f["use_investments"] else delta
        L.append("\nКВАРТИРА")
        L.append(f"  Стоимость сейчас:   {fmt(f['price'], c)}")
        L.append(f"  Уже накоплено:      {fmt(start, c)} ({start/f['price']*100:.1f}%)")
        L.append(f"  Осталось накопить:  {fmt(max(f['price'] - start, 0), c)}")
        m, price = flat_plan(f, monthly, start)
        if m == 0:
            L.append("  ✔ Денег уже хватает!")
        elif m:
            L.append(f"  Срок: {m} мес (~{m/12:.1f} лет), цена к тому моменту ≈ {fmt(price, c)}")
        else:
            L.append("  При текущей дельте не накопить за 50 лет.")
        for add in (income * 0.1, income * 0.2):
            if add > 0:
                m2, _ = flat_plan(f, monthly + add, start)
                if m2:
                    L.append(f"  Откладывать ещё {fmt(add, c)}: {m2} мес (~{m2/12:.1f} лет)")

    if d["businesses"]:
        free = max(cap - exp * 6, 0)
        L.append(f"\nБИЗНЕС-МОДЕЛИ (свободно после подушки 6 мес: {fmt(free, c)})")
        L.append(f"  {'Идея':<22}{'Старт,млн':>10}{'Приб,млн':>10}{'Маржа':>7}{'Окуп.':>8}{'За час':>12} Хватает")
        models = sorted((business_model(b, free) for b in d["businesses"]),
                        key=lambda x: x["payback"])
        for m in models:
            pb = f"{m['payback']:.1f}м" if m["payback"] != math.inf else "убыток"
            L.append(f"  {m['name'][:21]:<22}{m['start']/1e6:>10.1f}{m['profit']/1e6:>10.1f}"
                     f"{m['margin']:>6.0f}%{pb:>8}{fmt(m['per_hour']):>12} "
                     f"{'да' if m['affordable'] else 'нет'}")
        ok = [m for m in models if m["affordable"] and m["profit"] > 0]
        if ok:
            L.append(f"  → Лучший вариант: «{ok[0]['name']}», окупаемость "
                     f"{ok[0]['payback']:.1f} мес, +{fmt(ok[0]['profit'], c)} в месяц")
        else:
            L.append("  → Пока ни одна идея не по карману или не прибыльна.")

    L.append("\nКАК УВЕЛИЧИТЬ ДОП. ДОХОД И ДЕЛЬТУ")
    L += ["  " + t for t in advice(d, income, exp, delta, passive)]
    return "\n".join(L)


def load_data():
    d = json.loads(json.dumps(EMPTY))
    if os.path.exists(DATA_FILE):
        with open(DATA_FILE, encoding="utf-8") as fh:
            saved = json.load(fh)
        for k in d:
            if k in saved:
                d[k] = saved[k]
        # совместимость со старой консольной версией (словари -> списки)
        for k in ("extra_income", "expenses"):
            if isinstance(d[k], dict):
                d[k] = [{"name": n, "amount": a} for n, a in d[k].items()]
        d["flat"] = {**EMPTY["flat"], **d["flat"]}
        d["olx"] = {**EMPTY["olx"], **d["olx"]}
        d["ideas"] = {**EMPTY["ideas"], **d["ideas"]}
    return d

# ============================ ИНТЕРФЕЙС ============================

class TableEditor(ttk.Frame):
    """Таблица + поля ввода + кнопки Добавить/Изменить/Удалить."""

    def __init__(self, parent, title, fields, rows, on_change=None):
        super().__init__(parent, padding=6)
        self.fields, self.rows, self.on_change = fields, rows, on_change
        ttk.Label(self, text=title, font=("Segoe UI", 11, "bold")).pack(anchor="w")

        box = ttk.Frame(self)
        box.pack(fill="both", expand=True, pady=4)
        cols = [k for k, _, _ in fields]
        self.tree = ttk.Treeview(box, columns=cols, show="headings", height=7)
        for k, label, t in fields:
            self.tree.heading(k, text=label)
            self.tree.column(k, width=180 if t == "str" else 130,
                             anchor="w" if t == "str" else "e")
        sb = ttk.Scrollbar(box, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=sb.set)
        self.tree.pack(side="left", fill="both", expand=True)
        sb.pack(side="right", fill="y")
        self.tree.bind("<<TreeviewSelect>>", self._on_select)

        form = ttk.Frame(self)
        form.pack(fill="x")
        self.vars = {}
        for i, (k, label, _) in enumerate(fields):
            ttk.Label(form, text=label).grid(row=0, column=i, sticky="w", padx=3)
            v = tk.StringVar()
            e = ttk.Entry(form, textvariable=v, width=22 if i == 0 else 14)
            e.grid(row=1, column=i, padx=3, sticky="we")
            e.bind("<Return>", lambda _e: self.add())
            self.vars[k] = v

        btns = ttk.Frame(self)
        btns.pack(fill="x", pady=4)
        ttk.Button(btns, text="➕ Добавить", command=self.add).pack(side="left", padx=2)
        ttk.Button(btns, text="✏ Изменить", command=self.update).pack(side="left", padx=2)
        ttk.Button(btns, text="🗑 Удалить", command=self.delete).pack(side="left", padx=2)
        ttk.Button(btns, text="Очистить поля", command=self.clear).pack(side="left", padx=2)
        self.total_lbl = ttk.Label(btns, text="")
        self.total_lbl.pack(side="right")
        self.refresh()

    def set_rows(self, rows):
        self.rows = rows
        self.refresh()

    def refresh(self):
        self.tree.delete(*self.tree.get_children())
        for i, r in enumerate(self.rows):
            vals = [r[k] if t == "str" else fmt(r[k]) if abs(r[k]) >= 1000 else r[k]
                    for k, _, t in self.fields]
            self.tree.insert("", "end", iid=str(i), values=vals)
        if any(k == "amount" for k, _, _ in self.fields):
            self.total_lbl.config(text=f"Итого: {fmt(total(self.rows))}")
        if self.on_change:
            self.on_change()

    def _read(self):
        item = {}
        for k, label, t in self.fields:
            s = self.vars[k].get().strip()
            if t == "str":
                if not s:
                    raise ValueError(f"Заполните поле «{label}»")
                item[k] = s
            else:
                try:
                    item[k] = num(s)
                except ValueError:
                    raise ValueError(f"«{label}» должно быть числом")
        return item

    def _selected(self):
        sel = self.tree.selection()
        return int(sel[0]) if sel else None

    def _on_select(self, _e):
        i = self._selected()
        if i is None:
            return
        for k, _, t in self.fields:
            v = self.rows[i][k]
            self.vars[k].set(v if t == "str" else fmt(v) if abs(v) >= 1000 else v)

    def add(self):
        try:
            self.rows.append(self._read())
        except ValueError as e:
            messagebox.showwarning("Ошибка ввода", str(e))
            return
        self.clear()
        self.refresh()

    def update(self):
        i = self._selected()
        if i is None:
            messagebox.showinfo("Изменить", "Выберите строку в таблице.")
            return
        try:
            self.rows[i] = self._read()
        except ValueError as e:
            messagebox.showwarning("Ошибка ввода", str(e))
            return
        self.refresh()

    def delete(self):
        i = self._selected()
        if i is not None and messagebox.askyesno("Удалить", f"Удалить «{self.rows[i]['name']}»?"):
            self.rows.pop(i)
            self.clear()
            self.refresh()

    def clear(self):
        for v in self.vars.values():
            v.set("")


# ============================ OLX (Playwright) ============================

OLX_BASE = "https://www.olx.uz"
OLX_CATEGORIES = {
    "Квартиры — продажа": "/nedvizhimost/kvartiry/prodazha/",
    "Квартиры — аренда": "/nedvizhimost/kvartiry/arenda-dolgosrochnaya/",
    "Дома — продажа": "/nedvizhimost/doma/prodazha/",
    "Коммерческая недвижимость": "/nedvizhimost/kommercheskie-pomeshcheniya/",
    "Поиск по всем категориям": "/",
    "Своя ссылка (вставьте URL)": None,
}

# Извлечение карточек объявлений со страницы выдачи (несколько вариантов селекторов,
# т.к. OLX периодически меняет вёрстку).
OLX_JS = """
() => {
  let cards = [...document.querySelectorAll('[data-cy="l-card"], [data-testid="l-card"]')];
  if (!cards.length) {
    cards = [...document.querySelectorAll('a[href*="/obyavlenie/"]')]
      .map(a => a.closest('div') || a);
  }
  return cards.map(c => {
    const a = c.matches && c.matches('a[href]') ? c
            : c.querySelector('a[href*="/obyavlenie/"], a[href*="/d/"], a[href]');
    const t = c.querySelector('[data-cy="ad-card-title"] h4, [data-cy="ad-card-title"] h6, h4, h6, h3');
    const p = c.querySelector('[data-testid="ad-price"]');
    const l = c.querySelector('[data-testid="location-date"]');
    return {
      title: t ? t.innerText.trim() : '',
      price: p ? p.innerText.trim() : '',
      loc:   l ? l.innerText.trim() : '',
      href:  a ? a.href : '',
      text:  c.innerText || ''
    };
  });
}
"""


def olx_url(category, city, query, custom, page):
    if OLX_CATEGORIES.get(category) is None:          # своя ссылка
        url = custom.strip()
        if not url.startswith("http"):
            raise ValueError("Вставьте полную ссылку OLX (https://www.olx.uz/...)")
    else:
        path = OLX_CATEGORIES[category]
        if city.strip():
            path += city.strip().strip("/") + "/"
        if query.strip():
            path += "q-" + quote(re.sub(r"\s+", "-", query.strip().lower())) + "/"
        url = OLX_BASE + path
    if page > 1:
        url = re.sub(r"([?&])page=\d+&?", r"\1", url).rstrip("?&")
        url += ("&" if "?" in url else "?") + f"page={page}"
    return url


def parse_price(text, usd_rate):
    """'650 000 000 сум' / '55 000 у.е.' / '$ 55 000' -> (цена в сумах, 'USD'|'UZS'|None)."""
    if not text:
        return None, None
    first = text.split("\n")[0]
    m = re.search(r"\d[\d\s  ]*(?:[.,]\d+)?", first)
    if not m:
        return None, None
    value = float(re.sub(r"[\s  ]", "", m.group()).replace(",", "."))
    low = first.lower()
    if any(x in low for x in ("у.е", "y.e", "$", "usd", "долл")):
        return value * usd_rate, "USD"
    return value, "UZS"


def parse_area(text):
    m = re.search(r"(\d+(?:[.,]\d+)?)\s*(?:м²|м2|кв\.?\s*м|m²)", text or "", re.I)
    return float(m.group(1).replace(",", ".")) if m else None


def scrape_olx(urls, usd_rate, headless, progress):
    """Открывает страницы выдачи через Playwright и возвращает список объявлений."""
    from playwright.sync_api import sync_playwright, TimeoutError as PWTimeout

    rows, seen = [], set()
    with sync_playwright() as pw:
        browser = pw.chromium.launch(headless=headless)
        ctx = browser.new_context(
            locale="ru-RU",
            viewport={"width": 1366, "height": 900},
            user_agent=("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                        "(KHTML, like Gecko) Chrome/131.0 Safari/537.36"))
        page = ctx.new_page()
        for i, url in enumerate(urls, 1):
            progress(f"Страница {i}/{len(urls)}: {url}")
            page.goto(url, wait_until="domcontentloaded", timeout=45000)
            # баннер cookies — закрываем, если есть
            for sel in ('[data-testid="dismiss-cookies-banner"]', 'button:has-text("Принять")',
                        'button:has-text("Qabul qilish")'):
                try:
                    page.click(sel, timeout=1500)
                    break
                except Exception:
                    pass
            try:
                page.wait_for_selector('[data-cy="l-card"], [data-testid="l-card"], '
                                       'a[href*="/obyavlenie/"]', timeout=20000)
            except PWTimeout:
                progress(f"На странице {i} объявлений не найдено — дальше не идём.")
                break
            # прокрутка, чтобы подгрузились все карточки
            for _ in range(6):
                page.mouse.wheel(0, 2500)
                page.wait_for_timeout(400)
            found = 0
            for c in page.evaluate(OLX_JS):
                href = c["href"].split("?")[0].split("#")[0]
                if not href or href in seen:
                    continue
                seen.add(href)
                price, cur = parse_price(c["price"], usd_rate)
                area = parse_area(c["text"])
                title = c["title"] or c["text"].split("\n")[0][:80]
                rows.append({
                    "title": title, "price": price, "currency": cur,
                    "price_raw": c["price"].split("\n")[0],
                    "area": area,
                    "per_m2": price / area if price and area else None,
                    "loc": c["loc"].replace("\n", " "), "url": href,
                })
                found += 1
            progress(f"Страница {i}: найдено {found} объявлений (всего {len(rows)})")
            if found == 0:
                break
            if i < len(urls):
                time.sleep(random.uniform(1.5, 3.5))   # не перегружаем сайт
        browser.close()
    return rows


class OlxTab(ttk.Frame):
    """Вкладка: загрузка объявлений с OLX и перенос цены в расчёты."""

    def __init__(self, parent, app):
        super().__init__(parent, padding=6)
        self.app, self.rows, self.q = app, [], queue.Queue()
        o = app.d["olx"]

        f = ttk.LabelFrame(self, text="Параметры поиска", padding=6)
        f.pack(fill="x")
        self.v_cat = tk.StringVar(value=o["category"])
        self.v_city = tk.StringVar(value=o["city"])
        self.v_query = tk.StringVar(value=o["query"])
        self.v_url = tk.StringVar(value=o["url"])
        self.v_pages = tk.StringVar(value=str(o["pages"]))
        self.v_rate = tk.StringVar(value=fmt(o["usd_rate"]))
        self.v_show = tk.BooleanVar(value=o["show_browser"])

        ttk.Label(f, text="Категория").grid(row=0, column=0, sticky="w")
        ttk.Combobox(f, textvariable=self.v_cat, values=list(OLX_CATEGORIES), width=30,
                     state="readonly").grid(row=1, column=0, padx=3)
        ttk.Label(f, text="Город (латиницей, напр. tashkent, samarkand)").grid(row=0, column=1, sticky="w")
        ttk.Entry(f, textvariable=self.v_city, width=22).grid(row=1, column=1, padx=3, sticky="w")
        ttk.Label(f, text="Запрос (напр. 2 комнатная, Чиланзар)").grid(row=0, column=2, sticky="w")
        ttk.Entry(f, textvariable=self.v_query, width=28).grid(row=1, column=2, padx=3)
        ttk.Label(f, text="Страниц").grid(row=0, column=3, sticky="w")
        ttk.Spinbox(f, from_=1, to=10, textvariable=self.v_pages, width=5).grid(row=1, column=3, padx=3)
        ttk.Label(f, text="Курс $ → сум").grid(row=0, column=4, sticky="w")
        ttk.Entry(f, textvariable=self.v_rate, width=12).grid(row=1, column=4, padx=3)
        ttk.Label(f, text="Своя ссылка OLX (для категории «Своя ссылка»)").grid(
            row=2, column=0, columnspan=3, sticky="w", pady=(6, 0))
        ttk.Entry(f, textvariable=self.v_url, width=90).grid(row=3, column=0, columnspan=3,
                                                             sticky="we", padx=3)
        ttk.Checkbutton(f, text="Показывать браузер", variable=self.v_show).grid(row=3, column=3,
                                                                                 columnspan=2, sticky="w")
        self.btn = ttk.Button(f, text="🔎 Загрузить с OLX", command=self.start)
        self.btn.grid(row=1, column=5, padx=8)

        self.prog = ttk.Label(self, text="Курс $ проверьте сами — цены в у.е. пересчитываются по нему.",
                              foreground="#555")
        self.prog.pack(anchor="w", pady=4)

        box = ttk.Frame(self)
        box.pack(fill="both", expand=True)
        cols = [("title", "Объявление", 330, "w"), ("price", "Цена, сум", 130, "e"),
                ("raw", "Цена на сайте", 120, "e"), ("area", "м²", 55, "e"),
                ("m2", "Цена за м²", 110, "e"), ("loc", "Место / дата", 230, "w")]
        self.tree = ttk.Treeview(box, columns=[c[0] for c in cols], show="headings", height=12)
        for k, label, w, a in cols:
            self.tree.heading(k, text=label, command=lambda k=k: self.sort(k))
            self.tree.column(k, width=w, anchor=a)
        sb = ttk.Scrollbar(box, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=sb.set)
        self.tree.pack(side="left", fill="both", expand=True)
        sb.pack(side="right", fill="y")
        self.tree.bind("<Double-1>", self.open_link)

        self.stats = ttk.Label(self, text="", font=("Segoe UI", 10, "bold"))
        self.stats.pack(anchor="w", pady=4)

        b = ttk.Frame(self)
        b.pack(fill="x")
        ttk.Button(b, text="🏠 Медиану → стоимость квартиры",
                   command=lambda: self.to_flat(median=True)).pack(side="left", padx=2)
        ttk.Button(b, text="🏠 Выбранное → стоимость квартиры",
                   command=lambda: self.to_flat(median=False)).pack(side="left", padx=2)
        ttk.Button(b, text="💸 Медиану → расходы «Аренда (OLX)»",
                   command=self.to_rent).pack(side="left", padx=2)
        ttk.Button(b, text="Сохранить в CSV", command=self.to_csv).pack(side="left", padx=2)
        ttk.Label(b, text="Двойной щелчок — открыть объявление", foreground="#555").pack(side="right")

    # ----- настройки -----
    def store_settings(self):
        o = self.app.d["olx"]
        o.update(category=self.v_cat.get(), city=self.v_city.get(), query=self.v_query.get(),
                 url=self.v_url.get(), show_browser=self.v_show.get())
        try:
            o["pages"] = max(1, min(10, int(num(self.v_pages.get()))))
            o["usd_rate"] = num(self.v_rate.get()) or o["usd_rate"]
        except ValueError:
            pass

    # ----- загрузка в фоне -----
    def start(self):
        try:
            import playwright  # noqa: F401
        except ImportError:
            messagebox.showerror("Нет Playwright",
                                 "Установите Playwright:\n\npip install playwright\nplaywright install chromium")
            return
        self.store_settings()
        o = self.app.d["olx"]
        try:
            urls = [olx_url(o["category"], o["city"], o["query"], o["url"], p)
                    for p in range(1, o["pages"] + 1)]
        except ValueError as e:
            messagebox.showwarning("OLX", str(e))
            return
        self.btn.config(state="disabled")
        self.prog.config(text="Запуск браузера…", foreground="#555")
        args = (urls, o["usd_rate"], not o["show_browser"])
        threading.Thread(target=self._worker, args=args, daemon=True).start()
        self.after(200, self._poll)

    def _worker(self, urls, rate, headless):
        try:
            rows = scrape_olx(urls, rate, headless, lambda m: self.q.put(("progress", m)))
            self.q.put(("done", rows))
        except Exception as e:
            msg = str(e)
            if "Executable doesn't exist" in msg:
                msg = "Не установлен браузер. Выполните в терминале:\nplaywright install chromium"
            self.q.put(("error", msg))

    def _poll(self):
        try:
            while True:
                kind, val = self.q.get_nowait()
                if kind == "progress":
                    self.prog.config(text=val)
                elif kind == "done":
                    self.rows = val
                    self.fill()
                    self.btn.config(state="normal")
                    self.prog.config(text=f"Готово: {len(val)} объявлений.", foreground="#1f6f43")
                    if not val:
                        messagebox.showinfo("OLX", "Объявления не найдены. Попробуйте другой запрос, "
                                                   "включите «Показывать браузер» или вставьте свою ссылку.")
                    return
                elif kind == "error":
                    self.btn.config(state="normal")
                    self.prog.config(text="Ошибка загрузки", foreground="#c0392b")
                    messagebox.showerror("OLX", val[:800])
                    return
        except queue.Empty:
            pass
        self.after(200, self._poll)

    # ----- таблица и статистика -----
    def fill(self):
        self.tree.delete(*self.tree.get_children())
        for i, r in enumerate(self.rows):
            self.tree.insert("", "end", iid=str(i), values=(
                r["title"], fmt(r["price"]) if r["price"] else "—", r["price_raw"] or "—",
                f"{r['area']:g}" if r["area"] else "", fmt(r["per_m2"]) if r["per_m2"] else "",
                r["loc"]))
        prices = [r["price"] for r in self.rows if r["price"]]
        m2 = [r["per_m2"] for r in self.rows if r["per_m2"]]
        if prices:
            c = self.app.d["currency"]
            t = (f"Объявлений с ценой: {len(prices)}   мин {fmt(min(prices), c)}   "
                 f"медиана {fmt(statistics.median(prices), c)}   средняя {fmt(statistics.mean(prices), c)}   "
                 f"макс {fmt(max(prices), c)}")
            if m2:
                t += f"   |   медиана за м²: {fmt(statistics.median(m2), c)}"
            self.stats.config(text=t)
        else:
            self.stats.config(text="Нет объявлений с ценой.")

    def sort(self, key):
        field = {"title": "title", "price": "price", "raw": "price", "area": "area",
                 "m2": "per_m2", "loc": "loc"}[key]
        rev = getattr(self, "_rev", False)
        self.rows.sort(key=lambda r: (r[field] is None, r[field] or 0) if field not in ("title", "loc")
                       else r[field], reverse=rev)
        self._rev = not rev
        self.fill()

    def _median(self):
        prices = [r["price"] for r in self.rows if r["price"]]
        if not prices:
            messagebox.showinfo("OLX", "Сначала загрузите объявления.")
            return None
        return statistics.median(prices)

    def to_flat(self, median):
        if median:
            v = self._median()
        else:
            sel = self.tree.selection()
            if not sel:
                messagebox.showinfo("OLX", "Выберите объявление в таблице.")
                return
            v = self.rows[int(sel[0])]["price"]
        if not v:
            return
        self.app.v_fprice.set(fmt(v))
        self.app.nb.select(self.app.flat_lbl.master)
        self.app.calculate()
        self.app.nb.select(self.app.flat_lbl.master)

    def to_rent(self):
        v = self._median()
        if not v:
            return
        exp = self.app.d["expenses"]
        for x in exp:
            if x["name"] == "Аренда (OLX)":
                x["amount"] = round(v)
                break
        else:
            exp.append({"name": "Аренда (OLX)", "amount": round(v)})
        self.app.t_exp.refresh()
        messagebox.showinfo("OLX", f"В расходы добавлено «Аренда (OLX)»: {fmt(v)} в месяц.")

    def open_link(self, _e):
        sel = self.tree.selection()
        if sel:
            webbrowser.open(self.rows[int(sel[0])]["url"])

    def to_csv(self):
        if not self.rows:
            return
        path = os.path.join(os.path.dirname(DATA_FILE), "olx_results.csv")
        with open(path, "w", newline="", encoding="utf-8-sig") as fh:
            w = csv.DictWriter(fh, fieldnames=list(self.rows[0]), delimiter=";")
            w.writeheader()
            w.writerows(self.rows)
        self.prog.config(text=f"Сохранено: {path}", foreground="#1f6f43")


# ==================== ГЕНЕРАТОР БИЗНЕС-ИДЕЙ (анализ рынка OLX) ====================

DEMAND_WORDS = ["куплю", "ищу", "нужен", "нужна"]
STOP = set("""
куплю куплю, ищу нужен нужна нужно нужны срочно продам продаю продается продаётся
сдам сдаю сниму обмен дешево дорого цена цены сум долл новый новая новое новые
хороший хорошая хорошем состоянии состояние б/у бу недорого любой любую любые
тошкент ташкент tashkent toshkent самарканд бухара андижан наманган фергана
город городе район районе области область сегодня вчера мне для или все очень
есть нет без под над при где как что это тот эта который можно также только
olx объявление объявления звоните пишите телефон номер работа работу вакансия
sotaman sotiladi olaman kerak yangi arzon srochno
""".split())

# Шаблоны моделей по типу ниши: (ключевые слова, тип, старт. вложения, себест. %, пост. расх., часы/нед, продаж в мес)
NICHE_TEMPLATES = [
    (("ремонт", "мастер", "установ", "монтаж", "чистк", "уборк", "сантех", "электрик",
      "репетитор", "курс", "дизайн", "сайт", "smm", "перевод", "доставк", "грузчик", "няня"),
     "Услуга", 5_000_000, 15, 1_000_000, 25, 25),
    (("аренд", "прокат", "сдам"), "Прокат/аренда", 30_000_000, 10, 1_000_000, 8, 20),
    (("контейнер", "оборудование", "станок", "печь", "холодильник", "витрин"),
     "Перепродажа оборудования", 40_000_000, 75, 2_000_000, 15, 6),
]
DEFAULT_TEMPLATE = ("Товар (поставка/перепродажа)", 15_000_000, 70, 1_500_000, 15)

COUNT_JS = r"""
() => {
  const t = document.body ? document.body.innerText : '';
  if (/не нашли|ничего не найдено|hech narsa topilmadi/i.test(t)) return 0;
  const m = t.match(/(?:нашли|найдено|Найдено)\s+([\d\s ]+?)\s*объявлен/i)
         || t.match(/([\d\s ]+)\s*ta\s+e.lon/i);
  if (m) return parseInt(m[1].replace(/[\s ]/g, ''), 10);
  return -1;
}
"""


def tokens(title):
    words = re.findall(r"[a-zа-яёўқғҳ0-9]+", title.lower())
    return [w for w in words if len(w) >= 4 and w not in STOP and not w.isdigit()]


def pick_template(term):
    for keys, kind, start, cogs, fixed, hours, sales in NICHE_TEMPLATES:
        if any(k in term for k in keys):
            return kind, start, cogs, fixed, hours, sales
    return DEFAULT_TEMPLATE + (None,)


class OlxSession:
    """Один браузер Playwright на весь анализ."""

    def __init__(self, headless, progress):
        from playwright.sync_api import sync_playwright
        self.progress = progress
        self._pw = sync_playwright().start()
        self.browser = self._pw.chromium.launch(headless=headless)
        ctx = self.browser.new_context(
            locale="ru-RU", viewport={"width": 1366, "height": 900},
            user_agent=("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                        "(KHTML, like Gecko) Chrome/131.0 Safari/537.36"))
        self.page = ctx.new_page()
        self.first = True

    def load(self, url):
        """Возвращает (кол-во объявлений или -1, список карточек)."""
        if not self.first:
            time.sleep(random.uniform(1.2, 2.8))
        self.first = False
        self.page.goto(url, wait_until="domcontentloaded", timeout=45000)
        for sel in ('[data-testid="dismiss-cookies-banner"]', 'button:has-text("Принять")'):
            try:
                self.page.click(sel, timeout=1000)
                break
            except Exception:
                pass
        try:
            self.page.wait_for_selector('[data-cy="l-card"], [data-testid="l-card"], '
                                        'a[href*="/obyavlenie/"]', timeout=12000)
        except Exception:
            pass
        for _ in range(3):
            self.page.mouse.wheel(0, 2500)
            self.page.wait_for_timeout(300)
        count = self.page.evaluate(COUNT_JS)
        cards = self.page.evaluate(OLX_JS) if count != 0 else []
        return count, cards

    def close(self):
        try:
            self.browser.close()
            self._pw.stop()
        except Exception:
            pass


def discover_niches(sess, city, pages, top_n, own):
    """Собирает объявления «куплю/ищу/нужен» и находит самые частые запросы."""
    from collections import Counter
    freq, bigr = Counter(), Counter()
    for word in DEMAND_WORDS:
        for p in range(1, pages + 1):
            url = olx_url("Поиск по всем категориям", city, word, "", p)
            sess.progress(f"Ищу спрос: «{word}», стр. {p}")
            _, cards = sess.load(url)
            for c in cards:
                t = tokens(c["title"] or c["text"].split("\n")[0])
                freq.update(set(t))
                bigr.update({f"{a} {b}" for a, b in zip(t, t[1:])})
            if not cards:
                break
    terms = []
    for w, n in bigr.most_common(top_n * 3):
        if n < 2 or len(terms) >= top_n:
            break
        if not set(w.split()) & {x for t in terms for x in t.split()}:   # без дублей
            terms.append(w)
    for w, _ in freq.most_common(top_n * 2):
        if len(terms) >= top_n:
            break
        if not any(w in t.split() for t in terms):
            terms.append(w)
    owns = [x.strip().lower() for x in own.split(",") if x.strip()]
    return owns + [t for t in terms if t not in owns][:max(top_n - len(owns), 0)], freq


def analyze_niche(sess, term, city, usd_rate, freq_hint):
    sess.progress(f"Анализ ниши «{term}»: предложение")
    supply, cards = sess.load(olx_url("Поиск по всем категориям", city, term, "", 1))
    if supply < 0:
        supply = len(cards)
    prices = [parse_price(c["price"], usd_rate)[0] for c in cards]
    prices = [x for x in prices if x and x > 1000]
    median = statistics.median(prices) if prices else 0
    sess.progress(f"Анализ ниши «{term}»: спрос")
    demand, dcards = sess.load(olx_url("Поиск по всем категориям", city, "куплю " + term, "", 1))
    if demand < 0:
        demand = len(dcards)
    demand = max(demand, freq_hint.get(term, 0))
    return {"term": term, "supply": supply, "demand": demand, "median": median,
            "n_prices": len(prices)}


def score_niche(n, free_capital):
    """Оценка 0–100 + готовая бизнес-модель и объяснение."""
    kind, start, cogs, fixed, hours, sales = pick_template(n["term"])
    ratio = (n["demand"] + 1) / (n["supply"] + 1)
    s_ratio = min(ratio / 0.3, 1) * 40                         # спрос к предложению
    s_comp = max(0, 1 - math.log10(n["supply"] + 1) / 4) * 25  # чем меньше конкурентов, тем лучше
    s_dem = min(math.log10(n["demand"] + 1) / 2.5, 1) * 20     # абсолютный спрос
    price = n["median"]
    if price <= 0:
        price = 300_000 if kind == "Услуга" else 1_000_000
    if kind.startswith("Товар") or kind.startswith("Перепродажа"):
        start = max(start, price * 8 + 3_000_000)              # закупка партии
    if sales is None:
        sales = int(min(max(n["demand"] / 3, 5), 40))
    revenue = price * sales
    profit = revenue * (1 - cogs / 100) - fixed
    payback = start / profit if profit > 0 else math.inf
    s_money = 0 if profit <= 0 else min(12 / payback, 1) * 15 if payback else 15
    score = round(s_ratio + s_comp + s_dem + s_money)
    why = [f"Ниша: «{n['term']}» → тип: {kind}",
           f"Спрос (объявления «куплю/ищу»): {n['demand']}",
           f"Предложение (объявления о продаже/услуге): {n['supply']}",
           f"Спрос/предложение: {ratio:.2f} " + ("— мало конкурентов на спрос ✔" if ratio > 0.2
                                                  else "— рынок насыщен" if ratio < 0.05 else ""),
           f"Медианная цена на OLX: {fmt(n['median']) if n['median'] else 'нет данных (взята оценка)'}"
           + (f" по {n['n_prices']} объявл." if n['n_prices'] else ""),
           "",
           "Модель (грубая оценка, отредактируйте во вкладке «Бизнес-идеи»):",
           f"  вложения {fmt(start)}, продаж/заказов в мес {sales}, выручка {fmt(revenue)}",
           f"  себестоимость {cogs}%, постоянные расходы {fmt(fixed)}, ваших часов в неделю {hours}",
           f"  прибыль {fmt(profit)} в мес, окупаемость "
           + (f"{payback:.1f} мес" if payback != math.inf else "нет"),
           f"  свободный капитал {fmt(free_capital)} → " + ("хватает ✔" if start <= free_capital
                                                             else "не хватает, нужен партнёр/кредит/накопления"),
           "",
           f"Оценка {score}/100 = спрос/предложение {s_ratio:.0f} + конкуренция {s_comp:.0f} "
           f"+ объём спроса {s_dem:.0f} + деньги {s_money:.0f}"]
    if score >= 60:
        why.append("→ Перспективная ниша: проверьте вручную 10–20 объявлений и цены поставщиков.")
    elif score >= 40:
        why.append("→ Средняя ниша: ищите отличие (доставка, гарантия, сервис, узкий сегмент).")
    else:
        why.append("→ Слабая ниша: высокая конкуренция или мало спроса.")
    return {**n, "kind": kind, "score": score, "ratio": ratio, "start": round(start),
            "revenue": round(revenue), "cogs": cogs, "fixed": fixed, "hours": hours,
            "profit": profit, "payback": payback, "why": "\n".join(why)}


class IdeasTab(ttk.Frame):
    def __init__(self, parent, app):
        super().__init__(parent, padding=6)
        self.app, self.res, self.q = app, [], queue.Queue()
        o = app.d["ideas"]
        ttk.Label(self, foreground="#555", wraplength=1150, justify="left", text=(
            "Программа сама ищет ниши: собирает объявления «куплю / ищу / нужен» на OLX, находит частые "
            "запросы, затем по каждому сравнивает спрос и число предложений, смотрит цены и строит "
            "бизнес-модель. Можно добавить свои ниши через запятую.")).pack(anchor="w")

        f = ttk.LabelFrame(self, text="Параметры", padding=6)
        f.pack(fill="x", pady=4)
        self.v_city = tk.StringVar(value=o["city"])
        self.v_pages = tk.StringVar(value=str(o["pages"]))
        self.v_max = tk.StringVar(value=str(o["max_niches"]))
        self.v_own = tk.StringVar(value=o["own"])
        self.v_show = tk.BooleanVar(value=False)
        for i, (lbl, var, w) in enumerate([("Город (латиницей)", self.v_city, 14),
                                           ("Страниц спроса", self.v_pages, 6),
                                           ("Сколько ниш проверить", self.v_max, 6)]):
            ttk.Label(f, text=lbl).grid(row=0, column=i, sticky="w", padx=3)
            ttk.Entry(f, textvariable=var, width=w).grid(row=1, column=i, sticky="w", padx=3)
        ttk.Label(f, text="Свои ниши через запятую (необязательно)").grid(row=0, column=3, sticky="w")
        ttk.Entry(f, textvariable=self.v_own, width=50).grid(row=1, column=3, padx=3)
        ttk.Checkbutton(f, text="Показывать браузер", variable=self.v_show).grid(row=1, column=4, padx=6)
        self.btn = ttk.Button(f, text="💡 Найти ниши и идеи", command=self.start)
        self.btn.grid(row=1, column=5, padx=6)
        self.prog = ttk.Label(self, text="Анализ 15 ниш занимает ~2–4 минуты.", foreground="#555")
        self.prog.pack(anchor="w")

        pw = ttk.PanedWindow(self, orient="vertical")
        pw.pack(fill="both", expand=True, pady=4)
        box = ttk.Frame(pw)
        cols = [("score", "Оценка", 60), ("term", "Ниша", 200), ("kind", "Тип", 170),
                ("demand", "Спрос", 70), ("supply", "Предложение", 90), ("ratio", "С/П", 60),
                ("median", "Медиана цены", 120), ("start", "Вложения", 120),
                ("profit", "Прибыль/мес", 120), ("payback", "Окуп., мес", 80)]
        self.tree = ttk.Treeview(box, columns=[c[0] for c in cols], show="headings", height=10)
        for k, l, w in cols:
            self.tree.heading(k, text=l)
            self.tree.column(k, width=w, anchor="w" if k in ("term", "kind") else "e")
        sb = ttk.Scrollbar(box, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=sb.set)
        self.tree.pack(side="left", fill="both", expand=True)
        sb.pack(side="right", fill="y")
        self.tree.tag_configure("good", background="#e3f4e8")
        self.tree.tag_configure("mid", background="#fff7dc")
        self.tree.bind("<<TreeviewSelect>>", self.show_why)
        pw.add(box, weight=3)
        self.why = tk.Text(pw, height=12, wrap="word", font=("Consolas", 10))
        pw.add(self.why, weight=2)

        b = ttk.Frame(self)
        b.pack(fill="x")
        ttk.Button(b, text="➕ Добавить выбранную в «Бизнес-идеи»", command=self.add_selected).pack(side="left", padx=2)
        ttk.Button(b, text="➕ Добавить все с оценкой ≥ 60", command=self.add_good).pack(side="left", padx=2)
        ttk.Button(b, text="Сохранить в CSV", command=self.to_csv).pack(side="left", padx=2)

    def store_settings(self):
        o = self.app.d["ideas"]
        o.update(city=self.v_city.get().strip(), own=self.v_own.get())
        try:
            o["pages"] = max(1, min(5, int(num(self.v_pages.get()))))
            o["max_niches"] = max(3, min(40, int(num(self.v_max.get()))))
        except ValueError:
            pass

    def start(self):
        try:
            import playwright  # noqa: F401
        except ImportError:
            messagebox.showerror("Нет Playwright", "pip install playwright\nplaywright install chromium")
            return
        if not self.app.collect():
            return
        o = self.app.d["ideas"]
        _, _, _, exp, _ = summary(self.app.d)
        free = max(capital(self.app.d) - exp * 6, 0)
        rate = self.app.d["olx"]["usd_rate"]
        self.btn.config(state="disabled")
        threading.Thread(target=self._worker, daemon=True,
                         args=(dict(o), rate, free, not self.v_show.get())).start()
        self.after(200, self._poll)

    def _worker(self, o, rate, free, headless):
        prog = lambda m: self.q.put(("progress", m))
        sess = None
        try:
            sess = OlxSession(headless, prog)
            terms, freq = discover_niches(sess, o["city"], o["pages"], o["max_niches"], o["own"])
            if not terms:
                raise RuntimeError("Не удалось собрать запросы спроса. Включите «Показывать браузер» "
                                   "и проверьте, открывается ли OLX.")
            res = []
            for i, t in enumerate(terms, 1):
                prog(f"[{i}/{len(terms)}] {t}")
                try:
                    res.append(score_niche(analyze_niche(sess, t, o["city"], rate, freq), free))
                except Exception as e:
                    prog(f"Пропуск «{t}»: {e}")
                self.q.put(("partial", sorted(res, key=lambda x: -x["score"])))
            self.q.put(("done", sorted(res, key=lambda x: -x["score"])))
        except Exception as e:
            msg = str(e)
            if "Executable doesn't exist" in msg:
                msg = "Не установлен браузер. Выполните:\nplaywright install chromium"
            self.q.put(("error", msg))
        finally:
            if sess:
                sess.close()

    def _poll(self):
        try:
            while True:
                kind, val = self.q.get_nowait()
                if kind == "progress":
                    self.prog.config(text=val, foreground="#555")
                elif kind in ("partial", "done"):
                    self.res = val
                    self.fill()
                    if kind == "done":
                        self.btn.config(state="normal")
                        good = sum(r["score"] >= 60 for r in val)
                        self.prog.config(text=f"Готово: {len(val)} ниш, перспективных: {good}. "
                                              "Выберите строку, чтобы увидеть обоснование.",
                                         foreground="#1f6f43")
                        return
                elif kind == "error":
                    self.btn.config(state="normal")
                    self.prog.config(text="Ошибка", foreground="#c0392b")
                    messagebox.showerror("Генератор идей", val[:800])
                    return
        except queue.Empty:
            pass
        self.after(200, self._poll)

    def fill(self):
        self.tree.delete(*self.tree.get_children())
        for i, r in enumerate(self.res):
            tag = "good" if r["score"] >= 60 else "mid" if r["score"] >= 40 else ""
            self.tree.insert("", "end", iid=str(i), tags=(tag,), values=(
                r["score"], r["term"], r["kind"], r["demand"], r["supply"], f"{r['ratio']:.2f}",
                fmt(r["median"]) if r["median"] else "—", fmt(r["start"]), fmt(r["profit"]),
                f"{r['payback']:.1f}" if r["payback"] != math.inf else "—"))

    def show_why(self, _e=None):
        sel = self.tree.selection()
        if sel:
            self.why.delete("1.0", "end")
            self.why.insert("1.0", self.res[int(sel[0])]["why"])

    def _add(self, r):
        biz = self.app.d["businesses"]
        name = f"{r['kind']}: {r['term']}"[:60]
        if any(b["name"] == name for b in biz):
            return 0
        biz.append({"name": name, "start": r["start"], "revenue": r["revenue"],
                    "cogs": r["cogs"], "fixed": r["fixed"], "hours": r["hours"]})
        return 1

    def add_selected(self):
        sel = self.tree.selection()
        if not sel:
            messagebox.showinfo("Идеи", "Выберите нишу в таблице.")
            return
        n = self._add(self.res[int(sel[0])])
        self.app.t_biz.refresh()
        self.prog.config(text="Добавлено во вкладку «Бизнес-идеи»." if n else "Эта идея уже добавлена.",
                         foreground="#1f6f43")

    def add_good(self):
        n = sum(self._add(r) for r in self.res if r["score"] >= 60)
        self.app.t_biz.refresh()
        self.prog.config(text=f"Добавлено идей: {n}", foreground="#1f6f43")

    def to_csv(self):
        if not self.res:
            return
        path = os.path.join(os.path.dirname(DATA_FILE), "niches.csv")
        keys = ["score", "term", "kind", "demand", "supply", "ratio", "median",
                "start", "revenue", "profit", "payback"]
        with open(path, "w", newline="", encoding="utf-8-sig") as fh:
            w = csv.writer(fh, delimiter=";")
            w.writerow(keys)
            for r in self.res:
                w.writerow([r[k] for k in keys])
        self.prog.config(text=f"Сохранено: {path}", foreground="#1f6f43")


class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("Финансовый калькулятор")
        self.geometry("1250x780")
        self.minsize(1000, 650)
        try:
            ttk.Style().theme_use("clam")
        except tk.TclError:
            pass
        self.d = load_data()

        top = ttk.Frame(self, padding=(8, 6))
        top.pack(fill="x")
        ttk.Button(top, text="💾 Сохранить", command=self.save).pack(side="left", padx=2)
        ttk.Button(top, text="📊 Рассчитать", command=self.calculate).pack(side="left", padx=2)
        self.status = ttk.Label(top, text="", foreground="#2f7d4f")
        self.status.pack(side="left", padx=12)
        self.quick = ttk.Label(top, text="", font=("Segoe UI", 10, "bold"))
        self.quick.pack(side="right")

        self.nb = ttk.Notebook(self)
        self.nb.pack(fill="both", expand=True, padx=6, pady=4)
        self._tab_income()
        self._tab_invest()
        self._tab_expenses()
        self._tab_flat()
        self._tab_business()
        self.olx = OlxTab(self.nb, self)
        self.nb.add(self.olx, text="  🔎 OLX  ")
        self.ideas = IdeasTab(self.nb, self)
        self.nb.add(self.ideas, text="  💡 Генератор идей  ")
        self._tab_report()

        self.protocol("WM_DELETE_WINDOW", self.on_close)
        self.update_quick()

    # ---------- вспомогательное ----------
    def _form(self, parent, items):
        """items: [(подпись, ключ в self.d или в flat, StringVar)]"""
        f = ttk.Frame(parent, padding=8)
        for i, (label, var) in enumerate(items):
            ttk.Label(f, text=label).grid(row=i, column=0, sticky="w", pady=3)
            e = ttk.Entry(f, textvariable=var, width=22)
            e.grid(row=i, column=1, sticky="w", padx=8)
            e.bind("<FocusOut>", lambda _e: self.update_quick())
        return f

    def _sv(self, value):
        return tk.StringVar(value=fmt(value) if isinstance(value, (int, float)) and abs(value) >= 1000 else str(value))

    # ---------- вкладки ----------
    def _tab_income(self):
        t = ttk.Frame(self.nb)
        self.nb.add(t, text="  Доходы  ")
        self.v_salary = self._sv(self.d["salary"])
        self.v_pension = self._sv(self.d["pension"])
        self.v_cur = tk.StringVar(value=self.d["currency"])
        self.v_tax = self._sv(self.d["tax_on_invest"])
        self._form(t, [("Зарплата на руки в месяц", self.v_salary),
                       ("Пенсия в месяц", self.v_pension),
                       ("Валюта", self.v_cur),
                       ("Налог на инвест. доход, %", self.v_tax)]).pack(anchor="w")
        self.t_extra = TableEditor(t, "Дополнительные доходы (в месяц)",
                                   [("name", "Источник", "str"), ("amount", "Сумма в месяц", "num")],
                                   self.d["extra_income"], self.update_quick)
        self.t_extra.pack(fill="both", expand=True)

    def _tab_invest(self):
        t = ttk.Frame(self.nb)
        self.nb.add(t, text="  Вклады / Облигации / Акции  ")
        sub = ttk.Notebook(t)
        sub.pack(fill="both", expand=True, padx=4, pady=4)
        specs = [
            ("deposits", "Вклады", [("name", "Название", "str"), ("amount", "Сумма", "num"),
                                    ("rate", "Ставка, % год.", "num")]),
            ("bonds", "Облигации", [("name", "Название", "str"), ("amount", "Сумма", "num"),
                                    ("coupon", "Купон, % год.", "num")]),
            ("stocks", "Акции", [("name", "Название", "str"), ("amount", "Сумма", "num"),
                                 ("dividend", "Дивиденды, % год.", "num"),
                                 ("growth", "Рост цены, % год.", "num")]),
        ]
        self.t_inv = {}
        for key, title, fields in specs:
            ed = TableEditor(sub, title, fields, self.d[key], self.update_quick)
            sub.add(ed, text=f"  {title}  ")
            self.t_inv[key] = ed

    def _tab_expenses(self):
        t = ttk.Frame(self.nb)
        self.nb.add(t, text="  Расходы  ")
        self.t_exp = TableEditor(t, "Расходы по категориям (в месяц)",
                                 [("name", "Категория", "str"), ("amount", "Сумма в месяц", "num")],
                                 self.d["expenses"], self.update_quick)
        self.t_exp.pack(fill="both", expand=True)

    def _tab_flat(self):
        t = ttk.Frame(self.nb)
        self.nb.add(t, text="  Квартира  ")
        f = self.d["flat"]
        self.v_fprice = self._sv(f["price"])
        self.v_fsaved = self._sv(f["saved"])
        self.v_fgrowth = self._sv(f["price_growth"])
        self.v_frate = self._sv(f["savings_rate"])
        self.v_fuse = tk.BooleanVar(value=f["use_investments"])
        frm = self._form(t, [("Стоимость квартиры", self.v_fprice),
                             ("Отдельно накоплено на квартиру", self.v_fsaved),
                             ("Рост цен на жильё, % в год", self.v_fgrowth),
                             ("Под какой % копите (вклад), % в год", self.v_frate)])
        frm.pack(anchor="w")
        ttk.Checkbutton(frm, text="Считать вклады/облигации/акции накоплениями на квартиру",
                        variable=self.v_fuse).grid(row=4, column=0, columnspan=2, sticky="w", pady=6)
        ttk.Button(frm, text="Посчитать срок", command=self.calculate).grid(row=5, column=0, sticky="w")
        self.flat_lbl = ttk.Label(t, text="", padding=10, font=("Segoe UI", 10))
        self.flat_lbl.pack(anchor="w")

    def _tab_business(self):
        t = ttk.Frame(self.nb)
        self.nb.add(t, text="  Бизнес-идеи  ")
        ttk.Label(t, padding=6, foreground="#555",
                  text="Добавьте идеи: программа посчитает прибыль, маржу, окупаемость и доход за час "
                       "вашего времени, и покажет, хватает ли свободного капитала.").pack(anchor="w")
        self.t_biz = TableEditor(t, "Идеи бизнеса",
                                 [("name", "Идея", "str"), ("start", "Вложения", "num"),
                                  ("revenue", "Выручка/мес", "num"),
                                  ("cogs", "Себест., % выручки", "num"),
                                  ("fixed", "Пост. расходы/мес", "num"),
                                  ("hours", "Часов в неделю", "num")],
                                 self.d["businesses"])
        self.t_biz.pack(fill="both", expand=True)

    def _tab_report(self):
        t = ttk.Frame(self.nb)
        self.nb.add(t, text="  📊 Отчёт и гистограмма  ")
        self.report_tab = t
        pw = ttk.PanedWindow(t, orient="horizontal")
        pw.pack(fill="both", expand=True)
        left = ttk.Frame(pw)
        self.txt = tk.Text(left, wrap="none", font=("Consolas", 10), width=80)
        sy = ttk.Scrollbar(left, orient="vertical", command=self.txt.yview)
        sx = ttk.Scrollbar(left, orient="horizontal", command=self.txt.xview)
        self.txt.configure(yscrollcommand=sy.set, xscrollcommand=sx.set)
        sy.pack(side="right", fill="y")
        sx.pack(side="bottom", fill="x")
        self.txt.pack(fill="both", expand=True)
        pw.add(left, weight=3)

        right = ttk.Frame(pw)
        pw.add(right, weight=2)
        if HAS_MPL:
            self.fig = Figure(figsize=(5.5, 6.5), dpi=95)
            self.canvas = FigureCanvasTkAgg(self.fig, master=right)
            self.canvas.get_tk_widget().pack(fill="both", expand=True)
            ttk.Button(right, text="Сохранить график в PNG", command=self.save_png).pack(pady=4)
        else:
            ttk.Label(right, text="Для гистограммы установите matplotlib:\npip install matplotlib",
                      padding=20).pack()

    # ---------- логика ----------
    def collect(self):
        """Считывает поля форм в self.d. Возвращает False при ошибке."""
        try:
            self.d["salary"] = num(self.v_salary.get())
            self.d["pension"] = num(self.v_pension.get())
            self.d["tax_on_invest"] = num(self.v_tax.get())
            self.d["currency"] = self.v_cur.get().strip() or "сум"
            f = self.d["flat"]
            f["price"] = num(self.v_fprice.get())
            f["saved"] = num(self.v_fsaved.get())
            f["price_growth"] = num(self.v_fgrowth.get())
            f["savings_rate"] = num(self.v_frate.get())
            f["use_investments"] = self.v_fuse.get()
            self.olx.store_settings()
            self.ideas.store_settings()
        except ValueError:
            messagebox.showwarning("Ошибка ввода", "Проверьте числовые поля на вкладках «Доходы» и «Квартира».")
            return False
        return True

    def update_quick(self):
        if not hasattr(self, "v_frate"):
            return
        try:
            self.collect_silent()
            _, _, inc, exp, delta = summary(self.d)
            m = delta / inc * 100 if inc else 0
            c = self.d["currency"]
            self.quick.config(text=f"Доход {fmt(inc, c)}   Расход {fmt(exp, c)}   "
                                   f"Дельта {fmt(delta, c)}   Маржа {m:.0f}%",
                              foreground="#1f6f43" if delta >= 0 else "#c0392b")
        except ValueError:
            pass

    def collect_silent(self):
        self.d["salary"] = num(self.v_salary.get())
        self.d["pension"] = num(self.v_pension.get())
        self.d["tax_on_invest"] = num(self.v_tax.get())
        self.d["currency"] = self.v_cur.get().strip() or "сум"

    def calculate(self):
        if not self.collect():
            return
        self.update_quick()
        rep = build_report(self.d)
        self.txt.delete("1.0", "end")
        self.txt.insert("1.0", rep)
        # краткий итог на вкладке «Квартира»
        flat_part = rep.split("КВАРТИРА")[1].split("\n\n")[0] if "КВАРТИРА" in rep else \
            "\nВведите стоимость квартиры."
        self.flat_lbl.config(text="КВАРТИРА" + flat_part)
        self.draw_chart()
        if self.nb.select() != str(self.flat_lbl.master):
            self.nb.select(self.report_tab)

    def draw_chart(self):
        if not HAS_MPL:
            return
        self.fig.clear()
        _, _, inc, exp, delta = summary(self.d)
        items = sorted(self.d["expenses"], key=lambda x: x["amount"])
        ax1 = self.fig.add_subplot(2, 1, 1)
        if items:
            names = [x["name"] for x in items]
            vals = [x["amount"] for x in items]
            bars = ax1.barh(names, vals, color="#3b7dd8")
            bars[-1].set_color("#e0573c")
            for b, v in zip(bars, vals):
                ax1.text(b.get_width(), b.get_y() + b.get_height() / 2,
                         f" {v/1e6:.2f} млн ({v/exp*100:.0f}%)", va="center", fontsize=8)
            ax1.set_xlim(0, max(vals) * 1.45)
        else:
            ax1.text(0.5, 0.5, "Нет расходов", ha="center", transform=ax1.transAxes)
        ax1.set_title("Расходы по категориям, в месяц", fontsize=10)
        ax1.xaxis.set_major_formatter(lambda x, _: f"{x/1e6:g}")
        ax1.set_xlabel(f"млн {self.d['currency']}", fontsize=8)
        ax1.tick_params(labelsize=8)
        ax1.spines[["top", "right"]].set_visible(False)

        ax2 = self.fig.add_subplot(2, 1, 2)
        vals2 = [inc, exp, delta]
        ax2.bar(["Доходы", "Расходы", "Дельта"], vals2,
                color=["#2f9e5b", "#e0573c", "#3b7dd8" if delta >= 0 else "#999999"])
        for i, v in enumerate(vals2):
            ax2.text(i, v, f"{v/1e6:.1f} млн", ha="center",
                     va="bottom" if v >= 0 else "top", fontsize=8)
        ax2.axhline(0, color="black", lw=0.8)
        ax2.set_title("Доходы vs расходы", fontsize=10)
        ax2.yaxis.set_major_formatter(lambda x, _: f"{x/1e6:g}")
        ax2.tick_params(labelsize=8)
        ax2.spines[["top", "right"]].set_visible(False)
        self.fig.tight_layout()
        self.canvas.draw()

    def save_png(self):
        path = os.path.join(os.path.dirname(DATA_FILE), "expenses.png")
        self.fig.savefig(path, dpi=130)
        self.status.config(text=f"График сохранён: {path}")

    def save(self):
        if not self.collect():
            return False
        with open(DATA_FILE, "w", encoding="utf-8") as fh:
            json.dump(self.d, fh, ensure_ascii=False, indent=2)
        self.status.config(text=f"✔ Сохранено в {os.path.basename(DATA_FILE)}")
        return True

    def on_close(self):
        ans = messagebox.askyesnocancel("Выход", "Сохранить данные перед выходом?")
        if ans is None:
            return
        if ans and not self.save():
            return
        self.destroy()


if __name__ == "__main__":
    App().mainloop()
