"""
Utilitários para processamento de texto.

Funções para truncar, formatar e processar strings.
"""


def truncate_text(text: str | None, limit: int, default: str = "") -> str:
    """
    Trunca texto para um limite de caracteres.
    
    Se o texto exceder o limite, adiciona "..." no final
    (faz parte da contagem de caracteres).
    
    Args:
        text: Texto a truncar (None usa o valor padrão).
        limit: Limite de caracteres.
        default: Valor padrão se text for None.
    
    Returns:
        Texto truncado ou original se dentro do limite.
    
    Exemplo:
        >>> truncate_text("Hello World", 8)
        'Hello...'
        >>> truncate_text(None, 10, "Default")
        'Default'
    """
    value = text if text is not None else default
    if len(value) <= limit:
        return value
    return f"{value[: limit - 3]}..."


def pluralize(count: int, singular: str, plural: str | None = None) -> str:
    """
    Retorna forma singular ou plural conforme a quantidade.
    
    Args:
        count: Quantidade para determinar forma.
        singular: Forma singular.
        plural: Forma plural (se None, adiciona "s" ao singular).
    
    Returns:
        Forma apropriada do nome.
    
    Exemplo:
        >>> pluralize(1, "membro")
        'membro'
        >>> pluralize(2, "membro")
        'membros'
        >>> pluralize(2, "país", "países")
        'países'
    """
    if count == 1:
        return singular
    return plural if plural is not None else f"{singular}s"


def format_number(num: int | float) -> str:
    """
    Formata número com separador de milhares.
    
    Args:
        num: Número a formatar.
    
    Returns:
        Número formatado (ex: "1.234.567").
    
    Exemplo:
        >>> format_number(1234567)
        '1.234.567'
    """
    return f"{num:,.0f}".replace(",", ".")
