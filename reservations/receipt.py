# reservations/receipt.py
#
# The booking receipt ("Booking Confirmation" once confirmed, "Booking Received" while the payment is
# still being verified): one set of data, drawn three ways.
#   receipt_sections(reservation) -> the rows, in the order they are printed
#   receipt_pdf(reservation)      -> the PDF (needs:  pip install reportlab)
#   send_receipt(reservation)     -> emails the receipt (HTML in the mail + the PDF attached)
#
# Mail goes out through Django's normal email settings (EMAIL_* / DEFAULT_FROM_EMAIL in settings.py),
# the same Gmail account that already sends the login codes.
import io
import logging
from datetime import datetime
from decimal import Decimal
from pathlib import Path

from django.core.mail import EmailMultiAlternatives
from django.utils import timezone
from django.utils.html import escape

logger = logging.getLogger(__name__)

FONT_DIR = Path(__file__).resolve().parent / "fonts"   # DejaVu Sans: Helvetica has no peso sign
NOT_REQUESTED = "Not Requested"
FOOTER_NOTE = (
    "Thank You For Choosing Us. Please Present This Receipt Upon Check-In. For Booking Concerns, "
    "Kindly Contact Guest Services And Provide Your Reference Number."
)
DISCLAIMER = (
    "Illustrative Booking Receipt. Tax And Service Charge Figures Are Sample Calculations; "
    "This Document Is Not A BIR Tax Invoice Or Proof Of Payment."
)


# ---------------------------------------------------------------------------
# the data
# ---------------------------------------------------------------------------
def _date(value):
    return f"{value:%B} {value.day}, {value.year}"


def _time(raw):
    """'14:00' -> '2:00 PM' (blank stays blank)."""
    try:
        t = datetime.strptime(raw, "%H:%M")
    except (TypeError, ValueError):
        return ""
    return f"{t.hour % 12 or 12}:{t:%M} {'AM' if t.hour < 12 else 'PM'}"


def _when(day, raw_time):
    pretty = _time(raw_time)
    return f"{_date(day)} \u00b7 {pretty}" if pretty else _date(day)


def _meal(info):
    if not info:
        return NOT_REQUESTED, ""
    when = _date(datetime.strptime(info["date"], "%Y-%m-%d").date()) if info.get("date") else ""
    guests = info.get("guests") or ""
    parts = [
        info.get("venue", ""),
        when,
        _time(info.get("time", "")),
        f"{guests} Guest{'' if guests == '1' else 's'}" if guests else "",
        info.get("seating", ""),
    ]
    return " \u00b7 ".join(p for p in parts if p), info.get("notes", "")


def peso(amount):
    return f"\u20b1{Decimal(amount):,.2f}"


