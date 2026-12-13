"""Контракт API создания заказа, подтверждённый менеджером.

Все ожидаемые статусы, пути, имена полей и точные тексты ошибок собраны
в одном месте: тесты не хардкодят «магические» строки, а контракт меняется
здесь. Тексты намеренно сравниваются с ответом полностью, а не по
подстроке — иначе ошибку можно подменить похожим сообщением.

Единственный источник текстов — `app.messages`: контракт лишь даёт им имена
`DETAIL_*` для тестов. Так формулировки в сервисе и проверках не расходятся.

Порядок проверок в сервисе зафиксирован и покрыт тестами:
пользователь → товары → средства → остатки. При одновременном отсутствии
пользователя и товара возвращается 404 про пользователя; при одновременной
нехватке денег и остатка — 409 про средства.
"""

from app.messages import (
    DATA_CONFLICT,
    INTERNAL_ERROR,
    INSUFFICIENT_FUNDS,
    INSUFFICIENT_STOCK,
    ITEM_QUANTITY_LIMIT_PREFIX,
    ORDER_TOTAL_TOO_LARGE,
    PRODUCTS_NOT_FOUND_PREFIX,
    PRODUCTS_NOT_FOUND_TEMPLATE,
    SERVICE_UNAVAILABLE,
    USER_NOT_FOUND_TEMPLATE,
)

# --- Маршруты ---
ORDERS_PATH = "/orders"
HEALTH_PATH = "/health"

# --- Успешные ответы ---
STATUS_OK = 200
STATUS_CREATED = 201
ORDER_STATUS_CREATED = "created"

# Обязательный набор полей тела ответа 201 Created.
SUCCESS_RESPONSE_KEYS = frozenset({"order_id", "user_id", "total_price", "status"})

# Тело ответа проверки живости.
HEALTH_RESPONSE = {"status": "ok"}

# --- Ошибки: статусы ---
STATUS_VALIDATION_ERROR = 422
STATUS_NOT_FOUND = 404
STATUS_CONFLICT = 409
STATUS_INTERNAL_ERROR = 500
STATUS_SERVICE_UNAVAILABLE = 503

# --- Ошибки: точные тексты `detail` ---
DETAIL_USER_NOT_FOUND_TEMPLATE = USER_NOT_FOUND_TEMPLATE
DETAIL_PRODUCTS_NOT_FOUND_PREFIX = PRODUCTS_NOT_FOUND_PREFIX
DETAIL_PRODUCTS_NOT_FOUND_TEMPLATE = PRODUCTS_NOT_FOUND_TEMPLATE
DETAIL_INSUFFICIENT_FUNDS = INSUFFICIENT_FUNDS
DETAIL_INSUFFICIENT_STOCK = INSUFFICIENT_STOCK
DETAIL_DATA_CONFLICT = DATA_CONFLICT
DETAIL_INTERNAL_ERROR = INTERNAL_ERROR
DETAIL_SERVICE_UNAVAILABLE = SERVICE_UNAVAILABLE
DETAIL_ORDER_TOTAL_TOO_LARGE = ORDER_TOTAL_TOO_LARGE
DETAIL_ITEM_QUANTITY_LIMIT_PREFIX = ITEM_QUANTITY_LIMIT_PREFIX

# --- Имена таблиц БД, состояние которых проверяется в тестах ---
TABLE_USERS = "users"
TABLE_PRODUCTS = "products"
TABLE_ORDERS = "orders"
TABLE_ORDER_ITEMS = "order_items"
