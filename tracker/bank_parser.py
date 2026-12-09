"""
Turn a bank's exported CSV into clean transaction rows.

Pure Python on purpose (no Django imports) so it can be tested on its own.
views.import_bank() turns the rows into Transaction objects.

The steps, in order:
  1. decode the bytes and work out the delimiter
  2. find the header row (some banks put summary lines above it)
  3. work out which column is the date / description / amount (or debit+credit)
  4. work out the date format by testing it against EVERY row
  5. loop over the rows: parse date + amount, decide income/expense, guess a category
"""
import csv
import io
import re
from dataclasses import dataclass, field
from datetime import datetime
from decimal import Decimal, InvalidOperation

# ---------------------------------------------------------------------------
# 1. Column names banks use (lowercase, checked in priority order)
# ---------------------------------------------------------------------------
DATE_COLUMNS = ['transaction date', 'trans date', 'trans. date', 'date',
                'posting date', 'posted date', 'post date']
DESCRIPTION_COLUMNS = ['description', 'transaction description', 'details',
                       'payee', 'merchant', 'name', 'narrative', 'memo']
AMOUNT_COLUMNS = ['amount', 'transaction amount', 'amt']
DEBIT_COLUMNS = ['debit', 'debits', 'withdrawal', 'withdrawals', 'money out', 'paid out']
CREDIT_COLUMNS = ['credit', 'credits', 'deposit', 'deposits', 'money in', 'paid in']
BANK_CATEGORY_COLUMNS = ['category']

# tried in order; the first one that fits EVERY date in the file wins (US order first)
DATE_FORMATS = [
    '%Y-%m-%d', '%Y-%m-%d %H:%M:%S', '%m/%d/%Y', '%m/%d/%y', '%m-%d-%Y',
    '%d/%m/%Y', '%d/%m/%y', '%d-%m-%Y', '%Y/%m/%d',
    '%d %b %Y', '%d-%b-%Y', '%d-%b-%y', '%b %d, %Y', '%B %d, %Y',
]
# month-first formats and their day-first twins, used to warn about 03/04/2026
AMBIGUOUS_TWINS = {'%m/%d/%Y': '%d/%m/%Y', '%m/%d/%y': '%d/%m/%y', '%m-%d-%Y': '%d-%m-%Y'}

# ---------------------------------------------------------------------------
# 2. Category guessing. Names must match your Category names (case-insensitive).
#    Order matters: the first category with a matching keyword wins.
# ---------------------------------------------------------------------------
CATEGORY_RULES = [
    ('Subscriptions', [
        'netflix', 'spotify', 'hulu', 'disney+', 'disney plus', 'hbo', 'youtube premium',
        'apple.com/bill', 'itunes', 'icloud', 'google one', 'google storage', 'adobe',
        'dropbox', 'audible', 'amazon prime', 'prime video', 'patreon', 'nytimes',
        'openai', 'chatgpt', 'microsoft 365', 'playstation', 'xbox', 'nintendo']),
    ('Memberships / Subscriptions', [
        'gym', 'planet fitness', 'equinox', 'crunch fitness', 'peloton', 'ymca', 'membership']),
    ('Food', [
        'uber eats', 'ubereats', 'doordash', 'grubhub', 'seamless', 'instacart',
        'grocery', 'supermarket', 'whole foods', 'trader joe', 'safeway', 'kroger', 'aldi',
        'costco', 'restaurant', 'cafe', 'coffee', 'starbucks', 'dunkin', 'mcdonald',
        'chipotle', 'pizza', 'deli', 'bakery', 'burger', 'taco', 'sushi', 'diner', 'bagel']),
    ('Gas/Transportation', [
        'shell', 'exxon', 'mobil', 'chevron', 'bp', 'sunoco', 'speedway', 'gas station',
        'uber', 'lyft', 'mta', 'metro', 'transit', 'parking', 'toll', 'ez pass', 'e-zpass',
        'amtrak', 'citi bike', 'citibike', 'airlines', 'delta air', 'jetblue']),
    ('Utilities', [
        'electric', 'con ed', 'coned', 'national grid', 'verizon', 'at&t', 'comcast',
        'xfinity', 'spectrum', 'water', 'internet', 'utility', 'utilities', 'pg&e',
        't-mobile', 'sewer']),
    ('Mortgage/Rent', [
        'rent', 'mortgage', 'landlord', 'property management', 'apartments']),
    ('Medical', [
        'pharmacy', 'cvs', 'walgreens', 'rite aid', 'doctor', 'dental', 'dentist',
        'clinic', 'hospital', 'urgent care', 'medical', 'optical', 'labcorp', 'quest diag']),
    ('Repairs', [
        'repair', 'plumber', 'plumbing', 'hardware', 'home depot', "lowe's", 'lowes',
        'handyman', 'autozone', 'pep boys', 'mechanic']),
    ('Clothing', [
        'h&m', 'zara', 'uniqlo', 'old navy', 'gap', 'nike', 'adidas', 'nordstrom', 'macy',
        'tj maxx', 'tjmaxx', 'marshalls', 'urban outfitters', 'lululemon', 'clothing',
        'apparel', 'shoes']),
    ('Cosmetics', [
        'sephora', 'ulta', 'salon', 'barber', 'nail', 'beauty', 'cosmetic', 'bath & body']),
    ('Entertainment', [
        'cinema', 'amc', 'regal', 'movie', 'theater', 'theatre', 'ticketmaster',
        'stubhub', 'eventbrite', 'steam', 'concert', 'bowling', 'museum']),
]

