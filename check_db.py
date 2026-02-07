import sqlite3
import json
import os

db_path = "data/bot.db"
if not os.path.exists(db_path):
    print(f"Database not found at {db_path}")
    exit(1)

try:
    conn = sqlite3.connect(db_path)
    cursor = conn.cursor()
    guild_id = 1407363296327237702
    cursor.execute("SELECT vip_role_ids, vip_settings FROM guild_configs WHERE guild_id = ?", (guild_id,))
    row = cursor.fetchone()
    
    if row:
        print(f"VIP Role IDs (raw): {row[0]}")
        print(f"VIP Settings (raw): {row[1]}")
    else:
        print(f"No config found for guild {guild_id}")
        
    conn.close()
except Exception as e:
    print(f"Error: {e}")
