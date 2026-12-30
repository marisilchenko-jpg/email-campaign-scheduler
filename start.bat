@echo off
cd /d "%~dp0"
if not exist .venv\Scripts\python.exe py -3 -m venv .venv
call .venv\Scripts\activate.bat
python -m pip install -r requirements.txt
if errorlevel 1 goto end
if not exist .env python setup_env.py
if not exist .env goto end
python -c "import engine; engine.migrate()"
if errorlevel 1 goto end
start "Mailplan worker" .venv\Scripts\python.exe engine.py
echo Open http://localhost:8080
python app.py
:end
pause
