# ReserveWatch: серверна частина

REST API та база даних програмної системи для моніторингу резервних систем живлення.

## Запуск у Docker

1. Скопіюйте `.env.example` у `.env`, задайте `POSTGRES_PASSWORD` і `SECRET_KEY` (не менше 32 символів).
2. Запустіть контейнери: `docker compose up --build`. Міграції виконуються автоматично.
3. Відкрийте інтерактивну специфікацію: <http://localhost:8000/docs>.

## Запуск без контейнера API

Потрібні Python 3.12 або новіший і PostgreSQL із підтримкою ICU.

```
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements-dev.txt
alembic upgrade head
uvicorn app.main:app --reload
```

## Тести

Тести очищують таблиці, тому для них потрібна окрема база даних.

```
docker compose exec db createdb -U reservewatch reservewatch_test
$env:TEST_DATABASE_URL = "postgresql+psycopg://reservewatch:<пароль>@localhost:5432/reservewatch_test"
pytest -v
```

## Структура

| Каталог | Призначення |
| --- | --- |
| `app/models` | моделі ORM, які описують таблиці |
| `app/schemas` | перевірка запитів і структура відповідей |
| `app/services` | функції роботи з базою даних |
| `app/routers` | маршрути REST API |
| `migrations` | міграції Alembic |
| `tests` | тести API на базі PostgreSQL |
