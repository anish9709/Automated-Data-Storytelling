@echo off
cd /d "%~dp0"
if not exist app.py (
  echo app.py not found. Keep run.bat in the same folder as app.py.
  goto end
)
set PY=python
%PY% --version >nul 2>&1 || set PY=py
%PY% --version >nul 2>&1 || (
  echo Python was not found. Install it from python.org and tick "Add python.exe to PATH", then run this again.
  goto end
)
if not exist .env (
  copy .env.example .env >nul
  echo A settings file was created. Notepad will open: paste your API key after OPENAI_API_KEY= then save and close it.
  notepad .env
)
if not exist "%USERPROFILE%\.streamlit\credentials.toml" (
  mkdir "%USERPROFILE%\.streamlit" 2>nul
  >"%USERPROFILE%\.streamlit\credentials.toml" echo [general]
  >>"%USERPROFILE%\.streamlit\credentials.toml" echo email = ""
)
echo Installing what the app needs (the first time takes a few minutes)...
%PY% -m pip install -r requirements.txt || goto end
echo.
echo Starting the app. Your browser will open. Keep this window open; close it to stop the app.
%PY% -m streamlit run app.py
:end
pause
