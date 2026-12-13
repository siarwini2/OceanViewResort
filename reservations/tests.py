# reservations/tests.py
#
#   python manage.py test reservations
#
# Covers the booking rules:
#   1. booking and review submission need a signed-in guest who passed the email-code (OTP) check - on the SERVER
#   2. a new online booking is PENDING and only holds its room for a short time
#   3. staff verifying the payment confirms it; an unverified booking expires and frees the room
#   4. the receipt goes to the account's email, never to an address typed into the form
from datetime import timedelta

from django.conf import settings
from django.core import mail
from django.core.management import call_command
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from accounts import otp
from accounts.models import User
from reservations import holds
from reservations.models import Payment, Reservation
from rooms import booking
from rooms.models import Review, Room

RS, PS = Reservation.Status, Payment.Status
NO_OTP_MIDDLEWARE = [m for m in settings.MIDDLEWARE if "OTPMiddleware" not in m]


def make_guest(username="maria", email="maria@example.com"):
    return User.objects.create_user(
        username=username, email=email, password="pw-12345-pw",
        first_name="Maria", last_name="Santos", phone="0917 123 4567",
    )


def sign_in(client, user, code_entered=True):
    client.force_login(user)
    if code_entered:   # what verify_otp does once the guest types the right code
        session = client.session
        session[otp.S_VERIFIED] = user.pk
        session.save()


def booking_form(**extra):
    today = timezone.localdate()
    data = {
        "suite": "premium",
        "check_in_date": (today + timedelta(days=10)).isoformat(),
        "check_out_date": (today + timedelta(days=12)).isoformat(),
        "adults": "2",
        "payment": "GCash",
        "reference": "GC12345678",
        "email": "someone-else@example.com",   # a typed-in address that must be ignored
    }
    data.update(extra)
    return data


class BookingRulesTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.room = Room.objects.create(number="300", suite="premium")
        cls.guest = make_guest()
        cls.staff = User.objects.create_user(
            username="frontdesk", email="desk@example.com", password="pw-12345-pw", role=User.Role.STAFF,
        )

    def book(self, **extra):
        return self.client.post(reverse("book_room"), booking_form(**extra))

    def _stay(self):
        return Reservation.objects.create(
            guest=self.guest, guest_name="Maria Santos", suite="premium", room=self.room,
            check_in=timezone.localdate() - timedelta(days=3), check_out=timezone.localdate() - timedelta(days=1),
            status=RS.CHECKED_OUT, checked_out_at=timezone.now(),
        )

    # ---- 1. login + OTP on the server ------------------------------------------------------
    def test_rooms_page_stays_public(self):
        self.assertEqual(self.client.get(reverse("rooms")).status_code, 200)
        form = booking_form()
        response = self.client.get(reverse("room_availability"), {
            "suite": "premium", "check_in": form["check_in_date"], "check_out": form["check_out_date"],
        })
        self.assertEqual(response.status_code, 200)

    def test_anonymous_cannot_book(self):
        response = self.book()
        self.assertEqual(response.status_code, 401)
        self.assertEqual(response.json()["code"], "login_required")
        self.assertIn("next=", response.json()["loginUrl"])
        self.assertEqual(Reservation.objects.count(), 0)

    def test_signed_in_but_code_not_entered_cannot_book(self):
        sign_in(self.client, self.guest, code_entered=False)
        response = self.book()
        self.assertNotEqual(response.status_code, 200)   # the OTP middleware sends them to the code page
        self.assertEqual(Reservation.objects.count(), 0)

    @override_settings(MIDDLEWARE=NO_OTP_MIDDLEWARE)
    def test_view_refuses_unverified_even_without_the_middleware(self):
        """Second line of defence: the booking view checks the code itself."""
        sign_in(self.client, self.guest, code_entered=False)
        response = self.book()
        self.assertEqual(response.status_code, 403)
        self.assertEqual(response.json()["code"], "otp_required")
        self.assertEqual(Reservation.objects.count(), 0)

    def test_anonymous_cannot_post_a_review_but_verified_guest_can(self):
        stay = self._stay()
        url = reverse("suite_reviews", args=["premium"])
        response = self.client.post(url, {"rating": "5", "text": "Lovely stay"})
        self.assertEqual(response.status_code, 401)
        self.assertEqual(Review.objects.count(), 0)
        sign_in(self.client, self.guest)
        self.assertEqual(self.client.post(url, {"rating": "5", "text": "Lovely stay"}).status_code, 200)
        self.assertEqual(Review.objects.filter(reservation=stay).count(), 1)

    @override_settings(MIDDLEWARE=NO_OTP_MIDDLEWARE)
    def test_unverified_cannot_post_a_review(self):
        self._stay()
        sign_in(self.client, self.guest, code_entered=False)
        response = self.client.post(reverse("suite_reviews", args=["premium"]), {"rating": "5", "text": "Lovely stay"})
        self.assertEqual(response.status_code, 403)
        self.assertEqual(Review.objects.count(), 0)

    # ---- 2. pending + hold -----------------------------------------------------------------
    def test_online_booking_is_pending_with_a_hold(self):
        sign_in(self.client, self.guest)
        response = self.book()
        self.assertEqual(response.status_code, 200, response.content)
        data = response.json()
        self.assertEqual(data["status"], "pending")
        r = Reservation.objects.get(code=data["code"])
        self.assertEqual(r.status, RS.PENDING)
        self.assertEqual(r.room, self.room)
        self.assertEqual(r.guest, self.guest)
        self.assertAlmostEqual((r.hold_expires_at - timezone.now()).total_seconds(), holds.hold_minutes() * 60, delta=30)
        self.assertEqual(r.payments.get().status, PS.PENDING)
        self.assertEqual(r.amount_paid, 0)

    def test_held_room_cannot_be_booked_by_someone_else(self):
        sign_in(self.client, self.guest)
        self.assertEqual(self.book().status_code, 200)
        self.client.logout()
        sign_in(self.client, make_guest("pedro", "pedro@example.com"))
        response = self.book()
        self.assertEqual(response.status_code, 409)
        self.assertEqual(response.json()["code"], "sold_out")

    def test_receipt_goes_to_the_account_email_only(self):
        sign_in(self.client, self.guest)
        data = self.book().json()
        self.assertEqual(data["sent_to"], "maria@example.com")
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(mail.outbox[0].to, ["maria@example.com"])
        self.assertIn("NOT confirmed yet", mail.outbox[0].body)
        self.assertEqual(Reservation.objects.get(code=data["code"]).guest_email, "maria@example.com")

    def test_one_account_cannot_hold_unlimited_rooms(self):
        for number in ("301", "302", "303"):
            Room.objects.create(number=number, suite="premium")
        sign_in(self.client, self.guest)
        limit = holds.max_open_holds()
        for _ in range(limit):
            self.assertEqual(self.book().status_code, 200)
        response = self.book()
        self.assertEqual(response.status_code, 429)
        self.assertEqual(response.json()["code"], "too_many_holds")
        self.assertEqual(Reservation.objects.count(), limit)

    # ---- 3. expiry and confirmation --------------------------------------------------------
    def _held_booking(self):
        sign_in(self.client, self.guest)
        data = self.book().json()
        self.client.logout()
        return Reservation.objects.get(code=data["code"])

    def test_unverified_booking_expires_and_the_room_goes_back_on_sale(self):
        r = self._held_booking()
        Reservation.objects.filter(pk=r.pk).update(hold_expires_at=timezone.now() - timedelta(minutes=1))
        _, left = booking.free_rooms("premium", r.check_in, r.check_out)   # correct before any sweep has run
        self.assertEqual(left, 1)
        sign_in(self.client, make_guest("pedro", "pedro@example.com"))
        self.assertEqual(self.book().status_code, 200)
        r.refresh_from_db()
        self.assertEqual(r.status, RS.EXPIRED)

    def test_expire_holds_command(self):
        r = self._held_booking()
        Reservation.objects.filter(pk=r.pk).update(hold_expires_at=timezone.now() - timedelta(minutes=1))
        call_command("expire_holds")
        r.refresh_from_db()
        self.assertEqual(r.status, RS.EXPIRED)

    def test_old_pending_bookings_without_a_hold_never_expire(self):
        old = Reservation.objects.create(
            guest_name="Walk In", suite="premium", room=self.room,
            check_in=timezone.localdate() + timedelta(days=1), check_out=timezone.localdate() + timedelta(days=2),
            status=RS.PENDING,
        )
        self.assertEqual(holds.expire_stale_holds(), 0)
        old.refresh_from_db()
        self.assertEqual(old.status, RS.PENDING)

    def test_verifying_the_payment_confirms_the_booking_and_emails_the_receipt(self):
        r = self._held_booking()
        mail.outbox.clear()
        sign_in(self.client, self.staff)
        self.client.post(reverse("staff:payment_verify", args=[r.payments.get().pk]))
        r.refresh_from_db()
        self.assertEqual(r.status, RS.CONFIRMED)
        self.assertIsNone(r.hold_expires_at)
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(mail.outbox[0].to, ["maria@example.com"])
        self.assertIn("is confirmed", mail.outbox[0].body)
        holds.expire_stale_holds(timezone.now() + timedelta(days=30))
        r.refresh_from_db()
        self.assertEqual(r.status, RS.CONFIRMED)

    def test_rejecting_the_payment_leaves_the_booking_to_expire(self):
        r = self._held_booking()
        sign_in(self.client, self.staff)
        self.client.post(reverse("staff:payment_reject", args=[r.payments.get().pk]), {"reason": "No money received"})
        r.refresh_from_db()
        self.assertEqual(r.status, RS.PENDING)
        holds.expire_stale_holds(timezone.now() + timedelta(hours=2))
        r.refresh_from_db()
        self.assertEqual(r.status, RS.EXPIRED)

    def test_cannot_verify_a_payment_after_the_booking_expired(self):
        r = self._held_booking()
        Reservation.objects.filter(pk=r.pk).update(hold_expires_at=timezone.now() - timedelta(minutes=1))
        sign_in(self.client, self.staff)
        self.client.post(reverse("staff:payment_verify", args=[r.payments.get().pk]))
        r.refresh_from_db()
        self.assertEqual(r.status, RS.EXPIRED)
        self.assertEqual(r.payments.get().status, PS.PENDING)

    def test_partial_verified_payment_does_not_confirm(self):
        r = self._held_booking()
        sign_in(self.client, self.staff)
        pay = r.payments.get()
        Payment.objects.filter(pk=pay.pk).update(amount=pay.amount / 2)
        self.client.post(reverse("staff:payment_verify", args=[pay.pk]))
        r.refresh_from_db()
        self.assertEqual(r.status, RS.PENDING)

    def test_staff_can_still_confirm_by_hand(self):
        r = self._held_booking()
        sign_in(self.client, self.staff)
        self.client.post(reverse("staff:reservation_confirm", args=[r.pk]))
        r.refresh_from_db()
        self.assertEqual(r.status, RS.CONFIRMED)
        self.assertIsNone(r.hold_expires_at)
