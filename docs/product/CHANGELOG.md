# Журнал продуктовой версии
26.12.2026 · docs/product/ROADMAP.md — критерии и порядок работы. docs/product/BRIEF.md — исходное задание. docs/product/CHANGELOG.md — журнал. Сверены git status и ls-remote. До начала работы 6 изменённых и 7 новых файлов. Следующий шаг — сравнение рынка.
26.12.2026 · docs/product/MARKET.md — первичная матрица 15 альтернатив и гипотеза. Далее проверить оставшиеся тарифы, отзывы и сегменты.

26.12.2026 · MARKET.md — 17 альтернатив, источники, ограничения и выбор сегмента. ROADMAP.md — переход к этапу 5. Проверены открытием исходные 15 страниц поставщиков и 2 дополнительных продукта, цены с ограничениями отмечены. node --test tests/study.test.js прошёл до изменений.
## 26.12.2026 · этап 5, первая интеграция

Уточнение поручения. Снова разрешены исследования Macro F1, параллельная работа и углублённая проверка спроса. Запрет на изменение формул без согласования сохраняется.

- docs/product/DEMAND.md — данные РФ и проверяемые гипотезы цены.
- docs/product/METRICS.md, scripts/validation_status.py, scripts/validation_future.py, tests/test_validation_status.py — аудит внешней и внутренней проверок, будущая проверка и контроль утечки. Модели сайта и значения индексов не заменялись.
- src/parsers/hh_api_client.py, dashboard/app.py, tests/test_search_resilience.py — восстановление частичного поиска, отметка времени, контроль лимитов и кэша.
- src/analytics/hh_analyzer.py, tests/test_salary_groups.py — раздельный учёт валют, периодов и налогового статуса.
- dashboard/services/profession.py, tests/test_skill_extraction.py — фильтрация неоднозначных слов, очистка фрагмента, подтверждение контекста.
- dashboard/static/index.html, dashboard/static/js/analytics.js и dashboard/static/js/folio.js — предупреждение о неполной выборке над результатом, время сбора, досье и встроенный симулятор. Сняты фиксированные цифры из кнопок примеров. Элементы оформления отделены от данных.
- dashboard/static/js/study.js, dashboard/static/css/study.css, dashboard/static/js/weekly.js и tests/study_scenario.test.js — сравнение двух навыков, дополнительные совпадения, фильтр опыта, доступная без поиска история практики и удаление. Исходный tests/study.test.js сохранён.
- dashboard/static/js/archive.js, dashboard/static/css/archive.css — две выборки разного объёма из vacancy_evidence.json на первом экране. Исправлено переполнение мобильной шапки.
- Проверены 138 тестов pytest и 6 проверок Node. Сценарий Edge на 320, 360, 768, 1024, 1440 px на подготовленном ответе приложения из 477 архивных вакансий. Пройдены фильтр, сверка досье, сохранение, перезагрузка, завершение, отмена удаления, удаление. Частичная выдача, отсутствие тегов и HTTP 504 воспроизводились подстановкой ответов. Один отдельный живой поиск Python FastAPI, Москва, искусственный предел 100, получил 100 из 163 за 13,08 с, повтор из кэша за 0,08 с. Это не результаты нагрузочного или пользовательского теста.



27.12.2026 · Веха / Vekha в основном проекте

- dashboard/static/index.html и dashboard/static/brand/vekha.svg — выбранный знак № 6 «Ориентир», имя в шапке, вкладке, подвале и аналитике. Первый экран объясняет поиск зарплат и требований по профессии и региону.
- docs/product/sdm-original.svg — сохранены исходный знак и авторский комментарий из шапки.
- dashboard/service/login.html, dashboard/service/panel.html, dashboard/static/js/folio.js и dashboard/services/profession.py — обновлены видимые подписи. Ключи локального хранилища и формулы сохранены.
- AGENTS.md — правила работы в основном проекте, уточнения неоднозначных задач и критерий понятности первого экрана.

