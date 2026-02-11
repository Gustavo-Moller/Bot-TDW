"""
Recruitment Event Listeners

Tracks invite creation/usage to attribute recruits to recruiters.
"""

import discord
import logging
from app.bot_instance import bot
from db.repositories import recruitment

logger = logging.getLogger("bot.recruitment")

async def on_invite_create(invite: discord.Invite) -> None:
    """Track new invites."""
    if not invite.guild:
        return
    
    inviter = invite.inviter
    if not inviter:
        return

    try:
        recruitment.update_invite_tracker(
            guild_id=invite.guild.id,
            code=invite.code,
            uses=invite.uses or 0,
            inviter_id=inviter.id
        )
    except Exception as e:
        logger.error(f"Error tracking invite {invite.code}: {e}")


async def on_invite_delete(invite: discord.Invite) -> None:
    """Remove deleted invites."""
    if not invite.guild:
        return
    
    try:
        recruitment.remove_invite_tracker(invite.guild.id, invite.code)
    except Exception as e:
        logger.error(f"Error removing invite {invite.code}: {e}")


async def on_member_join(member: discord.Member) -> None:
    """
    Check which invite was used and register recruit.
    
    Algorithm:
    1. Get cached invites from DB.
    2. Get current invites from Discord API.
    3. Find which invite usage count incremented.
    4. Register recruit.
    5. Update cache.
    """
    guild = member.guild
    if not guild.me.guild_permissions.manage_guild:
        return

    try:
        # 1. Get cached state (snapshot before join) - simplified approach
        # In a perfect world we'd have a snapshot from just before, but here
        # we rely on the DB being slightly behind the API if we update it purely here.
        # Actually, we need to compare DB (old) vs API (new).
        
        cached_invites = recruitment.get_cached_invites(guild.id)
        current_invites = await guild.invites()
        
        used_invite = None
        
        for invite in current_invites:
            cached = cached_invites.get(invite.code)
            
            # Update DB with new state regardless
            recruitment.update_invite_tracker(
                guild.id, invite.code, invite.uses or 0, invite.inviter.id if invite.inviter else 0
            )
            
            # Logic to find the used invite
            if cached:
                old_uses = cached['uses']
                new_uses = invite.uses or 0
                if new_uses > old_uses:
                    used_invite = invite
                    # We found it, but we continue to update other invites in DB
            elif invite.uses == 1:
                # New invite used for the first time
                used_invite = invite
        
        if used_invite and used_invite.inviter:
            recruiter_id = used_invite.inviter.id
            if recruiter_id != member.id: # Ignore self-invite
                success = recruitment.add_recruit(
                    guild.id, 
                    recruiter_id, 
                    member.id, 
                    "invite_code"
                )
                if success:
                    logger.info(f"Recruit registered: {member} by {used_invite.inviter}")
                    
    except Exception as e:
        logger.error(f"Error processing join for recruitment: {e}")


def setup_recruitment_events():
    """Register event listeners."""
    bot.add_listener(on_invite_create)
    bot.add_listener(on_invite_delete)
    bot.add_listener(on_member_join)
