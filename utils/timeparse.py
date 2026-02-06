"""
Utilitários para parsing de durações e tempos.

Converte strings de duração (ex: "5m", "2h30m") para segundos.
"""

from utils.logger import get_logger

logger = get_logger(__name__)

# Multiplicadores de unidade de tempo
_TIME_MULTIPLIERS = {
    "s": 1,          # segundo
    "m": 60,         # minuto
    "h": 3600,       # hora
    "d": 86400,      # dia
}


def parse_duration_to_seconds(value: str | None) -> int | None:
    """
    Parse duração em string para segundos.
    
    Formatos suportados:
    - "5s" → 5 segundos
    - "10m" → 600 segundos
    - "2h" → 7200 segundos
    - "1d" → 86400 segundos
    - "2h30m" → 9000 segundos
    - Números sem unidade são tratados como segundos
    
    Args:
        value: String de duração (ex: "5m", "2h30m").
    
    Returns:
        Quantidade de segundos, ou None se inválido.
    
    Raises:
        Nada - retorna None em caso de erro.
    
    Example:
        >>> parse_duration_to_seconds("5m")
        300
        >>> parse_duration_to_seconds("2h")
        7200
        >>> parse_duration_to_seconds("invalid")
        None
    """
    if not value:
        return None
    
    value = value.strip().lower()
    if not value:
        return None
    
    # Remover espaços intermediários (ex: "2h 30m" → "2h30m")
    value = value.replace(" ", "")
    
    total_seconds = 0
    i = 0
    
    try:
        while i < len(value):
            # Encontrar número
            j = i
            while j < len(value) and value[j].isdigit():
                j += 1
            
            if j == i:
                # Nenhum número encontrado nesta posição
                logger.debug(f"Duração inválida (sem número): {value}")
                return None
            
            amount = int(value[i:j])
            if amount <= 0:
                logger.debug(f"Duração inválida (valor ≤ 0): {amount}")
                return None
            
            # Verificar unidade
            if j < len(value) and value[j].isalpha():
                unit = value[j]
                if unit not in _TIME_MULTIPLIERS:
                    logger.debug(f"Duração inválida (unidade desconhecida): {unit}")
                    return None
                total_seconds += amount * _TIME_MULTIPLIERS[unit]
                i = j + 1
            else:
                # Sem unidade, tratar como segundos
                total_seconds += amount
                i = j
    
    except (ValueError, IndexError) as exc:
        logger.debug(f"Erro ao fazer parse de duração '{value}': {exc}")
        return None
    
    if total_seconds <= 0:
        logger.debug(f"Duração total inválida (≤ 0): {total_seconds}")
        return None
    
    return total_seconds


def seconds_to_human(seconds: int) -> str:
    """
    Converte segundos para string legível.
    
    Args:
        seconds: Quantidade de segundos.
    
    Returns:
        String formatada (ex: "2h 30m 5s").
    
    Example:
        >>> seconds_to_human(7200)
        '2h'
        >>> seconds_to_human(9005)
        '2h 30m 5s'
    """
    if seconds <= 0:
        return "0s"
    
    parts = []
    
    # Dias
    days = seconds // 86400
    if days > 0:
        parts.append(f"{days}d")
        seconds %= 86400
    
    # Horas
    hours = seconds // 3600
    if hours > 0:
        parts.append(f"{hours}h")
        seconds %= 3600
    
    # Minutos
    minutes = seconds // 60
    if minutes > 0:
        parts.append(f"{minutes}m")
        seconds %= 60
    
    # Segundos
    if seconds > 0:
        parts.append(f"{seconds}s")
    
    return " ".join(parts) if parts else "0s"
