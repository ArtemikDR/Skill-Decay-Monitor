"""Запуск недельного тестового отчёта только при явном включении."""
from dashboard.services.weekly import run
from src.parsers.hh_api_client import HHApiClient

if __name__ == "__main__":
    print("Тестовых писем оформлено:", run(HHApiClient()))