def _hold_minutes(r):
    """How long the booking was held for, in minutes (from the moment it was made)."""
    if not (r.hold_expires_at and r.created_at):
        return 0
    return max(int((r.hold_expires_at - r.created_at).total_seconds() // 60), 1)


def _banner(r):
    """(page title, banner text, banner colour) - what the receipt says depends on what the booking has reached."""
    S = r.Status
    if r.status == S.PENDING:
        return "Booking Received", "Awaiting Payment Verification", "#b26a00"
    if r.status in (S.REJECTED, S.CANCELLED, S.EXPIRED):
        return "Booking Receipt", f"Booking {r.get_status_display()}", "#b42318"
    return "Booking Confirmation", "Booking Confirmed", "#1d8a4e"


def receipt_sections(r):
    """
    [(heading, [(label, value), ...]), ...] plus the total.
    Returns (sections, total_label, total_value, issued_date).
    """
    d = r.booking_details or {}
    breakfast, breakfast_notes = _meal(d.get("breakfast"))
    dinner, dinner_notes = _meal(d.get("dinner"))

    first_payment = r.payments.order_by("created_at").first() if r.pk else None
    method = d.get("payment_method") or (first_payment.get_method_display() if first_payment else "")
    detail = d.get("payment_detail") or (f"Ref. {first_payment.reference}" if first_payment and first_payment.reference else "")

    details = [
        ("Reference No.", r.code),
        ("Booking Status", r.get_status_display()),
        ("Suite Type", r.get_suite_display()),
        ("Room", f"Room {r.room.number}" if r.room_id else "To be assigned"),
        ("Guest", r.guest_name),
        ("Phone", r.guest_phone or "-"),
        ("Email", r.guest_email or "-"),
        ("Address", d.get("address") or "-"),
        ("Adults", str(r.guests)),
        ("Check-In", _when(r.check_in, d.get("check_in_time"))),
        ("Check-Out", _when(r.check_out, d.get("check_out_time"))),
        ("Guest Request", d.get("guest_request") or "None"),
    ]
    dining = [("Breakfast Buffet", breakfast)]
    if breakfast_notes:
        dining.append(("Breakfast Notes", breakfast_notes))
    dining.append(("Dinner Buffet", dinner))
    if dinner_notes:
        dining.append(("Dinner Notes", dinner_notes))

    payment = [("Payment Method", method or "-"), ("Payment Details", detail or "-")]
    if r.status == r.Status.PENDING and r.hold_expires_at:
        payment.append((
            "Payment Status",
            f"Awaiting verification. Your room is held for {_hold_minutes(r)} minutes from booking; "
            "the booking is confirmed once the resort verifies your payment.",
        ))

    c = r.charges
    if r.has_tax:
        money = [("Room Charge", peso(c["room"]))]
        if c["service_percent"]:
            money.append((f"Service Charge ({c['service_percent'].normalize():f}%)", peso(c["service"])))
        if c["vat_percent"]:
            money.append(("Subtotal Before VAT", peso(c["subtotal"])))
            money.append((f"VAT ({c['vat_percent'].normalize():f}%)", peso(c["vat"])))
    else:  # booked before service charge and VAT were added: the room charge is the whole amount
        money = [("Room Charge", peso(r.room_charge))]

    sections = [
        ("Guest & Reservation Details", details),
        ("Dining & Guest Preferences", dining),
        ("Payment Summary", payment),
        ("Room Charges, VAT & Service Charge", money),
    ]
    issued = timezone.localtime(r.created_at).date() if r.created_at else timezone.localdate()
    return sections, "Total Amount Due", peso(r.total), issued


# ---------------------------------------------------------------------------
# the PDF
# ---------------------------------------------------------------------------
def receipt_pdf(r):
    """The receipt as PDF bytes, laid out like the Ocean View receipt design."""
    from reportlab.lib import colors
    from reportlab.lib.enums import TA_RIGHT
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.lib.units import mm
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont
    from reportlab.pdfgen import canvas as rl_canvas
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

    for name, file in (("DejaVu", "DejaVuSans.ttf"), ("DejaVu-Bold", "DejaVuSans-Bold.ttf")):
        if name not in pdfmetrics.getRegisteredFontNames():
            pdfmetrics.registerFont(TTFont(name, str(FONT_DIR / file)))

    NAVY, BLUE, GREEN = colors.HexColor("#14304a"), colors.HexColor("#1f9bd7"), colors.HexColor("#1d8a4e")
    GREY, LINE = colors.HexColor("#5d6b78"), colors.HexColor("#d3dce4")
    LABEL_BG, BAND = colors.HexColor("#f2f6fa"), colors.HexColor("#eaf2f8")

    def style(name, **kw):
        base = dict(fontName="Helvetica", fontSize=8, leading=10.5, textColor=NAVY)
        base.update(kw)
        return ParagraphStyle(name, **base)

    kicker = style("kicker", fontName="Helvetica-Bold", fontSize=8, textColor=BLUE, leading=10)
    title = style("title", fontName="Helvetica-Bold", fontSize=25, leading=29)
    sub = style("sub", fontSize=7, textColor=GREY)
    heading = style("heading", fontName="Helvetica-Bold", fontSize=9, leading=12)
    label = style("label", fontName="Helvetica-Bold", fontSize=6.8, textColor=GREY)
    value = style("value", fontSize=8)
    note = style("note", fontSize=7.4, textColor=GREY, leading=10)
    fine = style("fine", fontName="Helvetica-Oblique", fontSize=6.4, textColor=GREY, leading=8.5)

    def money(text):  # the peso sign comes from DejaVu, the digits from Helvetica
        text = escape(text)
        return text.replace("\u20b1", '<font name="DejaVu">\u20b1</font>')

    sections, total_label, total_value, issued = receipt_sections(r)
    page_title, banner_text, banner_hex = _banner(r)
    banner_color = colors.HexColor(banner_hex)
    width = A4[0] - 2 * 17 * mm

    story = [
        Paragraph("OV | GUEST SERVICES", kicker),
        Spacer(1, 3),
        Paragraph(escape(page_title), title),
        Spacer(1, 2),
        Paragraph(f"Official Booking Receipt \u00b7 {_date(issued)}", sub),
        Spacer(1, 9),
    ]

    banner = Table(
        [[Paragraph(f'<font color="{banner_hex}">\u258c</font> <b>{escape(banner_text)}</b>', style("ok", textColor=banner_color, fontSize=9.5)),
          Paragraph(f"<b>Reference No.</b><br/>{escape(r.code)}", style("ref", fontSize=7.4, alignment=TA_RIGHT))]],
        colWidths=[width * 0.62, width * 0.38],
    )
    banner.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), BAND), ("BOX", (0, 0), (-1, -1), 0.7, colors.HexColor("#bcd3e3")),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"), ("LEFTPADDING", (0, 0), (-1, -1), 9),
        ("RIGHTPADDING", (0, 0), (-1, -1), 9), ("TOPPADDING", (0, 0), (-1, -1), 9), ("BOTTOMPADDING", (0, 0), (-1, -1), 9),
    ]))
    story += [banner, Spacer(1, 6)]

    for head, rows in sections:
        story.append(Paragraph(head, heading))
        story.append(Spacer(1, 3))
        table = Table(
            [[Paragraph(escape(k), label), Paragraph(money(v), value)] for k, v in rows],
            colWidths=[width * 0.20, width * 0.80],
        )
        table.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (0, -1), LABEL_BG), ("LINEBELOW", (0, 0), (-1, -1), 0.5, LINE),
            ("VALIGN", (0, 0), (-1, -1), "MIDDLE"), ("TOPPADDING", (0, 0), (-1, -1), 4.5),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 4.5), ("LEFTPADDING", (0, 0), (-1, -1), 7),
        ]))
        story += [table, Spacer(1, 7)]

    total = Table(
        [[Paragraph(f"<b>{total_label}</b>", style("tl", fontSize=8.5)),
          Paragraph(f"<b>{money(total_value)}</b>", style("tv", fontSize=15, leading=18, alignment=TA_RIGHT))]],
        colWidths=[width * 0.55, width * 0.45],
    )
    total.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), BAND), ("LINEABOVE", (0, 0), (-1, 0), 1.2, colors.HexColor("#9ec2da")),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"), ("LEFTPADDING", (0, 0), (-1, -1), 12),
        ("RIGHTPADDING", (0, 0), (-1, -1), 12), ("TOPPADDING", (0, 0), (-1, -1), 11), ("BOTTOMPADDING", (0, 0), (-1, -1), 11),
    ]))
    story += [total, Spacer(1, 8), Paragraph(escape(FOOTER_NOTE), note), Spacer(1, 3), Paragraph(escape(DISCLAIMER), fine)]

    class ReceiptCanvas(rl_canvas.Canvas):
        """Draws the faint OV watermark and the footer on every page, on top of the content."""

        def showPage(self):
            self._decorate()
            super().showPage()

        def _decorate(self):
            w, h = A4
            self.saveState()
            self.setFillColor(colors.HexColor("#9aa3ab"))
            self.setFillAlpha(0.22)
            self.setFont("Helvetica-Bold", 34)
            for row, y in enumerate(range(-20, int(h) + 80, 118)):
                for x in range(-40 + (row % 2) * 85, int(w) + 60, 170):
                    self.saveState()
                    self.translate(x, y)
                    self.rotate(24)
                    self.drawString(0, 0, "OV")
                    self.restoreState()
            self.restoreState()

            self.saveState()
            self.setStrokeColor(BLUE)
            self.setLineWidth(0.8)
            self.line(17 * mm, 15 * mm, w - 17 * mm, 15 * mm)
            self.setFont("Helvetica", 7)
            self.setFillColor(GREY)
            self.drawString(17 * mm, 10.5 * mm, "OV  |  BOOKING RECEIPT")
            self.drawRightString(w - 17 * mm, 10.5 * mm, f"Page {self._pageNumber}")
            self.restoreState()

    buffer = io.BytesIO()
    doc = SimpleDocTemplate(
        buffer, pagesize=A4, leftMargin=17 * mm, rightMargin=17 * mm, topMargin=15 * mm, bottomMargin=20 * mm,
        title=f"Booking Receipt {r.code}", author="Ocean View Resort and Beach",
    )
    doc.build(story, canvasmaker=ReceiptCanvas)
    return buffer.getvalue()


