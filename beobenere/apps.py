from django.contrib.admin.apps import AdminConfig


class BeoAdminConfig(AdminConfig):
    """Remplace l'admin standard par celui qui exige la double authentification (voir beobenere/admin.py)."""

    default_site = "beobenere.admin.BeoAdminSite"
