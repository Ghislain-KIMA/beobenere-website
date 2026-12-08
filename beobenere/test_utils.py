from django_otp import DEVICE_ID_SESSION_KEY
from django_otp.plugins.otp_totp.models import TOTPDevice


def login_verified(client, user):
    """Connecte `user` comme s'il avait saisi son mot de passe ET son code à 6 chiffres.

    Les tests de l'admin n'ont pas à refaire le parcours de double authentification : celui-ci est
    testé à part (apps/homepage/test_two_factor.py).
    """
    device = TOTPDevice.objects.create(user=user, name="test", confirmed=True)
    client.force_login(user)
    session = client.session
    session[DEVICE_ID_SESSION_KEY] = device.persistent_id
    session.save()
    return device
