import csv
import io
import re
import hashlib
from datetime import datetime, date
from decimal import Decimal, InvalidOperation
from pathlib import Path

import frappe
from frappe import _

COLUMN_ALIASES = {
    "transaction_date": ["date", "transaction date", "txn date", "posting date", "value date"],
    "transaction_id": ["transaction id", "transaction reference", "reference no", "reference number", "ref no", "txn id", "utr", "utr no", "cheque no", "chq no"],
    "account_id": ["account id", "account number", "account no", "bank account"],
    "credit": ["credit", "credit amount", "deposit", "deposit amount", "deposits", "cr amount"],
    "debit": ["debit", "debit amount", "withdrawal", "withdrawal amount", "withdrawals", "dr amount"],
    "customer": ["customer", "customer name", "customer id", "party", "party name", "party id"]
}


def get_uploaded_file(file_url):
    file_name = frappe.db.get_value("File", {"file_url": file_url}, "name")
    if not file_name:
        frappe.throw(_("Uploaded file not found."))
    file_doc = frappe.get_doc("File", file_name)
    file_doc.check_permission("read")
    content = file_doc.get_content()
    if isinstance(content, str):
        content = content.encode("utf-8")
    extension = Path(file_doc.file_name).suffix.lower()
    return content, extension, hashlib.sha256(content).hexdigest()


def extract_transactions(content, extension):
    if extension == ".csv":
        rows = extract_csv(content)
    elif extension == ".xlsx":
        rows = extract_excel(content)
    elif extension == ".pdf":
        rows = extract_pdf(content)
    elif extension in [".png", ".jpg", ".jpeg"]:
        rows = extract_image(content)
    else:
        frappe.throw(_("Unsupported file format: {0}").format(extension))
    transactions = normalize_transactions(rows)
    if not transactions:
        frappe.throw(_("No incoming credit transactions found in the uploaded file."))
    return transactions


def extract_csv(content):
    try:
        text = content.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = content.decode("cp1252")
    try:
        dialect = csv.Sniffer().sniff(text[:4096], delimiters=",;\t")
    except csv.Error:
        dialect = csv.excel
    return list(csv.reader(io.StringIO(text), dialect))


def extract_excel(content):
    from openpyxl import load_workbook
    workbook = load_workbook(io.BytesIO(content), read_only=True, data_only=True)
    try:
        return list(workbook.active.iter_rows(values_only=True))
    finally:
        workbook.close()


def extract_pdf(content):
    import pdfplumber
    rows = []
    with pdfplumber.open(io.BytesIO(content)) as pdf:
        for page in pdf.pages:
            page_rows = []
            for table in page.extract_tables():
                if table:
                    page_rows.extend(table)
            if find_header(page_rows):
                rows.extend(page_rows)
                continue
            text_rows = parse_text_rows(page.extract_text() or "")
            if find_header(text_rows):
                rows.extend(text_rows)
                continue
            ocr_rows = extract_ocr_rows(page.to_image(resolution=300).original)
            if not find_header(ocr_rows):
                frappe.throw(_("Unable to identify transaction columns on PDF page {0}.").format(page.page_number))
            rows.extend(ocr_rows)
    return rows


def extract_image(content):
    from PIL import Image
    with Image.open(io.BytesIO(content)) as image:
        return extract_ocr_rows(image)


def extract_ocr_rows(image):
    import pytesseract
    return parse_text_rows(pytesseract.image_to_string(image, config="--psm 6 -c preserve_interword_spaces=1"))


def parse_text_rows(text):
    rows = []
    for line in text.splitlines():
        columns = re.split(r"\s{2,}|\t+|\s*\|\s*", line.strip())
        if len(columns) > 1:
            rows.append(columns)
    return rows


def normalize_header(value):
    return re.sub(r"[^a-z0-9]+", " ", str(value or "").lower()).strip()


def get_column_mapping(row):
    mapping = {}
    for index, value in enumerate(row):
        header = normalize_header(value)
        for fieldname, aliases in COLUMN_ALIASES.items():
            if header in aliases:
                mapping.setdefault(fieldname, index)
    return mapping


def find_header(rows):
    for index, row in enumerate(rows):
        mapping = get_column_mapping(row)
        if "transaction_date" in mapping and "credit" in mapping:
            return index, mapping
    return None


def get_cell(row, mapping, fieldname):
    index = mapping.get(fieldname)
    return "" if index is None or index >= len(row) else row[index]


def parse_date(value):
    if isinstance(value, datetime):
        return value.date().isoformat()
    if isinstance(value, date):
        return value.isoformat()
    value = str(value or "").strip()
    for fmt in ["%d-%m-%Y", "%d/%m/%Y", "%Y-%m-%d", "%d-%m-%y", "%d/%m/%y", "%d %b %Y", "%d-%b-%Y"]:
        try:
            return datetime.strptime(value, fmt).date().isoformat()
        except ValueError:
            continue
    raise ValueError("Invalid transaction date: " + value)


def parse_amount(value):
    value = str(value if value is not None else "").strip()
    if value in ["", "-", "—"]:
        return Decimal("0")
    value = re.sub(r"(?i)INR|Rs\.?|₹|,|\s", "", value)
    try:
        amount = Decimal(value)
        if not amount.is_finite():
            raise ValueError("Invalid amount")
        return amount
    except InvalidOperation:
        raise ValueError("Invalid amount: " + value)


def normalize_transactions(rows):
    header = find_header(rows)
    if not header:
        frappe.throw(_("Transaction Date and Credit columns could not be identified in the uploaded file."))
    header_index, mapping = header
    transactions = []
    for index, row in enumerate(rows[header_index + 1:], start=header_index + 2):
        if not any(str(value or "").strip() for value in row):
            continue
        new_mapping = get_column_mapping(row)
        if "transaction_date" in new_mapping and "credit" in new_mapping:
            mapping = new_mapping
            continue
        date_value = get_cell(row, mapping, "transaction_date")
        if str(date_value or "").strip().lower() in ["total", "grand total", "opening balance", "closing balance"]:
            continue
        try:
            credit = parse_amount(get_cell(row, mapping, "credit"))
            debit = parse_amount(get_cell(row, mapping, "debit"))
            if credit <= 0:
                continue
            if debit != 0:
                raise ValueError("Both debit and credit amounts are present.")
            transaction_date = parse_date(date_value)
        except ValueError as error:
            frappe.throw(_("File Row {0}: {1}").format(index, str(error)))
        transactions.append({
            "transaction_date": transaction_date,
            "transaction_id": str(get_cell(row, mapping, "transaction_id") or "").strip(),
            "account_id": str(get_cell(row, mapping, "account_id") or "").strip(),
            "customer": str(get_cell(row, mapping, "customer") or "").strip(),
            "amount": float(credit)
        })
    return transactions