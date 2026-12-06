/* Fictional course and ads, deliberately designed to expose trade-offs. */
window.RECUT_DEMO={
plan:`id;name;hours;status;teaches;requires
sql;SQL и реляционная модель;12;fixed;sql;
py;Python для анализа;12;fixed;python;
excel;Excel и сводные таблицы;8;current;excel;
slides;Отчёт и презентация;8;current;storytelling;
pandas;Очистка данных с pandas;8;candidate;pandas;python
bi;Дашборды Power BI;8;candidate;power bi;sql
stats;Проверка гипотез;8;candidate;statistics;python
ab;Проект: A/B-тест;8;candidate;a/b;statistics
git;Воспроизводимость с Git;4;candidate;git;python`,
jobs:'id;cohort;group;skills\n'+[
['fit','BI','sql|power bi',6],['fit','BI','sql|excel',4],['fit','BI','sql|storytelling',2],
['fit','Продукт','sql|python|pandas',6],['fit','Продукт','sql|python|statistics',3],
['fit','Продукт','sql|python|statistics|a/b',3],['fit','Продукт','sql|python',5],
['fit','Инженерия данных','sql|python|pandas|git',3],['fit','BI','sql|tableau',2],
['check','BI','sql|power bi',4],['check','BI','sql|excel',3],['check','BI','sql|storytelling',2],
['check','Продукт','sql|python|pandas',3],['check','Продукт','sql|python|statistics',2],
['check','Продукт','sql|python|statistics|a/b',3],['check','Продукт','sql|python',3],
['check','Инженерия данных','sql|python|pandas|git',3],['check','BI','sql|tableau',2]
].flatMap(([c,g,s,n],i)=>Array.from({length:n},(_,j)=>['demo-'+c+'-'+(i+1)+'-'+(j+1),c,g,s].join(';'))).join('\n')
};
