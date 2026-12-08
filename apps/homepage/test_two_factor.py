from io import StringIO
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase, override_settings
from django.urls import reverse
from django_otp.oath import totp
from django_otp.plugins.otp_static.models import StaticDevice
from django_otp.plugins.otp_totp.models import TOTPDevice

PASSWORD = "mot-de-passe-test-solide"


def current_token(device):
    """Le code à 6 chiffres que l'application d'authentification afficherait en ce moment."""
    return f"{totp(device.bin_key, device.step, device.t0, device.digits, device.drift):06d}"


def run_setup(username, *args, codes_typed=()):
    """Lance setup_2fa en « tapant » les codes demandés ; None = le bon code, tiré de l'appareil en cours de liaison."""
    typed = iter(codes_typed)

    def fake_input(prompt=""):
        code = next(typed, None)
        if code is None:
            code = current_token(TOTPDevice.objects.get(user__username=username, confirmed=False))
        return code

    out = StringIO()
    with patch("builtins.input", side_effect=fake_input):
        call_command("setup_2fa", username, *args, stdout=out)
    return out.getvalue()


# Hachage rapide : le hachage réel est volontairement lent.
@override_settings(PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"])
class AdminTwoFactorLoginTests(TestCase):
    """Le mot de passe seul ne suffit plus : il faut aussi un code de l'application d'authentification (ou un code de secours)."""

    def setUp(self):
        self.user = get_user_model().objects.create_superuser("admin", "admin@example.com", PASSWORD)
        self.device = TOTPDevice.objects.create(user=self.user, name="Application", confirmed=True)
        self.login_url = reverse("admin:login")
        self.index_url = reverse("admin:index")

    def login(self, token=None, device=None):
        data = {"username": "admin", "password": PASSWORD}
        if token is not None:
            data["otp_device"] = (device or self.device).persistent_id
            data["otp_token"] = token
        return self.client.post(self.login_url, data)

    def assert_admin_closed(self):
        response = self.client.get(self.index_url)
        self.assertEqual(response.status_code, 302)
        self.assertIn(self.login_url, response["Location"])

    def test_login_page_is_displayed(self):
        self.assertEqual(self.client.get(self.login_url).status_code, 200)

    def test_password_and_valid_code_open_the_admin(self):
        response = self.login(current_token(self.device))
        self.assertEqual(response.status_code, 302)
        self.assertEqual(self.client.get(self.index_url).status_code, 200)

    def test_password_alone_does_not_open_the_admin(self):
        response = self.login()
        self.assertEqual(response.status_code, 200)
        self.assert_admin_closed()

    def test_wrong_code_does_not_open_the_admin(self):
        valid = current_token(self.device)
        wrong = "000000" if valid != "000000" else "111111"
        response = self.login(wrong)
        self.assertEqual(response.status_code, 200)
        self.assert_admin_closed()

    def test_already_logged_in_by_password_only_is_not_enough(self):
        # Une session ouverte sans le second facteur (ancienne connexion, par exemple) n'ouvre pas l'admin.
        self.client.force_login(self.user)
        self.assert_admin_closed()

    def test_account_without_device_cannot_enter(self):
        TOTPDevice.objects.all().delete()
        self.login("123456")
        self.assert_admin_closed()

    def test_someone_elses_code_does_not_work(self):
        other = get_user_model().objects.create_superuser("autre", "autre@example.com", PASSWORD)
        other_device = TOTPDevice.objects.create(user=other, name="Autre", confirmed=True)
        response = self.login(current_token(other_device), device=other_device)
        self.assertEqual(response.status_code, 200)
        self.assert_admin_closed()

    @override_settings(OTP_STATIC_THROTTLE_FACTOR=0)  # sans ce réglage, un échec bloque les essais suivants pendant 1 seconde
    def test_backup_code_works_once_only(self):
        static = StaticDevice.objects.create(user=self.user, name="Codes de secours", confirmed=True)
        static.token_set.create(token="abcd1234")
        static.token_set.create(token="wxyz5678")

        self.assertEqual(self.login("abcd1234", device=static).status_code, 302)
        self.assertEqual(self.client.get(self.index_url).status_code, 200)

        self.client.logout()
        self.assertEqual(self.login("abcd1234", device=static).status_code, 200)
        self.assert_admin_closed()
        # un autre code de secours, lui, est encore valable
        self.assertEqual(self.login("wxyz5678", device=static).status_code, 302)


@override_settings(PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"], OTP_TOTP_THROTTLE_FACTOR=0)
class SetupTwoFactorCommandTests(TestCase):
    """python manage.py setup_2fa <utilisateur> : lie un compte à une application d'authentification."""

    def setUp(self):
        self.user = get_user_model().objects.create_superuser("admin", "admin@example.com", PASSWORD)

    def confirmed_devices(self):
        return TOTPDevice.objects.filter(user=self.user, confirmed=True)

    def backup_codes(self):
        return {t.token for d in StaticDevice.objects.filter(user=self.user) for t in d.token_set.all()}

    def test_links_the_account_and_shows_backup_codes(self):
        output = run_setup("admin")

        self.assertEqual(self.confirmed_devices().count(), 1)
        self.assertEqual(TOTPDevice.objects.filter(user=self.user, confirmed=False).count(), 0)
        codes = self.backup_codes()
        self.assertEqual(len(codes), 8)
        for code in codes:
            self.assertIn(code, output)
        self.assertIn("Double authentification activée", output)

    def test_shows_qr_code_and_manual_key(self):
        output = run_setup("admin")
        self.assertIn("clé :", output)
        self.assertTrue(any(block in output for block in "▀▄█"))  # le QR code est dessiné avec des blocs

    def test_the_manual_key_matches_the_device(self):
        output = run_setup("admin")
        device = self.confirmed_devices().get()
        import base64

        secret = base64.b32encode(device.bin_key).decode().rstrip("=")
        self.assertIn(secret, output)

    def test_the_new_account_can_log_in_with_the_code_and_with_a_backup_code(self):
        run_setup("admin")
        device = self.confirmed_devices().get()
        # Le code vérifié pendant la liaison ne peut pas resservir : en vrai, on attend le code suivant (30 s).
        device.last_t = -1
        device.save()
        login_url = reverse("admin:login")

        response = self.client.post(
            login_url,
            {"username": "admin", "password": PASSWORD, "otp_device": device.persistent_id, "otp_token": current_token(device)},
        )
        self.assertEqual(response.status_code, 302)
        self.client.logout()

        static = StaticDevice.objects.get(user=self.user)
        code = sorted(self.backup_codes())[0]
        response = self.client.post(
            login_url,
            {"username": "admin", "password": PASSWORD, "otp_device": static.persistent_id, "otp_token": code},
        )
        self.assertEqual(response.status_code, 302)

    def test_wrong_code_three_times_changes_nothing(self):
        with self.assertRaises(CommandError):
            run_setup("admin", codes_typed=["000000", "000000", "000000"])
        self.assertEqual(TOTPDevice.objects.filter(user=self.user).count(), 0)
        self.assertEqual(StaticDevice.objects.filter(user=self.user).count(), 0)

    def test_a_typo_then_the_right_code_is_accepted(self):
        run_setup("admin", codes_typed=["12"])
        self.assertEqual(self.confirmed_devices().count(), 1)

    def test_refuses_to_replace_an_existing_device_without_reset(self):
        run_setup("admin")
        old = self.confirmed_devices().get()
        old_codes = self.backup_codes()

        with self.assertRaises(CommandError) as ctx:
            run_setup("admin")
        self.assertIn("--reset", str(ctx.exception))
        self.assertEqual(self.confirmed_devices().get().pk, old.pk)
        self.assertEqual(self.backup_codes(), old_codes)

    def test_reset_replaces_the_device_and_the_backup_codes(self):
        run_setup("admin")
        old = self.confirmed_devices().get()
        old_codes = self.backup_codes()

        run_setup("admin", "--reset")

        new = self.confirmed_devices().get()
        self.assertNotEqual(new.pk, old.pk)
        self.assertNotEqual(new.key, old.key)
        self.assertEqual(len(self.backup_codes()), 8)
        self.assertFalse(old_codes & self.backup_codes())

    def test_failed_reset_keeps_the_old_device_and_codes(self):
        run_setup("admin")
        old = self.confirmed_devices().get()
        old_codes = self.backup_codes()

        with self.assertRaises(CommandError):
            run_setup("admin", "--reset", codes_typed=["000000", "000000", "000000"])

        self.assertEqual(self.confirmed_devices().get().pk, old.pk)
        self.assertEqual(self.backup_codes(), old_codes)
        self.assertEqual(TOTPDevice.objects.filter(user=self.user).count(), 1)

    def test_unknown_user(self):
        with self.assertRaises(CommandError):
            run_setup("personne")

    def test_other_accounts_are_untouched(self):
        other = get_user_model().objects.create_superuser("autre", "autre@example.com", PASSWORD)
        other_device = TOTPDevice.objects.create(user=other, name="Autre", confirmed=True)
        run_setup("admin")
        run_setup("admin", "--reset")
        self.assertTrue(TOTPDevice.objects.filter(pk=other_device.pk, confirmed=True).exists())
