from django.test import TestCase


class LocationWordingTests(TestCase):
    """BeoBenere est basée à Tenkodogo et sert aussi à distance : aucune page ne doit annoncer une autre ville."""

    PAGES = ["/", "/a-propos/", "/mentions-legales/", "/services/", "/devis/", "/contact/"]

    def test_pages_do_not_claim_ouagadougou(self):
        for url in self.PAGES:
            with self.subTest(url=url):
                self.assertNotContains(self.client.get(url), "Ouagadougou")

    def test_legal_notice_gives_the_real_location(self):
        self.assertContains(self.client.get("/mentions-legales/"), "à Tenkodogo (Burkina Faso)")

    def test_default_meta_description_and_share_title_name_the_real_location(self):
        response = self.client.get("/")
        self.assertContains(response, "services informatiques à Tenkodogo")
        self.assertContains(response, 'property="og:title" content="BeoBenere — Services informatiques à Tenkodogo')

    def test_contact_page_does_not_promise_opening_days_in_its_description(self):
        self.assertNotContains(self.client.get("/contact/"), "du lundi au vendredi")


class PrivacyNoticeTests(TestCase):
    """La page de confidentialité informe les visiteurs comme l'article 16 de la loi 001-2021/AN le demande."""

    def setUp(self):
        self.page = self.client.get("/mentions-legales/")

    def test_says_which_information_is_required_and_what_happens_without_it(self):
        self.assertContains(self.page, "nécessaires pour traiter votre demande")
        self.assertContains(self.page, "sans eux, nous ne pouvons pas vous répondre")

    def test_mentions_the_right_to_object(self):
        self.assertContains(self.page, "vous opposer")

    def test_mentions_transfer_abroad(self):
        self.assertContains(self.page, "à l'étranger")

    def test_gives_the_deletion_delay_that_the_purge_command_applies(self):
        self.assertContains(self.page, "supprimée 12 mois après sa réception")
