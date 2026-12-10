# =============================================================================
# Модуль: main.py
# Назначение: Точка входа в аналитическую платформу Skill Decay Monitor.
#             Организует последовательный пайплайн: загрузка датасета,
#             извлечение технических навыков и расчет метрик устаревания.
# Входные данные: data/Initial data/ai_jobs_salaries_clean.csv (72k+ записей)
# Выходные данные: data/results/skill_decay_results.csv (метрики SGR, DV, DI)
# Зависимости: pandas, SkillExtractor, MetricsCalculator
# Автор: Мешков Артём | Дата: 2026 | Версия: 0.9
# =============================================================================

import pandas as pd
from src.analytics.skill_extractor import SkillExtractor #импорт класса манипуляций с колонками
from src.analytics.metrics_calculator import MetricsCalculator #рассчитывание метрик импорт тоже


def main() -> None:
    print("~" * 60)
    print("SKILL DECAY MONITOR")
    print("~" * 60)
    print("\n Загрузка данных")
    df = pd.read_csv('data/Initial data/ai_jobs_salaries_clean.csv')

    # Конвертация в числовые типы
    df['salary_in_usd'] = pd.to_numeric(df['salary_in_usd'], errors='coerce')
    df['work_year'] = pd.to_numeric(df['work_year'], errors='coerce')

    # Удаляем строки, где зарплата не конвертировалась (битые данные)
    df = df.dropna(subset=['salary_in_usd'])

    print(f"Загружено {len(df)} записей")
    print("\n Извлечение навыков")
    extractor = SkillExtractor() #компилирует выражения(теги) для поиска навыков в будущем
    df = extractor.process_dataframe(df) #меняем датасет и добавл колонку
    total_with_skills = df['extracted_skills'].apply(len).sum() #считаем сколько таких навыков
    print(f"Найдено {total_with_skills} упоминаний навыков")
    print("\n Расчет метрик устаревания")
    calculator = MetricsCalculator(df) #делаем копию по факту
    results = calculator.analyze_all_skills() #фильтрация расчет метрик и тд
    print(f"\nПроанализировано навыков: {len(results)}")
    print("\n Результаты анализа:")
    print("\nТоп-10 навыков по индексу устаревания (чем выше — тем хуже):")
    print(results.head(10).to_string(index=False)) #берем первые 10 самых плохих и убираем мишуру
    print("\n\nТоп-10 растущих навыков:")
    rising = results[results['classification'] == 'RISING'].head(10) #первые 10 с статусом растущие
    if len(rising) > 0:
        print(rising.to_string(index=False))
    else:
        print("Нет растущих навыков в данных")
    results.to_csv('data/results/skill_decay_results.csv', index=False) #сохраняем в виде csv и убираем мишуру также(номера строк)
    print(f"\nРезультаты сохранены в data/results/skill_decay_results.csv")


if __name__ == "__main__":
    try:
        main()
    except FileNotFoundError:
        print("Файл данных не найден. Проверьте наличие CSV и запускайте main.py из корня проекта.")
        raise SystemExit(1)
    except (pd.errors.EmptyDataError, pd.errors.ParserError, UnicodeError):
        print("Не удалось прочитать CSV. Проверьте содержимое и кодировку файла данных.")
        raise SystemExit(1)
    except PermissionError:
        print("Нет доступа к файлу данных. Проверьте права доступа и закройте файл в других программах.")
        raise SystemExit(1)

# Исходные комментарии к строкам прежней реализации.
# print("~" * 60)
#визуал
