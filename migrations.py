"""
Tiny, dependency-free schema migration for the "conversations" feature.

This app has no Alembic/migration framework - db.create_all() only creates
tables that don't exist yet, it never alters an existing table. So a
database created before the Conversation model existed has a chat_messages
table with no conversation_id column. This module detects that one-time
gap and fixes it safely, without losing any existing chat history:

  1. Add the missing `conversation_id` column (via raw ALTER TABLE).
  2. Give every user who already had messages a single "General" conversation
     and attach their old, otherwise-orphaned messages to it, so nothing they
     already said disappears from the new history sidebar.

On a brand-new install this does nothing - db.create_all() already built the
correct schema from the model definitions, so both checks below are no-ops.
"""

from sqlalchemy import inspect, text

from extensions import db


def migrate_legacy_chat_messages():
    inspector = inspect(db.engine)
    if "chat_messages" not in inspector.get_table_names():
        return  # brand new database - create_all() already built the right schema

    existing_columns = {c["name"] for c in inspector.get_columns("chat_messages")}
    if "conversation_id" in existing_columns:
        return  # already migrated (or never needed to be)

    with db.engine.begin() as conn:
        conn.execute(text("ALTER TABLE chat_messages ADD COLUMN conversation_id INTEGER"))

    # Local import: models.py doesn't import this module, so this only avoids
    # a needless import at module load time, not an actual circular import.
    from models import ChatMessage, Conversation, User

    for user in User.query.all():
        orphaned = ChatMessage.query.filter_by(user_id=user.id, conversation_id=None).all()
        if not orphaned:
            continue
        convo = Conversation(user_id=user.id, title="General")
        db.session.add(convo)
        db.session.flush()  # assign convo.id without a full commit yet
        for msg in orphaned:
            msg.conversation_id = convo.id

    db.session.commit()