27.12.2026 · Прогноз и недельная почта в основном проекте

- dashboard/static/index.html, js/folio.js, js/analytics.js, css/account.css, css/archive.css, js/account.js, js/archive.js и js/weekly.js в dashboard/static — главный вопрос об устаревании профессии, восстановленные точки, результат с пояснениями и выбор навыков. Блок study отключён, исходники оставлены.
- dashboard/app.py, dashboard/profile.py, dashboard/services/accounts.py, report_mail.py и weekly_reports.py, src/parsers/hh_api_client.py, serve.py и .env.example — регистрация, подтверждение адреса, выборки по неделям, защита от повторной доставки. Отправка через SMTP выключена. Проверки в tests/test_profiles.py, test_report_profile.py, test_weekly_reports.py.
- ML/forecast_v25.py, ML/data/v25/{survey,transitions,views,geography,reference}.csv, ML/data/status_2027_v25.csv — автономный расчёт 113 направлений и проверка 303 исторических наблюдений. Индексы и веса сохранены.
- dashboard/services/forecast.py, dashboard/services/profession.py, dashboard/static/js/folio.js, dashboard/static/css/account.css, Dockerfile, .dockerignore, tests/test_forecast_v25.py — выдача v25, разделение прогноза направления и величины, резервный режим с предупреждением.
- .run/Vekha_Local.run.xml и .run/Vekha_Model.run.xml — локальный сайт и проверка модели в PyCharm. README.md, docs/product/METRICS.md и ROADMAP.md актуализированы.
- Пройдено 203 теста Python и 6 тестов Node. Реальный поиск «Разработчик Rust» по РФ дал 47 вакансий, 26 из 31 технологий с индексами, 42,61 балла. В браузере проверены категории и пояснение на 360 px. Пользовательские испытания и публичный запуск ещё не проводились.

29.12.2026 · Прогноз v27 и расширение словаря Вехи

- ML/forecast_v25.py — повторная сборка 72 голосов, независимая разметка по двум опросам, проверка платформ и контроль предыдущего выпуска. ML/forecast_v27.py, ML/data/forecast_2027_v27.csv — проверка спадов и новый числовой прогноз для 167 индексов. Оригинальные формулы, таблицы и комментарии сохранены.
- dashboard/services/technologies.csv, profession.py и forecast.py — 1 259 названий, 204 дополнительных написания, фильтрация неоднозначных слов и версий, проверка целостности и резервный режим. weekly_reports.py — пропуск недельного замера при повреждении справочника и оговорка о версии при изменении индекса.
- dashboard/static/index.html и dashboard/static/js/folio.js — обозначение v27, пояснение разных выходов модели, условие сравнения истории и частоты навыков без оценок. Композиция главной страницы сохранена.
- .run/Vekha_Model.run.xml, Dockerfile, .dockerignore — проверка через .venv в основном проекте, таблица v27 добавлена в сборку. scripts/validation_future.py — фиксация составов v12, v25, CatBoost, v27 и последующая оценка F1 и MAE без переобучения.
- tests/test_forecast_v25.py, test_forecast_v27.py, test_model_audit.py, test_skill_extraction.py, test_validation_status.py и test_weekly_reports.py в папке tests — формулы, обработка повреждений, загрузка всех названий, подбор версий, границы обучения, контрольная выборка и недельный отчёт. README.md, docs/product/METRICS.md и ROADMAP.md актуализированы.
- В браузере по запросу «Разработчик Rust» по РФ обработано 48 из 48 вакансий. 27 из 58 технологий с индексами, 41,7 балла. В другом запросе сервис hh.ru вернул неполные данные после 200 вакансий. Отправка писем при локальном запуске выключена. Публикации не было.

29.12.2026 · Поправка по платформам и выпуск v28

