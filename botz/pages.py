"""Quiet copy for the public and help pages. No slogans."""

from __future__ import annotations

HELP = (
    (
        "start",
        "Start",
        (
            "Create an account, pick a paid plan, then sign in. "
            "The first screen is the conversation."
        ),
        (
            "Email and a password of at least eight characters. "
            "Starter, Pro, or Enterprise — there is no unpaid plan. "
            "After you create the account you land in chat.",
        ),
    ),
    (
        "chat",
        "Chat",
        "Type in the field at the bottom. Enter sends. Shift+Enter keeps the line.",
        (
            "Each thread keeps its own messages.",
            "New starts a blank thread. Older threads stay in the list on the left.",
            "The model menu on a thread is for that thread only.",
        ),
    ),
    (
        "voice",
        "Voice",
        "The microphone is optional. If the browser blocks it, type.",
        (
            "Click the mic, speak, click again or wait for the browser to stop.",
            "Spoken replies can be turned on under Settings → Voice.",
            "Voice uses the same monthly message count as typing.",
        ),
    ),
    (
        "history",
        "History",
        "Threads are stored on this account until you archive or delete them.",
        (
            "Open a thread from Conversations or from the list beside chat.",
            "Search looks through message text on this account.",
            "Export downloads a JSON file of threads and messages.",
        ),
    ),
    (
        "plans",
        "Plans",
        "Starter $15, Pro $45, Enterprise $200, billed as a stored plan.",
        (
            "Starter: 40 messages each month.",
            "Pro: 500 messages each month.",
            "Enterprise: no monthly cap.",
            "Payments are recorded on the account. They are not charged in v1.",
        ),
    ),
    (
        "models",
        "Models",
        "Any OpenRouter model id works on a paid plan. Stronger models cost more.",
        (
            "The list under Models is a short catalog. You can add any other id.",
            "A thread remembers the model you last used on it.",
            "Default model under Settings is used for new threads.",
        ),
    ),
    (
        "usage",
        "Usage",
        "Usage counts user messages in the current calendar month, UTC.",
        (
            "Replies do not count.",
            "The Usage pages split counts by thread, model, and type versus voice.",
            "When a cap is near, a notice is stored on the account.",
        ),
    ),
    (
        "billing",
        "Billing",
        "The current plan lives on the account. Invoices are a ledger, not a charge.",
        (
            "Changing plan writes a new invoice row for this month.",
            "Invoice pages list what was recorded.",
            "There is no unpaid tier.",
        ),
    ),
    (
        "account",
        "Account",
        "Email, password, export, and delete are under Account.",
        (
            "Change email with the current password.",
            "A forgotten password issues a reset page. Mail is not sent in v1.",
            "Delete removes this account and its threads from this host.",
        ),
    ),
    (
        "search",
        "Search",
        "Search matches text inside your messages.",
        (
            "From the top field or /search.",
            "Results open the thread that holds the line.",
        ),
    ),
    (
        "notices",
        "Notices",
        "Plan changes, usage warnings, and reset notes land here.",
        (
            "Unread count sits in the sidebar.",
            "Opening a notice marks it read.",
        ),
    ),
    (
        "privacy",
        "Privacy",
        "What this host stores, in short.",
        (
            "Account email, password hash, plan, threads, and messages.",
            "Optional voice never leaves the browser except as text you send.",
            "See the Privacy page for the full note.",
        ),
    ),
)

HELP_BY_SLUG = {item[0]: item for item in HELP}

PRIVACY = (
    "This host stores the email and password hash for each account, "
    "the paid plan on that account, conversation titles, and the messages "
    "in those conversations.",
    "Typed and spoken lines are stored as text. The microphone stays in "
    "the browser; only the transcript is sent.",
    "Replies are requested from the model id on the thread. "
    "Message bodies are sent to that model to produce the next line.",
    "Session cookies are httpOnly. Sign out clears the cookie.",
    "Export downloads your threads. Delete removes the account on this host.",
    "Contact notes are stored until an operator reads them.",
)

TERMS = (
    "Botz is a paid conversation. Plans are Starter $15, Pro $45, and "
    "Enterprise $200 per month. There is no unpaid plan.",
    "Plan limits are enforced. Starter allows 40 user messages a month. "
    "Pro allows 500. Enterprise has no monthly cap.",
    "Payments are recorded on the account in v1 and are not charged.",
    "You are responsible for what you type or speak. Do not use the "
    "service to break the law.",
    "This host may be wiped on a free deploy disk. Keep an export if the "
    "threads matter.",
    "We can close an account that is abusive. You can delete your own.",
)
