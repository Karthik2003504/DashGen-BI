import json
import os
import uuid
from datetime import datetime

from flask import (
    Blueprint,
    abort,
    current_app,
    flash,
    jsonify,
    redirect,
    render_template,
    request,
    send_file,
    session,
    url_for,
)
from werkzeug.utils import secure_filename

from ai_providers import PROVIDER_LABELS, get_ai_reply, has_active_key
from auth_utils import get_current_user, login_required, profile_required
from dashboard_engine import build_auto_dashboard, build_text_summary, read_dataframe
from extensions import db
from models import ChatMessage, Conversation
from powerbi_export import build_powerbi_workbook
from security import decrypt_text, encrypt_text, validate_csrf

main_bp = Blueprint("main", __name__)

TABULAR_EXTS = {"csv", "xlsx"}
TEXT_EXTS = {"txt"}

MAX_SIDEBAR_CONVERSATIONS = 50
TITLE_MAX_LEN = 60


def _ext(filename):
    return filename.rsplit(".", 1)[-1].lower() if "." in filename else ""


def _first_name(user):
    if user.full_name and user.full_name.strip():
        return user.full_name.strip().split(" ")[0]
    if user.email:
        return user.email.split("@")[0]
    return "there"


def _relative_time(dt):
    """Short, human relative timestamp for the sidebar ('2h ago', 'Aug 10')."""
    seconds = (datetime.utcnow() - dt).total_seconds()
    if seconds < 60:
        return "just now"
    minutes = seconds / 60
    if minutes < 60:
        return f"{int(minutes)}m ago"
    hours = minutes / 60
    if hours < 24:
        return f"{int(hours)}h ago"
    days = hours / 24
    if days < 7:
        return f"{int(days)}d ago"
    return f"{dt.strftime('%b')} {dt.day}"


def _format_timestamp(dt):
    """Full timestamp shown under each message ('Aug 14, 05:32 PM')."""
    return f"{dt.strftime('%b')} {dt.day}, {dt.strftime('%I:%M %p')}"


def _make_conversation_title(message, attachment_name):
    text = (message or "").strip()
    if text.startswith("Please analyze the attached file:") and attachment_name:
        text = attachment_name
    if not text and attachment_name:
        text = attachment_name
    if not text:
        return "New chat"
    return text[: TITLE_MAX_LEN - 1] + "…" if len(text) > TITLE_MAX_LEN else text


def _sidebar_conversations(user, active_id=None):
    convos = (
        Conversation.query.filter_by(user_id=user.id)
        .order_by(Conversation.updated_at.desc())
        .limit(MAX_SIDEBAR_CONVERSATIONS)
        .all()
    )
    return [
        {
            "id": c.id,
            "title": c.title or "New chat",
            "relative_time": _relative_time(c.updated_at),
            "active": c.id == active_id,
        }
        for c in convos
    ]


def _message_payload(m):
    return {
        "id": m.id,
        "role": m.role,
        "content": m.content,
        "dashboard": json.loads(m.dashboard_json) if m.dashboard_json else None,
        "attachment_name": m.attachment_name,
        "timestamp": _format_timestamp(m.created_at),
    }


