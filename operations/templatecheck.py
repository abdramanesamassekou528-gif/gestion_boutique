"""
Contrôle et réparation des gabarits Django abîmés par un formateur de code.

Un formateur HTML (Prettier, « Format on save » de VS Code...) ne comprend pas la syntaxe Django :
- il coupe une balise {{ ... }} ou {% ... %} sur plusieurs lignes : Django ne la reconnaît plus et
  l'affiche comme du texte brut dans la page ;
- il colle les opérateurs : {% if a==b %} provoque une TemplateSyntaxError.
"""
import re
from pathlib import Path

from django.template import Engine, TemplateSyntaxError

TAG = re.compile(r"\{\{.*?\}\}|\{%.*?%\}|\{#.*?#\}", re.DOTALL)
OPERATOR = re.compile(r"\s*(==|!=|<=|>=)\s*")
GLUED = re.compile(r"\S(==|!=|<=|>=)|(==|!=|<=|>=)\S")
MAX_TAG = 400  # une « balise » plus longue est probablement une balise non fermée


def find_templates(base):
    """Tous les gabarits .html du projet : templates/ et <application>/templates/."""
    base = Path(base)
    files = []
    for directory in (base / "templates", *base.glob("*/templates")):
        if directory.is_dir():
            files.extend(sorted(directory.rglob("*.html")))
    return files


def _needs_repair(tag):
    return "\n" in tag or (tag.startswith("{%") and bool(GLUED.search(tag)))


def scan(text):
    """Retourne [(numéro de ligne, message)] pour chaque balise abîmée."""
    problems = []
    for match in TAG.finditer(text):
        tag = match.group(0)
        line = text.count("\n", 0, match.start()) + 1
        apercu = " ".join(tag.split())[:70]
        if len(tag) > MAX_TAG:
            problems.append((line, f"balise non fermée ou trop longue : {apercu}"))
        elif "\n" in tag:
            problems.append((line, f"balise coupée sur plusieurs lignes : {apercu}"))
        elif tag.startswith("{%") and GLUED.search(tag):
            problems.append((line, f"opérateur collé, il faut des espaces : {apercu}"))
    return problems


def _repair_tag(match):
    tag = match.group(0)
    if len(tag) > MAX_TAG or not _needs_repair(tag):
        return tag
    tag = re.sub(r"\s*\n\s*", " ", tag)
    if tag.startswith("{%"):
        tag = OPERATOR.sub(r" \1 ", tag)
    return tag


def repair(text):
    """Remet chaque balise abîmée sur une ligne, avec des espaces autour des opérateurs."""
    return TAG.sub(_repair_tag, text)


def read(path):
    return Path(path).read_text(encoding="utf-8-sig")


def compile_errors(files):
    """Compile chaque gabarit avec le moteur Django ; retourne [(fichier, message)]."""
    engine = Engine.get_default()
    errors = []
    for path in files:
        try:
            engine.from_string(read(path))
        except TemplateSyntaxError as error:
            errors.append((path, str(error)))
        except UnicodeDecodeError:
            errors.append((path, "encodage invalide : enregistrez le fichier en UTF-8"))
    return errors
