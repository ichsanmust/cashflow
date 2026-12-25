import logging

# httpx mencatat URL lengkap di level INFO, padahal URL Bot API Telegram memuat token bot.
logging.getLogger("httpx").setLevel(logging.WARNING)
