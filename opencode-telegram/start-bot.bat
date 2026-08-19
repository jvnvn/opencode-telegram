@echo off
set TELEGRAM_BOT_TOKEN=8662551272:AAGYW9-GDHo-R7gG-bI3D0vgTcVbMoE0Ov0
cd /d C:\Users\tyron\Videos\opencode-telegram

call .venv\Scripts\activate.bat

echo Starting OpenCode Telegram Bot...
echo.

python bot.py

echo.
echo ================================
echo Bot stopped or crashed.
echo ================================
pause