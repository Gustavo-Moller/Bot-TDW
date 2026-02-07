import logging
import os
from pathlib import Path

def get_logger(name: str) -> logging.Logger:
    logger = logging.getLogger(name)
    if logger.handlers:
        return logger
    
    formatter = logging.Formatter("%(asctime)s [%(levelname)s] %(name)s: %(message)s")
    
    # Handler de Console (Sempre adicionar para garantir output no terminal)
    stream_handler = logging.StreamHandler()
    stream_handler.setFormatter(formatter)
    logger.addHandler(stream_handler)
    
    # Handler de Arquivo
    try:
        root_dir = Path(__file__).parent.parent
        data_dir = root_dir / "data"
        data_dir.mkdir(parents=True, exist_ok=True)
        
        log_file = data_dir / "bot.log"
        # Mode='a' append, encoding utf-8
        file_handler = logging.FileHandler(log_file, mode="a", encoding="utf-8")
        file_handler.setFormatter(formatter)
        logger.addHandler(file_handler)
    except Exception as e:
        # Fallback caso o log em arquivo falhe, imprime no stderr
        import sys
        print(f"Falha ao configurar log em arquivo: {e}", file=sys.stderr)

    logger.setLevel(logging.INFO)
    return logger
