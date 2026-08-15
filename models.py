from datetime import datetime

from extensions import db


class User(db.Model):
    __tablename__ = "users"

    id = db.Column(db.Integer, primary_key=True)

    # --- Login credentials ---
    email = db.Column(db.String(255), unique=True, nullable=False, index=True)
    password_hash = db.Column(db.String(255), nullable=False)

    # --- Profile info (collected right after first login) ---
    full_name = db.Column(db.String(150))
    age = db.Column(db.Integer)
    company_name = db.Column(db.String(200))
    profile_completed = db.Column(db.Boolean, default=False, nullable=False)

    # --- AI provider API keys (stored encrypted, never in plain text) ---
    claude_api_key_enc = db.Column(db.Text)
    gemini_api_key_enc = db.Column(db.Text)
    groq_api_key_enc = db.Column(db.Text)
    active_provider = db.Column(db.String(20))  # "claude" | "gemini" | "groq" | None

    created_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)

    messages = db.relationship(
        "ChatMessage", backref="user", lazy=True, cascade="all, delete-orphan"
    )
    conversations = db.relationship(
        "Conversation", backref="user", lazy=True, cascade="all, delete-orphan"
    )

    def has_key(self, provider):
        """True if an encrypted API key is stored for this provider."""
        return bool(getattr(self, f"{provider}_api_key_enc", None))

    def has_any_key(self):
        """True if at least one provider has a saved key, active or not.

        Used to tell "you haven't added a key at all" apart from "you added
        one but never marked it active" - the second is an easy trap since
        a saved key alone does nothing until it's selected as active.
        """
        return any(self.has_key(p) for p in ("claude", "gemini", "groq"))

    def __repr__(self):
        return f"<User {self.email}>"


class Conversation(db.Model):
    """A single chat thread. A user can have many - this is what powers the
    chat history sidebar and the "New chat" button. Created lazily: clicking
    "New chat" does not insert a row until the first message is actually sent,
    so an unused click never leaves a stray empty conversation behind.
    """

    __tablename__ = "conversations"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False, index=True)

    title = db.Column(db.String(200), default="New chat", nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)
    updated_at = db.Column(
        db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False, index=True
    )

    messages = db.relationship(
        "ChatMessage",
        backref="conversation",
        lazy=True,
        cascade="all, delete-orphan",
        order_by="ChatMessage.created_at",
    )

    def __repr__(self):
        return f"<Conversation {self.id} {self.title!r} user={self.user_id}>"


class ChatMessage(db.Model):
    __tablename__ = "chat_messages"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False, index=True)
    conversation_id = db.Column(
        db.Integer, db.ForeignKey("conversations.id"), nullable=True, index=True
    )

    role = db.Column(db.String(20), nullable=False)  # "user" | "assistant"
    content = db.Column(db.Text)
    dashboard_json = db.Column(db.Text)  # serialized auto-generated dashboard, if any
    attachment_name = db.Column(db.String(255))

    created_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False, index=True)

    def __repr__(self):
        return f"<ChatMessage {self.role} user={self.user_id} conversation={self.conversation_id}>"
