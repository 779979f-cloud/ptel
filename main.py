# File: main.py  -  نظام محاسبي متكامل (Shop Manager)
import json
import os
import re
import shutil
import sqlite3
import urllib.error
import urllib.request
import uuid
import webbrowser
from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional
from urllib.parse import quote

from kivy.animation import Animation
from kivy.clock import Clock
from kivy.core.text import LabelBase
from kivy.core.window import Window
from kivy.graphics import Color, Ellipse, Line, RoundedRectangle
from kivy.metrics import dp
from kivy.properties import ListProperty, NumericProperty
from kivy.uix.behaviors import ButtonBehavior
from kivy.uix.boxlayout import BoxLayout
from kivy.uix.floatlayout import FloatLayout
from kivy.uix.gridlayout import GridLayout
from kivy.uix.image import Image
from kivy.uix.screenmanager import FadeTransition, Screen, ScreenManager, SlideTransition
from kivy.uix.scrollview import ScrollView
from kivy.uix.widget import Widget
from kivymd.app import MDApp
from kivymd.uix.button import MDFlatButton, MDRaisedButton
from kivymd.uix.card import MDCard
from kivymd.uix.dialog import MDDialog
from kivymd.uix.label import MDLabel
from kivymd.uix.textfield import MDTextField

try:  # icon font (Material Design Icons) shipped with KivyMD
    from kivymd.icon_definitions import md_icons
    from kivymd.uix.label import MDIcon
except Exception:
    md_icons, MDIcon = {}, None

# Arabic shaping + bidirectional display. Database values always stay logical.
try:
    import arabic_reshaper
    from bidi.algorithm import get_display
except Exception:
    arabic_reshaper = None
    get_display = None

_ARABIC_RE = re.compile("[\u0600-\u06ff\u0750-\u077f\ufb50-\ufdff\ufe70-\ufeff]")
_AR_DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹", "01234567890123456789")


def display_arabic(value: Any) -> str:
    """Connect Arabic letters and put them in right-to-left visual order (per line)."""
    text = str(value if value is not None else "")
    if not _ARABIC_RE.search(text):
        return text
    if arabic_reshaper and get_display:
        try:
            return "\n".join(get_display(arabic_reshaper.reshape(line)) for line in text.split("\n"))
        except Exception:
            return text
    return text


class ArabicMDDialog(MDDialog):
    def __init__(self, **kwargs):
        for key in ("title", "text"):
            if key in kwargs:
                kwargs[key] = display_arabic(kwargs[key])
        super().__init__(**kwargs)


class ArabicMDLabel(MDLabel):
    def __init__(self, **kwargs):
        if "text" in kwargs:
            kwargs["text"] = display_arabic(kwargs["text"])
        super().__init__(**kwargs)

    def set_text(self, value: Any) -> None:
        self.text = display_arabic(value)


class ArabicMDTextField(MDTextField):
    """Text field that really types Arabic: letters get connected and the text
    runs right-to-left while typing.

    Kivy on Android cannot shape Arabic inside TextInput, so we keep the
    *logical* text in `raw_text` (use this for the database / searching) and
    show the shaped version in `text`.
    """

    def __init__(self, **kwargs):
        initial = str(kwargs.pop("text", "") or "")
        if "hint_text" in kwargs:
            kwargs["hint_text"] = display_arabic(kwargs["hint_text"])
        kwargs.setdefault("halign", "right")
        self._raw = ""
        super().__init__(**kwargs)
        if initial:
            self.set_value(initial)

    @property
    def raw_text(self) -> str:
        return self._raw

    def set_value(self, value: Any) -> None:
        self._raw = str(value or "")
        self._refresh_view()

    def _refresh_view(self) -> None:
        shown = display_arabic(self._raw)
        self.text = shown
        row = shown.count("\n")
        if self._raw[-1:] and _ARABIC_RE.match(self._raw[-1]):
            self.cursor = (0, row)  # newest Arabic letters appear on the left of the run
        else:
            self.cursor = self.get_cursor_from_index(len(shown))

    def insert_text(self, substring, from_undo=False):
        flt = self.input_filter
        if self.selection_text:  # visual and logical order differ: replace everything
            self._raw = ""
            self.cancel_selection()
        if flt in ("int", "float"):
            substring = substring.translate(_AR_DIGITS)
            if flt == "int":
                substring = re.sub(r"[^0-9]", "", substring)
            else:
                out, has_dot = [], "." in self._raw
                for ch in substring:
                    if ch.isdigit():
                        out.append(ch)
                    elif ch in ".,٫" and not has_dot:
                        out.append(".")
                        has_dot = True
                substring = "".join(out)
        elif callable(flt):
            substring = flt(substring, from_undo) or ""
        if not self.multiline:
            substring = substring.replace("\n", "").replace("\r", "")
        if not substring:
            return
        self._raw += substring
        self._refresh_view()

    def do_backspace(self, from_undo=False, mode="bkspc"):
        if self.selection_text:
            self._raw = ""
            self.cancel_selection()
        elif self._raw:
            self._raw = self._raw[:-1]
        self._refresh_view()

    def delete_selection(self, from_undo=False):
        if self.selection_text:
            self._raw = ""
            self.cancel_selection()
            self._refresh_view()


class ArabicRaisedButton(MDRaisedButton):
    def __init__(self, **kwargs):
        if "text" in kwargs:
            kwargs["text"] = display_arabic(kwargs["text"])
        super().__init__(**kwargs)


class ArabicFlatButton(MDFlatButton):
    def __init__(self, **kwargs):
        if "text" in kwargs:
            kwargs["text"] = display_arabic(kwargs["text"])
        super().__init__(**kwargs)


# ==================== الخط العربي ====================
# نستبدل خط Roboto (الذي لا يحتوي على العربية) بخط يدعم العربية والإنجليزية والرموز.
_BASE_DIR = os.path.dirname(os.path.abspath(__file__))
_FONT_REG = os.path.join(_BASE_DIR, "DejaVuSans.ttf")
_FONT_BOLD = os.path.join(_BASE_DIR, "DejaVuSans-Bold.ttf")
if os.path.exists(_FONT_REG):
    _bold = _FONT_BOLD if os.path.exists(_FONT_BOLD) else _FONT_REG
    for _name in ("Roboto", "RobotoThin", "RobotoLight", "RobotoMedium", "RobotoBlack"):
        LabelBase.register(name=_name, fn_regular=_FONT_REG, fn_bold=_bold)

ASSETS_DIR = os.path.join(_BASE_DIR, "assets")


DEFAULT_DB_PATH = "shop_manager.db"
DEFAULT_CACHE_PATH = "network_cache.json"


def normalize_phone(phone: str, default_country_code: str = "") -> str:
    digits = re.sub(r"\D+", "", phone or "")
    if not digits:
        return ""
    if digits.startswith("00"):
        digits = digits[2:]
    elif default_country_code and digits.startswith("0"):
        digits = default_country_code.lstrip("+") + digits[1:]
    return digits


def build_debt_message(
    customer_name: str,
    total_debt: float,
    shop_name: str = "المحل",
    currency: str = "",
) -> str:
    amount_str = f"{total_debt:,.2f}".rstrip("0").rstrip(".")
    curr_part = f" {currency}" if currency else ""
    return (
        f"السلام عليكم {customer_name}،\n"
        f"تذكير ودي من {shop_name} بأن رصيد الدين المتبقي عليكم هو: {amount_str}{curr_part}.\n"
        f"شاكرين تعاونكم معنا."
    )


def build_whatsapp_url(phone: str, message: str, default_country_code: str = "") -> str:
    clean_phone = normalize_phone(phone, default_country_code=default_country_code)
    encoded_msg = quote(message or "")
    return f"https://wa.me/{clean_phone}?text={encoded_msg}"


def build_sms_uri(phone: str, message: str = "") -> str:
    clean_phone = re.sub(r"[^\d+]+", "", phone or "")
    if message:
        return f"smsto:{clean_phone}?body={quote(message)}"
    return f"smsto:{clean_phone}"


def open_reminder_channel(
    channel: str,
    phone: str,
    message: str,
    default_country_code: str = "",
) -> str:
    ch = (channel or "").upper()
    if ch == "WHATSAPP":
        uri = build_whatsapp_url(phone, message, default_country_code=default_country_code)
    elif ch == "SMS":
        uri = build_sms_uri(phone, message)
    else:
        raise ValueError("Invalid channel. Choose 'WHATSAPP' or 'SMS'.")

    try:
        from jnius import autoclass  # type: ignore

        Intent = autoclass("android.content.Intent")
        Uri = autoclass("android.net.Uri")
        PythonActivity = autoclass("org.kivy.android.PythonActivity")

        intent = Intent(Intent.ACTION_VIEW)
        intent.setData(Uri.parse(uri))
        if ch == "SMS" and message:
            intent.putExtra("sms_body", message)

        PythonActivity.mActivity.startActivity(intent)
    except Exception:
        webbrowser.open(uri)

    return uri


def get_previous_ym(period_ym: Optional[str] = None) -> str:
    target = period_ym or datetime.now().strftime("%Y-%m")
    year_str, month_str = target.split("-")
    year = int(year_str)
    month = int(month_str)
    if month == 1:
        return f"{year - 1:04d}-12"
    return f"{year:04d}-{month - 1:02d}"


# ==================== المرحلة 1 و 5: قاعدة البيانات والنسخ الاحتياطي ====================

