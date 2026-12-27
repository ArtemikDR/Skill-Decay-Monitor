"""Подписываем только реально найденные навыки, а не произвольный текст клиента."""
from flask import current_app
from itsdangerous import URLSafeTimedSerializer, BadData


def serializer():
    return URLSafeTimedSerializer(current_app.secret_key, salt="vekha-watch-v1")


def sign(query, area, skill):
    return serializer().dumps([query, area, skill])


def verify(token):
    if not isinstance(token, str) or len(token) > 2048:
        return None
    try:
        query, area, skill = serializer().loads(token, max_age=3600)
    except (BadData, ValueError, TypeError):
        return None
    if (not isinstance(query, str) or not 1 <= len(query) <= 120
            or area not in {"113", "1", "2"}
            or not isinstance(skill, str) or not 1 <= len(skill) <= 200):
        return None
    return query, area, skill