def _render_workspace(user, active_conversation):
    """Shared renderer for all three workspace entry points below - a brand
    new/blank chat, a specific existing conversation, or the smart /dashboard
    redirect target. `active_conversation` is None for the blank state.
    """
    history = active_conversation.messages if active_conversation else []
    messages_payload = [_message_payload(m) for m in history]
    key_ready = has_active_key(user)
    saved_key = user.has_any_key()

    # A one-time "Welcome back" greeting, set as a session flag right after a
    # successful login/registration (see routes_auth.py) and consumed here so
    # it shows exactly once per login - not saved to the database, so it
    # never clutters the permanent chat history on refresh or on later visits
    # within the same session.
    synthetic_messages = []
    if session.pop("show_welcome", False):
        synthetic_messages.append({
            "id": None, "role": "assistant",
            "content": f"Welcome back, {_first_name(user)}!",
            "dashboard": None, "attachment_name": None, "timestamp": None,
        })
    if not history:
        if key_ready:
            tip = (
                "I'm your Power BI dashboard agent - attach a CSV/Excel file "
                "and I'll build the dashboard automatically, or just tell me "
                "what you need and I'll ask for the data."
            )
        elif saved_key:
            # The trap: a key is saved (shows "Configured" in Settings) but
            # was never selected as the *active* provider, so it's doing
            # nothing - distinct from never having added a key at all.
            tip = (
                "I'm an AI agent for building Power BI dashboards, but none "
                "of your saved API keys is set as the active provider yet - "
                "go to Settings -> API Keys, select one with the radio "
                "button under it, and save to get started."
            )
        else:
            tip = (
                "I'm an AI agent for building Power BI dashboards, but I "
                "need a provider connected to run - go to Settings -> API "
                "Keys, add a key, and set it active to get started."
            )
        synthetic_messages.append({
            "id": None, "role": "assistant",
            "content": tip,
            "dashboard": None, "attachment_name": None, "timestamp": None,
        })
    messages_payload = synthetic_messages + messages_payload

    active_id = active_conversation.id if active_conversation else None
    return render_template(
        "dashboard.html",
        user=user,
        conversations=_sidebar_conversations(user, active_id=active_id),
        active_conversation_id=active_id,
        messages_json=json.dumps(messages_payload),
        active_provider=user.active_provider,
        provider_labels=PROVIDER_LABELS,
        has_active_key=key_ready,
        has_saved_key=saved_key,
    )


@main_bp.route("/dashboard")
@login_required
@profile_required
def dashboard():
    user = get_current_user()
    latest = (
        Conversation.query.filter_by(user_id=user.id)
        .order_by(Conversation.updated_at.desc())
        .first()
    )
    if latest:
        return redirect(url_for("main.dashboard_conversation", conversation_id=latest.id))
    return _render_workspace(user, None)


@main_bp.route("/dashboard/new")
@login_required
@profile_required
def dashboard_new():
    """The "+ New chat" target - always a blank slate, even if the user has
    other conversations. No row is created yet; api_chat() creates one lazily
    on the first message, so clicking this and changing your mind leaves
    nothing behind in the history sidebar.
    """
    return _render_workspace(get_current_user(), None)


@main_bp.route("/dashboard/<int:conversation_id>")
@login_required
@profile_required
def dashboard_conversation(conversation_id):
    user = get_current_user()
    convo = Conversation.query.get_or_404(conversation_id)
    if convo.user_id != user.id:
        abort(404)
    return _render_workspace(user, convo)


