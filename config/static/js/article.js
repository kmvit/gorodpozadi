(() => {
    const article = document.querySelector('.reading');
    const bar = document.querySelector('.read-progress');
    const headings = [...article.querySelectorAll('h2[id]')];
    const toc = document.querySelector('.mobile-toc');
    let current;
    function update() {
        const rect = article.getBoundingClientRect();
        const finished = rect.bottom <= window.innerHeight;
        if (bar) {
            const ratio = finished ? 1 : Math.max(0, -rect.top / Math.max(1, rect.height - innerHeight));
            bar.style.transform = 'scaleX(' + ratio + ')';
        }
        const active = finished ? headings.at(-1) :
            headings.findLast(h => h.getBoundingClientRect().top <= 90) || headings[0];
        if (!active || active === current) return;
        current = active;
        for (const link of document.querySelectorAll('.chapters a')) {
            if (link.hash === '#' + active.id) link.setAttribute('aria-current', 'location');
            else link.removeAttribute('aria-current');
        }
    }
    toc?.addEventListener('click', event => {
        if (event.target.closest('a')) toc.open = false;
    });
    window.addEventListener('scroll', update, {passive: true});
    window.addEventListener('resize', update);
    new ResizeObserver(update).observe(article);
    update();

    const form = document.getElementById('estimate');
    form?.addEventListener('input', () => form.querySelector('output').replaceChildren());
    form?.addEventListener('submit', async event => {
        event.preventDefault();
        const button = form.querySelector('button');
        const params = new URLSearchParams(new FormData(form));
        const output = form.querySelector('output');
        button.disabled = true;
        try {
            const response = await fetch('?' + params);
            if (!response.ok) throw new Error();
            const doc = new DOMParser().parseFromString(await response.text(), 'text/html');
            if (params.toString() !== new URLSearchParams(new FormData(form)).toString()) return;
            form.querySelectorAll('.errorlist').forEach(el => el.remove());
            const result = doc.querySelector('#estimate output');
            output.replaceChildren(...result.childNodes);
            if (output.querySelector('b')) form.dispatchEvent(new CustomEvent('calculated', {bubbles:true}));
            if (!output.textContent.trim()) output.textContent = 'Проверьте значения и введите не более 10 цифр до запятой.';
            if (output.getBoundingClientRect().bottom > innerHeight) output.scrollIntoView({block:'nearest'});
        } catch {
            output.textContent = 'Не удалось рассчитать. Попробуйте ещё раз.';
        } finally {
            button.disabled = false;
        }
    });

    const viewer = document.querySelector('.viewer');
    const image = viewer.querySelector('img');
    const area = viewer.querySelector('.photo-area');
    const zoom = viewer.querySelector('.zoom');
    function setZoom(enlarged, x = 0.5, y = 0.5) {
        area.classList.toggle('zoomed', enlarged);
        zoom.textContent = enlarged ? 'Вписать' : 'Увеличить';
        if (enlarged) {
            area.scrollTo(image.clientWidth * x - area.clientWidth / 2,
                          image.clientHeight * y - area.clientHeight / 2);
        } else {
            area.scrollTo(0, 0);
        }
    }
    zoom.addEventListener('click', () => setZoom(!area.classList.contains('zoomed')));
    image.addEventListener('click', event => {
        setZoom(!area.classList.contains('zoomed'),
                event.offsetX / image.clientWidth, event.offsetY / image.clientHeight);
    });
    let photos, position;
    function show(index) {
        position = (index + photos.length) % photos.length;
        const photo = photos[position];
        setZoom(false);
        image.src = photo.href;
        image.alt = photo.querySelector('img').alt;
        const caption = photo.parentElement.querySelector('figcaption')?.innerText.trim() || image.alt;
        viewer.querySelector('span').textContent = photos.length > 1
            ? (position + 1) + ' / ' + photos.length + ' · ' + caption
            : caption;
        viewer.querySelectorAll('[data-step]').forEach(btn => btn.hidden = photos.length < 2);
    }
    for (const grid of article.querySelectorAll('.photo-grid, .inline-photo')) {
        const links = [...grid.querySelectorAll('[data-photo]')];
        links.forEach((link, index) => link.addEventListener('click', event => {
            if (event.ctrlKey || event.metaKey || event.shiftKey) return;
            event.preventDefault();
            photos = links;
            show(index);
            viewer.showModal();
        }));
    }
    viewer.querySelector('.dismiss').onclick = () => viewer.close();
    viewer.querySelectorAll('[data-step]').forEach(btn => {
        btn.onclick = () => show(position + Number(btn.dataset.step));
    });
    viewer.addEventListener('keydown', event => {
        if (event.key === 'ArrowRight') show(position + 1);
        if (event.key === 'ArrowLeft') show(position - 1);
    });
})();
