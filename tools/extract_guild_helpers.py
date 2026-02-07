import os
import re

GUILD_FILE = "panel/routes/guild.py"
HELPERS_FILE = "panel/routes/guild_helpers.py"

def extract_helpers():
    with open(GUILD_FILE, "r", encoding="utf-8") as f:
        lines = f.readlines()
        
    # Helper ranges (0-indexed inclusive-exclusive for array slicing)
    # Range 1: Parsers (approx 121-174 in file, so 120-174 in list)
    # Range 2: Embed Builders (approx 181-314 in file, so 180-314 in list)
    
    # Let's find exact lines just to be safe
    # Start of parsers: "def _parse_channel_field"
    # End of parsers: "_parse_float_fields" closing brace or next section
    
    # We will assume lines based on review:
    # 121 to 174 is parsers block.
    # 181 to 313 is embed builders.
    
    range1 = (120, 174) # lines 121-174
    range2 = (180, 313) # lines 181-313
    
    content1 = "".join(lines[range1[0]:range1[1]])
    content2 = "".join(lines[range2[0]:range2[1]])
    
    # Find exported functions
    exported = []
    for content in [content1, content2]:
        matches = re.findall(r"def\s+(_[a-zA-Z0-9_]+)\(", content)
        exported.extend(matches)
        
    print(f"Exporting {len(exported)} functions: {exported}")
    
    # Create guild_helpers.py
    with open(HELPERS_FILE, "w", encoding="utf-8") as f:
        f.write("# Helper functions extracted from guild.py\n")
        f.write("import discord\n")
        f.write("from typing import Optional\n")
        f.write("from panel.helpers import (\n")
        f.write("    parse_channel_id,\n")
        f.write("    parse_category_id,\n")
        f.write("    parse_role_id,\n")
        f.write("    parse_limited_int,\n")
        f.write("    parse_limited_float,\n")
        f.write(")\n\n")
        f.write(content1)
        f.write("\n\n")
        f.write(content2)
        
    # Update guild.py
    # We need to insert the import and remove the lines
    
    # Original imports end around line 60?
    # We can add the new import after existing imports.
    
    new_guild_lines = []
    
    # Copy up to line 120 (idx 120 is excluded)
    new_guild_lines.extend(lines[0:120])
    
    # Add import
    import_stmt = f"from .guild_helpers import ({', '.join(exported)})\n"
    # To avoid long line, we can format it? Let's just dump it for now or wrap
    import_stmt = "from .guild_helpers import (\n"
    for func in exported:
        import_stmt += f"    {func},\n"
    import_stmt += ")\n\n"
    
    # We insert it around line 55 (after imports)
    # Actually, let's insert it at line 55
    new_guild_lines.insert(55, import_stmt)
    
    # Skip Range 1
    # Add gap lines 174-180
    new_guild_lines.extend(lines[174:180])
    
    # Skip Range 2
    # Add rest
    new_guild_lines.extend(lines[313:])
    
    with open(GUILD_FILE + ".new", "w", encoding="utf-8") as f:
        f.writelines(new_guild_lines)
        
    print("Extraction complete. Verify and renamed guild.py.new")

if __name__ == "__main__":
    extract_helpers()
