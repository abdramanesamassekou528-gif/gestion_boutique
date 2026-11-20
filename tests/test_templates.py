"""Les gabarits ne doivent jamais être abîmés par un formateur de code (et savent se réparer)."""
import re
from pathlib import Path

import pytest
from django.conf import settings
from django.core.management import call_command
from django.core.management.base import CommandError

from operations import templatecheck


def normalise(text):
    return re.sub(r"\s+", " ", text).strip()


def test_les_gabarits_du_projet_sont_intacts_et_compilent():
    fichiers = templatecheck.find_templates(settings.BASE_DIR)
    assert len(fichiers) > 30
    abimes = {p.name: templatecheck.scan(templatecheck.read(p)) for p in fichiers}
    abimes = {nom: problemes for nom, problemes in abimes.items() if problemes}
    assert not abimes, f"gabarits abîmés (python manage.py check_templates --fix) : {abimes}"
    assert templatecheck.compile_errors(fichiers) == []


def test_un_operateur_colle_est_detecte_et_repare():
    abime = '<option {% if statut==value %} selected{% endif %}>{{ label }}</option>'
    problemes = templatecheck.scan(abime)
    assert [ligne for ligne, _ in problemes] == [1]
    assert "opérateur collé" in problemes[0][1]
    assert templatecheck.repair(abime) == (
        '<option {% if statut == value %} selected{% endif %}>{{ label }}</option>'
    )


@pytest.mark.parametrize("abime,attendu", [
    ("{% if a!=b %}x{% endif %}", "{% if a != b %}x{% endif %}"),
    ("{% if a>=10 %}x{% endif %}", "{% if a >= 10 %}x{% endif %}"),
    ("{% if a ==b %}x{% endif %}", "{% if a == b %}x{% endif %}"),
    ('{% if a=="x y" %}x{% endif %}', '{% if a == "x y" %}x{% endif %}'),
])
def test_tous_les_operateurs_collés_sont_repares(abime, attendu):
    assert templatecheck.repair(abime) == attendu


def test_une_balise_coupee_sur_plusieurs_lignes_est_detectee_et_reparee():
    abime = "<option>{{\n            label }}</option>\n{% if a\n   and b %}x{% endif %}"
    problemes = templatecheck.scan(abime)
    assert [ligne for ligne, _ in problemes] == [1, 3]
    assert all("coupée" in message for _, message in problemes)
    assert templatecheck.repair(abime) == (
        "<option>{{ label }}</option>\n{% if a and b %}x{% endif %}"
    )


def test_la_reparation_ne_touche_pas_un_gabarit_sain_et_est_idempotente():
    sain = '{% extends "base.html" %}\n{% if a == b %}\n  <p>{{ x|default:"-" }}</p>\n{% endif %}\n'
    assert templatecheck.repair(sain) == sain
    abime = "{% if a==b %}x{% endif %}"
    assert templatecheck.repair(templatecheck.repair(abime)) == templatecheck.repair(abime)


def test_une_balise_non_fermee_est_signalee_sans_etre_reparee():
    abime = "{{ x\n" + "texte " * 100 + "\n}}"
    assert "non fermée" in templatecheck.scan(abime)[0][1]
    assert templatecheck.repair(abime) == abime


def deteriore(text):
    """Imite un formateur : colle les opérateurs et coupe les balises sur plusieurs lignes."""
    def balise(match):
        tag = match.group(0)
        if tag.startswith("{%") and re.search(r"\s(==|!=|<=|>=)\s", tag):
            tag = re.sub(r"\s*(==|!=|<=|>=)\s*", r"\1", tag)
        mots = tag.split(" ")
        if len(mots) > 3:
            tag = " ".join(mots[:-1]) + "\n            " + mots[-1]
        return tag

    return templatecheck.TAG.sub(balise, text)


def test_des_gabarits_deteriores_par_un_formateur_sont_remis_a_l_identique():
    fichiers = templatecheck.find_templates(settings.BASE_DIR)
    deteriores = 0
    for chemin in fichiers:
        original = templatecheck.read(chemin)
        abime = deteriore(original)
        if abime != original:
            deteriores += 1
            assert templatecheck.scan(abime), chemin.name
        assert normalise(templatecheck.repair(abime)) == normalise(original), chemin.name
    assert deteriores > 20


def test_la_commande_signale_puis_repare(tmp_path, settings, capsys):
    (tmp_path / "templates").mkdir()
    gabarit = tmp_path / "templates" / "essai.html"
    gabarit.write_text('{% if statut==value %}ok{% endif %}', encoding="utf-8")
    settings.BASE_DIR = Path(tmp_path)
    with pytest.raises(CommandError, match="--fix"):
        call_command("check_templates")
    assert "opérateur collé" in capsys.readouterr().out
    call_command("check_templates", fix=True)
    assert gabarit.read_text(encoding="utf-8") == '{% if statut == value %}ok{% endif %}'
    call_command("check_templates")
