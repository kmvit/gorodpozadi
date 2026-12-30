(() => {
    const $ = selector => document.querySelector(selector);
    const all = selector => document.querySelectorAll(selector);
    const json = id => JSON.parse($(id).textContent);
    const options = json('#rates'), labels = json('#labels'), keys = Object.keys(labels);
    const root = $('.builder'), form = $('.wizard'), feedback = $('.feedback');
    const colors = ['#2d4d30','#889747','#dea439','#b74b25','#dcb98c','#568b80','#83637b','#718d9f'];
    const num = value => value.toLocaleString('ru-RU');
    const rub = value => num(value) + ' ₽';
    const element = (tag,text='',cls='') => {
        const node = document.createElement(tag);
        node.textContent = text;
        node.className = cls;
        return node;
    };
    let state = json('#initial'), step = 1, amounts = [];
    const choose = key => options[key].find(option => option.code === state[key]);
    const setMessage = text => {feedback.textContent = text;};

    function price(key) {
        const floor = ['services','finish'].includes(key) ? 1000 : choose('floor').factor;
        return Math.round(state.area * choose(key).price * choose('region').factor * floor / 1000000);
    }

    function update() {
        const automatic = keys.map(price);
        amounts = keys.map((key,i) => state.edits[key] ?? automatic[i]).concat(state.extras.map(row=>row.amount));
        const total = amounts.reduce((sum,v)=>sum+v,0);
        all('[data-total]').forEach(el=>el.textContent=rub(total));
        $('#unit').textContent = rub(Math.round(total/state.area)) + '/м²';
        $('.configuration').textContent = [state.area+' м²',choose('floor').name,choose('wall').name,choose('region').name].join(' · ');
        $('.coeffs').textContent = 'Коэффициент региона — '+num(choose('region').factor/1000)+', этажности — '+num(choose('floor').factor/1000)+'.';
        const list = $('.subtotals');
        list.replaceChildren();
        for (const [label,amount] of [['Дом',amounts.slice(0,4).reduce((a,b)=>a+b,0)],['Коммуникации',amounts[4]],['Отделка',amounts[5]],['Доплаты',amounts.slice(6).reduce((a,b)=>a+b,0)]]) {
            if (label !== 'Доплаты' || state.extras.length) list.append(element('dt',label),element('dd',rub(amount)));
        }
        keys.forEach((key,i)=>{
            const rate = rub(choose(key).price)+'/м²';
            $('[data-price="'+key+'"]').textContent = rate + (key in state.edits ? ' · вручную' : '');
            const line = $('#line-'+key);
            line.querySelector('small').textContent = choose(key).name+' · '+rate;
            line.querySelector('button').hidden = !(key in state.edits);
            const input = line.querySelector('input');
            if (document.activeElement !== input) input.syncAmount(amounts[i]);
        });
        $('.legend').replaceChildren();
        let start=0;
        const gradient=amounts.map((v,i)=>{
            const color=colors[i % colors.length];
            const pct = total ? v*100/total : 0;
            const row=element('div');
            const label = element('span',labels[keys[i]] || state.extras[i-keys.length].name || 'Доплата');
            label.style.setProperty('--color',color);
            row.append(label,element('b',num(Math.round(pct*10)/10)+'%'));
            $('.legend').append(row);
            const part=color+' '+start+'% '+(start+pct)+'%';
            start+=pct;
            return part;
        });
        $('.donut').style.background = total ? 'conic-gradient('+gradient.join(',')+')' : '#cdd1bb';
        $('#add').disabled = state.extras.length>=20;
    }

    function displayMoney(input, amount) {
        input.type='text';
        input.value=rub(amount);
    }

    function amountInput(label, value, set) {
        const input=element('input');
        Object.assign(input,{type:'number',min:0,max:9999999999,step:1,value,required:true});
        input.setAttribute('aria-label',label+', ₽');
        let current=value;
        input.syncAmount = amount=>{current=amount;displayMoney(input,current);};
        displayMoney(input,current);
        input.onfocus=()=>{
            input.type='number';
            input.value=current;
            input.select();
        };
        input.onblur=()=>{
            if (input.validity.valid) displayMoney(input,current);
        };
        input.oninput=()=>{
            if (input.validity.valid) {
                current=input.valueAsNumber;
                set(current);
                update();
            }
        };
        return input;
    }

    function renderRows() {
        $('#lines').replaceChildren();
        keys.forEach((key,i)=>{
            const line=element('div','','estimate-row');
            line.id='line-'+key;
            const desc=element('div',labels[key]);
            desc.style.setProperty('--color',colors[i]);
            desc.append(element('small'));
            const box=element('div');
            const reset=element('button','Вернуть расчёт','plain');
            reset.type='button';
            reset.onclick=()=>{delete state.edits[key];setMessage('');update();};
            box.append(amountInput(labels[key],0,v=>state.edits[key]=v), reset);
            line.append(desc,box);
            $('#lines').append(line);
        });
        $('#extras').replaceChildren();
        state.extras.forEach((row,i)=>{
            const line=element('div','','estimate-row extra');
            const name=element('input');
            Object.assign(name,{required:true,maxLength:80,value:row.name,placeholder:'Название расхода'});
            name.setAttribute('aria-label','Название расхода '+(i+1));
            name.oninput=()=>{row.name=name.value;update();};
            const remove=element('button','Удалить','plain');
            remove.type='button';
            remove.onclick=()=>{state.extras.splice(i,1);setMessage('');renderRows();update();};
            line.append(name,amountInput('Доплата '+(i+1),row.amount,v=>row.amount=v),remove);
            $('#extras').append(line);
        });
    }

    function sync() {
        $('#area-slider').value=$('#floor-area').value=state.area;
        all('.wizard input[type=radio]').forEach(input=>input.checked=state[input.name]===input.value);
        all('[data-key]').forEach(el=>el.value=state[el.dataset.key]);
        renderRows();
        update();
    }
    function valid() {
        const bad = $('[data-pane]:not([hidden]) input:invalid');
        if (bad) bad.reportValidity();
        return !bad;
    }
    if ('IntersectionObserver' in window) {
        new IntersectionObserver(([entry])=>{
            $('.mobile-cost').classList.toggle('offscreen',entry.isIntersecting);
        }).observe($('.totals'));
    }
    function show(next,scroll=true) {
        if (!valid()) return;
        step=next;
        all('[data-pane]').forEach(el=>el.hidden=Number(el.dataset.pane)!==step);
        all('.progress-steps button').forEach(btn=>{
            if (+btn.dataset.step===step) btn.setAttribute('aria-current','step');
            else btn.removeAttribute('aria-current');
        });
        $('.overview').hidden=step!==1;
        $('.distribution').hidden=$('.downloads').hidden=step!==3;
        $('.subtotals').hidden=$('.totals h2').hidden=step===3;
        root.dataset.stage=step;
        if (step===3) form.dispatchEvent(new CustomEvent('calculated'));
        if (scroll) $('.progress-steps').scrollIntoView({block:'start'});
    }
    all('.wizard [data-step]').forEach(btn=>btn.onclick=()=>show(+btn.dataset.step));
    form.onsubmit=e=>e.preventDefault();
    form.addEventListener('input',()=>setMessage(''));
    all('#floor-area,#area-slider').forEach(el=>el.oninput=()=>{
        if (el.validity.valid) {
            state.area=el.valueAsNumber;
            $(el.id==='floor-area'?'#area-slider':'#floor-area').value=state.area;
            update();
        }
    });
    all('.wizard input[type=radio],[data-key]').forEach(input=>input.onchange=()=>{
        state[input.dataset.key || input.name]=input.value;
        sync();
    });
    all('[data-part]').forEach(btn=>btn.onclick=()=>{
        const input=$('[data-key="'+btn.dataset.part+'"]');
        input.focus();
        try {input.showPicker?.();} catch {input.scrollIntoView({block:'nearest'});}
    });
    $('#add').onclick=()=>{
        if (!valid() || state.extras.length>=20) return;
        state.extras.push({name:'',amount:0});
        setMessage('');renderRows();update();
        $('#extras .extra:last-child input').focus();
    };
    $('#reset').onclick=()=>{
        if (!confirm('Сбросить параметры и ручные изменения?')) return;
        state=json('#initial'); setMessage('');$('#estimate-name').value='Мой дом';sync();show(1);
    };
    const sessionKey='house-before-login';
    $('.login-save')?.addEventListener('click',event=>{
        if (!valid()) {event.preventDefault();return;}
        sessionStorage.setItem(sessionKey,JSON.stringify({state,step,name:$('#estimate-name').value}));
    });
    if (root.dataset.user==='yes' && sessionStorage.getItem(sessionKey)) {
        const saved=JSON.parse(sessionStorage.getItem(sessionKey));
        sessionStorage.removeItem(sessionKey);
        if (Object.keys(options).every(k=>options[k].some(v=>v.code===saved.state[k]))) {
            state=saved.state;step=saved.step;$('#estimate-name').value=saved.name;
            $('.saving').open=true;setMessage('Проверьте сумму и подтвердите сохранение.');
        }
    }
    all('[data-action]').forEach(button=>button.onclick=async()=>{
        if (!valid()) return;
        const action=button.dataset.action;
        const name=$('#estimate-name').value.trim() || 'Мой дом';
        button.disabled=true;
        setMessage('Подготовка…');
        try {
            const response=await fetch(root.dataset.home+action+'/',{
                method:'POST',headers:{'Content-Type':'application/json','X-CSRFToken':form.elements.csrfmiddlewaretoken.value},
                body:JSON.stringify({state,name,amounts})});
            if (!response.ok) {
                setMessage((await response.json()).error); return;
            }
            if (action==='save') {
                const item=await response.json();
                const link=element('a','Открыть сохранённую смету →');
                link.href=item.url;feedback.replaceChildren(link);
            } else {
                const file = await response.blob();
                const expectedType = action === 'pdf'
                    ? 'application/pdf'
                    : 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet';
                if (!file.size || file.type !== expectedType) throw new Error('Invalid export');
                const link=element('a');
                link.href=URL.createObjectURL(file);
                link.download='gorod-pozadi.'+action;
                link.click();setTimeout(()=>URL.revokeObjectURL(link.href),30000);
                form.dispatchEvent(new CustomEvent('estimate-exported', {detail: action}));
                setMessage('Смета подготовлена.');
            }
        } catch {setMessage('Не удалось завершить операцию. Обновите страницу и попробуйте снова.');}
        finally {button.disabled=false;}
    });
    sync();show(step,false);
})();
