from django.test import TestCase


class PagesTests(TestCase):
    def test_start_redirects_to_login_and_pages_load(self):
        self.assertEqual(self.client.get("/").status_code, 302)
        self.assertEqual(self.client.get("/home/").status_code, 200)
        self.assertEqual(self.client.get("/welcome/").status_code, 200)