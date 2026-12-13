import pytest

from app.services.text import strip_wrapping_quotes


@pytest.mark.parametrize(
    "raw,expected",
    [
        ('"¿Qué es un índice?"', "¿Qué es un índice?"),
        ("“¿Qué es un índice?”", "¿Qué es un índice?"),
        ("«¿Qué es un índice?»", "¿Qué es un índice?"),
        ('  "con espacios"  ', "con espacios"),
        ('" interior con espacios "', "interior con espacios"),
    ],
)
def test_quita_las_comillas_que_envuelven_todo_el_texto(raw, expected):
    assert strip_wrapping_quotes(raw) == expected


@pytest.mark.parametrize(
    "raw",
    [
        "¿Qué es un índice?",
        '"a" y "b"',
        '"solo al principio',
        'solo al final"',
        '¿Qué hace "SELECT *"?',
        '"',
        "",
        "“abierta” y “otra”",
    ],
)
def test_no_toca_el_texto_si_las_comillas_no_lo_envuelven(raw):
    assert strip_wrapping_quotes(raw) == raw.strip()


def test_un_par_de_comillas_vacio_queda_vacio():
    assert strip_wrapping_quotes('""') == ""