@main_bp.route("/api/chat", methods=["POST"])
@login_required
@profile_required
def api_chat():
    user = get_current_user()

    token = request.form.get("csrf_token") or request.headers.get("X-CSRFToken")
    if not validate_csrf(token):
        return jsonify({"error": "Your session expired. Please refresh the page."}), 400

    # AI-first gate: this app doesn't have a "local/offline" mode - the agent
    # needs a connected provider to do anything, whether that's chatting or
    # building a dashboard. Checked before anything else so an unconfigured
    # account can't trigger any processing (no file read, no dashboard
    # built, no row saved).
    if not has_active_key(user):
        if user.has_any_key():
            # The trap: a key is saved somewhere but was never marked as the
            # *active* provider (a separate radio-button + save step), so
            # nothing runs - telling them to "add a key" here would be wrong,
            # since they already did.
            error = (
                "You've saved an API key, but none of them is set as the "
                "active provider. Go to Settings -> API Keys, select one "
                "with the radio button under it, and save."
            )
        else:
            error = (
                "Your dashboard agent needs a connected AI provider to run. "
                "Go to Settings -> API Keys, add a key for Claude, Gemini, "
                "or Groq, and set it active - then chat and dashboard "
                "generation will both work."
            )
        return jsonify({"error": error}), 400

    message = (request.form.get("message") or "").strip()
    file = request.files.get("file")
    conversation_id_raw = (request.form.get("conversation_id") or "").strip()

    # Resolve (or lazily create) the conversation this message belongs to.
    is_new_conversation = False
    if conversation_id_raw:
        try:
            convo = Conversation.query.get(int(conversation_id_raw))
        except ValueError:
            convo = None
        if not convo or convo.user_id != user.id:
            return jsonify({"error": "That conversation no longer exists."}), 404
    else:
        convo = Conversation(user_id=user.id, title="New chat")
        db.session.add(convo)
        db.session.flush()  # assigns convo.id for use below, before the final commit
        is_new_conversation = True

    dashboard_data = None
    data_context = None
    attachment_name = None

    if file and file.filename:
        filename = secure_filename(file.filename)
        ext = _ext(filename)
        attachment_name = filename

        upload_dir = os.path.join(current_app.config["UPLOAD_FOLDER"], str(user.id))
        os.makedirs(upload_dir, exist_ok=True)
        stored_name = f"{uuid.uuid4().hex}_{filename}"
        filepath = os.path.join(upload_dir, stored_name)
        file.save(filepath)

        try:
            if ext in TABULAR_EXTS:
                df = read_dataframe(filepath, ext)
                dashboard_data = build_auto_dashboard(df)
                data_context = build_text_summary(df)
            elif ext in TEXT_EXTS:
                with open(filepath, "r", errors="ignore") as fh:
                    data_context = fh.read(3500)
            else:
                data_context = (
                    f"(User attached a file named '{filename}'. Preview isn't "
                    "available for this file type - CSV and XLSX get full "
                    "auto-dashboards.)"
                )
        except Exception as exc:  # malformed upload, wrong format, etc.
            dashboard_data = {"error": f"Couldn't read '{filename}': {exc}"}

    if not message and attachment_name:
        message = f"Please analyze the attached file: {attachment_name}"

    if not message and not attachment_name:
        return jsonify({"error": "Please type a message or attach a file."}), 400

    if convo.title == "New chat":
        convo.title = _make_conversation_title(message, attachment_name)
    convo.updated_at = datetime.utcnow()

    user_msg = ChatMessage(
        user_id=user.id,
        conversation_id=convo.id,
        role="user",
        content=message,
        attachment_name=attachment_name,
        dashboard_json=json.dumps(dashboard_data) if dashboard_data else None,
    )
    db.session.add(user_msg)
    db.session.commit()

    # Pull a little conversation history for context (excluding the message we just saved)
    recent = (
        ChatMessage.query.filter_by(conversation_id=convo.id)
        .order_by(ChatMessage.created_at.desc())
        .limit(10)
        .all()
    )
    history = [{"role": m.role, "content": m.content} for m in reversed(recent[1:])]

    reply_text = get_ai_reply(user, message, history=history, data_context=data_context)

    assistant_msg = ChatMessage(
        user_id=user.id, conversation_id=convo.id, role="assistant", content=reply_text
    )
    db.session.add(assistant_msg)
    db.session.commit()

    return jsonify(
        {
            "id": user_msg.id,
            "reply": reply_text,
            "dashboard": dashboard_data,
            "attachment_name": attachment_name,
            "timestamp": _format_timestamp(assistant_msg.created_at),
            "conversation_id": convo.id,
            "conversation_title": convo.title,
            "is_new_conversation": is_new_conversation,
        }
    )


