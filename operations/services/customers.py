"""F04 : clients, détection de doublons, plafonds de crédit."""
from django.db import transaction
from django.http import Http404
from django.utils import timezone

from accounts.permissions import Action

from ..exceptions import BusinessConflict, ValidationFailed
from ..models import CreditPolicy, Customer
from ..models.customers import normalize_name, phone_digits
from . import audit
from .credit import lock_credit_settings
from .rights import require

MAX_LIMIT = 9_999_999_999  # XOF
MIN_PHONE_DIGITS = 6
PHONE_TAIL = 8


def _clean(value, label, max_length, required=False):
    text = " ".join((value or "").split())
    if required and not text:
        raise ValidationFailed(f"{label} : champ obligatoire.")
    if len(text) > max_length:
        raise ValidationFailed(f"{label} : {max_length} caractères au plus.")
    return text


def find_duplicates(shop, name, phone="", exclude_id=None):
    """
    Clients qui PEUVENT être la même personne : même nom (sans tenir compte des accents ni de la
    casse) ou même numéro de téléphone. Aucune fusion automatique : on avertit, on ne décide pas.
    """
    matches = Customer.objects.for_shop(shop)
    if exclude_id:
        matches = matches.exclude(pk=exclude_id)
    from django.db.models import Q

    condition = Q(name_key=normalize_name(name))
    digits = phone_digits(phone)
    if len(digits) >= MIN_PHONE_DIGITS:
        # Comparaison sur les 8 derniers chiffres : « +223 70 12 34 56 » et « 70 12 34 56 »
        # sont le même numéro (l'indicatif du pays ne compte pas).
        condition |= Q(phone_digits__endswith=digits[-PHONE_TAIL:])
    return list(matches.filter(condition))


def _candidate(customer):
    return {
        "id": customer.pk, "reference": customer.reference, "name": customer.name,
        "phone": customer.phone, "neighborhood": customer.neighborhood, "note": customer.note,
    }


def _check_duplicates(shop, name, phone, confirm, exclude_id=None):
    duplicates = find_duplicates(shop, name, phone, exclude_id)
    if duplicates and not confirm:
        raise BusinessConflict(
            "Un client semblable existe déjà. Vérifiez qu'il ne s'agit pas de la même personne.",
            code="POSSIBLE_DUPLICATE",
            details={"candidates": [_candidate(c) for c in duplicates]},
        )


def create_customer(*, shop, membership, name, phone="", neighborhood="", note="",
                    confirm_duplicates=False):
    require(membership, Action.CUSTOMER_CREATE)
    name = _clean(name, "Nom", 150, required=True)
    phone = _clean(phone, "Téléphone", 30)
    neighborhood = _clean(neighborhood, "Quartier", 100)
    note = _clean(note, "Repère", 200)
    _check_duplicates(shop, name, phone, confirm_duplicates)
    return Customer.objects.create(
        shop=shop, name=name, phone=phone, neighborhood=neighborhood, note=note
    )


def update_customer(*, shop, membership, customer, name, phone="", neighborhood="", note="",
                    confirm_duplicates=False):
    require(membership, Action.CUSTOMER_CREATE)
    name = _clean(name, "Nom", 150, required=True)
    phone = _clean(phone, "Téléphone", 30)
    neighborhood = _clean(neighborhood, "Quartier", 100)
    note = _clean(note, "Repère", 200)
    identity_changed = (
        normalize_name(name) != customer.name_key or phone_digits(phone) != customer.phone_digits
    )
    if identity_changed:
        _check_duplicates(shop, name, phone, confirm_duplicates, exclude_id=customer.pk)
    customer.name, customer.phone = name, phone
    customer.neighborhood, customer.note = neighborhood, note
    customer.save()
    return customer


def _clean_limit(value, label):
    from ..numbers import parse_decimal

    number = parse_decimal(value if value not in (None, "") else "0", label)
    if number != number.to_integral_value() or number < 0 or number > MAX_LIMIT:
        raise ValidationFailed(f"{label} : un montant entier en XOF, de 0 à 9 999 999 999.")
    return int(number)


def set_credit_policy(*, shop, membership, customer, credit_limit, authorized, note=""):
    """Plafond et autorisation d'un client : réservés au gérant, tracés dans le journal d'audit."""
    require(membership, Action.CUSTOMER_SET_LIMIT)
    limit = _clean_limit(credit_limit, "Plafond de crédit")
    note = _clean(note, "Motif", 255)
    with transaction.atomic():
        # Même verrou que la validation d'une vente à crédit : pas de changement en plein calcul.
        locked = Customer.objects.select_for_update().filter(pk=customer.pk, shop=shop).first()
        if locked is None:
            raise Http404
        policy = CreditPolicy.objects.filter(customer=locked).first()
        before = (
            {"limit": policy.credit_limit, "authorized": policy.authorized} if policy
            else {"limit": 0, "authorized": False}
        )
        authorized = bool(authorized)
        values = {
            "credit_limit": limit, "authorized": authorized, "note": note,
            "authorized_by": membership.user if authorized else None,
            "authorized_at": timezone.now() if authorized else None,
        }
        if policy is None:
            policy = CreditPolicy.objects.create(shop=shop, customer=locked, **values)
        else:
            for field, value in values.items():
                setattr(policy, field, value)
            policy.save()
        audit.log(
            shop=shop, actor=membership.user, action="credit.policy_changed", obj=locked,
            details={"before": before, "after": {"limit": limit, "authorized": authorized},
                     "note": note},
        )
    return policy


def set_shop_settings(*, shop, membership, global_limit, seller_discount_limit_percent):
    """Plafond global de crédit et limite de remise des vendeurs : réservés au gérant."""
    require(membership, Action.CREDIT_SET_GLOBAL_LIMIT)
    require(membership, Action.SALE_DISCOUNT_ANY)
    limit = _clean_limit(global_limit, "Plafond global")
    from ..numbers import parse_decimal

    percent = parse_decimal(seller_discount_limit_percent, "Remise maximale du vendeur")
    if percent != percent.to_integral_value() or percent < 0 or percent > 100:
        raise ValidationFailed("Remise maximale du vendeur : un entier de 0 à 100.")
    with transaction.atomic():
        settings = lock_credit_settings(shop)
        before = {"global_limit": settings.global_limit,
                  "seller_discount_limit_percent": shop.seller_discount_limit_percent}
        settings.global_limit = limit
        settings.version += 1
        settings.updated_by = membership.user
        settings.save()
        shop.seller_discount_limit_percent = int(percent)
        shop.save(update_fields=["seller_discount_limit_percent", "updated_at"])
        audit.log(
            shop=shop, actor=membership.user, action="credit.shop_settings_changed", obj=settings,
            details={"before": before, "after": {
                "global_limit": limit, "seller_discount_limit_percent": int(percent)}},
        )
    return settings
