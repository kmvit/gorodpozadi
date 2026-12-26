(() => {
    const form = document.querySelector('#tool-form');
    const result = document.querySelector('#result');
    const print = document.querySelector('.print-tool');
    const kind = form.elements.namedItem('kind');
    let pending, timer;
    function labels() {
        for (const side of form.querySelectorAll('.line-side')) {
            const hidden = side.querySelector('select').value !== 'extra';
            side.querySelector('.line-price').hidden = hidden;
            side.querySelector('input').disabled = hidden;
        }
        if (!kind) return;
        const strip = kind.value === 'strip';
        form.querySelector('[for="id_length"]').textContent = strip ? 'Суммарная длина ленты, м' : 'Длина плиты, м';
        form.querySelector('[for="id_width"]').textContent = strip ? 'Ширина ленты, м' : 'Ширина плиты, м';
        form.querySelector('[for="id_height"]').textContent = strip ? 'Высота ленты, м' : 'Толщина плиты, м';
    }
    async function recalculate(submitted) {
        pending?.abort();
        pending = new AbortController();
        const {signal} = pending;
        print.hidden = true;
        result.setAttribute('aria-busy', 'true');
        try {
            const response = await fetch(location.pathname, {
                method:'POST', body:new FormData(form), signal
            });
            if (!response.ok) throw new Error();
            const doc = new DOMParser().parseFromString(await response.text(), 'text/html');
            if (signal.aborted) return;
            for (const error of form.querySelectorAll('.errors')) {
                error.replaceChildren(...doc.getElementById(error.id).childNodes);
                const input = error.parentNode.querySelector('input,select');
                input.setAttribute('aria-invalid', String(!!error.textContent.trim()));
                input.setAttribute('aria-describedby', error.id);
            }
            result.replaceChildren(...doc.querySelector('#result').childNodes);
            print.hidden = !result.querySelector('dl');
            if (submitted && !print.hidden) {
                form.dispatchEvent(new CustomEvent('calculated'));
                result.scrollIntoView({block:'nearest'});
            } else if (submitted) {
                const field=form.querySelector('[aria-invalid=true]');
                const details=field?.closest('details');
                if(details) details.open=true;
                field?.focus();
            }
        } catch {
            if (!signal.aborted) result.textContent='Расчёт недоступен. Повторите попытку.';
        } finally {
            if (!signal.aborted) result.removeAttribute('aria-busy');
        }
    }
    labels();
    print.hidden = !result.querySelector('dl');
    print.onclick = () => window.print();
    form.addEventListener('input', () => {
        clearTimeout(timer);
        pending?.abort();
        labels();
        print.hidden = true;
        if (form.matches(':invalid')) {
            result.removeAttribute('aria-busy');
            result.textContent = 'Проверьте введённые значения.';
            return;
        }
        timer = setTimeout(() => recalculate(false), 300);
    });
    form.addEventListener('submit', e => {
        e.preventDefault();
        clearTimeout(timer);
        recalculate(true);
    });
})();
