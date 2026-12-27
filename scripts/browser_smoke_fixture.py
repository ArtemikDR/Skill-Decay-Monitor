"""Локальный проверочный сервер: все объявления искусственные; никакого сетевого API."""
from dashboard.app import app, client
from waitress import serve


def search(query, area):
    return {"found": 4, "items": [
        {"id":str(i),"name":query,"area":{"name":"Москва"},"employer":{"name":"Тест"},
         "snippet":{"requirement":"Python SQL PostgreSQL"},
         "key_skills":[{"name":"Python"},{"name":"SQL"}],
         "salary_range":{"from":100000+i*10000,"to":120000+i*10000,"currency":"RUR","gross":False,
                         "mode":{"id":"MONTH"}},
         "salary":{"from":100000+i*10000,"to":120000+i*10000,"currency":"RUR","gross":False},
         "alternate_url":"https://hh.ru/vacancy/"+str(i)}
        for i in range(1,5)]}


if __name__ == "__main__":
    client.search_vacancies = search
    serve(app, host="127.0.0.1", port=8766)