# Some banks (Chase, Capital One) include their own category; used only if no keyword matched
BANK_CATEGORY_HINTS = {
    'food & drink': 'Food', 'groceries': 'Food', 'dining': 'Food',
    'gas': 'Gas/Transportation', 'travel': 'Gas/Transportation',
    'automotive': 'Gas/Transportation', 'transportation': 'Gas/Transportation',
    'health & wellness': 'Medical', 'health care': 'Medical',
    'entertainment': 'Entertainment', 'bills & utilities': 'Utilities',
    'phone/cable': 'Utilities', 'home': 'Repairs', 'personal': 'Cosmetics',
    'merchandise': 'Other', 'shopping': 'Other',
}

# Card payments and transfers move money between YOUR accounts. Importing them
# would count the same money twice, so they are skipped.
TRANSFER_KEYWORDS = [
    'payment thank you', 'autopay', 'auto pay', 'online payment', 'mobile pymt',
    'credit card payment', 'online transfer', 'transfer to', 'transfer from', 'xfer',
]
TRANSFER_BANK_CATEGORIES = {'payment', 'payment/credit', 'transfer', 'payments and credits'}


def _keyword_pattern(keywords):
    """Short keywords must match a whole word (so 'rent' doesn't match 'current')."""
    parts = []
    for kw in keywords:
        piece = re.escape(kw)
        parts.append(piece + (r'(?!\w)' if len(kw) <= 4 else ''))
    return re.compile(r'(?<!\w)(?:' + '|'.join(parts) + ')')


_RULES = [(name, _keyword_pattern(words)) for name, words in CATEGORY_RULES]
_TRANSFER_RE = _keyword_pattern(TRANSFER_KEYWORDS)


@dataclass
class ParsedRow:
    date: object          # datetime.date
    amount: Decimal       # always positive
    type: str             # 'income' or 'expense'
    description: str
    category: str         # a category NAME; the view maps it to a Category object


@dataclass
class ParseResult:
    rows: list = field(default_factory=list)
    skipped: int = 0      # rows with no usable date/amount (blank lines, balances, footers)
    transfers: int = 0    # card payments / transfers deliberately left out
    warnings: list = field(default_factory=list)
    error: str = ''


# ---------------------------------------------------------------------------
# Small helpers
# ---------------------------------------------------------------------------
def decode_csv_bytes(raw):
    try:
        return raw.decode('utf-8-sig')
    except UnicodeDecodeError:
        return raw.decode('cp1252', errors='replace')   # older Excel exports


def parse_amount(raw):
    """'$1,234.50' -> 1234.50   '(12.00)' -> -12.00   '45.00-' -> -45.00   '' -> None"""
    s = str(raw or '').strip()
    if not s:
        return None
    negative = False
    if s.startswith('(') and s.endswith(')'):
        negative, s = True, s[1:-1]
    upper = s.upper()
    if upper.endswith('DR'):
        negative, s = True, s[:-2]
    elif upper.endswith('CR'):
        s = s[:-2]
    if s.strip().endswith('-'):
        negative, s = True, s.strip()[:-1]
    s = re.sub(r'[^\d.\-+]', '', s)           # drop $, commas, spaces, other currency signs
    try:
        value = Decimal(s)
    except InvalidOperation:
        return None
    return -abs(value) if negative else value


