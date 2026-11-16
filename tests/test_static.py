"""
Le Dockerfile exécute collectstatic avec le stockage de PRODUCTION (WhiteNoise, avec manifeste).
Ce stockage échoue si un fichier statique référence un fichier absent (par exemple une
carte .map de Bootstrap). Ce test détecte le problème avant le docker build de la CI.
"""
import pytest
from django.core.management import call_command

pytestmark = pytest.mark.django_db


def test_collectstatic_fonctionne_avec_le_stockage_de_production(settings, tmp_path):
    settings.STATIC_ROOT = tmp_path / "staticfiles"
    settings.STORAGES = {
        "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
        "staticfiles": {"BACKEND": "whitenoise.storage.CompressedManifestStaticFilesStorage"},
    }
    call_command("collectstatic", "--noinput", verbosity=0)
    assert (tmp_path / "staticfiles" / "staticfiles.json").exists()


def test_toutes_les_pages_s_affichent_avec_le_stockage_de_production(
    settings, tmp_path, client, gerant, shop
):
    """
    En production, `{% static %}` échoue (ValueError) si un fichier référencé par un gabarit
    manque dans le manifeste. On rend donc chaque page avec le vrai stockage.
    """
    from operations.services import catalog
    from tests.factories import PASSWORD, create_product, create_supplier, create_unit

    piece = create_unit(shop, "PCE", "Pièce")
    produit = create_product(shop, piece)
    create_supplier(shop)
    settings.STATIC_ROOT = tmp_path / "staticfiles"
    settings.STORAGES = {
        "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
        "staticfiles": {"BACKEND": "whitenoise.storage.CompressedManifestStaticFilesStorage"},
    }
    call_command("collectstatic", "--noinput", verbosity=0)
    assert client.get("/connexion/").status_code == 200
    assert client.login(username=gerant.username, password=PASSWORD)
    catalog.set_product_active(produit, True)
    pages = [
        "/", "/catalogue/", "/catalogue/nouveau/", "/catalogue/unites/",
        f"/catalogue/{produit.pk}/", f"/catalogue/{produit.pk}/modifier/", "/stock/",
        f"/stock/produits/{produit.pk}/", "/stock/receptions/", "/stock/receptions/nouvelle/",
        "/stock/fournisseurs/",
    ]
    for url in pages:
        assert client.get(url).status_code == 200, url


def test_les_pages_de_vente_client_et_inventaire_se_rendent_en_production(
    settings, tmp_path, client, gerant, vendeur, magasinier, shop
):
    """Même garde-fou pour les pages F02b, F03 et F04 (fichiers statiques du manifeste)."""
    from datetime import timedelta

    from django.utils import timezone

    from operations.services import inventory
    from tests.factories import (
        PASSWORD,
        authorize_credit,
        create_product,
        create_supplier,
        create_unit,
        make_customer,
        make_draft,
        membership_of,
        set_shop_limits,
        stock_up,
        validate,
    )

    piece = create_unit(shop, "PCE", "Pièce")
    produit = create_product(shop, piece, price=5000)
    stock_up(shop, magasinier, create_supplier(shop), produit, piece, 20, 2000)
    awa = make_customer(shop, membership_of(vendeur), "Awa Traoré")
    authorize_credit(shop, gerant, awa, 100_000)
    set_shop_limits(shop, gerant, 1_000_000, 10)
    brouillon = make_draft(shop, vendeur, [(produit, 2)], mode="CREDIT", customer=awa,
                           due_date=timezone.localdate() + timedelta(days=30))
    validee = validate(shop, vendeur, make_draft(shop, vendeur, [(produit, 1)]))
    ouvert = inventory.open_inventory(shop=shop, membership=membership_of(magasinier))

    settings.STATIC_ROOT = tmp_path / "staticfiles"
    settings.STORAGES = {
        "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
        "staticfiles": {"BACKEND": "whitenoise.storage.CompressedManifestStaticFilesStorage"},
    }
    call_command("collectstatic", "--noinput", verbosity=0)
    assert client.login(username=gerant.username, password=PASSWORD)
    pages = [
        "/clients/", "/clients/nouveau/", f"/clients/{awa.pk}/", f"/clients/{awa.pk}/modifier/",
        "/boutique/parametres/", "/ventes/", f"/ventes/{brouillon.pk}/",
        f"/ventes/{validee.pk}/", f"/ventes/{validee.pk}/recu/", "/stock/inventaires/",
        f"/stock/inventaires/{ouvert.pk}/",
    ]
    for url in pages:
        assert client.get(url).status_code == 200, url
