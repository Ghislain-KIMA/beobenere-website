from django_otp.admin import OTPAdminSite


class BeoAdminSite(OTPAdminSite):
    """Admin du site : en plus du mot de passe, il faut le code à 6 chiffres de l'application d'authentification.

    Un compte sans appareil de vérification ne peut pas entrer. Pour en lier un :
    python manage.py setup_2fa <nom d'utilisateur>
    """

    def __init__(self, name="admin"):
        # OTPAdminSite s'appelle « otpadmin » par défaut ; le nom doit rester « admin » pour que
        # reverse("admin:...") et les liens du site continuent de fonctionner.
        super().__init__(name)
