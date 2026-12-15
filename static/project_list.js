(() => {
  const root = document.querySelector('.pb-list');
  if (!root) return;
  const $ = id => document.getElementById(id);
  const input = $('live-search-input'), tbody = $('projects-tbody'), cards = $('card-view-container');
  const form = $('filter-form'), country = form.elements.country, language = form.elements.language;
  const initialCountry = country.value, initialLanguage = language.value;
  const initialRows = tbody.innerHTML, initialCount = $('project-count-text').textContent;
  let mode = matchMedia('(max-width: 767px)').matches ? 'grid' : 'table', timer, controller, sequence = 0;
  const el = (tag, text, cls) => { const n = document.createElement(tag); if (text != null) n.textContent = text; if (cls) n.className = cls; return n; };
  const value = v => v == null || v === '' ? '—' : String(v);
  function link(url, text, cls) { const a = el('a', text, cls); a.href = url; return a; }
  function detailUrl(p) {
    if (p.detail_url) { const u = new URL(p.detail_url, location.origin); if (u.origin === location.origin && /^https?:$/.test(u.protocol)) return u.href; }
    if (!/^\d+$/.test(String(p.id))) throw new Error('Ungültige Projekt-ID');
    return root.dataset.detailUrl.replace(/\/0(?=\/|$)/, '/' + p.id);
  }
  function highlight(node, text, query) {
    text = value(text); if (!query) { node.textContent = text; return; }
    const re = new RegExp(query.replace(/[.*+?^${}()|[\]\\]/g, '\\$&'), 'gi');
    let last = 0; for (const m of text.matchAll(re)) { node.append(document.createTextNode(text.slice(last, m.index)), el('mark', m[0])); last = m.index + m[0].length; } node.append(document.createTextNode(text.slice(last)));
  }
  function rebuildCards() {
    cards.replaceChildren();
    for (const row of tbody.querySelectorAll('[data-project-row]')) {
      const c = row.cells, url = c[1].querySelector('a').href, card = el('article', null, 'pb-list-card');
      const top = el('div', null, 'pb-list-card-top'); top.append(el('span', c[0].textContent, 'pb-list-number'), el('span', c[4].textContent, 'pb-list-badge'));
      const h = el('h2'); h.append(link(url, c[1].textContent, 'pb-list-title'));
      const dl = el('dl'); for (const [label, i] of [['Land',2],['Standort',3],['Startdatum',5],['Enddatum',6],['Bilder',7]]) { const d = el('div'); d.append(el('dt',label),el('dd',c[i].textContent)); dl.append(d); }
      card.append(top,h,dl,link(url,'Projekt anzeigen →','pb-list-card-bottom')); cards.append(card);
    }
    const empty = !tbody.querySelector('[data-project-row]'); $('empty-state').hidden = !empty; $('table-view-container').hidden = empty || mode !== 'table'; cards.hidden = empty || mode !== 'grid';
  }
  function setMode(next) { mode = next; $('view-table-btn').setAttribute('aria-pressed',String(mode==='table')); $('view-grid-btn').setAttribute('aria-pressed',String(mode==='grid')); rebuildCards(); }
  $('view-table-btn').onclick = () => setMode('table'); $('view-grid-btn').onclick = () => setMode('grid');
  tbody.addEventListener('click', e => { const row = e.target.closest('[data-project-row]'); if (row && !e.target.closest('a,button') && !window.getSelection().toString()) location.href = row.cells[1].querySelector('a').href; });
  function chips(query,count) { const box = $('active-filter-chips'); box.replaceChildren(); for (const text of [query && 'Suche: '+query, country.value && 'Land: '+country.selectedOptions[0].text, language.value && 'Sprache: '+language.selectedOptions[0].text]) if(text) box.append(el('span',text,'pb-list-badge')); $('active-filter-bar').hidden = !box.children.length; $('search-results-count').textContent = count+' Ergebnisse'; }
  function renderRows(results,query) { const fragment = document.createDocumentFragment(); for (const p of results) { const row = el('tr'); row.dataset.projectRow=''; const url=detailUrl(p); const fields=[p.project_number,p.project_title,p.country,p.location,p.language,p.date_from,p.date_until,p.images_count]; fields.forEach((v,i)=>{const td=el('td'); if(i===1){const a=link(url,'','pb-list-title');highlight(a,v,query);td.append(a);}else if(i===0||i===4){const s=el('span',null,i===0?'pb-list-number':'pb-list-badge');highlight(s,v,query);td.append(s);}else highlight(td,v,query);row.append(td);}); const td=el('td'); const a=link(url,'›','pb-list-open');a.setAttribute('aria-label','Projekt anzeigen');td.append(a);row.append(td);fragment.append(row); } tbody.replaceChildren(fragment); rebuildCards(); }
  function pagination(data,query) { const box=$('pagination-list');box.replaceChildren();const page=Number(data.page),total=Number(data.total_pages);function add(text,n){const b=el('button',text);b.type='button';b.onclick=()=>{search(query,n);window.scrollTo({top:0});};box.append(b);} if(data.has_previous){add('« Erste',1);add('‹ Vorherige',data.previous_page);}for(let n=Math.max(1,page-2);n<=Math.min(total,page+2);n++){if(n===page){const s=el('span',n);s.setAttribute('aria-current','page');box.append(s);}else add(n,n);}if(data.has_next){add('Nächste ›',data.next_page);add('Letzte »',total);} $('pagination-info').textContent=`Seite ${page} von ${total} (Gesamt: ${data.count} Projekte)`; }
  async function search(query,page=1){ const token=++sequence;controller?.abort();controller=new AbortController();const url=new URL(root.dataset.searchUrl,location.origin);url.searchParams.set('q',query);url.searchParams.set('page',page);if(country.value)url.searchParams.set('country',country.value);if(language.value)url.searchParams.set('language',language.value);root.setAttribute('aria-busy','true');$('pb-list-error').hidden=true;try{const response=await fetch(url,{signal:controller.signal,headers:{Accept:'application/json'}});if(!response.ok)throw new Error('HTTP '+response.status);const data=await response.json();if(token!==sequence)return;renderRows(data.results,query);pagination(data,query);$('project-count-text').textContent=data.count;chips(query,data.count);$('static-pagination-content').hidden=true;$('dynamic-pagination-content').hidden=false;}catch(e){if(e.name==='AbortError'||token!==sequence)return;$('pb-list-error').textContent='Fehler bei der Suche. Bitte versuchen Sie es erneut.';$('pb-list-error').hidden=false;}finally{if(token===sequence)root.removeAttribute('aria-busy');} }
  input.addEventListener('input',()=>{clearTimeout(timer);++sequence;controller?.abort();root.removeAttribute('aria-busy');const q=input.value.trim();if(!q&&country.value===initialCountry&&language.value===initialLanguage){tbody.innerHTML=initialRows;$('project-count-text').textContent=initialCount;$('static-pagination-content').hidden=false;$('dynamic-pagination-content').hidden=true;$('pb-list-error').hidden=true;chips('',initialCount);rebuildCards();return;}timer=setTimeout(()=>search(q),300);});
  form.addEventListener('submit',e=>{if(input.value.trim()){e.preventDefault();clearTimeout(timer);search(input.value.trim());}});
  setMode(mode);chips('',initialCount);
})();