@main_bp.route("/api/conversations/<int:conversation_id>/delete", methods=["POST"])
@login_required
@profile_required
def delete_conversation(conversation_id):
    user = get_current_user()
    convo = Conversation.query.get_or_404(conversation_id)
    if convo.user_id != user.id:
        abort(404)

    if not validate_csrf(request.form.get("csrf_token") or request.headers.get("X-CSRFToken")):
        return jsonify({"error": "Your session expired. Please refresh the page."}), 400

    db.session.delete(convo)  # cascades to its messages (see Conversation.messages)
    db.session.commit()

    next_convo = (
        Conversation.query.filter_by(user_id=user.id)
        .order_by(Conversation.updated_at.desc())
        .first()
    )
    return jsonify({"deleted": True, "next_url": url_for(
        "main.dashboard_conversation", conversation_id=next_convo.id
    ) if next_convo else url_for("main.dashboard_new")})


@main_bp.route("/api/dashboard/<int:message_id>/export.xlsx")
@login_required
@profile_required
def export_dashboard_xlsx(message_id):
    """Download a message's auto-generated dashboard as a Power BI-ready
    Excel workbook. Every sheet is a real Excel Table, which Power BI
    Desktop's "Get Data -> Excel Workbook" imports cleanly in one click -
    see powerbi_export.py for why this is a .xlsx and not a .pbix.
    """
    user = get_current_user()

    # Same AI-first gate as /api/chat - Power BI export requires a connected
    # provider right now, not just at the time the dashboard was generated.
    if not has_active_key(user):
        flash("Add an API key in Settings -> API Keys to enable Power BI export.", "error")
        return redirect(url_for("main.api_keys"))

    message = ChatMessage.query.get_or_404(message_id)

    # Ownership check: a message id is just a sequential integer, so without
    # this, one user could download another user's exported data by guessing ids.
    if message.user_id != user.id:
        abort(404)

    if not message.dashboard_json:
        abort(404)

    dashboard_data = json.loads(message.dashboard_json)
    if dashboard_data.get("error"):
        abort(404)

    buf = build_powerbi_workbook(dashboard_data)

    base = os.path.splitext(message.attachment_name or "dashgen-bi-report")[0]
    safe_base = secure_filename(base) or "dashgen-bi-report"
    download_name = f"{safe_base}-powerbi.xlsx"

    return send_file(
        buf,
        as_attachment=True,
        download_name=download_name,
        mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    )


@main_bp.route("/settings")
@login_required
@profile_required
def settings():
    return render_template("settings.html", user=get_current_user())


@main_bp.route("/settings/api-keys", methods=["GET", "POST"])
@login_required
@profile_required
def api_keys():
    user = get_current_user()

    if request.method == "POST":
        if not validate_csrf(request.form.get("csrf_token")):
            flash("Your session expired. Please try again.", "error")
            return redirect(url_for("main.api_keys"))

        for provider in ("claude", "gemini", "groq"):
            new_key = (request.form.get(f"{provider}_api_key") or "").strip()
            remove = request.form.get(f"remove_{provider}") == "on"
            field = f"{provider}_api_key_enc"

            if remove:
                setattr(user, field, None)
                if user.active_provider == provider:
                    user.active_provider = None
            elif new_key:
                setattr(user, field, encrypt_text(new_key))

        chosen = request.form.get("active_provider", "")
        if chosen in ("claude", "gemini", "groq") and getattr(user, f"{chosen}_api_key_enc"):
            user.active_provider = chosen
        elif chosen == "":
            user.active_provider = None

        db.session.commit()
        flash("API key settings saved.", "success")
        return redirect(url_for("main.api_keys"))

    # Decrypt each saved key so the page can show its real value (behind a
    # "Show/Hide" toggle, masked by default) rather than leaving the field
    # blank. Nothing here is sent anywhere except back to the same signed-in
    # user's own browser.
    revealed_keys = {
        provider: decrypt_text(getattr(user, f"{provider}_api_key_enc", None))
        for provider in ("claude", "gemini", "groq")
    }

    return render_template("api_keys.html", user=user, revealed_keys=revealed_keys)
