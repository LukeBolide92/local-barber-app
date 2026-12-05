"""Test della pagina Info (task doc/ai-prompt/04-paginainfo/prompt.md)."""

from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent


def test_info_page_file_exists():
    assert (PROJECT_ROOT / "pages" / "8_Info.py").is_file()


def test_info_page_is_registered_in_every_navigation():
    app_src = (PROJECT_ROOT / "app.py").read_text(encoding="utf-8")
    entry = 'st.Page("pages/8_Info.py", title="Info")'
    nav_count = app_src.count("st.navigation([")
    assert nav_count >= 1
    assert app_src.count(entry) == nav_count


def test_info_page_content_covers_requirements():
    content = (PROJECT_ROOT / "pages" / "8_Info.py").read_text(encoding="utf-8")
    required_phrases = [
        "Local Barber App nasce",
        "filosofia",
        "proprietà e al controllo dei propri dati",
        "database locale",
        "Supabase",
        "piano Supabase Free",
        "piano Pro",
        "prenotazioni online",
        "futuro",
        "La libertà di scelta",
    ]
    for phrase in required_phrases:
        assert phrase in content, f"Frase mancante nella pagina Info: {phrase}"


def test_info_page_does_not_touch_database():
    content = (PROJECT_ROOT / "pages" / "8_Info.py").read_text(encoding="utf-8")
    for forbidden in ("from db", "import db", "init_db", "get_session"):
        assert forbidden not in content
