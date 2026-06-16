from aiogram.types import KeyboardButton, ReplyKeyboardMarkup

HELP_BUTTON = "Help"
FEEDBACK_BUTTON = "Feedback"
CANCEL_BUTTON = "Cancel"


def main_menu_keyboard() -> ReplyKeyboardMarkup:
    return ReplyKeyboardMarkup(
        keyboard=[
            [KeyboardButton(text=HELP_BUTTON), KeyboardButton(text=FEEDBACK_BUTTON)],
        ],
        resize_keyboard=True,
        input_field_placeholder="Send a video link or choose an option",
    )


def feedback_keyboard() -> ReplyKeyboardMarkup:
    return ReplyKeyboardMarkup(
        keyboard=[[KeyboardButton(text=CANCEL_BUTTON)]],
        resize_keyboard=True,
        input_field_placeholder="Describe the problem",
    )
