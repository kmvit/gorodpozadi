(() => {
    const {counter, goals} = document.currentScript.dataset;
    const id = Number(counter);
    const key = 'gp-analytics-v1';
    const duration = 180 * 86400000;
    const prompt = document.querySelector('.analytics-choice');
    const status = document.getElementById('analytics-status');
    let active = false;
    function readChoice() {
        try {
            const saved = JSON.parse(localStorage.getItem(key));
            if (saved && saved.until > Date.now() && ['yes', 'no'].includes(saved.value)) return saved.value;
        } catch { /* Storage is unavailable. Leave analytics off. */ }
        return null;
    }
    function apply(choice) {
        if (prompt) prompt.hidden = !!choice;
        if (status) {
            status.textContent = choice === 'yes' ? 'Вы разрешили статистику посещений.' :
                choice === 'no' ? 'Вы отказались от статистики посещений.' : 'Статистика выключена. Выберите настройку для этого браузера.';
            status.nextElementSibling.hidden = false;
        }
        if (active && choice !== 'yes') {
            window.ym(id, 'destruct');
            location.reload();
        } else if (!active && choice === 'yes' && Number.isSafeInteger(id) && id > 0) {
            active = true;
            start();
        }
    }
    document.querySelectorAll('button[data-analytics]').forEach(button => {
        button.addEventListener('click', () => {
            const value = button.dataset.analytics;
            try {
                localStorage.setItem(key, JSON.stringify({value, until: Date.now() + duration}));
            } catch {
                if (prompt) prompt.hidden = true;
                if (status) status.textContent = 'Хранилище браузера недоступно. Статистика выключена.';
                return;
            }
            apply(value);
        });
    });
    window.addEventListener('storage', event => {
        if (event.key === key || event.key === null) apply(readChoice());
    });
    window.addEventListener('pageshow', event => {
        if (event.persisted) apply(readChoice());
    });
    apply(readChoice());

    function start() {
        window.ym = window.ym || function () {
            (window.ym.a = window.ym.a || []).push(arguments);
        };
        window.ym.l = Date.now();
        const script = document.createElement('script');
        script.src = 'https://mc.yandex.ru/metrika/tag.js';
        script.async = true;
        script.referrerPolicy = 'origin';
        document.head.append(script);
        const url = location.origin + location.pathname;
        const referer = document.referrer ? new URL(document.referrer).origin : '';
        window.ym(id, 'init', {defer: true, webvisor: false, clickmap: false, trackLinks: false});
        window.ym(id, 'hit', url, {referer});
        if (goals !== 'yes') return;
        const goal = key => window.ym(id, 'reachGoal', key);
        document.querySelectorAll('#estimate, [data-tool]').forEach(form => {
            form.addEventListener('input', () => goal('calculator_start'), {once:true});
            form.addEventListener('calculated', () => goal('calculator_complete'));
            if (form.hasAttribute('data-calculated')) goal('calculator_complete');
        });
        const printButton = document.querySelector('.print-tool');
        if (printButton) {
            window.addEventListener('beforeprint', () => {
                if (!printButton.hidden && document.querySelector('#result dl')) goal('calculator_print');
            });
        }
        document.querySelector('.wizard[data-tool]')?.addEventListener('estimate-exported', event => {
            if (event.detail === 'pdf') goal('calculator_export_pdf');
            if (event.detail === 'xlsx') goal('calculator_export_xlsx');
        });
        document.querySelectorAll('a[href^="/forum/"]').forEach(link => {
            link.addEventListener('click', () => {
                if (!location.pathname.startsWith('/forum/')) goal('forum_open');
            });
        });
    }
})();
