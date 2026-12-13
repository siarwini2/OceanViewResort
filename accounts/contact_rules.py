# accounts/contact_rules.py
#
# One set of rules for the guest's name and phone number, used by the profile page, the booking
# form and the booking save, so a value that is good in one place is good in all of them.
# (They mirror the checks in rooms/static/js/rooms.js.)
import re

NAME_RE = re.compile(r"^[A-Za-zÀ-ÿ][A-Za-zÀ-ÿ '’.\-]+$")
PHONE_RE = re.compile(r"^\+?\d{10,13}$")


def is_valid_name(value):
    return bool(NAME_RE.match((value or "").strip()))


def is_valid_phone(value):
    return bool(PHONE_RE.match(re.sub(r"[\s-]", "", (value or "").strip())))
