const menu = document.querySelector('.menu');
const nav = document.getElementById('menu');
const groups = nav.querySelectorAll('.nav-group:has(.expand)');
const desktop = window.matchMedia('(min-width: 1081px) and (hover: hover)');

function expand(active) {
    for (const group of groups) {
        group.querySelector('.expand').setAttribute('aria-expanded', String(group === active));
        group.querySelector('.submenu').hidden = group !== active;
    }
}

function toggleMenu(open) {
    expand(null);
    menu.setAttribute('aria-expanded', String(open));
    nav.classList.toggle('open', open);
}

for (const group of groups) {
    const button = group.querySelector('.expand');
    group.addEventListener('mouseenter', () => {
        if (desktop.matches) expand(group);
    });
    group.addEventListener('mouseleave', () => {
        if (desktop.matches && !group.querySelector(":focus-visible")) expand(null);
    });
    button.addEventListener('click', () => {
        expand(button.getAttribute('aria-expanded') === 'true' ? null : group);
    });
    group.addEventListener('focusout', event => {
        if (!group.contains(event.relatedTarget) && button.getAttribute('aria-expanded') === 'true') expand(null);
    });
}
menu.addEventListener('click', () => toggleMenu(!nav.classList.contains('open')));
document.addEventListener('click', event => {
    if (event.target.closest('a') || !event.target.closest('header')) toggleMenu(false);
});
document.addEventListener('keydown', event => {
    if (event.key !== 'Escape') return;
    const active = nav.querySelector('.expand[aria-expanded=true]');
    if (active) {
        expand(null);
        active.focus();
    } else if (nav.classList.contains('open')) {
        toggleMenu(false);
        menu.focus();
    }
});
desktop.addEventListener('change', () => toggleMenu(false));
