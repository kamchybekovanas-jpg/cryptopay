@echo off
rem Selenium-тесты CryptoPay (Windows). Нужны Python 3.10+ и Google Chrome.
chcp 65001 >nul
cd /d "%~dp0.."
python -m pip install -q -r requirements.txt -r requirements-selenium.txt
set CRYPTOPAY_UI_DELAY=1
python -m pytest tests/e2e_selenium -v
pause
