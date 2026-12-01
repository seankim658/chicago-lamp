"""Names and text made safe to place in a SQL statement."""


def identifier(name: str) -> str:
    """A name as a quoted SQL identifier, so a column CTA names like a keyword still works."""
    return '"' + name.replace('"', '""') + '"'


def quote(text: str) -> str:
    """Text as a SQL string literal."""
    return "'" + text.replace("'", "''") + "'"
