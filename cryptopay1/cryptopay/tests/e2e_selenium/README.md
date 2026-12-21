# Selenium-тесты CryptoPay

Программа на Selenium сама открывает CryptoPay в Chrome на странице `/docs` и по очереди проходит тест-кейсы TC-01…TC-16 из `docs/testing/test-cases.md`. Порядок такой же, как на sequence-диаграмме: оплата, повтор, отказы, статус, возвраты. Тест-стратегия описана в `docs/testing/test-strategy.md`.

| Файл | Что внутри |
|---|---|
| `test_payment_flow_ui.py` | Тест-кейсы, по одному тесту на кейс: `test_tc05_successful_payment` и т. д. |
| `swagger_page.py` | Page Object: как найти кнопки и поля в интерфейсе и выполнить запрос |
| `conftest.py` | Запуск сервиса и браузера, скриншот после каждого теста |

## Запуск

Нужны Python 3.10+ и Google Chrome. Драйвер для Chrome Selenium скачает сам.

**Windows:** дважды кликнуть `scripts\run_selenium_tests.bat`.

**Любая система:**

```bash
pip install -r requirements.txt -r requirements-selenium.txt
pytest tests/e2e_selenium -v
```

Тесты сами поднимают CryptoPay на свободном порту (кошелёк и база в памяти) и выключают его в конце. Откроется окно Chrome, и будет видно, как программа нажимает кнопки.

Результат по каждому кейсу печатается в консоли (`PASSED` / `FAILED`). Скриншоты и лог сервера сохраняются в `tests/e2e_selenium/artifacts/`.

## Настройки

| Переменная | Что делает |
|---|---|
| `CRYPTOPAY_UI_DELAY=1` | пауза 1 секунда после каждого запроса, удобно для показа |
| `CRYPTOPAY_HEADLESS=1` | Chrome без окна |
| `CRYPTOPAY_BASE_URL=https://...` | проверить уже запущенный сервис, например Codespaces с настоящим Bitcoin Core |
| `CRYPTOPAY_API_KEY=...` | API-ключ этого сервиса (по умолчанию `selenium-key`) |

Пример для Codespaces (ключ печатает `scripts/codespace_start.sh`):

```bash
CRYPTOPAY_BASE_URL=https://<имя>-8000.app.github.dev CRYPTOPAY_API_KEY=<ключ> pytest tests/e2e_selenium -v
```