class DatabaseManager:
    def __init__(self, db_path: str = DEFAULT_DB_PATH) -> None:
        self.db_path = db_path
        parent_dir = os.path.dirname(os.path.abspath(self.db_path))
        if parent_dir and not os.path.exists(parent_dir):
            os.makedirs(parent_dir, exist_ok=True)
        self._init_db()

    def get_connection(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON;")
        return conn

    @staticmethod
    def _now_str() -> str:
        return datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    @staticmethod
    def _today_str() -> str:
        return datetime.now().strftime("%Y-%m-%d")

    @staticmethod
    def _current_ym() -> str:
        return datetime.now().strftime("%Y-%m")

    def _init_db(self) -> None:
        with self.get_connection() as conn:
            cursor = conn.cursor()

            cursor.execute("""
                CREATE TABLE IF NOT EXISTS products (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    name TEXT NOT NULL,
                    barcode TEXT DEFAULT '',
                    quantity REAL NOT NULL DEFAULT 0,
                    cost_price REAL NOT NULL DEFAULT 0,
                    sell_price REAL NOT NULL DEFAULT 0,
                    min_quantity REAL NOT NULL DEFAULT 0,
                    updated_at TEXT NOT NULL
                );
            """)

            cursor.execute("""
                CREATE TABLE IF NOT EXISTS customers (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    name TEXT NOT NULL,
                    phone TEXT NOT NULL DEFAULT '',
                    total_debt REAL NOT NULL DEFAULT 0,
                    reminder_period TEXT NOT NULL DEFAULT 'NONE',
                    last_reminder_at TEXT DEFAULT NULL
                );
            """)

            cursor.execute("""
                CREATE TABLE IF NOT EXISTS sales (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    product_id INTEGER NOT NULL,
                    customer_id INTEGER DEFAULT NULL,
                    payment_type TEXT NOT NULL CHECK(payment_type IN ('CASH', 'CREDIT', 'GIFT')),
                    quantity REAL NOT NULL,
                    unit_price REAL NOT NULL,
                    total_amount REAL NOT NULL,
                    created_at TEXT NOT NULL,
                    sale_date TEXT NOT NULL,
                    FOREIGN KEY (product_id) REFERENCES products(id) ON DELETE RESTRICT,
                    FOREIGN KEY (customer_id) REFERENCES customers(id) ON DELETE SET NULL
                );
            """)

            cursor.execute("""
                CREATE TABLE IF NOT EXISTS product_cost_history (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    product_id INTEGER NOT NULL,
                    period_ym TEXT NOT NULL,
                    unit_cost REAL NOT NULL,
                    recorded_at TEXT NOT NULL,
                    FOREIGN KEY (product_id) REFERENCES products(id) ON DELETE CASCADE
                );
            """)

            cursor.execute("""
                CREATE TABLE IF NOT EXISTS shop_identity (
                    id INTEGER PRIMARY KEY CHECK (id = 1),
                    shop_id TEXT NOT NULL,
                    shop_name TEXT NOT NULL,
                    owner_phone TEXT NOT NULL,
                    location_area_or_coords TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );
            """)

            cursor.execute("""
                CREATE TABLE IF NOT EXISTS local_stock_signals (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    product_id INTEGER DEFAULT NULL,
                    item_name TEXT NOT NULL,
                    signal_type TEXT NOT NULL CHECK(signal_type IN ('NEEDED', 'SURPLUS')),
                    quantity REAL NOT NULL DEFAULT 1,
                    notes TEXT DEFAULT '',
                    updated_at TEXT NOT NULL
                );
            """)

            cursor.execute("""
                CREATE TABLE IF NOT EXISTS exchange_requests (
                    id TEXT PRIMARY KEY,
                    from_shop_id TEXT NOT NULL,
                    from_shop_name TEXT NOT NULL,
                    to_shop_id TEXT NOT NULL,
                    item_name TEXT NOT NULL,
                    quantity REAL NOT NULL,
                    request_type TEXT NOT NULL CHECK(request_type IN ('REQUEST_ITEM', 'OFFER_SURPLUS')),
                    message TEXT DEFAULT '',
                    status TEXT NOT NULL DEFAULT 'PENDING',
                    created_at TEXT NOT NULL
                );
            """)

            cursor.execute("""
                CREATE TABLE IF NOT EXISTS shop_offers (
                    offer_id TEXT PRIMARY KEY,
                    shop_id TEXT NOT NULL,
                    shop_name TEXT NOT NULL,
                    shop_location TEXT NOT NULL,
                    owner_phone TEXT NOT NULL,
                    title TEXT NOT NULL,
                    description TEXT NOT NULL,
                    price_or_discount TEXT NOT NULL,
                    is_active INTEGER NOT NULL DEFAULT 1,
                    updated_at TEXT NOT NULL
                );
            """)

            cursor.execute("CREATE INDEX IF NOT EXISTS idx_products_name ON products(name);")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_products_barcode ON products(barcode);")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_customers_name ON customers(name);")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_customers_phone ON customers(phone);")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_customers_debt ON customers(total_debt DESC, name ASC);")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_sales_date ON sales(sale_date);")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_cost_history_prod_ym ON product_cost_history(product_id, period_ym);")
            conn.commit()

    def add_or_update_product(
        self,
        name: str,
        barcode: str = "",
        quantity: float = 0.0,
        cost_price: float = 0.0,
        sell_price: float = 0.0,
        min_quantity: float = 0.0,
        increment_if_exists: bool = False,
    ) -> int:
        clean_name = name.strip()
        clean_barcode = (barcode or "").strip()
        now = self._now_str()
        ym = self._current_ym()

        with self.get_connection() as conn:
            cursor = conn.cursor()
            existing = None

            if clean_barcode:
                cursor.execute("SELECT * FROM products WHERE barcode = ? LIMIT 1;", (clean_barcode,))
                existing = cursor.fetchone()

            if existing is None:
                cursor.execute("SELECT * FROM products WHERE LOWER(name) = LOWER(?) LIMIT 1;", (clean_name,))
                existing = cursor.fetchone()

            if existing:
                prod_id = int(existing["id"])
                new_qty = (float(existing["quantity"]) + float(quantity)) if increment_if_exists else float(quantity)
                new_cost = float(cost_price) if cost_price > 0 else float(existing["cost_price"])
                new_sell = float(sell_price) if sell_price > 0 else float(existing["sell_price"])
                new_min = float(min_quantity) if min_quantity >= 0 else float(existing["min_quantity"])

                cursor.execute("""
                    UPDATE products
                    SET name = ?, barcode = ?, quantity = ?, cost_price = ?, sell_price = ?, min_quantity = ?, updated_at = ?
                    WHERE id = ?;
                """, (clean_name or existing["name"], clean_barcode or existing["barcode"], new_qty, new_cost, new_sell, new_min, now, prod_id))
            else:
                cursor.execute("""
                    INSERT INTO products (name, barcode, quantity, cost_price, sell_price, min_quantity, updated_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?);
                """, (clean_name, clean_barcode, float(quantity), float(cost_price), float(sell_price), float(min_quantity), now))
                prod_id = int(cursor.lastrowid)
                new_cost = float(cost_price)

            if new_cost > 0:
                cursor.execute("""
                    INSERT INTO product_cost_history (product_id, period_ym, unit_cost, recorded_at)
                    VALUES (?, ?, ?, ?);
                """, (prod_id, ym, new_cost, now))

            conn.commit()
            return prod_id

    def search_products(self, query: str = "") -> List[Dict[str, Any]]:
        q = (query or "").strip()
        with self.get_connection() as conn:
            cursor = conn.cursor()
            if not q:
                cursor.execute("SELECT * FROM products ORDER BY name ASC;")
            else:
                like_q = f"%{q}%"
                cursor.execute("""
                    SELECT * FROM products
                    WHERE name LIKE ? OR barcode LIKE ?
                    ORDER BY name ASC;
                """, (like_q, like_q))
            return [dict(row) for row in cursor.fetchall()]

    def add_customer(
        self,
        name: str,
        phone: str = "",
        initial_debt: float = 0.0,
        reminder_period: str = "NONE",
    ) -> int:
        period = reminder_period.upper() if reminder_period.upper() in ("WEEKLY", "MONTHLY", "NONE") else "NONE"
        with self.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("""
                INSERT INTO customers (name, phone, total_debt, reminder_period, last_reminder_at)
                VALUES (?, ?, ?, ?, NULL);
            """, (name.strip(), phone.strip(), float(initial_debt), period))
            conn.commit()
            return int(cursor.lastrowid)

    def search_customers(self, query: str = "") -> List[Dict[str, Any]]:
        q = (query or "").strip()
        with self.get_connection() as conn:
            cursor = conn.cursor()
            if not q:
                cursor.execute("SELECT * FROM customers ORDER BY total_debt DESC, name ASC;")
            else:
                like_q = f"%{q}%"
                cursor.execute("""
                    SELECT * FROM customers
                    WHERE name LIKE ? OR phone LIKE ?
                    ORDER BY total_debt DESC, name ASC;
                """, (like_q, like_q))
            return [dict(row) for row in cursor.fetchall()]

    def mark_customer_reminded(self, customer_id: int) -> None:
        now = self._now_str()
        with self.get_connection() as conn:
            conn.execute("UPDATE customers SET last_reminder_at = ? WHERE id = ?;", (now, customer_id))
            conn.commit()

    def record_debt_payment(self, customer_id: int, amount: float) -> float:
        if amount <= 0:
            raise ValueError("Payment amount must be greater than zero.")
        with self.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT total_debt FROM customers WHERE id = ?;", (customer_id,))
            row = cursor.fetchone()
            if not row:
                raise ValueError("Customer not found.")
            new_debt = max(0.0, float(row["total_debt"]) - float(amount))
            cursor.execute("UPDATE customers SET total_debt = ? WHERE id = ?;", (new_debt, customer_id))
            conn.commit()
            return new_debt

    def record_sale(
        self,
        product_id: int,
        quantity: float,
        payment_type: str,
        customer_id: Optional[int] = None,
        unit_price_override: Optional[float] = None,
    ) -> Dict[str, Any]:
        p_type = payment_type.upper()
        if p_type not in ("CASH", "CREDIT", "GIFT"):
            raise ValueError("payment_type must be CASH, CREDIT, or GIFT.")
        if quantity <= 0:
            raise ValueError("quantity must be greater than zero.")
        if p_type == "CREDIT" and customer_id is None:
            raise ValueError("customer_id is required for CREDIT sales.")

        now = self._now_str()
        today = self._today_str()

        with self.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT * FROM products WHERE id = ?;", (product_id,))
            prod = cursor.fetchone()
            if not prod:
                raise ValueError("Product not found.")

            current_qty = float(prod["quantity"])
            if current_qty < quantity:
                raise ValueError(f"Insufficient stock. Available: {current_qty}, Requested: {quantity}")

            unit_price = float(unit_price_override) if unit_price_override is not None else float(prod["sell_price"])
            total_amount = round(float(quantity) * unit_price, 2)
            new_stock = round(current_qty - float(quantity), 4)

            cursor.execute("""
                UPDATE products SET quantity = ?, updated_at = ? WHERE id = ?;
            """, (new_stock, now, product_id))

            if p_type == "CREDIT":
                cursor.execute("SELECT id, total_debt FROM customers WHERE id = ?;", (customer_id,))
                cust = cursor.fetchone()
                if not cust:
                    raise ValueError("Customer not found for CREDIT sale.")
                new_cust_debt = round(float(cust["total_debt"]) + total_amount, 2)
                cursor.execute("UPDATE customers SET total_debt = ? WHERE id = ?;", (new_cust_debt, customer_id))

            cursor.execute("""
                INSERT INTO sales (product_id, customer_id, payment_type, quantity, unit_price, total_amount, created_at, sale_date)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?);
            """, (product_id, customer_id, p_type, float(quantity), unit_price, total_amount, now, today))

            sale_id = int(cursor.lastrowid)
            conn.commit()
            return {
                "sale_id": sale_id,
                "product_id": product_id,
                "payment_type": p_type,
                "quantity": float(quantity),
                "total_amount": total_amount,
                "remaining_stock": new_stock,
            }

    def get_daily_breakdown(self, target_date: Optional[str] = None) -> Dict[str, float]:
        day = target_date or self._today_str()
        with self.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("""
                SELECT
                    COALESCE(SUM(total_amount), 0) AS total_sales,
                    COALESCE(SUM(CASE WHEN payment_type = 'CASH' THEN total_amount ELSE 0 END), 0) AS cash_sales,
                    COALESCE(SUM(CASE WHEN payment_type = 'CREDIT' THEN total_amount ELSE 0 END), 0) AS credit_sales,
                    COALESCE(SUM(CASE WHEN payment_type = 'GIFT' THEN total_amount ELSE 0 END), 0) AS gift_sales
                FROM sales
                WHERE sale_date = ?;
            """, (day,))
            row = cursor.fetchone()

            cursor.execute("SELECT COALESCE(SUM(total_debt), 0) AS total_all_debts FROM customers;")
            debt_row = cursor.fetchone()

            return {
                "date": day,
                "total_sales": round(float(row["total_sales"]), 2),
                "cash_sales": round(float(row["cash_sales"]), 2),
                "credit_sales": round(float(row["credit_sales"]), 2),
                "gift_sales": round(float(row["gift_sales"]), 2),
                "total_all_debts": round(float(debt_row["total_all_debts"]), 2),
            }

    def get_all_time_sales_total(self) -> float:
        with self.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT COALESCE(SUM(total_amount), 0) AS grand_total FROM sales;")
            row = cursor.fetchone()
            return round(float(row["grand_total"]), 2)

    def export_backup(self, destination_path: str) -> str:
        dest_dir = os.path.dirname(os.path.abspath(destination_path))
        if dest_dir and not os.path.exists(dest_dir):
            os.makedirs(dest_dir, exist_ok=True)
        with self.get_connection() as src_conn:
            with sqlite3.connect(destination_path) as dst_conn:
                src_conn.backup(dst_conn)
        return destination_path

    def restore_backup(self, backup_file_path: str) -> None:
        if not os.path.exists(backup_file_path):
            raise FileNotFoundError(f"Backup file not found: {backup_file_path}")
        shutil.copy2(backup_file_path, self.db_path)
        self._init_db()


