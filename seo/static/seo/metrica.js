(() => {
    const {counter, goals} = document.currentScript.dataset;
    const id = Number(counter);
    if (!Number.isSafeInteger(id) || id < 1) return;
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
    document.querySelectorAll('a[href^="/forum/"]').forEach(link => {
        link.addEventListener('click', () => {
            if (!location.pathname.startsWith('/forum/')) goal('forum_open');
        });
    });
})();
