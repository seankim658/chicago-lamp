from contextlib import closing

import duckdb
from lamp_duck import identifier, quote


def test_a_quoted_text_reads_back_unchanged() -> None:
    text = "it's a 'test'"

    with closing(duckdb.connect()) as connection:
        result = connection.execute(f"SELECT {quote(text)}").fetchone()

    assert result == (text,)


def test_an_identifier_holding_a_keyword_or_a_double_quote_names_its_column() -> None:
    names = ["select", 'odd"name']
    columns = ", ".join(f"1 AS {identifier(name)}" for name in names)

    with closing(duckdb.connect()) as connection:
        connection.execute(f"SELECT {columns}")
        described = [column[0] for column in connection.description or []]

    assert described == names
