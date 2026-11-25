import pytest

from finbot.dinheiro import formatar, parse_valor


@pytest.mark.parametrize(
    "txt,esperado",
    [
        ("32", 3200),
        ("32,5", 3250),
        ("32,50", 3250),
        ("32.50", 3250),
        ("1.234,56", 123456),
        ("R$ 1.234,56", 123456),
        ("r$32", 3200),
        ("1234", 123400),
        ("1.234", 123400),
        ("0,99", 99),
        (" 18,90 ", 1890),
    ],
)
def test_parse_valor(txt, esperado):
    assert parse_valor(txt) == esperado


@pytest.mark.parametrize("txt", ["", "abc", "1,2,3", "-5", "0", "0,00", "12,345", "1.2.3,4"])
def test_parse_invalido(txt):
    with pytest.raises(ValueError):
        parse_valor(txt)


def test_formatar():
    assert formatar(123456) == "R$ 1.234,56"
    assert formatar(-3200) == "-R$ 32,00"
    assert formatar(5) == "R$ 0,05"
    assert formatar(123456789) == "R$ 1.234.567,89"
