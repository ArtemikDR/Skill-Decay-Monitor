# =============================================================================
# Модуль: skill_extractor.py
# Назначение: Компонент извлечения технических навыков (NLP).
#             Автоматически распознает языки, фреймворки и инструменты
#             в текстовых полях (job_title, role_family, label, description) через регулярные выражения.
# Входные данные: DataFrame pandas с текстовыми колонками.
# Выходные данные: DataFrame с добавленной колонкой extracted_skills (list).
# Автор: Мешков Артём | Дата: 2026 | Версия: 0.9
# =============================================================================
import re
import pandas as pd
from typing import List, Dict, Set


class SkillExtractor:
    """ """
    def __init__(self) -> None:
        """

        """
        # словарь с работами, \b это границы слова чтобы код не искал одно внутри другого, \ это обработка спец символов а r значит чтобы питон их игнорил а как ровного пацана обработал
        self.skills_dict: Dict[str, str] = {
            # Языки программирования
            "Python": r"\bpython\b",
            "R": r"\br\b|\blanguage r\b",
            "Java": r"\bjava\b",
            "C++": r"(?<!\w)c\+\+(?!\w)",
            "SQL": r"\bsql\b",
            "Scala": r"\bscala\b",

            # ML / AI фреймворки
            "TensorFlow": r"\btensorflow\b",
            "PyTorch": r"\bpytorch\b|\btorch\b",
            "Scikit-learn": r"\bscikit-learn\b|\bsklearn\b",
            "Keras": r"\bkeras\b",
            "Hugging Face": r"\bhugging\s*face\b|\btransformers\b",
            "LangChain": r"\blangchain\b",
            "OpenAI": r"\bopenai\b|\bgpt\b",

            # Data Engineering & Big Data
            "Spark": r"\bspark\b|\bapache\s*spark\b",
            "Hadoop": r"\bhadoop\b",
            "Kafka": r"\bkafka\b",
            "Airflow": r"\bairflow\b",
            "Snowflake": r"\bsnowflake\b",

            # Cloud & DevOps
            "AWS": r"\baws\b|\bamazon\s*web\s*services\b",
            "GCP": r"\bgcp\b|\bgoogle\s*cloud\b",
            "Azure": r"\bazure\b",
            "Docker": r"\bdocker\b",
            "Kubernetes": r"\bkubernetes\b|\bk8s\b",

            # BI & Визуализация
            "Tableau": r"\btableau\b",
            "Power BI": r"\bpower\s*bi\b",
            "Excel": r"\bexcel\b",

            # Специализированные области
            "NLP": r"\bnlp\b|\bnatural\s*language\s*processing\b",
            "Computer Vision": r"\b(?:computer|machine)\s+vision\b|\bcv\b",
            "MLOps": r"\bmlops\b",
            "Deep Learning": r"\bdeep\s*learning\b",
        }

        # компилируем выражения с высокой скоростью
        self.compiled_patterns: Dict[str, re.Pattern[str]] = {
            skill: re.compile(pattern, re.IGNORECASE) # компилируем,игнорируя регистр
            for skill, pattern in self.skills_dict.items() # перебираем ключи и значения словаря выше
        }

    def extract_from_text(self, text: str) -> List[str]: # принимает строку и вернет навыки уже
        if not isinstance(text, str): # если поступит не текст и не строка обработаем ошибку
            return []

        found_skills = [] # создания списка с найденными навыками
        for skill, pattern in self.compiled_patterns.items(): # берем ттже самое
            if pattern.search(text): # ищем совпадение паттерна
                found_skills.append(skill) # добавляем в список
        return found_skills

    def process_dataframe(self, df: pd.DataFrame) -> pd.DataFrame: # на вход идет датасет и вернет новый с проффесиями
        df = df.copy() # копируем во избежания неурядиц
        text_columns = ['job_title', 'role_family', 'label', 'description']
        search_text = pd.Series('', index=df.index)
        for column in text_columns:
            if column in df.columns:
                search_text = search_text + ' ' + df[column].fillna('').astype(str)
        df['extracted_skills'] = search_text.apply(self.extract_from_text)
        return df # возвращаем дятясет фембойчик

# Исходные комментарии к строкам прежней реализации.
# '')
# объеденяем название и метку чепез пробел дабы создать  временную новую колоночку
# self.extract_from_text)
# делаем новую колонку с окончательными рабоатми из временной новой колонки и применяем к ним нашу функцию обработки
# inplace=True)
# удаляем временную колнку,а изменения применим к изначальрой inplace=True
