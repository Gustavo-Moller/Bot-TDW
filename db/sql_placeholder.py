"""Helpers de compatibilidade de placeholders SQL.

Converte queries no formato SQLite ("?") para o formato nomeado utilizado
pelos drivers SQLAlchemy/PostgreSQL.
"""

from typing import Any


def convert_qmark_to_named(query: str, params: tuple[Any, ...]) -> tuple[str, dict[str, Any]]:
    """Converte placeholders "?" em binds nomeados ":pN".

    A funcao ignora "?" dentro de literais de string simples/duplas.
    """
    text = str(query)
    if not params:
        if "?" in text:
            raise ValueError("Quantidade de parametros menor que placeholders na query.")
        return text, {}
    out: list[str] = []
    values: dict[str, Any] = {}
    in_single = False
    in_double = False
    param_index = 0
    i = 0
    size = len(text)

    while i < size:
        ch = text[i]
        prev = text[i - 1] if i > 0 else ""
        if ch == "'" and not in_double and prev != "\\":
            in_single = not in_single
            out.append(ch)
            i += 1
            continue
        if ch == '"' and not in_single and prev != "\\":
            in_double = not in_double
            out.append(ch)
            i += 1
            continue
        if ch == "?" and not in_single and not in_double:
            if param_index >= len(params):
                raise ValueError("Quantidade de parametros menor que placeholders na query.")
            key = f"p{param_index}"
            out.append(f":{key}")
            values[key] = params[param_index]
            param_index += 1
            i += 1
            continue
        out.append(ch)
        i += 1

    if param_index != len(params):
        raise ValueError("Quantidade de parametros maior que placeholders na query.")
    return "".join(out), values
