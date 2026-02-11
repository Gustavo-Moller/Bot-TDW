"""
Verify server template serialization logic.
"""

import sys
import os
import unittest
from unittest.mock import MagicMock, AsyncMock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from app.commands import server_template
import discord

class TestTemplateSerialization(unittest.IsolatedAsyncioTestCase):

    async def test_serialize_permissions(self):
        perms = discord.Permissions(8) # Admin
        val = server_template.serialize_permissions(perms)
        self.assertEqual(val, 8)

    async def test_serialize_role(self):
        role = MagicMock(spec=discord.Role)
        role.id = 123
        role.name = "Admin"
        role.permissions = discord.Permissions(8)
        role.color = discord.Color(0xFF0000)
        role.hoist = True
        role.mentionable = False
        role.position = 10
        
        data = server_template.serialize_role(role)
        self.assertEqual(data["name"], "Admin")
        self.assertEqual(data["permissions"], 8)
        self.assertEqual(data["color"], 0xFF0000)
    
    async def test_serialize_channel(self):
        channel = MagicMock(spec=discord.TextChannel)
        channel.id = 777
        channel.name = "chat-geral"
        channel.type = discord.ChannelType.text
        channel.position = 0
        channel.topic = "Topic"
        channel.nsfw = False
        channel.category_id = 999
        channel.overwrites = {}
        
        data = server_template.serialize_channel(channel)
        self.assertEqual(data["name"], "chat-geral")
        self.assertEqual(data["type"], "text")
        self.assertEqual(data["topic"], "Topic")
    
    async def test_create_guild_template(self):
        guild = MagicMock(spec=discord.Guild)
        guild.name = "Test Guild"
        guild.icon = MagicMock()
        guild.icon.url = "http://icon.url"
        
        # Roles
        r1 = MagicMock(spec=discord.Role)
        r1.name = "R1"
        r1.position = 1
        r1.is_default.return_value = False
        r1.managed = False
        
        guild.roles = [r1]
        
        # Channels
        c1 = MagicMock(spec=discord.TextChannel)
        c1.name = "C1"
        c1.type = discord.ChannelType.text
        c1.overwrites = {}
        c1.position = 0
        
        guild.categories = []
        guild.channels = [c1]
        
        data = await server_template.create_guild_template(guild)
        
        self.assertEqual(data["name"], "Test Guild")
        self.assertEqual(len(data["roles"]), 1)
        self.assertEqual(len(data["channels"]), 1)
        self.assertEqual(data["roles"][0]["name"], "R1")

if __name__ == "__main__":
    unittest.main()