# ==================== المرحلة 2: الفواتير OCR ومقارنة التكلفة الشهرية ====================

class InvoiceOCRService:
    def __init__(self, db_manager: DatabaseManager) -> None:
        self.db = db_manager

    def extract_text_from_image(self, image_path: str) -> str:
        if not image_path:
            raise ValueError("image_path is required for OCR extraction.")
        try:
            from PIL import Image  # type: ignore
            import pytesseract  # type: ignore

            img = Image.open(image_path)
            text = pytesseract.image_to_string(img, lang="ara+eng")
            if text and text.strip():
                return text
            return pytesseract.image_to_string(img) or ""
        except Exception:
            return ""

    @staticmethod
    def parse_invoice_lines(raw_text: str) -> List[Dict[str, Any]]:
        items: List[Dict[str, Any]] = []
        if not raw_text:
            return items

        for raw_line in raw_text.splitlines():
            line = raw_line.strip()
            if not line or len(line) < 2:
                continue

            barcode_match = re.search(r"\b(\d{8,14})\b", line)
            barcode_optional = barcode_match.group(1) if barcode_match else ""
            cleaned_line = line.replace(barcode_optional, " ").strip() if barcode_optional else line

            numbers = [float(n) for n in re.findall(r"\d+(?:\.\d+)?", cleaned_line)]
            name_part = re.sub(r"[\d.,:xX*×=\-|/]+", " ", cleaned_line)
            item_name = re.sub(r"\s+", " ", name_part).strip() or f"صنف {len(items) + 1}"

            if len(numbers) >= 2:
                quantity = numbers[0] if numbers[0] > 0 else 1.0
                unit_cost = numbers[1]
            elif len(numbers) == 1:
                quantity = 1.0
                unit_cost = numbers[0]
            else:
                quantity = 1.0
                unit_cost = 0.0

            items.append({
                "item_name": item_name,
                "quantity": float(quantity),
                "unit_cost": float(unit_cost),
                "barcode_optional": barcode_optional,
            })

        return items

    def scan_invoice_for_review(
        self,
        image_path: Optional[str] = None,
        raw_text_override: Optional[str] = None,
    ) -> Dict[str, Any]:
        raw_text = raw_text_override if raw_text_override is not None else self.extract_text_from_image(image_path or "")
        return {
            "raw_text": raw_text,
            "items": self.parse_invoice_lines(raw_text),
            "requires_user_review": True,
        }

    def confirm_and_apply_invoice(
        self,
        reviewed_items: List[Dict[str, Any]],
        period_ym: Optional[str] = None,
    ) -> List[Dict[str, Any]]:
        target_ym = period_ym or datetime.now().strftime("%Y-%m")
        now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        applied: List[Dict[str, Any]] = []

        for entry in reviewed_items:
            name = str(entry.get("item_name") or "").strip()
            if not name:
                continue
            qty = float(entry.get("quantity") or 0.0)
            unit_cost = float(entry.get("unit_cost") or 0.0)
            barcode = str(entry.get("barcode_optional") or "").strip()

            prod_id = self.db.add_or_update_product(
                name=name,
                barcode=barcode,
                quantity=qty,
                cost_price=unit_cost,
                increment_if_exists=True,
            )

            with self.db.get_connection() as conn:
                conn.execute("""
                    INSERT INTO product_cost_history (product_id, period_ym, unit_cost, recorded_at)
                    VALUES (?, ?, ?, ?);
                """, (prod_id, target_ym, unit_cost, now_str))
                conn.commit()

            applied.append(self.compare_product_monthly_cost(prod_id, current_ym=target_ym))

        return applied

    def compare_product_monthly_cost(
        self,
        product_id: int,
        current_ym: Optional[str] = None,
    ) -> Dict[str, Any]:
        curr_period = current_ym or datetime.now().strftime("%Y-%m")
        prev_period = get_previous_ym(curr_period)

        with self.db.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT id, name, cost_price FROM products WHERE id = ?;", (product_id,))
            prod_row = cursor.fetchone()
            product_name = prod_row["name"] if prod_row else f"Product #{product_id}"
            fallback_cost = float(prod_row["cost_price"]) if prod_row else 0.0

            cursor.execute("""
                SELECT unit_cost FROM product_cost_history
                WHERE product_id = ? AND period_ym = ?
                ORDER BY id DESC LIMIT 1;
            """, (product_id, curr_period))
            curr_row = cursor.fetchone()
            current_cost = float(curr_row["unit_cost"]) if curr_row else fallback_cost

            cursor.execute("""
                SELECT unit_cost FROM product_cost_history
                WHERE product_id = ? AND period_ym = ?
                ORDER BY id DESC LIMIT 1;
            """, (product_id, prev_period))
            prev_row = cursor.fetchone()

        if prev_row is None:
            return {
                "product_id": product_id,
                "product_name": product_name,
                "current_period": curr_period,
                "previous_period": prev_period,
                "current_month_cost": round(current_cost, 2),
                "previous_month_cost": None,
                "price_difference_amount": 0.0,
                "price_difference_percent": 0.0,
                "trend_direction": "NO_PREVIOUS_DATA",
            }

        prev_cost = float(prev_row["unit_cost"])
        diff_amount = round(current_cost - prev_cost, 2)
        diff_percent = round(((current_cost - prev_cost) / prev_cost) * 100.0, 2) if prev_cost > 0 else 0.0
        trend = "UP" if diff_amount > 0 else ("DOWN" if diff_amount < 0 else "UNCHANGED")

        return {
            "product_id": product_id,
            "product_name": product_name,
            "current_period": curr_period,
            "previous_period": prev_period,
            "current_month_cost": round(current_cost, 2),
            "previous_month_cost": round(prev_cost, 2),
            "price_difference_amount": diff_amount,
            "price_difference_percent": diff_percent,
            "trend_direction": trend,
        }

    def get_all_products_monthly_comparison(self, current_ym: Optional[str] = None) -> List[Dict[str, Any]]:
        products = self.db.search_products("")
        return [self.compare_product_monthly_cost(int(p["id"]), current_ym=current_ym) for p in products]


# ==================== المرحلة 3 و 4: شبكة المحلات والعروض والاتصال المباشر ====================