# ---------------------------------------------------------------------------
# the email
# ---------------------------------------------------------------------------
def receipt_html(r):
    sections, total_label, total_value, issued = receipt_sections(r)
    page_title, banner_text, banner_hex = _banner(r)
    mark = "&#10003;" if r.status not in (r.Status.PENDING, r.Status.REJECTED, r.Status.CANCELLED, r.Status.EXPIRED) else "&#9679;"
    out = [
        '<div style="font-family:Arial,Helvetica,sans-serif;max-width:620px;margin:auto;color:#14304a">',
        '<p style="margin:0;font-size:12px;font-weight:bold;letter-spacing:.12em;color:#1f9bd7">OV | GUEST SERVICES</p>',
        f'<h1 style="margin:4px 0 2px;font-size:26px">{escape(page_title)}</h1>',
        f'<p style="margin:0 0 14px;font-size:12px;color:#5d6b78">Official Booking Receipt &middot; {escape(_date(issued))}</p>',
        '<table width="100%" cellpadding="10" cellspacing="0" style="background:#eaf2f8;border:1px solid #bcd3e3;margin-bottom:12px"><tr>'
        f'<td style="color:{banner_hex};font-weight:bold;font-size:15px">{mark} {escape(banner_text)}</td>'
        f'<td align="right" style="font-size:12px"><b>Reference No.</b><br>{escape(r.code)}</td></tr></table>',
    ]
    for head, rows in sections:
        out.append(f'<h3 style="margin:14px 0 4px;font-size:14px">{escape(head)}</h3>')
        out.append('<table width="100%" cellpadding="6" cellspacing="0" style="border-collapse:collapse;font-size:13px">')
        for k, v in rows:
            out.append(
                f'<tr><td width="34%" style="background:#f2f6fa;color:#5d6b78;font-weight:bold;border-bottom:1px solid #d3dce4">{escape(k)}</td>'
                f'<td style="border-bottom:1px solid #d3dce4">{escape(v)}</td></tr>'
            )
        out.append("</table>")
    out.append(
        '<table width="100%" cellpadding="12" cellspacing="0" style="background:#eaf2f8;border-top:2px solid #9ec2da;margin-top:14px"><tr>'
        f'<td style="font-weight:bold">{escape(total_label)}</td>'
        f'<td align="right" style="font-size:22px;font-weight:bold">{escape(total_value)}</td></tr></table>'
    )
    out.append(f'<p style="font-size:12px;color:#5d6b78">{escape(FOOTER_NOTE)}</p>')
    out.append(f'<p style="font-size:11px;font-style:italic;color:#5d6b78">{escape(DISCLAIMER)}</p></div>')
    return "".join(out)


