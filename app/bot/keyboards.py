from aiogram.types import KeyboardButton, ReplyKeyboardMarkup

HELP_BUTTON = "Help"
FEEDBACK_BUTTON = "Feedback"
CANCEL_BUTTON = "Cancel"
ADMIN_REPORT_BUTTON = "📊 Report"
ADMIN_USAGE_BUTTON = "👥 Users"
ADMIN_PROBLEMS_BUTTON = "⚠️ Problems"
ADMIN_FAILURES_BUTTON = "🧯 Failures"
ADMIN_DOMAINS_BUTTON = "🌐 Platforms"
ADMIN_JOBS_BUTTON = "📋 Jobs"


def main_menu_keyboard() -> ReplyKeyboardMarkup:
    return ReplyKeyboardMarkup(
        keyboard=[
            [KeyboardButton(text=HELP_BUTTON), KeyboardButton(text=FEEDBACK_BUTTON)],
        ],
        resize_keyboard=True,
        input_field_placeholder="Send a video link or choose an option",
    )


def admin_menu_keyboard() -> ReplyKeyboardMarkup:
    return ReplyKeyboardMarkup(
        keyboard=[
            [KeyboardButton(text=ADMIN_REPORT_BUTTON), KeyboardButton(text=ADMIN_USAGE_BUTTON)],
            [KeyboardButton(text=ADMIN_PROBLEMS_BUTTON), KeyboardButton(text=ADMIN_FAILURES_BUTTON)],
            [KeyboardButton(text=ADMIN_DOMAINS_BUTTON), KeyboardButton(text=ADMIN_JOBS_BUTTON)],
            [KeyboardButton(text=HELP_BUTTON), KeyboardButton(text=FEEDBACK_BUTTON)],
        ],
        resize_keyboard=True,
        input_field_placeholder="Choose an admin report or send a media link",
    )


def menu_keyboard(is_admin: bool = False) -> ReplyKeyboardMarkup:
    return admin_menu_keyboard() if is_admin else main_menu_keyboard()


def feedback_keyboard() -> ReplyKeyboardMarkup:
    return ReplyKeyboardMarkup(
        keyboard=[[KeyboardButton(text=CANCEL_BUTTON)]],
        resize_keyboard=True,
        input_field_placeholder="Describe the problem",
    )
