import os
import re

SOURCE_FILE = "db/repositories.py"
TARGET_DIR = "db/repositories_new"

def split_repositories():
    if not os.path.exists(TARGET_DIR):
        os.makedirs(TARGET_DIR)
        
    with open(SOURCE_FILE, "r", encoding="utf-8") as f:
        content = f.read()
        
    lines = content.splitlines()
    
    # Define sections based on line numbers (approximate from previous analysis)
    # Imports: 1-40
    # Schema Helpers: 46-81
    # Guild Config Table: 82-343
    # Custom Embeds: 344-540
    # Guild Config Logic: 541-END
    
    # Extract Imports
    imports_block = []
    for line in lines[0:40]:
        if line.startswith("import") or line.startswith("from"):
            imports_block.append(line)
    
    imports_str = "\n".join(imports_block)
    
    # 1. Common
    common_content = """from typing import Any

def _normalize_columns(columns: list[tuple[str, str, Any]]) -> list[tuple[str, str]]:
    normalized = []
    for name, sql_type, default in columns:
        if default is None:
            definition = f"{name} {sql_type}"
        else:
            if isinstance(default, str):
                default_val = f"'{default}'"
            elif default is None:
                default_val = "NULL"
            else:
                default_val = str(default)
            definition = f"{name} {sql_type} DEFAULT {default_val}"
        normalized.append((name, definition))
    return normalized

def _normalize_guild_id(value: int | str) -> int:
    return int(value)

def _sql_literal(value: Any) -> str:
    if value is None:
        return "NULL"
    if isinstance(value, str):
        return f"'{value}'"
    return str(value)
"""
    # Note: I am rewriting common helpers because extracting them exactly might be tricky with imports.
    # Actually _sql_literal is imported from config_utils in original file!
    # Let's import it in local common if needed or just use from config_utils.
    
    # Let's rely on reading the actual lines to be safe.
    
    # Helper to get lines
    def get_lines(start, end):
        # start is 1-based, so start-1. end is inclusive.
        return "\n".join(lines[start-1:end])

    # Custom Embeds Content
    custom_embeds_code = get_lines(344, 540)
    
    # Guild Config Content (Table init + Logic)
    guild_config_table = get_lines(82, 343)
    guild_config_logic = get_lines(541, len(lines))
    
    # Construct Files
    
    # custom_embeds.py
    with open(os.path.join(TARGET_DIR, "custom_embeds.py"), "w", encoding="utf-8") as f:
        f.write("import time\n")
        f.write("from typing import Any\n")
        f.write("from db import database\n")
        f.write("from .common import _normalize_guild_id\n\n")
        f.write(custom_embeds_code)
        
    # guild_config.py
    with open(os.path.join(TARGET_DIR, "guild_config.py"), "w", encoding="utf-8") as f:
        f.write(imports_str + "\n")
        f.write("from .common import _normalize_guild_id, _normalize_columns\n")
        f.write("# Schema Helpers from common are imported above\n\n")
        f.write(guild_config_table + "\n\n")
        f.write(guild_config_logic)
        
    # common.py (Extract lines 51-80)
    common_code = get_lines(51, 80)
    with open(os.path.join(TARGET_DIR, "common.py"), "w", encoding="utf-8") as f:
        f.write("from typing import Any\n")
        f.write("from db.config_utils import _sql_literal\n\n")
        f.write(common_code)
        
    # __init__.py
    with open(os.path.join(TARGET_DIR, "__init__.py"), "w", encoding="utf-8") as f:
        f.write("from .guild_config import *\n")
        f.write("from .custom_embeds import *\n")
        f.write("from .common import _normalize_guild_id\n")

    print("Split completed successfully.")

if __name__ == "__main__":
    split_repositories()
