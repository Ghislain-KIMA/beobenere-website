from datetime import timedelta
from io import StringIO

from django.core.management import CommandError, call_command
from django.test import TestCase
from django.utils import timezone

from contact.models import ContactMessage
from devis.models import Devis


def days_ago(days):
    return timezone.now() - timedelta(days=days)


class PurgeOldRequestsTests(TestCase):
    """Les demandes qui n'aboutissent pas sont supprimées 12 mois après leur réception ; les clients sont gardés."""

    def create_message(self, days_old):
        message = ContactMessage.objects.create(full_name="Awa Test", email="awa@example.com", message="Bonjour")
        ContactMessage.objects.filter(pk=message.pk).update(created_at=days_ago(days_old))   # created_at est automatique
        return message

    def create_devis(self, days_old, status="new"):
        return Devis.objects.create(
            full_name="Awa Test", email="awa@example.com", message="Bonjour", status=status, created_at=days_ago(days_old)
        )

    def purge(self, *args):
        out = StringIO()
        call_command("purge_old_requests", *args, stdout=out)
        return out.getvalue()

    def test_nothing_is_deleted_without_the_delete_option(self):
        self.create_message(400)
        self.create_devis(400)

        output = self.purge()

        self.assertEqual(ContactMessage.objects.count(), 1)
        self.assertEqual(Devis.objects.count(), 1)
        self.assertIn("--delete", output)

    def test_old_contact_messages_are_deleted_and_recent_ones_kept(self):
        self.create_message(400)
        recent = self.create_message(30)

        self.purge("--delete")

        self.assertEqual(list(ContactMessage.objects.all()), [recent])

    def test_old_quotes_that_did_not_lead_to_a_client_are_deleted(self):
        for status in ("new", "contacted", "closed"):
            self.create_devis(400, status=status)

        self.purge("--delete")

        self.assertEqual(Devis.objects.count(), 0)

    def test_converted_quotes_are_kept_whatever_their_age(self):
        client = self.create_devis(800, status="converted")

        self.purge("--delete")

        self.assertEqual(list(Devis.objects.all()), [client])

    def test_recent_quotes_are_kept(self):
        recent = self.create_devis(30)

        self.purge("--delete")

        self.assertEqual(list(Devis.objects.all()), [recent])

    def test_default_limit_is_twelve_months(self):
        kept = self.create_message(360)
        self.create_message(370)

        self.purge("--delete")

        self.assertEqual(list(ContactMessage.objects.all()), [kept])

    def test_months_option_changes_the_limit(self):
        kept = self.create_message(100)
        self.create_message(200)

        self.purge("--delete", "--months", "6")

        self.assertEqual(list(ContactMessage.objects.all()), [kept])

    def test_output_gives_counts_but_no_personal_data(self):
        self.create_message(400)
        self.create_devis(400)

        output = self.purge("--delete")

        self.assertIn("1 devis", output)
        self.assertIn("1 message", output)
        self.assertNotIn("Awa", output)
        self.assertNotIn("awa@example.com", output)

    def test_months_below_one_is_refused(self):
        self.create_message(400)

        with self.assertRaises(CommandError):
            self.purge("--delete", "--months", "0")

        self.assertEqual(ContactMessage.objects.count(), 1)