class ShopNetworkService:
    def __init__(
        self,
        db_manager: DatabaseManager,
        api_base_url: str = "",
        cache_file_path: str = DEFAULT_CACHE_PATH,
    ) -> None:
        self.db = db_manager
        self.api_base_url = (api_base_url or "").rstrip("/")
        self.cache_file_path = cache_file_path

    @staticmethod
    def _now_str() -> str:
        return datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    def get_shop_identity(self) -> Optional[Dict[str, str]]:
        with self.db.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT * FROM shop_identity WHERE id = 1;")
            row = cursor.fetchone()
            return dict(row) if row else None

    def build_local_shop_signals(self, fast_moving_min_qty_sold: float = 5.0) -> Dict[str, Any]:
        identity = self.get_shop_identity() or {
            "shop_id": "local_shop",
            "shop_name": "محلي",
            "owner_phone": "",
            "location_area_or_coords": "",
        }
        needed_items: List[Dict[str, Any]] = []
        fast_moving_items: List[Dict[str, Any]] = []
        surplus_items: List[Dict[str, Any]] = []

        with self.db.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("""
                SELECT id, name, quantity, min_quantity
                FROM products
                WHERE min_quantity > 0 AND quantity <= min_quantity;
            """)
            for row in cursor.fetchall():
                needed_items.append({
                    "product_id": int(row["id"]),
                    "item_name": row["name"],
                    "quantity": float(row["quantity"]),
                    "min_quantity": float(row["min_quantity"]),
                })

            cursor.execute("SELECT * FROM local_stock_signals ORDER BY id DESC;")
            for row in cursor.fetchall():
                entry = {
                    "item_name": row["item_name"],
                    "quantity": float(row["quantity"]),
                    "notes": row["notes"] or "",
                }
                if row["signal_type"] == "NEEDED":
                    needed_items.append(entry)
                elif row["signal_type"] == "SURPLUS":
                    surplus_items.append(entry)

            cursor.execute("""
                SELECT p.id, p.name, p.quantity, COALESCE(SUM(s.quantity), 0) AS total_sold
                FROM products p
                JOIN sales s ON s.product_id = p.id
                GROUP BY p.id, p.name, p.quantity
                HAVING total_sold >= ?
                ORDER BY total_sold DESC;
            """, (float(fast_moving_min_qty_sold),))
            for row in cursor.fetchall():
                fast_moving_items.append({
                    "product_id": int(row["id"]),
                    "item_name": row["name"],
                    "current_quantity": float(row["quantity"]),
                    "total_sold": float(row["total_sold"]),
                })

        return {
            "shop": identity,
            "needed_items": needed_items,
            "fast_moving_items": fast_moving_items,
            "available_surplus_for_exchange": surplus_items,
        }

    def _load_cache(self) -> Dict[str, Any]:
        if not os.path.exists(self.cache_file_path):
            return {"peer_shops": [], "offers": []}
        try:
            with open(self.cache_file_path, "r", encoding="utf-8") as f:
                data = json.load(f)
                return data if isinstance(data, dict) else {"peer_shops": [], "offers": []}
        except Exception:
            return {"peer_shops": [], "offers": []}

    def _save_cache(self, payload: Dict[str, Any]) -> None:
        with open(self.cache_file_path, "w", encoding="utf-8") as f:
            json.dump(payload, f, ensure_ascii=False, indent=2)

    def _http_request(self, method: str, path: str, body: Optional[Dict[str, Any]] = None) -> Optional[Any]:
        if not self.api_base_url:
            return None
        url = f"{self.api_base_url}{path}"
        data_bytes = json.dumps(body).encode("utf-8") if body is not None else None
        req = urllib.request.Request(url, data=data_bytes, headers={"Content-Type": "application/json"}, method=method.upper())
        try:
            with urllib.request.urlopen(req, timeout=8) as resp:
                raw = resp.read().decode("utf-8")
                return json.loads(raw) if raw else {}
        except (urllib.error.URLError, urllib.error.HTTPError, TimeoutError, ValueError):
            return None

    def upsert_offer(
        self,
        title: str,
        description: str,
        price_or_discount: str,
        is_active: bool = True,
        offer_id: Optional[str] = None,
        shop_name_override: Optional[str] = None,
        shop_location_override: Optional[str] = None,
        owner_phone_override: Optional[str] = None,
    ) -> Dict[str, Any]:
        identity = self.get_shop_identity() or {}
        resolved_offer_id = (offer_id or f"offer_{uuid.uuid4().hex[:10]}").strip()
        offer_data = {
            "offer_id": resolved_offer_id,
            "shop_id": identity.get("shop_id") or "local_shop",
            "shop_name": (shop_name_override or identity.get("shop_name") or "محلي").strip(),
            "shop_location": (shop_location_override or identity.get("location_area_or_coords") or "").strip(),
            "owner_phone": (owner_phone_override or identity.get("owner_phone") or "").strip(),
            "title": title.strip(),
            "description": description.strip(),
            "price_or_discount": str(price_or_discount).strip(),
            "is_active": bool(is_active),
            "updated_at": self._now_str(),
        }

        with self.db.get_connection() as conn:
            conn.execute("""
                INSERT INTO shop_offers (
                    offer_id, shop_id, shop_name, shop_location, owner_phone,
                    title, description, price_or_discount, is_active, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(offer_id) DO UPDATE SET
                    shop_name = excluded.shop_name,
                    shop_location = excluded.shop_location,
                    owner_phone = excluded.owner_phone,
                    title = excluded.title,
                    description = excluded.description,
                    price_or_discount = excluded.price_or_discount,
                    is_active = excluded.is_active,
                    updated_at = excluded.updated_at;
            """, (
                offer_data["offer_id"],
                offer_data["shop_id"],
                offer_data["shop_name"],
                offer_data["shop_location"],
                offer_data["owner_phone"],
                offer_data["title"],
                offer_data["description"],
                offer_data["price_or_discount"],
                1 if is_active else 0,
                offer_data["updated_at"],
            ))
            conn.commit()

        self._http_request("POST", "/offers", offer_data)
        return offer_data

    def get_customer_offers_grouped_by_shop(self, active_only: bool = True) -> List[Dict[str, Any]]:
        remote_offers = self._http_request("GET", "/offers")
        cache = self._load_cache()

        if isinstance(remote_offers, list):
            cache["offers"] = remote_offers
            self._save_cache(cache)
            rows_list = remote_offers
        else:
            with self.db.get_connection() as conn:
                cursor = conn.cursor()
                if active_only:
                    cursor.execute("SELECT * FROM shop_offers WHERE is_active = 1 ORDER BY updated_at DESC;")
                else:
                    cursor.execute("SELECT * FROM shop_offers ORDER BY updated_at DESC;")
                db_rows = [dict(r) for r in cursor.fetchall()]
            rows_list = db_rows if db_rows else cache.get("offers", [])

        grouped: Dict[str, Dict[str, Any]] = {}
        for item in rows_list:
            if active_only and (item.get("is_active") is False or item.get("is_active") == 0):
                continue
            s_id = str(item.get("shop_id") or item.get("shop_name") or "shop")
            phone = str(item.get("owner_phone") or "").strip()
            clean_tel = re.sub(r"[^\d+]+", "", phone)

            if s_id not in grouped:
                grouped[s_id] = {
                    "shop_id": s_id,
                    "shop_name": str(item.get("shop_name") or ""),
                    "shop_location": str(item.get("shop_location") or ""),
                    "owner_phone": phone,
                    "call_uri": f"tel:{clean_tel}" if clean_tel else "",
                    "offers": [],
                }

            detail_text = f"{item.get('title', '')} - {item.get('description', '')} ({item.get('price_or_discount', '')})".strip(" -")
            grouped[s_id]["offers"].append({
                "offer_id": item.get("offer_id"),
                "title": str(item.get("title") or ""),
                "description": str(item.get("description") or ""),
                "price_or_discount": str(item.get("price_or_discount") or ""),
                "offer_details": detail_text,
            })

        return list(grouped.values())

    @staticmethod
    def trigger_direct_phone_call(owner_phone: str) -> str:
        clean_phone = re.sub(r"[^\d+]+", "", owner_phone or "")
        if not clean_phone:
            raise ValueError("owner_phone is empty.")
        tel_uri = f"tel:{clean_phone}"
        try:
            from jnius import autoclass  # type: ignore

            Intent = autoclass("android.content.Intent")
            Uri = autoclass("android.net.Uri")
            PythonActivity = autoclass("org.kivy.android.PythonActivity")

            intent = Intent(Intent.ACTION_DIAL)
            intent.setData(Uri.parse(tel_uri))
            PythonActivity.mActivity.startActivity(intent)
        except Exception:
            webbrowser.open(tel_uri)
        return tel_uri




# ==================== واجهة التطبيق ====================

NAVY = (0.05, 0.16, 0.42, 1)
MUTED = (0.28, 0.37, 0.52, 1)
WHITE = (1, 1, 1, 1)
SOFT_WHITE = (1, 1, 1, 0.88)

# ألوان الأقسام
C_BLUE = (0.14, 0.44, 0.96, 1)
C_INDIGO = (0.33, 0.36, 0.95, 1)
C_GREEN = (0.10, 0.68, 0.42, 1)
C_ORANGE = (0.98, 0.55, 0.10, 1)
C_RED = (0.90, 0.25, 0.36, 1)
C_PURPLE = (0.58, 0.32, 0.92, 1)
C_TEAL = (0.00, 0.66, 0.72, 1)
C_GOLD = (0.95, 0.68, 0.08, 1)
RED = (0.80, 0.12, 0.12, 1)
GREEN = (0.04, 0.52, 0.27, 1)

