from django.test import TestCase
from django.urls import reverse

from .models import User

PW = "pass12345"


class RoleTests(TestCase):
    def test_signup_defaults_to_guest(self):
        u = User.objects.create_user("g", password=PW)
        self.assertEqual(u.role, User.Role.GUEST)
        self.assertFalse(u.is_staff)

    def test_only_one_admin(self):
        User.objects.create_user("boss", password=PW, role="admin")
        with self.assertRaises(Exception):
            User.objects.create_user("boss2", password=PW, role="admin")

    def test_groups_follow_role(self):
        staff = User.objects.create_user("ana", password=PW, role="staff")
        guest = User.objects.create_user("gus", password=PW)
        self.assertTrue(staff.groups.filter(name="Staff").exists())
        self.assertTrue(guest.groups.filter(name="Guest").exists())


class DashboardAccessTests(TestCase):
    def setUp(self):
        self.admin = User.objects.create_user("boss", email="b@x.com", password=PW, role="admin")
        self.staff = User.objects.create_user("ana", email="a@x.com", password=PW, role="staff")
        self.guest = User.objects.create_user("gus", email="g@x.com", password=PW)

    def login(self, username):
        self.assertTrue(self.client.login(username=username, password=PW))

    def test_anonymous_is_sent_to_login(self):
        for url in ("/dashboard/", "/dashboard/staff/", "/dashboard/user/"):
            r = self.client.get(url)
            self.assertEqual(r.status_code, 302)
            self.assertIn("/accounts/login/", r.url)

    def test_router_sends_each_role_to_its_dashboard(self):
        self.login("boss")
        self.assertEqual(self.client.get("/dashboard/").url, "/manage-oceanview/")
        self.client.logout(); self.login("ana")
        self.assertEqual(self.client.get("/dashboard/").url, "/dashboard/staff/")
        self.client.logout(); self.login("gus")
        self.assertEqual(self.client.get("/dashboard/").url, "/dashboard/user/")

    def test_staff_cannot_open_user_dashboard(self):
        self.login("ana")
        self.assertEqual(self.client.get("/dashboard/staff/").status_code, 200)
        self.assertEqual(self.client.get("/dashboard/user/").status_code, 403)

    def test_guest_cannot_open_staff_dashboard(self):
        self.login("gus")
        self.assertEqual(self.client.get("/dashboard/user/").status_code, 200)
        self.assertEqual(self.client.get("/dashboard/staff/").status_code, 403)

    def test_only_admin_enters_django_admin(self):
        self.login("ana")
        self.assertEqual(self.client.get("/manage-oceanview/").status_code, 302)
        self.client.logout(); self.login("boss")
        self.assertEqual(self.client.get("/manage-oceanview/").status_code, 200)

    def test_login_page_loads(self):
        self.assertEqual(self.client.get("/accounts/login/").status_code, 200)


class ProfileTests(TestCase):
    def setUp(self):
        self.guest = User.objects.create_user(
            "gus", email="g@x.com", password=PW, first_name="Gus", last_name="Ramos",
            middle_name="Cruz", phone="+639171234567", points=2500,
        )
        self.other = User.objects.create_user("zed", email="z@x.com", password=PW)

    def login(self):
        self.assertTrue(self.client.login(username="gus", password=PW))

    def test_requires_login(self):
        for name in ("profile", "profile_edit", "profile_history", "profile_reset_password"):
            r = self.client.get(reverse(f"accounts:{name}"))
            self.assertEqual(r.status_code, 302)

    def test_profile_shows_own_data(self):
        self.login()
        r = self.client.get(reverse("accounts:profile"))
        for text in ("Gus Ramos", "Ramos", "Cruz", "+639171234567", "g@x.com", "2500", "Gold Membership"):
            self.assertContains(r, text)

    def test_edit_updates_phone_and_email_only(self):
        self.login()
        r = self.client.post(reverse("accounts:profile_edit"), {"phone": "09171112222", "email": "new@x.com", "first_name": "Hack"})
        self.assertEqual(r.status_code, 302)
        self.guest.refresh_from_db()
        self.assertEqual((self.guest.phone, self.guest.email, self.guest.first_name), ("09171112222", "new@x.com", "Gus"))

    def test_edit_rejects_taken_email_and_bad_phone(self):
        self.login()
        r = self.client.post(reverse("accounts:profile_edit"), {"phone": "abc", "email": "z@x.com"})
        self.assertEqual(r.status_code, 200)
        self.assertIn("phone", r.context["errors"])
        self.assertIn("email", r.context["errors"])

    def test_reset_password(self):
        self.login()
        r = self.client.post(reverse("accounts:profile_reset_password"), {"password": "Sunny-beach-77", "confirm": "Sunny-beach-77"})
        self.assertEqual(r.status_code, 302)
        self.guest.refresh_from_db()
        self.assertTrue(self.guest.check_password("Sunny-beach-77"))
