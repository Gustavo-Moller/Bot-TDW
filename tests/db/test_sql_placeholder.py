from db.sql_placeholder import convert_qmark_to_named


def test_convert_qmark_to_named_basic() -> None:
    sql, params = convert_qmark_to_named(
        "SELECT * FROM users WHERE guild_id = ? AND user_id = ?",
        (123, 456),
    )
    assert sql == "SELECT * FROM users WHERE guild_id = :p0 AND user_id = :p1"
    assert params == {"p0": 123, "p1": 456}


def test_convert_qmark_to_named_ignores_literal_question_mark() -> None:
    sql, params = convert_qmark_to_named(
        "SELECT * FROM logs WHERE content LIKE '%?%' AND guild_id = ?",
        (999,),
    )
    assert sql == "SELECT * FROM logs WHERE content LIKE '%?%' AND guild_id = :p0"
    assert params == {"p0": 999}


def test_convert_qmark_to_named_raises_on_param_mismatch() -> None:
    try:
        convert_qmark_to_named("SELECT * FROM users WHERE guild_id = ?", ())
    except ValueError as exc:
        assert "menor" in str(exc)
    else:
        raise AssertionError("Esperava ValueError por falta de parametro.")