- ML/forecast_v27.py — выделены параметризованные функции пересчёта и отбора уникальных технологий до сравнения с фактом. ML/forecast_v28.py, ML/data/v28_platforms.csv, ML/data/forecast_2027_v28.csv и scripts/build_platform_geography.py — подключение и воспроизведение географического сигнала GitHub для платформ. Исторический выпуск v27 сохранён.
- dashboard/services/forecast.py, profession.py, dashboard/static/index.html и js/folio.js — v28, предупреждение у расходящихся сигналов и статистика 367 наблюдений. .run/Vekha_Model.run.xml, Dockerfile, .dockerignore, README.md, docs/product/METRICS.md и ROADMAP.md — основной запуск и документация.
- scripts/validation_future.py, tests/test_forecast_v27.py, test_model_audit.py и test_validation_status.py в папке tests — контроль обеих версий и оценка следующей волны на одинаковых 167 ключах. Проверены 148 строк GitHub, 235 тестов Python пройдены.
- Вспомогательные исследования в папке Документы/ChatGPT/SDM не требуются для запуска. extra_waves.py и extra_waves.csv — редакторы. ide_heldout_2024.csv … ide_heldout_2027.csv — проверка переносимости. issued_v27_inputs.csv — исходные прогнозы. f28_walk.py, f28_walk.csv, f28_oof.py, f28cohort_anchor.py, f28_weighted_geo.py и f28_platforms.py — последовательная проверка калибровки и платформ. gh28_prior_developers.csv и v28_platforms.csv — локальные срезы и промежуточный расчёт. Из рассмотренных поправок выбрана только исходная географическая медиана для платформ.

29.12.2026 · Уточнение слабых прогнозов роста, v29

- ML/forecast_v29.py и ML/data/forecast_2027_v29.csv — проверка планов разработчиков по смежным опросам. Изменились 6 направлений из 167, все числовые поля совпали с v28. На сопоставимых 367 наблюдениях 209 верных направлений вместо 206. Порог 85% Macro F1 не достигнут.
- dashboard/services/forecast.py, dashboard/services/profession.py, dashboard/static/index.html, dashboard/static/js/folio.js — сайт использует направления v29, числовой прогноз v28 и пояснение для двух разных сигналов. .run/Vekha_Model.run.xml, Dockerfile, .dockerignore, README.md, docs/product/METRICS.md и docs/product/ROADMAP.md — запуск, сборка и документация.
- scripts/validation_future.py, tests/test_forecast_v27.py, tests/test_model_audit.py, tests/test_validation_status.py — контроль версий, неизменности чисел и дат признаков. Сверены сохранённые таблицы, пройдены 237 тестов Python и 6 JavaScript. На локальном сервере по запросу «Разработчик Rust» по РФ обработано 50 вакансий. Из 58 обнаруженных технологий у 27 есть индексы. Средний Decay Index 41,7 балла. Отправка писем выключена.
- Проверки вне рабочего сайта в Документы/ChatGPT/SDM — f29_gap.py, f29_quarters.py, f29_confirm.py, f29_intent.py, f29_growth.py, f29_gate.py, f29_magnitude.py и gh29_developers.csv. Проверялись запас до 85%, сроки доступности данных GitHub, сигналы намерений, калибровка величины роста. Для воспроизведения рабочего прогноза вспомогательные файлы не требуются.

29.12.2026 · Проверка метрик и расширение выпуска v30

