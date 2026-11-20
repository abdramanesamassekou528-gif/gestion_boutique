"""
Réglages du pipeline et des tests.

La base vient de DB_HOST, DB_NAME, DB_USER, DB_PASSWORD (service PostgreSQL de la CI).
La clé Django ci-dessous est fictive et ne sert qu'aux tests.
"""
import os

os.environ.setdefault("DJANGO_SECRET_KEY", "cle-fictive-uniquement-pour-les-tests")
os.environ["DJANGO_DEBUG"] = "0"

from .settings import *  # noqa: E402, F403

ALLOWED_HOSTS = ["testserver", "localhost"]
SECURE_SSL_REDIRECT = False
SESSION_COOKIE_SECURE = False
CSRF_COOKIE_SECURE = False
PASSWORD_HASHERS = ["django.contrib.auth.hashers.MD5PasswordHasher"]  # tests plus rapides
STORAGES = {
    "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
    "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"},
}
# WhiteNoise n'est pas utile aux tests (les fichiers statiques ne sont pas collectés avant).
MIDDLEWARE = [m for m in MIDDLEWARE if "whitenoise" not in m]  # noqa: F405
