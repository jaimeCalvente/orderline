import pytest

from orderline.app import create_app
from orderline.config import Settings
from orderline.menu import translation_problems

from .test_menu_schema import variant


def problems(tmp_path, change):
    return translation_problems(variant(tmp_path, change))


def test_the_demo_menu_is_complete():
    from .test_session import MENU

    assert translation_problems(MENU) == []


@pytest.mark.parametrize(("change", "expected"), [
    (lambda raw: raw["modifiers"]["no-onion"]["names"].pop("es"), "option no-onion: no es name"),
    (lambda raw: raw["modifiers"]["no-onion"]["say"].pop("de"), "option no-onion (spoken form): no de name"),
    (lambda raw: raw["modifiers"]["no-onion"].update(aliases=[]), "option no-onion: no synonyms"),
    (lambda raw: raw["items"][0].update(aliases=[]), "item al-pastor-taco: no synonyms"),
    (lambda raw: raw["sizes"]["large"]["names"].pop("en"), "size large: no en name"),
    (lambda raw: raw["sizes"]["large"].update(aliases=[]), "size large: no synonyms"),
    (lambda raw: raw["items"][-1]["choices"][0]["names"].pop("es"), "choice drink: no es name"),
    (lambda raw: raw["restaurant"]["greeting"].pop("es"), "greeting: no es name"),
    (lambda raw: raw["restaurant"]["facts"].pop("es"), "facts: nothing (or a TODO) in es"),
    (lambda raw: raw["restaurant"]["hours"]["exceptions"][1]["name"].pop("de"), "no de name"),
    (lambda raw: raw["items"][2]["names"].update(en="TODO: Carnitas taco"), "item carnitas-taco: the en text is still a TODO"),
    (lambda raw: ([i["names"].update(fr="x") for i in raw["items"]], raw["restaurant"]["languages"].append("fr")),
     "fixed texts: no file for fr"),
])
def test_every_missing_translation_is_found(tmp_path, change, expected):
    found = problems(tmp_path, change)
    assert any(expected in problem for problem in found), found


def test_outside_demo_mode_an_incomplete_menu_stops_the_start_with_the_list(tmp_path):
    import yaml

    from orderline.menu import MENUS_DIR

    raw = yaml.safe_load((MENUS_DIR / "tres-molinos.yaml").read_text(encoding="utf-8"))
    del raw["modifiers"]["bowl"]["names"]["es"]
    raw["items"][0]["aliases"] = []
    path = tmp_path / "incomplete.yaml"
    path.write_text(yaml.safe_dump(raw, allow_unicode=True), encoding="utf-8")
    with pytest.raises(RuntimeError) as stopped:
        create_app(Settings(data_dir=tmp_path / "prod", menu_path=path, demo=False, allowed_hosts=("testserver",)))
    message = str(stopped.value)
    assert "not complete in every language" in message and "option bowl: no es name" in message
    assert "item al-pastor-taco: no synonyms" in message
    create_app(Settings(data_dir=tmp_path / "demo", menu_path=path, demo=True, allowed_hosts=("testserver",))).state.store.close()


def test_a_draft_from_the_importer_is_not_accepted_for_production(tmp_path):
    from pathlib import Path

    from orderline.menu import load_menu
    from orderline.menu_import import draft_yaml, parse_dump

    dump = Path(__file__).resolve().parent.parent / "fixtures" / "menu-dumps" / "sample-pizzeria.txt"
    path = tmp_path / "draft.yaml"
    path.write_text(draft_yaml(parse_dump(dump.read_text(encoding="utf-8")), name="Pizzeria Beispiel", city="Berlin",
                               language="de"), encoding="utf-8")
    found = translation_problems(load_menu(path))
    assert any("still a TODO" in problem for problem in found) and any("no synonyms" in problem for problem in found)
    with pytest.raises(RuntimeError):
        create_app(Settings(data_dir=tmp_path / "prod", menu_path=path, demo=False, allowed_hosts=("testserver",)))