def categorize(description, bank_category=''):
    text = description.lower()
    for name, pattern in _RULES:
        if pattern.search(text):
            return name
    return BANK_CATEGORY_HINTS.get(bank_category.strip().lower(), 'Other')


def _try_date(text, fmt):
    try:
        return datetime.strptime(text, fmt).date()
    except ValueError:
        return None


def _normalize(cell):
    return re.sub(r'\s+', ' ', cell.strip().lower())


def _find_col(headers, aliases):
    for alias in aliases:
        if alias in headers:
            return headers.index(alias)
    return None


def _read_rows(text):
    try:
        delimiter = csv.Sniffer().sniff(text[:4096], delimiters=',;\t|').delimiter
    except csv.Error:
        delimiter = ','
    return list(csv.reader(io.StringIO(text), delimiter=delimiter))


def _find_header(rows):
    """Banks sometimes put summary lines above the real header, so look at the first 25 rows."""
    for i, row in enumerate(rows[:25]):
        headers = [_normalize(c) for c in row]
        cols = {
            'date': _find_col(headers, DATE_COLUMNS),
            'description': _find_col(headers, DESCRIPTION_COLUMNS),
            'amount': _find_col(headers, AMOUNT_COLUMNS),
            'debit': _find_col(headers, DEBIT_COLUMNS),
            'credit': _find_col(headers, CREDIT_COLUMNS),
            'bank_category': _find_col(headers, BANK_CATEGORY_COLUMNS),
        }
        has_money = any(cols[k] is not None for k in ('amount', 'debit', 'credit'))
        if cols['date'] is not None and has_money:
            return i, cols
    return None, None


def _detect_date_format(date_strings):
    best_fmt, best_count = None, -1
    for fmt in DATE_FORMATS:
        count = sum(1 for s in date_strings if _try_date(s, fmt))
        if count == len(date_strings):
            return fmt, count
        if count > best_count:
            best_fmt, best_count = fmt, count
    return best_fmt, best_count


# ---------------------------------------------------------------------------
# The main function
# ---------------------------------------------------------------------------
def parse_bank_csv(text, positive_is_expense=False, skip_transfers=True):
    result = ParseResult()
    rows = _read_rows(text)

    header_index, cols = _find_header(rows)
    if header_index is None:
        result.error = ("I couldn't find a header row. The file needs column names such as "
                        "Date, Description and Amount (or Debit / Credit). If your bank's "
                        "file has no header row, add one as the first line.")
        return result

    body = [r for r in rows[header_index + 1:] if any(c.strip() for c in r)]

    def cell(row, key):
        i = cols[key]
        return row[i].strip() if i is not None and i < len(row) else ''

    # Work out the date format from ALL rows, so one odd row can't fool it.
    date_strings = [cell(r, 'date') for r in body if cell(r, 'date')]
    if not date_strings:
        result.error = "I found the header row but no dated transactions under it."
        return result
    fmt, _ = _detect_date_format(date_strings)

    twin = AMBIGUOUS_TWINS.get(fmt)
    if twin and all(_try_date(s, twin) for s in date_strings):
        result.warnings.append(
            "Every date has a day and month of 12 or less, so I can't tell MM/DD from DD/MM "
            "and assumed month first. Check a couple of dates.")

    # The loop: one pass over the rows
    for row in body:
        day = _try_date(cell(row, 'date'), fmt)
        if day is None:
            result.skipped += 1
            continue

        description = ' '.join(cell(row, 'description').split())[:255]
        bank_category = cell(row, 'bank_category')

        if cols['amount'] is not None:
            value = parse_amount(cell(row, 'amount'))
            if not value:                       # None (blank) or zero
                result.skipped += 1
                continue
            is_expense = (value > 0) if positive_is_expense else (value < 0)
            amount = abs(value)
        else:                                    # separate Debit / Credit columns
            debit = parse_amount(cell(row, 'debit'))
            credit = parse_amount(cell(row, 'credit'))
            if debit:
                is_expense, amount = True, abs(debit)
            elif credit:
                is_expense, amount = False, abs(credit)
            else:
                result.skipped += 1
                continue

        if skip_transfers and (_TRANSFER_RE.search(description.lower())
                               or bank_category.lower() in TRANSFER_BANK_CATEGORIES):
            result.transfers += 1
            continue

        result.rows.append(ParsedRow(
            date=day,
            amount=amount.quantize(Decimal('0.01')),
            type='expense' if is_expense else 'income',
            description=description,
            category=categorize(description, bank_category) if is_expense else 'Monthly Income',
        ))

    return result