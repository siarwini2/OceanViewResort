from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from django.urls import reverse

from accounts.models import User

from .models import RateRequest

PW = "pass12345"


class PagesTests(TestCase):
    def test_start_redirects_to_login_and_pages_load(self):
        self.assertEqual(self.client.get("/").status_code, 302)
        self.assertEqual(self.client.get("/home/").status_code, 200)
        self.assertEqual(self.client.get("/welcome/").status_code, 200)
JPEG = b"\xff\xd8\xff\xe0" + b"0" * 64
PDF = b"%PDF-1.4\n" + b"0" * 64


def upload(name, data=JPEG, filename="id.jpg"):
    return SimpleUploadedFile(filename, data)


class SpecialRateFormTests(TestCase):
    def setUp(self):
        self.guest = User.objects.create_user("gus", email="g@x.com", password=PW)
        self.url = reverse("pages:special_rates")
        self.senior = {
            "selected_rates": "senior", "senior_birth_date": "1950-05-05",
            "senior_id": upload("senior_id"), "confirmed": "yes",
        }

    def test_page_still_opens(self):
        self.assertEqual(self.client.get(self.url).status_code, 200)

    def test_must_be_logged_in(self):
        r = self.client.post(self.url, self.senior)
        self.assertEqual(r.status_code, 401)
        self.assertEqual(RateRequest.objects.count(), 0)

    def test_valid_senior_request_is_saved_for_staff(self):
        self.client.force_login(self.guest)
        r = self.client.post(self.url, self.senior)
        self.assertEqual(r.status_code, 200, r.content)
        req = RateRequest.objects.get()
        self.assertEqual(req.status, "pending")
        self.assertEqual(req.rates, ["Senior Rate"])
        self.assertEqual(req.proofs.count(), 1)

    def test_bad_values_are_rejected_on_the_server(self):
        self.client.force_login(self.guest)
        bad = {
            "selected_rates": "government", "gov_purpose": "leisure", "gov_branch": "Army", "gov_agency": "AFP",
            "gov_last_name": "R2D2", "gov_first_name": "Ana", "gov_phone": "123", "gov_email": "nope",
            "confirmed": "yes",
        }
        r = self.client.post(self.url, bad)
        self.assertEqual(r.status_code, 400)
        self.assertEqual(set(r.json()["errors"]), {"gov_last_name", "gov_phone", "gov_email"})
        self.assertEqual(RateRequest.objects.count(), 0)

    def test_too_young_for_senior(self):
        self.client.force_login(self.guest)
        data = {**self.senior, "senior_birth_date": "2000-01-01", "senior_id": upload("senior_id")}
        r = self.client.post(self.url, data)
        self.assertIn("senior_birth_date", r.json()["errors"])

    def test_fake_file_is_rejected(self):
        self.client.force_login(self.guest)
        data = {**self.senior, "senior_id": upload("senior_id", b"MZ not an image", "id.jpg")}
        r = self.client.post(self.url, data)
        self.assertIn("senior_id", r.json()["errors"])

    def test_missing_proof_and_missing_ack(self):
        self.client.force_login(self.guest)
        r = self.client.post(self.url, {"selected_rates": "aaa", "aaa_membership": "AB12-3456"})
        self.assertEqual(set(r.json()["errors"]), {"aaa_card", "confirmed"})

    def test_only_one_rate(self):
        self.client.force_login(self.guest)
        r = self.client.post(self.url, {"selected_rates": ["senior", "aaa"], "confirmed": "yes"})
        self.assertIn("selected_rates", r.json()["errors"])

    def test_promotion_code_needs_id_and_pdf_is_ok(self):
        self.client.force_login(self.guest)
        data = {"promotion_code": "SUMMER-24", "promotion_code_entry": "SUMMER-24",
                "promotion_id": upload("x", PDF, "id.pdf"), "confirmed": "yes"}
        self.assertEqual(self.client.post(self.url, data).status_code, 200)
        self.assertEqual(RateRequest.objects.get().rates, ["Promotion code"])


class StaffReviewTests(TestCase):
    def setUp(self):
        self.guest = User.objects.create_user("gus", email="g@x.com", password=PW)
        self.staff = User.objects.create_user("ana", email="a@x.com", password=PW, role="staff")
        self.client.force_login(self.guest)
        self.client.post(reverse("pages:special_rates"), {
            "selected_rates": "senior", "senior_birth_date": "1950-05-05",
            "senior_id": upload("senior_id"), "confirmed": "yes"})
        self.req = RateRequest.objects.get()
        self.client.logout()
        self.detail = reverse("pages:rate_review_detail", args=[self.req.pk])
        self.decide = reverse("pages:rate_review_decide", args=[self.req.pk])

    def test_guest_and_anonymous_cannot_see_the_queue_or_proof(self):
        proof = reverse("pages:rate_proof", args=[self.req.proofs.get().pk])
        for url in (reverse("pages:rate_review_list"), self.detail, proof):
            self.assertEqual(self.client.get(url).status_code, 302)      # anonymous -> login
        self.client.force_login(self.guest)
        for url in (reverse("pages:rate_review_list"), self.detail, proof):
            self.assertEqual(self.client.get(url).status_code, 403)
        self.assertEqual(self.client.post(self.decide, {"action": "valid"}).status_code, 403)

    def test_staff_sees_queue_detail_and_proof(self):
        self.client.force_login(self.staff)
        self.assertContains(self.client.get(reverse("pages:rate_review_list")), "Senior Rate")
        self.assertContains(self.client.get(self.detail), "1950-05-05")
        r = self.client.get(reverse("pages:rate_proof", args=[self.req.proofs.get().pk]))
        self.assertEqual(r["Content-Type"], "image/jpeg")
        self.assertEqual(r["X-Content-Type-Options"], "nosniff")

    def test_mark_valid_then_original_seen_at_checkin(self):
        self.client.force_login(self.staff)
        self.client.post(self.decide, {"action": "valid"})
        self.req.refresh_from_db()
        self.assertEqual((self.req.status, self.req.reviewed_by), ("valid", self.staff))
        self.assertFalse(self.req.proof_seen_at_checkin)
        self.client.post(self.decide, {"action": "checkin"})
        self.req.refresh_from_db()
        self.assertTrue(self.req.proof_seen_at_checkin)

    def test_not_valid_needs_a_reason(self):
        self.client.force_login(self.staff)
        self.client.post(self.decide, {"action": "invalid", "staff_note": ""})
        self.req.refresh_from_db()
        self.assertEqual(self.req.status, "pending")
        self.client.post(self.decide, {"action": "invalid", "staff_note": "ID is blurry"})
        self.req.refresh_from_db()
        self.assertEqual((self.req.status, self.req.staff_note), ("invalid", "ID is blurry"))

    def test_checkin_only_after_valid(self):
        self.client.force_login(self.staff)
        self.assertEqual(self.client.post(self.decide, {"action": "checkin"}).status_code, 403)