def receipt_recipient(r):
    """
    The email of the guest's ACCOUNT (the one that passed the email-code check), never an address typed
    into a form. Only a booking with no account behind it (an old walk-in) falls back to the email on the booking.
    """
    if r.guest_id and r.guest.email:
        return r.guest.email
    return r.guest_email if not r.guest_id else ""


def send_receipt(r, to=None):
    """Email the receipt (HTML in the message, PDF attached). Returns True if the mail was handed over."""
    to = to or receipt_recipient(r)
    if not to:
        logger.warning("No email address for reservation %s: receipt not sent", r.code)
        return False

    stay_lines = (
        f"{r.get_suite_display()}{' - Room ' + r.room.number if r.room_id else ''}\n"
        f"Check-in {_date(r.check_in)}, check-out {_date(r.check_out)}\n"
        f"Total amount due: {peso(r.total)}\n\n"
    )
    if r.status == r.Status.PENDING:
        subject = f"Your Ocean View booking is on hold - {r.code}"
        text = (
            f"Hello {r.guest_name},\n\n"
            f"Thank you for booking with Ocean View Resort and Beach. We received booking {r.code} and are "
            f"holding your room for {_hold_minutes(r)} minutes while our staff verify your payment.\n"
            "Your booking is NOT confirmed yet. We will email your confirmed receipt as soon as the payment is "
            "verified. If it is not verified in time, the hold expires and the room is released.\n\n"
            + stay_lines
            + "- Ocean View Resort and Beach"
        )
    else:
        subject = f"Your Ocean View booking receipt - {r.code}"
        text = (
            f"Hello {r.guest_name},\n\n"
            f"Thank you for booking with Ocean View Resort and Beach. Your booking {r.code} is confirmed.\n"
            + stay_lines
            + "Your receipt is attached as a PDF. Please present it upon check-in.\n\n"
            "- Ocean View Resort and Beach"
        )
    message = EmailMultiAlternatives(subject, text, None, [to])
    message.attach_alternative(receipt_html(r), "text/html")
    try:
        message.attach(f"OceanView-Receipt-{r.code}.pdf", receipt_pdf(r), "application/pdf")
    except Exception:  # e.g. reportlab not installed: still send the receipt inside the email
        logger.exception("Could not build the PDF receipt for %s; sending the email without it", r.code)
    try:
        message.send()
    except Exception:
        logger.exception("Could not email the receipt for %s", r.code)
        return False
    return True
