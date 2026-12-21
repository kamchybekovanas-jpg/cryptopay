"""Selenium: сквозная проверка CryptoPay через веб-интерфейс Swagger UI (/docs).

Каждый тест — один тест-кейс из docs/testing/test-cases.md (номер TC в имени).
Тесты идут по порядку sequence-диаграммы docs/diagrams/2-sequence.mmd:
мерчант отправляет запрос → проверка ключа и данных → поиск по order_id →
проверка клиента и кошелька → баланс → списание → ответ; затем возвраты
по диаграмме состояний 4-state.mmd.

Тесты выполняются по порядку и передают друг другу данные через STATE
(id платежа), как шаги одного сценария.
"""
from __future__ import annotations

import uuid

import pytest

pytest.importorskip("selenium")

RUN = uuid.uuid4().hex[:6]  # уникальные клиенты и заказы на каждый запуск
ALICE = f"alice_{RUN}"
BOB = f"bob_{RUN}"
ORDER = f"ui-{RUN}-1001"
STATE: dict = {}

PAYMENTS = "/api/v1/payments"
PAYMENT = "/api/v1/payments/{payment_id}"
REFUNDS = "/api/v1/payments/{payment_id}/refunds"


def _payment_id() -> str:
    if "payment_id" not in STATE:
        pytest.skip("Нет платежа из TC-05: сначала должен пройти успешный платёж")
    return STATE["payment_id"]


# --- Открытие сервиса и доступ ---

def test_tc01_swagger_opens(swagger):
    """TC-01. Веб-интерфейс сервиса открывается и показывает методы оплаты и возврата."""
    assert "CryptoPay" in swagger.title
    paths = swagger.operation_paths()
    for path in (PAYMENTS, PAYMENT, REFUNDS, "/api/v1/health"):
        assert path in paths


def test_tc02_health(swagger):
    """TC-02. Сервис и кошелёк работают: /health отвечает 200 и status=ok."""
    r = swagger.call("GET", "/api/v1/health")
    assert r.status == 200
    assert r["status"] == "ok"


def test_tc03_payment_without_api_key_is_rejected(swagger):
    """TC-03 (шаг 2 диаграммы). Запрос без X-API-Key отклоняется с кодом 401."""
    r = swagger.call("POST", PAYMENTS, body={"order_id": f"{ORDER}-noauth", "client_id": ALICE, "amount": "0.001"})
    assert r.status == 401
    assert r["detail"]["code"] == "UNAUTHORIZED"


def test_tc04_authorize_and_create_client(swagger, api_key):
    """TC-04. После Authorize создаётся кошелёк клиента с балансом 1 BTC (демо-метод)."""
    swagger.authorize(api_key)
    r = swagger.call("POST", "/api/v1/demo/clients", body={"client_id": ALICE, "fund_btc": "1"})
    assert r.status == 200
    assert r["client_id"] == ALICE


# --- Оплата: основной путь sequence-диаграммы ---

def test_tc05_successful_payment(swagger):
    """TC-05 (шаги 1–20). Успешное списание: 201, SUCCEEDED, txid и все статусы по порядку."""
    r = swagger.call("POST", PAYMENTS, body={
        "order_id": ORDER, "client_id": ALICE, "amount": "0.0015", "description": "Selenium TC-05",
    })
    assert r.status == 201
    assert r["status"] == "SUCCEEDED"
    assert r["message"] == "Деньги успешно списаны"
    assert r["amount_sat"] == 150_000
    assert r["txid"]
    assert [h["status"] for h in r["history"]] == [
        "CREATED", "CLIENT_FOUND", "CLIENT_VERIFIED", "FUNDS_CONFIRMED", "PROCESSING", "SUCCEEDED",
    ]
    STATE["payment_id"] = r["id"]


def test_tc06_repeat_order_does_not_charge_twice(swagger):
    """TC-06 (ветка alt, шаги 4–5). Повтор того же order_id: 200, тот же платёж, деньги не списаны второй раз."""
    r = swagger.call("POST", PAYMENTS, body={"order_id": ORDER, "client_id": ALICE, "amount": "0.0015"})
    assert r.status == 200
    assert r["id"] == _payment_id()
    assert r["status"] == "SUCCEEDED"


def test_tc07_same_order_other_amount_conflict(swagger):
    """TC-07. Тот же order_id с другой суммой: 409 IDEMPOTENCY_CONFLICT."""
    _payment_id()
    r = swagger.call("POST", PAYMENTS, body={"order_id": ORDER, "client_id": ALICE, "amount": "0.002"})
    assert r.status == 409
    assert r["error"]["code"] == "IDEMPOTENCY_CONFLICT"