- ML/forecast_v30.py, ML/forecast_extension.py, ML/data/v30_retained.csv, ML/data/v30_extra.csv и ML/data/forecast_2027_v30.csv — контроль доли лояльной аудитории, числовой прогноз для новых категорий и 285 индексов. scripts/build_survey_extension.py проверяет агрегаты по исходным файлам. scripts/validation_names.py отдельно сопоставляет пять смен названий. scripts/validation_future.py проверяет архивные прогнозы и охват дополнительных категорий.
- dashboard/services/forecast.py, dashboard/services/profession.py, dashboard/services/technologies.csv — 1 316 технологий и 1 533 написания. Учтены пробелы в номерах версий, варианты написания JS-фреймворков и «Яндекс Go». dashboard/static/index.html и dashboard/static/js/folio.js — предварительные индексы обозначены в сводке и деталях. Формулы и веса сохранены.
- .run/Vekha_Model.run.xml, Dockerfile, .dockerignore, README.md, docs/product/METRICS.md, docs/product/ROADMAP.md и docs/product/CHANGELOG.md — пересчёт, подключение выпуска, описание проверок и ограничений. tests/test_forecast_v27.py, tests/test_model_audit.py и tests/test_validation_status.py — контроль исходных 167 строк, 118 дополнительных, отсутствующих исходов и временны́х границ. Пройдено 254 теста Python и 6 JavaScript.
- На 477 вакансиях из проекта распознано 178 разных технологий. Число совпадений с индексами выросло с 44 до 49. При локальной проверке по РФ запрос «Разработчик Rust» дал 50 вакансий и 30 технологий с индексами из 59. Запрос «Автотестировщик» дал 24 вакансии и 14 индексов из 32. Это разовая функциональная проверка. Публичный запуск и рассылка не выполнялись.
- Исследовательские файлы в Документы/ChatGPT/SDM не нужны для сайта. f30_github_topics.py, category_mae.py, f30_names_train.py и f30_amplitude.py — проверка альтернативных моделей. f30_retained.py, f30_counts.py, f30_counts.csv и f30_signal.py — динамика лояльной аудитории. f30_source.py, f30_source.csv, f30_transfer.py, f30_tools.csv, f30_extra_test.py и f30_extra_test.csv — источники, перенос модели и проверка числового прогноза. f30_noise.py и f30_evidence.py — проверка влияния шума. f30_gap.py — минимальное число исправлений до Macro F1 85% на обеих выборках.
- Следующие проверки — снижение числа ложных предупреждений на всех годах и поиск сопоставимых источников. Переименование отложено по просьбе владельца.

## 30.12.2026 · Ядро v32 поверх 96570f5

- ML/forecast_v32.py, ML/data/forecast_2027_v32.csv и ML/data/validation_2026_v32.csv — сверка истории и строгий фильтр. Формулы не менялись. Полная пересборка совпала.
- dashboard/services/forecast.py, dashboard/services/profession.py, dashboard/app.py, dashboard/static/index.html, dashboard/static/privacy.html, dashboard/static/js/folio.js — версия, сигналы, синонимы и расчёт конкретной технологии. Dockerfile, .dockerignore и .run/Izlom_site.run.xml, .run/Izlom_v32.run.xml — файлы запуска.
- scripts/validation_future.py, scripts/validate_core.py, scripts/check_ru_market.py — проверка будущей волны, весов и российских данных. docs/product/METRICS.md и ROADMAP.md — результаты и ограничения.
- tests/test_forecast_results.py, tests/test_decline_alerts.py, tests/test_forecast_v27.py, tests/test_model_audit.py, tests/folio_browser.cjs — 282 теста Python, 6 JS и пять ширин браузера прошли. Публикации нет.

## Изменение весов по решению владельца

ML/decay_score.py, ML/forecast_v32.py и ML/data/forecast_2027_v32.csv — выпуск по весам 1/99/0. dashboard/services/forecast.py, profession.py и weekly_reports.py — контроль, резервный расчёт и оговорка в письмах. dashboard/static/index.html и js/folio.js — формула и разделение замеров. Dockerfile и .dockerignore — модуль расчёта. Обновлены tests/test_forecast_v25.py, test_forecast_v27.py, test_weekly_reports.py и test_decline_alerts.py. Прежние выпуски и исследовательские сравнения сохранены. docs/product/METRICS.md и WEIGHTS.md — уточнение действующих весов.

## Версия 1.5 · Излом с v32+

За основу взят «Излом» из `izlom-backup` (`c1d3b11`). В `version-1.5` перенесён выпуск `a06ff1b` с моделью v32+ и прогнозами на 2027 год для 303 технологий. Предыдущая версия «Среза» доступна в истории по коммиту `905c11c`. Результаты и команды проверки приведены в [METRICS.md](METRICS.md).
