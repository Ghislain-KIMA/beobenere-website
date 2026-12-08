from urllib.parse import parse_qs, urlparse

import segno
from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django_otp.plugins.otp_static.models import StaticDevice, StaticToken
from django_otp.plugins.otp_totp.models import TOTPDevice

BACKUP_CODES_COUNT = 8
MAX_ATTEMPTS = 3


class Command(BaseCommand):
    help = (
        "Lie un compte de l'admin à une application d'authentification (Aegis, 2FAS…) : affiche un QR code, "
        "vérifie le premier code à 6 chiffres, puis crée des codes de secours à usage unique. "
        "Avec --reset, remplace l'appareil existant (téléphone perdu ou changé)."
    )

    def add_arguments(self, parser):
        parser.add_argument("username", help="Nom d'utilisateur du compte admin.")
        parser.add_argument("--reset", action="store_true", help="Supprime l'appareil et les codes de secours existants, puis recommence.")

    def handle(self, *args, username, reset, **options):
        user = get_user_model().objects.filter(username=username).first()
        if user is None:
            raise CommandError(f"Aucun utilisateur nommé « {username} ».")

        has_device = TOTPDevice.objects.filter(user=user, confirmed=True).exists()
        if has_device and not reset:
            raise CommandError(
                f"« {username} » a déjà une double authentification. "
                "Pour la remplacer (téléphone perdu ou changé), relancer avec --reset."
            )

        # Rien n'est remplacé tant que le nouveau code n'a pas été vérifié : en cas d'erreur, l'ancien appareil reste valable.
        device = TOTPDevice.objects.create(user=user, name="Application d'authentification", confirmed=False)
        try:
            self.show_enrolment(device)
            if not self.ask_for_valid_code(device):
                raise CommandError("Code incorrect trois fois : rien n'a été modifié. Relancer la commande pour réessayer.")
        except BaseException:
            device.delete()
            raise

        with transaction.atomic():
            TOTPDevice.objects.filter(user=user).exclude(pk=device.pk).delete()
            StaticDevice.objects.filter(user=user).delete()
            device.confirmed = True
            device.save()
            codes = self.create_backup_codes(user)

        self.stdout.write(self.style.SUCCESS(f"\nDouble authentification activée pour « {username} »."))
        self.stdout.write(
            "\nCODES DE SECOURS : à noter maintenant sur papier ou dans un gestionnaire de mots de passe, "
            "chacun ne sert qu'une fois, et ils ne seront plus jamais affichés.\n"
        )
        for code in codes:
            self.stdout.write(f"    {code}")

    def show_enrolment(self, device):
        url = device.config_url
        secret = parse_qs(urlparse(url).query)["secret"][0]
        self.stdout.write("\nDans Aegis (ou 2FAS) : « + » puis « Scanner un QR code », et scanner ce code :\n")
        segno.make(url, error="m").terminal(out=self.stdout._out, compact=True)
        self.stdout.write("\nSi le scan est impossible, saisie manuelle :")
        self.stdout.write(f"    clé : {secret}   (type : TOTP, 6 chiffres, 30 secondes, SHA-1)\n")

    def ask_for_valid_code(self, device):
        for _ in range(MAX_ATTEMPTS):
            code = input("Code à 6 chiffres affiché par l'application : ").strip().replace(" ", "")
            if device.verify_token(code):
                return True
            self.stdout.write(self.style.ERROR("Code incorrect."))
        return False

    def create_backup_codes(self, user):
        static_device = StaticDevice.objects.create(user=user, name="Codes de secours", confirmed=True)
        codes = []
        for _ in range(BACKUP_CODES_COUNT):
            token = StaticToken.random_token()
            static_device.token_set.create(token=token)
            codes.append(token)
        return codes