_PAY_MAP = {
    "CASH": "CASH", "نقدي": "CASH", "نقد": "CASH", "كاش": "CASH",
    "CREDIT": "CREDIT", "آجل": "CREDIT", "اجل": "CREDIT", "أجل": "CREDIT", "دين": "CREDIT",
    "GIFT": "GIFT", "هدية": "GIFT", "هديه": "GIFT",
}
_PERIOD_MAP = {
    "WEEKLY": "WEEKLY", "أسبوعي": "WEEKLY", "اسبوعي": "WEEKLY",
    "MONTHLY": "MONTHLY", "شهري": "MONTHLY",
    "NONE": "NONE", "بدون": "NONE", "": "NONE",
}
_PERIOD_AR = {"WEEKLY": "أسبوعي", "MONTHLY": "شهري", "NONE": "بدون"}
_TREND_AR = {
    "UP": ("ارتفاع ▲", RED),
    "DOWN": ("انخفاض ▼", GREEN),
    "UNCHANGED": ("ثابت", MUTED),
    "NO_PREVIOUS_DATA": ("لا توجد بيانات سابقة", MUTED),
}


def fmt_num(value: Any) -> str:
    try:
        text = f"{float(value):,.2f}"
    except (TypeError, ValueError):
        return str(value)
    return text.rstrip("0").rstrip(".") if "." in text else text


def friendly_error(exc: Exception) -> str:
    msg = str(exc)
    if "Insufficient stock" in msg:
        m = re.search(r"Available:\s*([\d.]+)", msg)
        return "الكمية غير كافية في المخزون" + (f" (المتوفر: {fmt_num(m.group(1))})" if m else "")
    table = (
        ("Product not found", "الصنف غير موجود"),
        ("Customer not found", "العميل غير موجود"),
        ("customer_id is required", "اختر عميلاً (رقم العميل) للبيع الآجل"),
        ("quantity must be", "الكمية يجب أن تكون أكبر من صفر"),
        ("payment_type must", "نوع الدفع غير صحيح (نقدي / آجل / هدية)"),
        ("Payment amount", "المبلغ يجب أن يكون أكبر من صفر"),
    )
    for key, ar in table:
        if key in msg:
            return ar
    if isinstance(exc, ValueError) and "invalid literal" in msg:
        return "أدخل أرقاماً صحيحة"
    return msg


def to_float(field: "ArabicMDTextField", default: float = 0.0) -> float:
    try:
        return float(field.raw_text or default)
    except ValueError:
        return default


def fade_in(widget, index: int = 0, duration: float = 0.4) -> None:
    """Staggered fade-in used to make lists and tiles feel alive."""
    widget.opacity = 0
    Clock.schedule_once(
        lambda *_: Animation(opacity=1, duration=duration, t="out_cubic").start(widget),
        min(index, 10) * 0.06,
    )


# ---------------------------------------------------------------- widgets
class TintedBox(BoxLayout):
    """Colourful frosted-glass box (solid tint + glossy top half + soft border)."""

    def __init__(self, tint=C_BLUE, radius=20, **kwargs):
        kwargs.setdefault("orientation", "vertical")
        kwargs.setdefault("padding", dp(12))
        kwargs.setdefault("spacing", dp(2))
        super().__init__(**kwargs)
        self._r = dp(radius)
        with self.canvas.before:
            self._tint = Color(*tint)
            self._bg = RoundedRectangle(radius=[self._r])
            Color(1, 1, 1, 0.20)
            self._sheen = RoundedRectangle(radius=[self._r, self._r, 0, 0])
        with self.canvas.after:
            Color(1, 1, 1, 0.55)
            self._border = Line(rounded_rectangle=(0, 0, 10, 10, self._r), width=dp(1.1))
        self.bind(pos=self._update, size=self._update)

    def set_tint(self, tint) -> None:
        self._tint.rgba = tint

    def _update(self, *_):
        self._bg.pos, self._bg.size = self.pos, self.size
        self._sheen.pos = (self.x, self.y + self.height * 0.5)
        self._sheen.size = (self.width, self.height * 0.5)
        self._border.rounded_rectangle = (self.x, self.y, self.width, self.height, self._r)


class ColorTile(ButtonBehavior, TintedBox):
    """Clickable colourful tile with a press effect."""

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.bind(on_press=lambda *_: setattr(self, "opacity", 0.72),
                  on_release=lambda *_: Animation(opacity=1, duration=0.18).start(self))


class GlassCard(BoxLayout):
    """White frosted card with a coloured accent stripe on the right (RTL)."""

    def __init__(self, accent=None, **kwargs):
        kwargs.setdefault("orientation", "vertical")
        kwargs.setdefault("size_hint_y", None)
        kwargs.setdefault("spacing", dp(4))
        kwargs.setdefault("padding", (dp(14), dp(10), dp(20) if accent else dp(14), dp(10)))
        super().__init__(**kwargs)
        self._accent = accent
        with self.canvas.before:
            Color(1, 1, 1, 0.86)
            self._bg = RoundedRectangle(radius=[dp(18)])
        with self.canvas.after:
            Color(1, 1, 1, 0.95)
            self._border = Line(rounded_rectangle=(0, 0, 10, 10, dp(18)), width=dp(1))
            if accent:
                Color(*accent)
                self._stripe = RoundedRectangle(radius=[dp(3)])
        self.bind(pos=self._update, size=self._update)

    def _update(self, *_):
        self._bg.pos, self._bg.size = self.pos, self.size
        self._border.rounded_rectangle = (self.x, self.y, self.width, self.height, dp(18))
        if self._accent:
            self._stripe.pos = (self.right - dp(13), self.y + dp(14))
            self._stripe.size = (dp(6), max(self.height - dp(28), 0))


class RoundIcon(ButtonBehavior, FloatLayout):
    """Round translucent button holding an icon (back button / section badge)."""

    def __init__(self, icon_name, size=44, **kwargs):
        kwargs.setdefault("size_hint", (None, None))
        kwargs["size"] = (dp(size), dp(size))
        super().__init__(**kwargs)
        with self.canvas.before:
            Color(1, 1, 1, 0.22)
            self._circle = Ellipse()
            Color(1, 1, 1, 0.5)
            self._ring = Line(ellipse=(0, 0, 10, 10), width=dp(1))
        self.bind(pos=self._update, size=self._update)
        self.add_widget(make_icon(icon_name, WHITE, "24sp", pos_hint={"center_x": 0.5, "center_y": 0.5}))

    def _update(self, *_):
        self._circle.pos, self._circle.size = self.pos, self.size
        self._ring.ellipse = (self.x, self.y, self.width, self.height)


class AccentBar(Widget):
    def __init__(self, color, **kwargs):
        super().__init__(**kwargs)
        with self.canvas:
            Color(*color)
            self._rect = RoundedRectangle(radius=[dp(2)])
        self.bind(pos=self._update, size=self._update)

    def _update(self, *_):
        self._rect.pos, self._rect.size = self.pos, self.size


class CountLabel(ArabicMDLabel):
    """Number label that counts up smoothly whenever its value changes."""
    value = NumericProperty(0)

    def on_value(self, _inst, val):
        self.text = display_arabic(fmt_num(round(val, 2)))

    target = 0.0

    def count_to(self, target, duration: float = 0.9) -> None:
        self.target = float(target)
        Animation.cancel_all(self, "value")
        Animation(value=self.target, duration=duration, t="out_quad").start(self)


class LoadingBar(Widget):
    progress = NumericProperty(0)

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        with self.canvas:
            Color(1, 1, 1, 0.25)
            self._track = RoundedRectangle(radius=[dp(4)])
            Color(1, 1, 1, 0.95)
            self._fill = RoundedRectangle(radius=[dp(4)])
        self.bind(pos=self._update, size=self._update, progress=self._update)

    def _update(self, *_):
        self._track.pos, self._track.size = self.pos, self.size
        self._fill.pos = self.pos
        self._fill.size = (max(self.width * self.progress, 0), self.height)


def make_icon(name, color=WHITE, size="30sp", **kwargs):
    if MDIcon is None or name not in md_icons:
        return ArabicMDLabel(text="●", halign="center", theme_text_color="Custom", text_color=color, **kwargs)
    return MDIcon(icon=name, halign="center", theme_text_color="Custom", text_color=color, font_size=size, **kwargs)


def make_label(text, bold=False, color=NAVY, style="Body1", halign="right", **kwargs) -> ArabicMDLabel:
    return ArabicMDLabel(
        text=text, halign=halign, bold=bold, font_style=style,
        theme_text_color="Custom", text_color=color, **kwargs,
    )


def make_button(text, callback, color=None, **kwargs):
    kwargs.setdefault("size_hint", (1, None))
    if color is not None:
        kwargs["md_bg_color"] = color
    return ArabicRaisedButton(text=text, on_release=callback, **kwargs)


def make_field(**kwargs) -> ArabicMDTextField:
    field = ArabicMDTextField(**kwargs)
    if field.size_hint_y is not None and "size_hint_y" not in kwargs:
        field.size_hint_y = None
        field.height = dp(56)
    return field


