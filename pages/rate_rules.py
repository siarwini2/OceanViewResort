# pages/rate_rules.py
#
# Server-side copy of the checks in static/js/special-rates.js. The browser checks are only
# for convenience; everything is checked again here, so nothing invalid reaches the staff queue.
import re
from datetime import date

from accounts.contact_rules import is_valid_name, is_valid_phone
from django.core.validators import validate_email
from django.core.exceptions import ValidationError

MIN_SENIOR_AGE = 60
MAX_FILE_MB = 5

CODE_RE = re.compile(r"^[A-Za-z0-9-]{4,20}$")

RATE_LABELS = {
    "government": "Government & Military Rate",
    "use_points": "Use Points",
    "travel_agents": "Travel Agents",
    "senior": "Senior Rate",
    "aaa": "AAA Rate",
}


def _email(v):
    try:
        validate_email(v)
        return True
    except ValidationError:
        return False


def _text(v):
    return len(v) >= 2


def _code(v):
    return bool(CODE_RE.match(v))


def _login(v):
    return _email(v) or _code(v)


def _choice(*allowed):
    return lambda v: v in allowed


# rate -> list of (field name, label, check, error message, optional)
FIELDS = {
    "government": [
        ("gov_purpose", "Purpose of travel", _choice("leisure", "official", "undisclosed"), "Choose one option.", False),
        ("gov_branch", "Military branch", _text, "Enter at least 2 characters.", False),
        ("gov_agency", "Military agency", _text, "Enter at least 2 characters.", False),
        ("gov_last_name", "Last name", is_valid_name, "Use letters only, at least 2 characters.", False),
        ("gov_first_name", "First name", is_valid_name, "Use letters only, at least 2 characters.", False),
        ("gov_middle_name", "Middle name", is_valid_name, "Use letters only, at least 2 characters.", True),
        ("gov_phone", "Phone number", is_valid_phone, "Enter a valid phone number, like 0917 123 4567.", False),
        ("gov_email", "Email account", _email, "Enter a valid email address.", False),
    ],
    "use_points": [
        ("points_member_id", "Loyalty member ID / email", _login, "Enter your member ID or a valid email address.", False),
        ("points_payment", "Payment option", _choice("full", "cash_points"), "Choose one option.", False),
    ],
    "travel_agents": [
        ("travel_accreditation_type", "Accreditation type", _text, "Enter at least 2 characters.", False),
        ("travel_accreditation_number", "Accreditation number", _code, "Use 4 to 20 letters, numbers or dashes.", False),
        ("travel_agency_name", "Agency name", _text, "Enter at least 2 characters.", False),
        ("travel_reservation", "Reservation type", _choice("client", "personal"), "Choose one option.", False),
    ],
    "senior": [
        ("senior_birth_date", "Birth date", None, "", False),     # checked by _check_birth_date
    ],
    "aaa": [
        ("aaa_membership", "AAA or CAA membership", _code, "Use 4 to 20 letters, numbers or dashes.", False),
    ],
}

# rate -> (upload field, label)
UPLOADS = {
    "senior": ("senior_id", "Valid ID / Senior ID"),
    "aaa": ("aaa_card", "Membership card / photo ID"),
}
CORPORATE_UPLOAD = ("corporate_id", "Active corporate ID")
PROMOTION_UPLOAD = ("promotion_id", "Valid ID")

# What a real file starts with -> content type. We trust the bytes, not the name the browser sends.
SIGNATURES = (
    (b"\xff\xd8\xff", "image/jpeg"),
    (b"\x89PNG\r\n\x1a\n", "image/png"),
    (b"GIF87a", "image/gif"),
    (b"GIF89a", "image/gif"),
    (b"%PDF-", "application/pdf"),
)


def sniff(data):
    for magic, kind in SIGNATURES:
        if data.startswith(magic):
            return kind
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    return None


def _check_birth_date(raw):
    try:
        born = date.fromisoformat(raw)
    except ValueError:
        return None, "Enter your birth date."
    today = date.today()
    if born < date(1900, 1, 1):
        return None, "Enter a real birth date."
    age = today.year - born.year - ((today.month, today.day) < (born.month, born.day))
    if age < MIN_SENIOR_AGE:
        return None, f"The senior rate is for guests aged {MIN_SENIOR_AGE} and above."
    return born.isoformat(), ""


def validate_request(post, files):
    """Return (cleaned, errors). cleaned = {rates, details, proofs}; errors = {field: message}."""
    errors, details, proofs, rates = {}, {}, [], []

    picked = post.getlist("selected_rates")
    if len(picked) > 1:
        errors["selected_rates"] = "Choose only one rate at a time."
    for key in picked:
        if key not in RATE_LABELS:
            errors["selected_rates"] = "That rate does not exist."
        else:
            rates.append(RATE_LABELS[key])

    corporate = post.get("corporate_code", "").strip()
    promotion = post.get("promotion_code", "").strip()
    for name, value in (("corporate_code", corporate), ("promotion_code", promotion)):
        if value and not _code(value):
            errors[name] = "Use 4 to 20 letters, numbers or dashes."
    if corporate:
        rates.append("Corporate code")
        details["corporate_code"] = corporate
        details["corporate_email"] = ""
    if promotion:
        rates.append("Promotion code")
        details["promotion_code"] = promotion
    if not picked and not corporate and not promotion:
        errors["selected_rates"] = "Choose at least one rate or enter a code."

    needed = []                                          # (field, label, check, message, optional)
    for key in picked:
        needed += FIELDS.get(key, [])
    if corporate:
        needed.append(("corporate_email", "Corporate email address", _email, "Enter a valid email address.", False))
    if promotion:
        needed.append(("promotion_code_entry", "Promotion code", _code, "Use 4 to 20 letters, numbers or dashes.", False))

    for name, label, check, message, optional in needed:
        value = post.get(name, "").strip()
        if not value:
            if not optional:
                errors[name] = f"{label} is required."
            continue
        if name == "senior_birth_date":
            value, problem = _check_birth_date(value)
            if problem:
                errors[name] = problem
                continue
        elif not check(value):
            errors[name] = message
            continue
        details[name] = value

    uploads = [UPLOADS[k] for k in picked if k in UPLOADS]
    if corporate:
        uploads.append(CORPORATE_UPLOAD)
    if promotion:
        uploads.append(PROMOTION_UPLOAD)
    for field, label in uploads:
        upload = files.get(field)
        if not upload:
            errors[field] = f"Upload your {label.lower()}."
            continue
        if upload.size > MAX_FILE_MB * 1048576:
            errors[field] = f"File is too large. Keep it under {MAX_FILE_MB} MB."
            continue
        data = upload.read()
        kind = sniff(data)
        if not kind:
            errors[field] = "Upload a photo (JPG, PNG, GIF, WebP) or a PDF."
            continue
        proofs.append({"field": field, "label": label, "filename": upload.name[:200], "content_type": kind, "data": data})

    if post.get("confirmed") != "yes":
        errors["confirmed"] = "Please tick \"I understand\" to continue."

    return {"rates": rates, "details": details, "proofs": proofs}, errors


EXTRA_LABELS = {
    "corporate_code": "Corporate code",
    "corporate_email": "Corporate email address",
    "promotion_code": "Promotion code",
    "promotion_code_entry": "Promotion code (re-entered)",
}


def label_for(name):
    for rows in FIELDS.values():
        for field, label, *_ in rows:
            if field == name:
                return label
    return EXTRA_LABELS.get(name, name)
