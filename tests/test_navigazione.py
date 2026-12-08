"""Test per la navigazione del gestionale e la cartella delle pagine.

Riferimento: doc/ai-prompt/05-navigazione/prompt.md
"""

import re
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent

EXPECTED_PAGES = [
    "1_Dashboard.py",
    "2_Appuntamenti.py",
    "3_Clienti.py",
    "4_Servizi.py",
    "5_Collaboratori.py",
    "6_Incassi.py",
    "7_Impostazioni.py",
    "8_Info.py",
]

EXPECTED_TITLES = [
    "Dashboard",
    "Appuntamenti",
    "Clienti",
    "Servizi",
    "Collaboratori",
    "Incassi",
    "Impostazioni",
    "Info",
]

_PAGE_RE = re.compile(
    r'st\.Page\(\s*"(?P<path>[^"]+)"\s*,\s*'
    r'title="(?P<title>[^"]+)"(?:\s*,\s*default=True)?\s*\)'
)

# Riferimento alla vecchia cartella pages/ (pattern di una stringa di percorso).
_OLD_PATH_RE = re.compile(r'["\']pages/')


def parse_navigation_entries(source):
    """Estrae le voci st.Page(...) in ordine, con path, titolo e flag default."""
    entries = []
    for match in _PAGE_RE.finditer(source):
        entries.append(
            (match.group("path"), match.group("title"), "default=True" in match.group(0))
        )
    return entries


def test_no_pages_directory_next_to_main_script():
    """La cartella pages/ non deve esistere accanto a app.py: altrimenti
    Streamlit attiva il comportamento v1 dei multipage (PagesManager.uses_pages_directory)."""
    assert not (PROJECT_ROOT / "pages").exists()


def test_app_pages_directory_contains_expected_page_files():
    for name in EXPECTED_PAGES:
        assert (PROJECT_ROOT / "app_pages" / name).is_file(), name


def test_app_py_has_no_references_to_old_pages_folder():
    source = (PROJECT_ROOT / "app.py").read_text(encoding="utf-8")
    assert not _OLD_PATH_RE.search(source)
    for name in EXPECTED_PAGES:
        assert f'"app_pages/{name}"' in source


def test_navigation_when_mode_not_configured_shows_only_settings_and_info():
    """Modalità non configurata: solo Impostazioni (default) e Info."""
    source = (PROJECT_ROOT / "app.py").read_text(encoding="utf-8")
    unconfigured_part = source.split("if mode is None:", 1)[1].split("else:", 1)[0]
    entries = parse_navigation_entries(unconfigured_part)
    assert entries == [
        ("app_pages/8_Info.py", "Info", True),
        ("app_pages/7_Impostazioni.py", "Impostazioni", False),
    ]


def test_navigation_when_mode_configured_shows_all_pages_in_order():
    """Modalità locale/remota: tutte le 8 pagine, in ordine, default solo su Dashboard."""
    source = (PROJECT_ROOT / "app.py").read_text(encoding="utf-8")
    configured_part = source.split("else:", 1)[1]
    entries = parse_navigation_entries(configured_part)
    assert [(path, title) for path, title, _ in entries] == [
        (f"app_pages/{name}", title) for name, title in zip(EXPECTED_PAGES, EXPECTED_TITLES)
    ]
    assert [is_default for _, _, is_default in entries] == [True] + [False] * (len(entries) - 1)
    for path, _, _ in entries:
        assert (PROJECT_ROOT / path).is_file()


def test_all_st_page_paths_exist_in_app_pages():
    source = (PROJECT_ROOT / "app.py").read_text(encoding="utf-8")
    for path, _, _ in parse_navigation_entries(source):
        assert (PROJECT_ROOT / path).is_file(), path


def test_no_obsolete_pages_path_in_python_sources():
    """Nessun file .py del progetto deve più referenziare la vecchia cartella pages/."""
    for py_file in PROJECT_ROOT.rglob("*.py"):
        if ".venv" in py_file.parts:
            continue
        content = py_file.read_text(encoding="utf-8")
        assert not _OLD_PATH_RE.search(content), py_file