class ShopManagerApp(MDApp):
    title = "Shop Manager | إدارة المتجر"

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        os.makedirs(self.user_data_dir, exist_ok=True)
        self.db = DatabaseManager(os.path.join(self.user_data_dir, DEFAULT_DB_PATH))
        self.ocr = InvoiceOCRService(self.db)
        self.network = ShopNetworkService(self.db, cache_file_path=os.path.join(self.user_data_dir, DEFAULT_CACHE_PATH))
        self._dialog: Optional[MDDialog] = None
        self.tile_sub: Dict[str, ArabicMDLabel] = {}
        self.home_stats: Dict[str, CountLabel] = {}
        self.stat_labels: Dict[str, CountLabel] = {}
        self.stat_tiles: Dict[str, TintedBox] = {}
        self._home_tiles: List[Any] = []

    # ---------- dialogs ----------
    def show_dialog(self, title: str, text: str) -> None:
        if self._dialog:
            self._dialog.dismiss()
        self._dialog = ArabicMDDialog(
            title=title,
            text=text,
            buttons=[ArabicFlatButton(text="حسناً", on_release=lambda *_: self._dialog.dismiss())],
        )
        self._dialog.open()

    # ---------- build / navigation ----------
    def build(self):
        self.theme_cls.primary_palette = "Blue"
        self.theme_cls.accent_palette = "Cyan"
        self.theme_cls.theme_style = "Light"
        Window.softinput_mode = "below_target"
        Window.clearcolor = (0.04, 0.27, 0.80, 1)
        Window.bind(on_keyboard=self._on_key)

        self.sm = ScreenManager(transition=FadeTransition(duration=0.45))
        self.sm.add_widget(self._build_splash())
        self.sm.add_widget(self._build_home())
        self.sm.add_widget(self._section("inventory", "المخزون والمبيعات", "package-variant", C_BLUE, self._build_inventory()))
        self.sm.add_widget(self._section("debts", "العملاء والديون", "account-group", C_ORANGE, self._build_debts()))
        self.sm.add_widget(self._section("invoices", "الفواتير والأسعار", "receipt", C_PURPLE, self._build_invoices()))
        self.sm.add_widget(self._section("offers", "العروض", "tag-multiple", C_GREEN, self._build_offers()))
        self.refresh_products()
        self.refresh_customers()
        self.refresh_price_comparison()
        self.refresh_offers()
        return self.sm

    def on_start(self):
        Animation(progress=1, duration=2.4, t="in_out_quad").start(self._loading_bar)
        Clock.schedule_once(self._go_home, 2.8)
        Clock.schedule_interval(self._tick_clock, 1)
        self._tick_clock()

    def _go_home(self, *_):
        if self.sm.current == "splash":
            self.sm.transition = FadeTransition(duration=0.45)
            self.sm.current = "home"

    def go(self, name: str, back: bool = False) -> None:
        self.sm.transition = SlideTransition(direction="right" if back else "left", duration=0.28)
        self.sm.current = name

    def _on_key(self, _window, key, *_args):
        if key == 27 and self.sm.current not in ("home", "splash"):  # Android back button
            self.go("home", back=True)
            return True
        return False

    def _tick_clock(self, *_):
        if hasattr(self, "clock_label"):
            now = datetime.now()
            self.clock_label.set_text(f"{now.strftime('%Y-%m-%d')}   {now.strftime('%H:%M:%S')}")

    # ---------- splash ----------
    def _build_splash(self) -> Screen:
        scr = Screen(name="splash")
        root = FloatLayout()
        root.add_widget(Image(source=os.path.join(ASSETS_DIR, "bg_splash.jpg"), fit_mode="cover"))
        logo = Image(
            source=os.path.join(ASSETS_DIR, "logo.png"), size_hint=(None, None),
            size=(dp(150), dp(150)), pos_hint={"center_x": 0.5, "center_y": 0.76},
        )
        root.add_widget(logo)
        pulse = Animation(opacity=0.82, duration=0.9, t="in_out_sine") + Animation(opacity=1, duration=0.9, t="in_out_sine")
        pulse.repeat = True
        pulse.start(logo)
        root.add_widget(make_label(
            "نظام محاسبي متكامل", bold=True, color=WHITE, style="H4", halign="center",
            size_hint=(1, None), height=dp(56), pos_hint={"center_x": 0.5, "center_y": 0.625},
        ))
        root.add_widget(make_label(
            "إدارة أسهل .. أعمال أنجح", color=(1, 1, 1, 0.88), style="Subtitle1", halign="center",
            size_hint=(1, None), height=dp(34), pos_hint={"center_x": 0.5, "center_y": 0.57},
        ))
        root.add_widget(make_label(
            "جاري التحميل...", color=(1, 1, 1, 0.85), style="Caption", halign="center",
            size_hint=(1, None), height=dp(24), pos_hint={"center_x": 0.5, "center_y": 0.115},
        ))
        self._loading_bar = LoadingBar(
            size_hint=(None, None), size=(dp(190), dp(6)), pos_hint={"center_x": 0.5, "center_y": 0.085},
        )
        root.add_widget(self._loading_bar)
        scr.add_widget(root)
        scr.bind(on_touch_down=lambda *_: self._go_home())  # tap to skip
        return scr

    # ---------- home (colourful navigation tiles) ----------
    def _build_home(self) -> Screen:
        scr = Screen(name="home")
        root = FloatLayout()
        root.add_widget(Image(source=os.path.join(ASSETS_DIR, "bg_main.jpg"), fit_mode="cover"))
        col = BoxLayout(orientation="vertical")

        header = BoxLayout(size_hint_y=None, height=dp(74), padding=(dp(16), dp(8)), spacing=dp(10))
        titles = BoxLayout(orientation="vertical")
        titles.add_widget(make_label("نظام محاسبي متكامل", bold=True, color=WHITE, style="H6"))
        self.clock_label = make_label("", color=(1, 1, 1, 0.9), style="Caption")
        titles.add_widget(self.clock_label)
        header.add_widget(titles)
        logo_cell = FloatLayout(size_hint=(None, 1), width=dp(60))
        logo = Image(source=os.path.join(ASSETS_DIR, "logo.png"), size_hint=(None, None), size=(dp(48), dp(48)),
                     pos_hint={"center_x": 0.5, "center_y": 0.5})
        logo_cell.add_widget(logo)
        beat = Animation(opacity=0.75, duration=1.1, t="in_out_sine") + Animation(opacity=1, duration=1.1, t="in_out_sine")
        beat.repeat = True
        beat.start(logo)
        header.add_widget(logo_cell)
        col.add_widget(header)

        scroll = ScrollView(bar_width=dp(3))
        body = BoxLayout(orientation="vertical", spacing=dp(12), padding=(dp(14), dp(14), dp(14), dp(24)), size_hint_y=None)
        body.bind(minimum_height=body.setter("height"))

        # live summary
        summary = BoxLayout(size_hint_y=None, height=dp(92), spacing=dp(12))
        for key, title, tint in (("debts", "إجمالي الديون", C_ORANGE), ("today", "مبيعات اليوم", C_GREEN)):
            box = TintedBox(tint=tint, padding=(dp(14), dp(10)))
            box.add_widget(make_label(title, color=SOFT_WHITE, style="Caption", size_hint_y=None, height=dp(22)))
            val = CountLabel(text="0", halign="right", font_style="H5", bold=True, theme_text_color="Custom", text_color=WHITE)
            box.add_widget(val)
            self.home_stats[key] = val
            summary.add_widget(box)
            self._home_tiles.append(box)
        body.add_widget(summary)

        # navigation tiles (first item is placed on the right: RTL)
        items = [
            ("sale", "تسجيل بيع", "cash-multiple", C_RED, lambda *_: self.open_record_sale()),
            ("inventory", "المخزون", "package-variant", C_BLUE, lambda *_: self.go("inventory")),
            ("add", "إضافة صنف", "plus-box", C_INDIGO, lambda *_: self.open_add_product()),
            ("debts", "العملاء والديون", "account-group", C_ORANGE, lambda *_: self.go("debts")),
            ("invoices", "الفواتير والأسعار", "receipt", C_PURPLE, lambda *_: self.go("invoices")),
            ("offers", "العروض", "tag-multiple", C_GREEN, lambda *_: self.go("offers")),
            ("backup", "نسخ احتياطي", "cloud-upload", C_TEAL, lambda *_: self.backup_db()),
            ("restore", "استعادة", "backup-restore", C_GOLD, lambda *_: self.restore_db()),
        ]
        rows = (len(items) + 1) // 2
        grid = GridLayout(cols=2, spacing=dp(12), size_hint_y=None, height=dp(rows * 122 + (rows - 1) * 12))
        ordered = []
        for i in range(0, len(items), 2):
            ordered.extend(reversed(items[i:i + 2]))
        for key, title, icon, tint, action in ordered:
            tile = ColorTile(tint=tint, padding=(dp(8), dp(10)), on_release=action)
            cell = FloatLayout(size_hint_y=0.5)
            cell.add_widget(make_icon(icon, WHITE, "40sp", pos_hint={"center_x": 0.5, "center_y": 0.5}))
            tile.add_widget(cell)
            tile.add_widget(make_label(title, bold=True, color=WHITE, style="Subtitle1", halign="center", size_hint_y=None, height=dp(26)))
            sub = make_label("", color=SOFT_WHITE, style="Caption", halign="center", size_hint_y=None, height=dp(18))
            tile.add_widget(sub)
            self.tile_sub[key] = sub
            grid.add_widget(tile)
            self._home_tiles.append(tile)
        body.add_widget(grid)
        scroll.add_widget(body)
        col.add_widget(scroll)
        root.add_widget(col)
        scr.add_widget(root)
        scr.bind(on_pre_enter=self._animate_home)
        return scr

    def _animate_home(self, *_):
        for i, tile in enumerate(self._home_tiles):
            fade_in(tile, i)
        for label in self.home_stats.values():
            label.value = 0
            label.count_to(label.target)

    # ---------- generic section screen ----------
    def _section(self, name: str, title: str, icon: str, color, content) -> Screen:
        scr = Screen(name=name)
        root = FloatLayout()
        root.add_widget(Image(source=os.path.join(ASSETS_DIR, "bg_main.jpg"), fit_mode="cover"))
        col = BoxLayout(orientation="vertical")
        header = BoxLayout(size_hint_y=None, height=dp(66), padding=(dp(14), dp(10)), spacing=dp(10))
        header.add_widget(RoundIcon(icon, 44))
        header.add_widget(make_label(title, bold=True, color=WHITE, style="H6"))
        back = RoundIcon("arrow-right", 44)
        back.bind(on_release=lambda *_: self.go("home", back=True))
        header.add_widget(back)
        col.add_widget(header)

        holder = FloatLayout(size_hint_y=None, height=dp(5))
        bar = AccentBar(color, size_hint=(0.001, 1), pos_hint={"right": 0.96, "y": 0})
        holder.add_widget(bar)
        col.add_widget(holder)
        col.add_widget(content)
        root.add_widget(col)
        scr.add_widget(root)

        def on_enter(*_):
            bar.size_hint_x = 0.001
            Animation(size_hint_x=0.92, duration=0.55, t="out_cubic").start(bar)
            for i, child in enumerate(self._animated_children(name)):
                fade_in(child, i, 0.3)

        scr.bind(on_pre_enter=on_enter)
        return scr

    def _animated_children(self, name: str):
        box = {"inventory": getattr(self, "prod_list", None), "debts": getattr(self, "cust_list", None),
               "invoices": getattr(self, "ocr_list", None), "offers": getattr(self, "offers_list", None)}.get(name)
        return list(reversed(box.children)) if box is not None else []

    def _scroll_column(self):
        scroll = ScrollView(bar_width=dp(3))
        col = BoxLayout(orientation="vertical", spacing=dp(10), padding=(dp(12), dp(8), dp(12), dp(24)), size_hint_y=None)
        col.bind(minimum_height=col.setter("height"))
        scroll.add_widget(col)
        return scroll, col

    @staticmethod
    def _list_box() -> BoxLayout:
        box = BoxLayout(orientation="vertical", spacing=dp(8), size_hint_y=None)
        box.bind(minimum_height=box.setter("height"))
        return box

    def _build_inventory(self):
        scroll, col = self._scroll_column()
        grid = GridLayout(cols=2, spacing=dp(10), size_hint_y=None, height=dp(3 * 80 + 2 * 10))
        for key, title, tint in (
            ("all_sales", "إجمالي المبيعات", C_BLUE), ("today", "مبيعات اليوم", C_GREEN),
            ("credit", "آجل اليوم", C_ORANGE), ("cash", "نقدي اليوم", C_TEAL),
            ("low", "أصناف منخفضة", C_PURPLE), ("debts", "إجمالي الديون", C_RED),
        ):
            tile = TintedBox(tint=tint, padding=(dp(12), dp(8)), radius=18)
            tile.add_widget(make_label(title, color=SOFT_WHITE, style="Caption", size_hint_y=None, height=dp(20)))
            val = CountLabel(text="0", halign="right", font_style="H6", bold=True, theme_text_color="Custom", text_color=WHITE)
            tile.add_widget(val)
            self.stat_labels[key] = val
            self.stat_tiles[key] = tile
            grid.add_widget(tile)
        col.add_widget(grid)

        self.prod_search = make_field(hint_text="بحث بالاسم أو الباركود...", on_text=lambda *_: self.refresh_products())
        col.add_widget(self.prod_search)
        row = BoxLayout(size_hint_y=None, height=dp(44), spacing=dp(8))
        row.add_widget(make_button("إضافة صنف", lambda *_: self.open_add_product(), C_BLUE))
        row.add_widget(make_button("تسجيل بيع", lambda *_: self.open_record_sale(), C_GREEN))
        col.add_widget(row)
        self.prod_list = self._list_box()
        col.add_widget(self.prod_list)
        return scroll

    def _build_debts(self):
        scroll, col = self._scroll_column()
        self.cust_search = make_field(hint_text="بحث بالاسم أو الهاتف...", on_text=lambda *_: self.refresh_customers())
        col.add_widget(self.cust_search)
        row = BoxLayout(size_hint_y=None, height=dp(44), spacing=dp(8))
        row.add_widget(make_button("إضافة عميل", lambda *_: self.open_add_customer(), C_ORANGE))
        col.add_widget(row)
        self.cust_list = self._list_box()
        col.add_widget(self.cust_list)
        return scroll

    def _build_invoices(self):
        scroll, col = self._scroll_column()
        self.ocr_img_input = make_field(hint_text="مسار صورة الفاتورة...")
        self.ocr_txt_input = make_field(
            hint_text="نص الفاتورة (مثال: سكر 5 20)...", multiline=True, size_hint_y=None, height=dp(96),
        )
        col.add_widget(self.ocr_img_input)
        col.add_widget(self.ocr_txt_input)
        row = BoxLayout(size_hint_y=None, height=dp(44), spacing=dp(8))
        row.add_widget(make_button("ترحيل للمخزون", lambda *_: self.run_ocr_update(), C_PURPLE))
        row.add_widget(make_button("مقارنة الأسعار", lambda *_: self.refresh_price_comparison(), C_TEAL))
        col.add_widget(row)
        self.ocr_list = self._list_box()
        col.add_widget(self.ocr_list)
        return scroll

    def _build_offers(self):
        scroll, col = self._scroll_column()
        row = BoxLayout(size_hint_y=None, height=dp(44), spacing=dp(8))
        row.add_widget(make_button("إضافة عرض", lambda *_: self.open_add_offer(), C_GREEN))
        col.add_widget(row)
        self.offers_list = self._list_box()
        col.add_widget(self.offers_list)
        return scroll

    @staticmethod
    def _empty_card(text: str) -> GlassCard:
        card = GlassCard(height=dp(64))
        card.add_widget(make_label(text, color=MUTED, halign="center"))
        return card

    # ---------- inventory ----------
    def refresh_products(self) -> None:
        daily = self.db.get_daily_breakdown()
        grand = self.db.get_all_time_sales_total()
        all_products = self.db.search_products("")
        low_count = sum(1 for p in all_products if p["min_quantity"] > 0 and p["quantity"] <= p["min_quantity"])
        for key, val in (
            ("today", daily["total_sales"]), ("all_sales", grand), ("cash", daily["cash_sales"]),
            ("credit", daily["credit_sales"]), ("debts", daily["total_all_debts"]), ("low", low_count),
        ):
            self.stat_labels[key].count_to(val)
        self.stat_tiles["low"].set_tint(C_RED if low_count else C_PURPLE)
        self.home_stats["today"].count_to(daily["total_sales"])
        self.home_stats["debts"].count_to(daily["total_all_debts"])
        self.tile_sub["inventory"].set_text(f"{len(all_products)} صنف" + (f" • {low_count} منخفض" if low_count else ""))

        self.prod_list.clear_widgets()
        products = self.db.search_products(self.prod_search.raw_text)
        if not products:
            self.prod_list.add_widget(self._empty_card("لا توجد أصناف. اضغط «إضافة صنف» للبدء."))
        for i, p in enumerate(products):
            low = p["min_quantity"] > 0 and p["quantity"] <= p["min_quantity"]
            card = GlassCard(accent=C_RED if low else C_GREEN, height=dp(88))
            card.add_widget(make_label(f"#{p['id']} - {p['name']} | باركود: {p['barcode'] or '-'}", bold=True))
            details = f"الكمية: {fmt_num(p['quantity'])} | تكلفة: {fmt_num(p['cost_price'])} | بيع: {fmt_num(p['sell_price'])}"
            if low:
                details += " | مخزون منخفض"
            card.add_widget(make_label(details, color=RED if low else MUTED, style="Body2"))
            self.prod_list.add_widget(card)
            fade_in(card, i, 0.3)

    def open_add_product(self) -> None:
        box = BoxLayout(orientation="vertical", spacing=dp(6), size_hint_y=None, height=dp(340))
        f_name = make_field(hint_text="اسم الصنف")
        f_bar = make_field(hint_text="الباركود")
        f_qty = make_field(hint_text="الكمية", input_filter="float")
        f_cost = make_field(hint_text="سعر التكلفة", input_filter="float")
        f_sell = make_field(hint_text="سعر البيع", input_filter="float")
        f_min = make_field(hint_text="الحد الأدنى", input_filter="float")
        for w in (f_name, f_bar, f_qty, f_cost, f_sell, f_min):
            box.add_widget(w)

        def save(*_):
            if not f_name.raw_text.strip():
                return
            self.db.add_or_update_product(
                name=f_name.raw_text,
                barcode=f_bar.raw_text,
                quantity=to_float(f_qty),
                cost_price=to_float(f_cost),
                sell_price=to_float(f_sell),
                min_quantity=to_float(f_min),
            )
            dlg.dismiss()
            self.refresh_products()

        dlg = ArabicMDDialog(title="إضافة صنف", type="custom", content_cls=box, buttons=[
            ArabicFlatButton(text="إلغاء", on_release=lambda *_: dlg.dismiss()),
            ArabicRaisedButton(text="حفظ", md_bg_color=C_BLUE, on_release=save),
        ])
        dlg.open()

    def open_record_sale(self) -> None:
        box = BoxLayout(orientation="vertical", spacing=dp(6), size_hint_y=None, height=dp(250))
        f_pid = make_field(hint_text="رقم الصنف", input_filter="int")
        f_qty = make_field(hint_text="الكمية", input_filter="float", text="1")
        f_type = make_field(hint_text="نوع الدفع: نقدي / آجل / هدية", text="نقدي")
        f_cid = make_field(hint_text="رقم العميل (للبيع الآجل)", input_filter="int")
        for w in (f_pid, f_qty, f_type, f_cid):
            box.add_widget(w)

        def submit(*_):
            try:
                key = f_type.raw_text.strip().upper() or "CASH"
                res = self.db.record_sale(
                    product_id=int(f_pid.raw_text),
                    quantity=to_float(f_qty, 1.0),
                    payment_type=_PAY_MAP.get(key, key),
                    customer_id=int(f_cid.raw_text) if f_cid.raw_text.strip() else None,
                )
                dlg.dismiss()
                self.refresh_products()
                self.refresh_customers()
                self.show_dialog("تم البيع", f"الإجمالي: {fmt_num(res['total_amount'])} | المتبقي: {fmt_num(res['remaining_stock'])}")
            except Exception as exc:
                self.show_dialog("خطأ", friendly_error(exc))

        dlg = ArabicMDDialog(title="تسجيل بيع", type="custom", content_cls=box, buttons=[
            ArabicFlatButton(text="إلغاء", on_release=lambda *_: dlg.dismiss()),
            ArabicRaisedButton(text="تأكيد", md_bg_color=C_GREEN, on_release=submit),
        ])
        dlg.open()

    # ---------- customers / debts ----------
    def refresh_customers(self) -> None:
        self.cust_list.clear_widgets()
        customers = self.db.search_customers(self.cust_search.raw_text)
        debtors = sum(1 for c in customers if float(c["total_debt"]) > 0)
        self.tile_sub["debts"].set_text(f"{len(customers)} عميل" + (f" • {debtors} مدين" if debtors else ""))
        if not customers:
            self.cust_list.add_widget(self._empty_card("لا يوجد عملاء. اضغط «إضافة عميل» للبدء."))
        for i, c in enumerate(customers):
            has_debt = float(c["total_debt"]) > 0
            card = GlassCard(accent=C_ORANGE if has_debt else C_GREEN, height=dp(134))
            card.add_widget(make_label(f"#{c['id']} - {c['name']} | هاتف: {c['phone'] or '-'}", bold=True))
            card.add_widget(make_label(
                f"الدين: {fmt_num(c['total_debt'])} | التذكير: {_PERIOD_AR.get(c['reminder_period'], c['reminder_period'])}",
                color=RED if has_debt else GREEN, style="Body2",
            ))
            row = BoxLayout(size_hint_y=None, height=dp(40), spacing=dp(6))
            row.add_widget(make_button("تسديد", lambda *_, cust=c: self.open_pay_debt(cust), C_ORANGE))
            row.add_widget(make_button("WhatsApp", lambda *_, cust=c: self._send_rem(cust, "WHATSAPP"), (0.15, 0.72, 0.35, 1)))
            row.add_widget(make_button("SMS", lambda *_, cust=c: self._send_rem(cust, "SMS"), C_BLUE))
            card.add_widget(row)
            self.cust_list.add_widget(card)
            fade_in(card, i, 0.3)

    def _send_rem(self, cust: dict, ch: str) -> None:
        msg = build_debt_message(cust["name"], float(cust["total_debt"]))
        open_reminder_channel(ch, cust["phone"], msg)
        self.db.mark_customer_reminded(int(cust["id"]))
        self.refresh_customers()

    def open_pay_debt(self, cust: dict) -> None:
        box = BoxLayout(orientation="vertical", size_hint_y=None, height=dp(70))
        f_amt = make_field(hint_text=f"المبلغ المسدد (الدين الحالي: {fmt_num(cust['total_debt'])})", input_filter="float")
        box.add_widget(f_amt)

        def submit(*_):
            try:
                new_debt = self.db.record_debt_payment(int(cust["id"]), to_float(f_amt))
            except Exception as exc:
                dlg.dismiss()
                self.show_dialog("خطأ", friendly_error(exc))
                return
            dlg.dismiss()
            self.refresh_products()
            self.refresh_customers()
            self.show_dialog("تم التسديد", f"الدين المتبقي: {fmt_num(new_debt)}")

        dlg = ArabicMDDialog(title=f"تسديد دين: {cust['name']}", type="custom", content_cls=box, buttons=[
            ArabicFlatButton(text="إلغاء", on_release=lambda *_: dlg.dismiss()),
            ArabicRaisedButton(text="تسديد", md_bg_color=C_ORANGE, on_release=submit),
        ])
        dlg.open()

    def open_add_customer(self) -> None:
        box = BoxLayout(orientation="vertical", spacing=dp(6), size_hint_y=None, height=dp(250))
        f_name = make_field(hint_text="اسم العميل")
        f_phone = make_field(hint_text="رقم الهاتف", input_filter="int")
        f_debt = make_field(hint_text="دين ابتدائي", input_filter="float", text="0")
        f_per = make_field(hint_text="التذكير: أسبوعي / شهري / بدون", text="بدون")
        for w in (f_name, f_phone, f_debt, f_per):
            box.add_widget(w)

        def save(*_):
            if not f_name.raw_text.strip():
                return
            period = _PERIOD_MAP.get(f_per.raw_text.strip().upper(), "NONE")
            self.db.add_customer(f_name.raw_text, f_phone.raw_text, to_float(f_debt), period)
            dlg.dismiss()
            self.refresh_customers()
            self.refresh_products()

        dlg = ArabicMDDialog(title="إضافة عميل", type="custom", content_cls=box, buttons=[
            ArabicFlatButton(text="إلغاء", on_release=lambda *_: dlg.dismiss()),
            ArabicRaisedButton(text="حفظ", md_bg_color=C_ORANGE, on_release=save),
        ])
        dlg.open()

    # ---------- invoices / price comparison ----------
    def run_ocr_update(self) -> None:
        raw_txt = self.ocr_txt_input.raw_text.strip() or None
        img_p = self.ocr_img_input.raw_text.strip() or None
        if not raw_txt and not img_p:
            self.show_dialog("تنبيه", "أدخل مسار صورة أو نص فاتورة.")
            return
        try:
            scan = self.ocr.scan_invoice_for_review(image_path=img_p, raw_text_override=raw_txt)
            applied = self.ocr.confirm_and_apply_invoice(scan.get("items", []))
            self.refresh_products()
            self.refresh_price_comparison()
            self.show_dialog("تم التحديث", f"تم ترحيل {len(applied)} بند وتحديث الأسعار.")
        except Exception as exc:
            self.show_dialog("خطأ", friendly_error(exc))

    def refresh_price_comparison(self) -> None:
        self.ocr_list.clear_widgets()
        rows = self.ocr.get_all_products_monthly_comparison()
        up = sum(1 for r in rows if r["trend_direction"] == "UP")
        self.tile_sub["invoices"].set_text(f"{up} ارتفاع أسعار" if up else "مقارنة شهرية")
        if not rows:
            self.ocr_list.add_widget(self._empty_card("لا توجد أصناف للمقارنة بعد."))
        for i, r in enumerate(rows):
            prev = fmt_num(r["previous_month_cost"]) if r["previous_month_cost"] is not None else "-"
            trend_text, trend_color = _TREND_AR.get(r["trend_direction"], (r["trend_direction"], MUTED))
            card = GlassCard(accent=trend_color, height=dp(88))
            card.add_widget(make_label(f"{r['product_name']} | {trend_text}", bold=True, color=trend_color))
            card.add_widget(make_label(
                f"الحالي: {fmt_num(r['current_month_cost'])} | السابق: {prev} | "
                f"الفرق: {fmt_num(r['price_difference_amount'])} ({fmt_num(r['price_difference_percent'])}%)",
                color=MUTED, style="Body2",
            ))
            self.ocr_list.add_widget(card)
            fade_in(card, i, 0.3)

    # ---------- offers / backup ----------
    def refresh_offers(self) -> None:
        self.offers_list.clear_widgets()
        shops = self.network.get_customer_offers_grouped_by_shop(active_only=True)
        total = sum(len(s["offers"]) for s in shops)
        self.tile_sub["offers"].set_text(f"{total} عرض" if total else "انشر عرضك")
        self.tile_sub["backup"].set_text("حفظ البيانات")
        self.tile_sub["restore"].set_text("آخر نسخة")
        self.tile_sub["sale"].set_text("نقدي • آجل • هدية")
        self.tile_sub["add"].set_text("صنف جديد")
        if not shops:
            self.offers_list.add_widget(self._empty_card("لا توجد عروض. اضغط «إضافة عرض» لنشر عرضك."))
        for i, shop in enumerate(shops):
            card = GlassCard(accent=C_GREEN, height=dp(128))
            card.add_widget(make_label(f"{shop['shop_name']} - {shop['shop_location']}", bold=True))
            card.add_widget(make_label(" | ".join(o["offer_details"] for o in shop["offers"]), color=MUTED, style="Body2"))
            if shop["owner_phone"]:
                card.add_widget(make_button(
                    f"اتصال مباشر: {shop['owner_phone']}",
                    lambda *_, ph=shop["owner_phone"]: self.network.trigger_direct_phone_call(ph),
                    C_GREEN,
                ))
            self.offers_list.add_widget(card)
            fade_in(card, i, 0.3)

    def open_add_offer(self) -> None:
        box = BoxLayout(orientation="vertical", spacing=dp(6), size_hint_y=None, height=dp(340))
        f_shop = make_field(hint_text="اسم المحل")
        f_loc = make_field(hint_text="الموقع")
        f_ph = make_field(hint_text="رقم الهاتف", input_filter="int")
        f_ti = make_field(hint_text="عنوان العرض")
        f_de = make_field(hint_text="تفاصيل العرض")
        f_pr = make_field(hint_text="السعر أو الخصم")
        for w in (f_shop, f_loc, f_ph, f_ti, f_de, f_pr):
            box.add_widget(w)

        def save(*_):
            if not f_ti.raw_text.strip():
                return
            self.network.upsert_offer(
                title=f_ti.raw_text,
                description=f_de.raw_text,
                price_or_discount=f_pr.raw_text,
                shop_name_override=f_shop.raw_text or "محلي",
                shop_location_override=f_loc.raw_text or "المدينة",
                owner_phone_override=f_ph.raw_text or "",
            )
            dlg.dismiss()
            self.refresh_offers()

        dlg = ArabicMDDialog(title="إضافة عرض", type="custom", content_cls=box, buttons=[
            ArabicFlatButton(text="إلغاء", on_release=lambda *_: dlg.dismiss()),
            ArabicRaisedButton(text="حفظ", md_bg_color=C_GREEN, on_release=save),
        ])
        dlg.open()

    def backup_db(self) -> None:
        name = f"shop_manager_backup_{datetime.now().strftime('%Y%m%d_%H%M%S')}.db"
        path = os.path.join(self.user_data_dir, name)
        self.db.export_backup(path)
        self.show_dialog("نسخ احتياطي", f"تم حفظ النسخة في:\n{path}")

    def restore_db(self) -> None:
        files = sorted([f for f in os.listdir(self.user_data_dir) if f.startswith("shop_manager_backup_") and f.endswith(".db")])
        if not files:
            self.show_dialog("تنبيه", "لا يوجد ملف نسخة احتياطية.")
            return
        latest = os.path.join(self.user_data_dir, files[-1])
        self.db.restore_backup(latest)
        self.refresh_products()
        self.refresh_customers()
        self.refresh_price_comparison()
        self.refresh_offers()
        self.show_dialog("استعادة", f"تمت الاستعادة من:\n{latest}")


if __name__ == "__main__":
    ShopManagerApp().run()
