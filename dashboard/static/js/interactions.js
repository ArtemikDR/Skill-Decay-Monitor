    const reducedMotion = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
    const observer = new IntersectionObserver(entries => {
      entries.forEach(entry => {
        if (entry.isIntersecting) {
          entry.target.classList.add('visible');
          observer.unobserve(entry.target);
        }
      });
    }, { threshold: 0.12 });
    document.querySelectorAll('.reveal').forEach(element => observer.observe(element));

    const story = document.querySelector('.story');
    const curve = document.querySelector('.main-curve');
    const chart = document.querySelector('.chart-card');
    const progressBar = document.querySelector('.progress');
    const storyCopies = [
      'Сначала виден отдельный сигнал. Продолжай листать, чтобы увидеть, как складывается история навыка.',
      'Периоды складываются в динамику. Зарплатная история и наблюдения помогают задать более точные вопросы.',
      'Теперь видна траектория. Изучи контекст, сопоставь направления и выбери свой следующий шаг.'
    ];
    const storyLabels = ['01 / Замечай сигналы', '02 / Собирай контекст', '03 / Выбирай направление'];
    let ticking = false;
    let activeStoryStep = -1;
    function updateScroll() {
      const maxScroll = document.documentElement.scrollHeight - window.innerHeight;
      progressBar.style.width = `${maxScroll > 0 ? window.scrollY / maxScroll * 100 : 0}%`;
      const rect = story.getBoundingClientRect();
      const duration = Math.max(1, story.offsetHeight - window.innerHeight);
      const progress = Math.max(0, Math.min(1, -rect.top / duration));
      curve.style.setProperty('--dash', reducedMotion ? 0 : 1000 * (1 - progress));
      chart.style.setProperty('--chart-y', `${reducedMotion ? 0 : (1 - progress) * 25}px`);
      const step = Math.min(2, Math.floor(progress * 3));
      if (step !== activeStoryStep) {
        activeStoryStep = step;
        document.querySelector('#story-copy').textContent = storyCopies[step];
        document.querySelector('#story-caption').textContent = storyLabels[step];
        document.querySelector('#story-number').textContent = ['01', '02', '03'][step];
        document.querySelector('#story-unit').textContent = ['/ наблюдение', '/ контекст', '/ направление'][step];
        document.querySelectorAll('.story-step').forEach((element, index) => element.classList.toggle('active', index <= step));
      }
      ticking = false;
    }
    window.addEventListener('scroll', () => {
      if (!ticking) {
        requestAnimationFrame(updateScroll);
        ticking = true;
      }
    }, { passive: true });
    window.addEventListener('resize', updateScroll);
    updateScroll();

    document.querySelectorAll('[data-billing]').forEach(button => {
      button.addEventListener('click', () => {
        const yearly = button.dataset.billing === 'year';
        document.querySelectorAll('[data-billing]').forEach(item => {
          const active = item === button;
          item.classList.toggle('active', active);
          item.setAttribute('aria-pressed', String(active));
        });
        document.querySelector('#growth-price').textContent = yearly ? '392' : '490';
        document.querySelector('#pro-price').textContent = yearly ? '792' : '990';
        document.querySelector('#growth-note').textContent = yearly ? '4 704 ₽ за год · пример цены' : 'Пример ежемесячной цены';
        document.querySelector('#pro-note').textContent = yearly ? '9 504 ₽ за год · пример цены' : 'Пример ежемесячной цены';
      });
    });
    const dialog = document.querySelector('#plan-dialog');
    document.querySelectorAll('[data-plan]').forEach(button => {
      button.addEventListener('click', () => {
        document.querySelector('#dialog-title').textContent = `Тариф ${button.dataset.plan}`;
        dialog.showModal();
      });
    });
    document.querySelector('#close-dialog').addEventListener('click', () => dialog.close());
    dialog.addEventListener('click', event => {
      const bounds = dialog.getBoundingClientRect();
      if (event.clientX < bounds.left || event.clientX > bounds.right || event.clientY < bounds.top || event.clientY > bounds.bottom) dialog.close();
    });
    let toastTimeout;
    const storageKey = 'sdm-premium-demo-v1';
    const toast = document.querySelector('#interaction-toast');
    function notify(message) {
      clearTimeout(toastTimeout);
      toast.textContent = message;
      toast.classList.add('show');
      toastTimeout = setTimeout(() => toast.classList.remove('show'), 3200);
    }
    function readSaved() {
      try {
        const data = JSON.parse(localStorage.getItem(storageKey) || '{}');
        return data && typeof data === 'object' && !Array.isArray(data) ? data : {};
      } catch { return {}; }
    }
    function writeSaved(data) {
      try {
        localStorage.setItem(storageKey, JSON.stringify(data));
        return true;
      } catch { return false; }
    }
    const storedDemo = readSaved();
    const goals = {
      start: { title: 'От интереса к первой роли', step: 'Выбери небольшой проект для практики.' },
      grow: { title: 'Добавь глубины своему опыту', step: 'Проверь выбранный навык на рабочем или учебном проекте.' },
      switch: { title: 'Найди точку перехода', step: 'Собери проект на пересечении текущего и нового направления.' }
    };
    let selectedGoal = 'start';
    const selectedSkills = new Set(['Python', 'SQL']);
    const hoursInput = document.querySelector('#weekly-hours');
    function updateFocus() {
      const hours = Number(hoursInput.value);
      const names = [...selectedSkills];
      const hoursText = hours === 1 ? '1 час' : hours < 5 ? `${hours} часа` : `${hours} часов`;
      document.querySelector('#hours-value').textContent = hoursText;
      document.querySelector('#focus-title').textContent = goals[selectedGoal].title;
      document.querySelector('#focus-summary').textContent = `${names.length ? names.join(' + ') : 'Выбери интересные навыки'} · ${hoursText} в неделю`;
      const steps = [
        names.length ? `Открой карточки по выбранным навыкам (${names.length}).` : 'Отметь хотя бы один навык слева.',
        'Сопоставь требования нескольких вакансий.',
        `${goals[selectedGoal].step} ${hours < 4 ? 'Начни с одной короткой сессии в неделю.' : hours < 9 ? 'Раздели время на две учебные сессии.' : 'Чередуй изучение материала и практику.'}`
      ];
      document.querySelector('#focus-steps').replaceChildren(...steps.map(text => {
        const item = document.createElement('li');
        item.textContent = text;
        return item;
      }));
      document.querySelectorAll('[data-goal]').forEach(button => button.setAttribute('aria-pressed', String(button.dataset.goal === selectedGoal)));
      document.querySelectorAll('[data-focus-skill]').forEach(button => {
        const selected = selectedSkills.has(button.dataset.focusSkill);
        button.setAttribute('aria-pressed', String(selected));
        button.textContent = `${button.dataset.focusSkill} ${selected ? '✓' : '+'}`;
      });
      document.querySelector('#focus-feedback').textContent = '';
    }
    document.querySelectorAll('[data-goal]').forEach(button => button.addEventListener('click', () => {
      selectedGoal = button.dataset.goal;
      updateFocus();
    }));
    document.querySelectorAll('[data-focus-skill]').forEach(button => button.addEventListener('click', () => {
      const name = button.dataset.focusSkill;
      if (selectedSkills.has(name)) selectedSkills.delete(name);
      else selectedSkills.add(name);
      updateFocus();
    }));
    hoursInput.addEventListener('input', updateFocus);
    document.querySelector('#save-focus').addEventListener('click', () => {
      const feedback = document.querySelector('#focus-feedback');
      if (!selectedSkills.size) {
        feedback.textContent = 'Сначала выбери хотя бы один навык.';
        return;
      }
      const saved = writeSaved({ ...readSaved(), focus: { goal: selectedGoal, skills: [...selectedSkills], hours: Number(hoursInput.value) } });
      feedback.textContent = saved ? 'Фокус сохранён в этом браузере. Можно вернуться позже.' : 'Фокус выбран для текущего просмотра. Браузер ограничил сохранение.';
      notify(saved ? 'Твой фокус сохранён на этом устройстве' : 'Фокус выбран для текущего просмотра');
    });
    document.querySelector('#reset-focus').addEventListener('click', () => {
      selectedGoal = 'start';
      selectedSkills.clear();
      selectedSkills.add('Python');
      selectedSkills.add('SQL');
      hoursInput.value = '5';
      const data = readSaved();
      delete data.focus;
      writeSaved(data);
      updateFocus();
      notify('Можно собрать новый фокус');
    });
    const allowedFocusSkills = [...document.querySelectorAll('[data-focus-skill]')].map(button => button.dataset.focusSkill);
    if (storedDemo.focus && Object.hasOwn(goals, storedDemo.focus.goal) && Array.isArray(storedDemo.focus.skills)) {
      selectedGoal = storedDemo.focus.goal;
      selectedSkills.clear();
      storedDemo.focus.skills.filter(name => allowedFocusSkills.includes(name)).forEach(name => selectedSkills.add(name));
      const hours = Number(storedDemo.focus.hours);
      hoursInput.value = String(Number.isFinite(hours) ? Math.max(1, Math.min(15, Math.round(hours))) : 5);
    }
    updateFocus();

    const planNeeds = {
      explore: { plan: 'Explorer', description: 'Для знакомства с интерфейсом начни с базовых возможностей.' },
      track: { plan: 'Growth', description: 'В этой концепции подборки и сравнение навыков входят в Growth.' },
      reports: { plan: 'Pro', description: 'В этой концепции расширенные срезы и экспорт входят в Pro.' }
    };
    document.querySelectorAll('[data-need]').forEach(button => button.addEventListener('click', () => {
      const need = planNeeds[button.dataset.need];
      document.querySelectorAll('[data-need]').forEach(item => item.setAttribute('aria-pressed', String(item === button)));
      document.querySelectorAll('.plan').forEach(plan => plan.classList.toggle('recommended', plan.querySelector('[data-plan]').dataset.plan === need.plan));
      document.querySelector('#recommended-plan').textContent = `Под твой выбор · ${need.plan}`;
      document.querySelector('#recommend-description').textContent = need.description;
    }));