# --- Оплата: отказы (примечание на диаграмме) ---

def test_tc08_unknown_client(swagger):
    """TC-08 (шаги 7–8). Клиента нет в кошельке: FAILED, причина CLIENT_NOT_FOUND."""
    r = swagger.call("POST", PAYMENTS, body={"order_id": f"{ORDER}-ghost", "client_id": f"ghost_{RUN}", "amount": "0.001"})
    assert r.status == 201
    assert r["status"] == "FAILED"
    assert r["failure_reason"] == "CLIENT_NOT_FOUND"
    assert r["message"] == "Оплата не прошла: клиент не найден в кошельке"


def test_tc09_insufficient_funds(swagger):
    """TC-09 (шаги 13–14). Денег не хватает: FAILED, причина INSUFFICIENT_FUNDS."""
    created = swagger.call("POST", "/api/v1/demo/clients", body={"client_id": BOB, "fund_btc": "0.001"})
    assert created.status == 200
    r = swagger.call("POST", PAYMENTS, body={"order_id": f"{ORDER}-bob", "client_id": BOB, "amount": "0.01"})
    assert r.status == 201
    assert r["status"] == "FAILED"
    assert r["failure_reason"] == "INSUFFICIENT_FUNDS"
    assert r["message"] == "Оплата не прошла: недостаточно средств"


@pytest.mark.parametrize("amount", ["-1", "0", "0.000000001"])
def test_tc10_invalid_amount_rejected(swagger, amount):
    """TC-10 (шаг 2). Неверная сумма (отрицательная, ноль, больше 8 знаков): 422, платёж не создаётся."""
    r = swagger.call("POST", PAYMENTS, body={"order_id": f"{ORDER}-bad", "client_id": ALICE, "amount": amount})
    assert r.status == 422


# --- Статус платежа ---

def test_tc11_get_payment_status(swagger):
    """TC-11. Статус платежа по id: 200, тот же платёж в статусе SUCCEEDED."""
    payment_id = _payment_id()
    r = swagger.call("GET", PAYMENT, params={"payment_id": payment_id})
    assert r.status == 200
    assert r["id"] == payment_id
    assert r["status"] == "SUCCEEDED"


def test_tc12_unknown_payment_not_found(swagger):
    """TC-12. Несуществующий платёж: 404 PAYMENT_NOT_FOUND."""
    r = swagger.call("GET", PAYMENT, params={"payment_id": f"pay_missing_{RUN}"})
    assert r.status == 404
    assert r["error"]["code"] == "PAYMENT_NOT_FOUND"


# --- Возвраты (диаграмма состояний) ---

def test_tc13_refund_before_confirmation_rejected(swagger):
    """TC-13. Возврат до подтверждения транзакции в блоке: 422 NOT_CONFIRMED."""
    r = swagger.call("POST", REFUNDS, params={"payment_id": _payment_id()}, body={"amount": "0.0005"})
    assert r.status == 422
    assert r["error"]["code"] == "NOT_CONFIRMED"


def test_tc14_partial_refund(swagger):
    """TC-14. После подтверждения частичный возврат 0.0005 BTC: COMPLETED, платёж PARTIALLY_REFUNDED."""
    payment_id = _payment_id()
    mined = swagger.call("POST", "/api/v1/demo/mine", body={"blocks": 1})
    assert mined.status == 200
    r = swagger.call("POST", REFUNDS, params={"payment_id": payment_id},
                     body={"amount": "0.0005", "reason": "Selenium TC-14"})
    assert r.status == 201
    assert r["status"] == "COMPLETED"
    status = swagger.call("GET", PAYMENT, params={"payment_id": payment_id})
    assert status["status"] == "PARTIALLY_REFUNDED"


def test_tc15_refund_more_than_left_rejected(swagger):
    """TC-15. Возврат больше остатка: 422 AMOUNT_EXCEEDS_REFUNDABLE."""
    r = swagger.call("POST", REFUNDS, params={"payment_id": _payment_id()}, body={"amount": "0.01"})
    assert r.status == 422
    assert r["error"]["code"] == "AMOUNT_EXCEEDS_REFUNDABLE"


def test_tc16_full_refund_of_remainder(swagger):
    """TC-16. Возврат без суммы возвращает весь остаток: платёж REFUNDED, вернуть больше нечего."""
    payment_id = _payment_id()
    r = swagger.call("POST", REFUNDS, params={"payment_id": payment_id}, body={})
    assert r.status == 201
    assert r["status"] == "COMPLETED"
    status = swagger.call("GET", PAYMENT, params={"payment_id": payment_id})
    assert status["status"] == "REFUNDED"
    assert status["refunded_amount"] == status["amount"]
