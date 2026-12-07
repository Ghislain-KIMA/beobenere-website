from datetime import timedelta

from django.core.management.base import BaseCommand, CommandError
from django.utils import timezone

from contact.models import ContactMessage
from devis.models import Devis


class Command(BaseCommand):
    help = (
        "Supprime les demandes de contact et de devis reçues il y a plus de 12 mois (réglable avec --months). "
        "Les devis des clients (statut « Converti ») sont conservés. "
        "Sans l'option --delete, la commande ne fait que compter, sans rien supprimer."
    )

    def add_arguments(self, parser):
        parser.add_argument("--months", type=int, default=12, help="Âge à partir duquel une demande est supprimée (défaut : 12 mois).")
        parser.add_argument("--delete", action="store_true", help="Supprime vraiment. Sans cette option : simple simulation.")

    def handle(self, *args, months, delete, **options):
        if months < 1:
            raise CommandError("--months doit valoir au moins 1.")

        limit = timezone.now() - timedelta(days=round(months * 365 / 12))
        old_messages = ContactMessage.objects.filter(created_at__lt=limit)
        old_quotes = Devis.objects.filter(created_at__lt=limit).exclude(status="converted")
        messages_count, quotes_count = old_messages.count(), old_quotes.count()

        if not delete:
            self.stdout.write(
                f"Simulation : {quotes_count} devis et {messages_count} message(s) de contact de plus de {months} mois "
                f"seraient supprimés. Relancez avec --delete pour les supprimer."
            )
            return

        old_messages.delete()
        old_quotes.delete()
        if messages_count or quotes_count:
            self.stdout.write(
                f"{timezone.localtime():%Y-%m-%d %H:%M} Suppression : {quotes_count} devis et "
                f"{messages_count} message(s) de contact de plus de {months} mois supprimés."
            )
