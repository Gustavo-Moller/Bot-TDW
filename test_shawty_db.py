#!/usr/bin/env python3
"""Test script to check if shawty_role_id is being saved and loaded correctly."""

import sqlite3
import sys

# Connect to database
conn = sqlite3.connect('data/bot.db')
cursor = conn.cursor()

print("=" * 60)
print("CHECKING SHAWTY_ROLE_ID IN DATABASE")
print("=" * 60)

# Get current value
result = cursor.execute(
    "SELECT guild_id, shawty_role_id FROM guild_configs"
).fetchall()

if not result:
    print("❌ No guild configs found in database!")
    sys.exit(1)

for guild_id, shawty_role_id in result:
    print(f"\nGuild ID: {guild_id}")
    print(f"Shawty Role ID: {shawty_role_id}")
    print(f"Type: {type(shawty_role_id)}")
    
    if shawty_role_id == 0:
        print("⚠️  Value is 0 (Não definido)")
    else:
        print(f"✅ Value is set to: {shawty_role_id}")

print("\n" + "=" * 60)
print("TEST: Setting shawty_role_id to 999888777 manually")
print("=" * 60)

# Try to update manually
cursor.execute(
    "UPDATE guild_configs SET shawty_role_id = ? WHERE guild_id = ?",
    (999888777, result[0][0])
)
conn.commit()

# Verify update
new_result = cursor.execute(
    "SELECT shawty_role_id FROM guild_configs WHERE guild_id = ?",
    (result[0][0],)
).fetchone()

print(f"After manual update: {new_result[0]}")

if new_result[0] == 999888777:
    print("✅ Manual update worked! Database can save the value.")
else:
    print("❌ Manual update FAILED! Database issue.")

# Reset to 0
cursor.execute(
    "UPDATE guild_configs SET shawty_role_id = 0 WHERE guild_id = ?",
    (result[0][0],)
)
conn.commit()
print("\nReset back to 0")

conn.close()
print("\n" + "=" * 60)
print("Now try saving through the web panel and run this script again!")
print("=" * 60)
