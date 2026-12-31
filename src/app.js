import {filterRecords} from '/search.mjs';
import {sessionUser} from '/announcements.js';
import {batchDescriptionSections, displayDate, displayMoney, sourceText, planName, planFeatures, textNotes, metadataParts, conflictingPrice, testingFlag} from '/batch-display.mjs';
import '/users.js';

const $ = selector => document.querySelector(selector);
const elements = {results: $('#results'), search: $('#search'), group: $('#group'), fill: $('#filled-by'), dialog: $('#details')};
let directory = {forms: [], escalations: []};
let state = 'loading';
let selectedView = 'all';
let opener;
let directoryGeneration = 0;
const batchPageSize = 50;
let batchOffset = 0;
let batchRequest = 0;
let batchSearchTimer;
let batchSearchController;
let catalogStatusRequest = 0;
let testSeriesTimer;
let testSeriesRequest = 0;
let testSeriesController;
const catalogFilters = ['exam','class','board','language','mode','category'];
const sessionEnded = 'Your session has ended. Sign in again with your @pw.live Google account.';

function node(tag, className, value) {
  const el = document.createElement(tag);
  if (className) el.className = className;
  if (value !== undefined && value !== null) el.textContent = value;
  return el;
}

function external(label, url, className = 'source-link') {
  const el = node('a', className, label);
  try {
    const parsed = new URL(url);
    if (parsed.protocol !== 'https:' || parsed.username || parsed.password) throw new Error('Unsafe URL');
    el.href = parsed.href;
    el.target = '_blank';
    el.rel = 'noopener noreferrer';
    el.setAttribute('aria-label', `${label} (opens in a new tab)`);
    return el;
  } catch {
    return node('span', 'muted', 'Link unavailable');
  }
}

function observed(value) {
  if (!value || Number.isNaN(Date.parse(value))) return 'Not available';
  return new Intl.DateTimeFormat('en-IN', {dateStyle: 'medium', timeStyle: 'short', timeZone: 'Asia/Kolkata'}).format(new Date(value)) + ' IST';
}

function sourceBlock(record) {
  const wrap = node('div', 'source-block');
  wrap.append(external(`${record.source.tab.trim()} · row ${record.source.row} ↗`, record.source.url),
    node('small', '', `Observed ${observed(record.source.observedAt)}`));
  return wrap;
}

function tag(value, extra = '') { return node('span', `tag ${extra}`, value); }

function showDetails(record, button) {
  opener = button;
  const target = $('#detail-content');
  target.replaceChildren();
  const badges = node('div', 'badges');
  badges.append(tag(record.group), tag(record.kind === 'form' ? `Filled by ${record.filledBy}` : 'Escalation directory', record.filledBy === 'Agent' ? 'agent' : ''));
  const heading = node('h2', '', record.name); heading.id = 'details-title';
  target.append(badges, heading);
  if (record.kind === 'form') {
    target.append(node('h3', '', 'When to use this form'), node('p', 'verbatim', record.purpose), external('Open original form ↗', record.url, 'primary-link'));
    target.append(node('p', 'muted small', 'The link is listed in the source directory. Destination access has not been checked.'));
    if (record.tracker?.title) {
      target.append(node('h3', '', 'Related tracker'), node('p', '', record.tracker.title));
      target.append(record.tracker.url ? external('Open related tracker ↗', record.tracker.url) : node('p', 'muted small', 'The source lists a tracker title without a link.'));
    }
  } else {
    target.append(node('p', 'muted', 'Contacts appear as supplied in the directory. Names without email addresses have been kept as names.'));
    const list = node('dl', 'contacts');
    for (const contact of record.contacts) {
      list.append(node('dt', '', contact.role), node('dd', 'verbatim', contact.value?.text || 'Not supplied'));
    }
    target.append(list);
    if (record.notes?.length) {
      target.append(node('h3', '', 'Additional source notes'));
      record.notes.forEach(note => target.append(node('p', 'verbatim', note)));
    }
  }
  target.append(node('h3', '', 'Source'), sourceBlock(record), node('p', 'muted small', `File last modified: ${observed(record.source.modifiedAt)}. This is not a record review date.`));
  elements.dialog.showModal();
}

function card(record) {
  const card = node('article', 'record');
  const top = node('div', 'record-top');
  const icon = node('div', `record-icon ${record.kind}`, record.kind === 'form' ? '▤' : '↗');
  const badges = node('div', 'badges');
  badges.append(tag(record.group), tag(record.kind === 'form' ? `Filled by ${record.filledBy}` : 'Contact directory', record.filledBy === 'Agent' ? 'agent' : ''));
  top.append(icon, badges);
  card.append(top, node('h3', '', record.name));
  if (record.kind === 'form') {
    card.append(node('p', 'description', record.purpose));
  } else {
    const available = record.contacts.filter(c => c.value);
    const preview = available.slice(0, 2).map(c => `${c.role}: ${c.value.text}`).join('\n');
    card.append(node('p', 'description contact-preview', preview));
  }
  card.append(sourceBlock(record));
  const actions = node('div', 'actions');
  const detail = node('button', 'secondary-button', record.kind === 'form' ? 'View instructions' : 'View contacts');
  detail.type = 'button';
  detail.setAttribute('aria-label', `${detail.textContent}: ${record.name}`);
  detail.addEventListener('click', () => showDetails(record, detail));
  actions.append(detail);
  if (record.kind === 'form') actions.append(external('Open form ↗', record.url, 'open-form'));
  card.append(actions);
  return card;
}

function render() {
  $('#directory-retry').hidden = state !== 'unavailable';
  const records = selectedView === 'forms' ? directory.forms : selectedView === 'escalations' ? directory.escalations : [...directory.forms, ...directory.escalations];
  const hits = filterRecords(records, {query: elements.search.value, group: elements.group.value, filledBy: elements.fill.value});
  $('#result-count').textContent = state === 'available' ? `${hits.length} ${hits.length === 1 ? 'result' : 'results'}` : '';
  $('#results-title').textContent = selectedView === 'forms' ? 'Support forms' : selectedView === 'escalations' ? 'Escalation contacts' : 'Directory';
  elements.results.className = hits.length ? 'records' : '';
  elements.results.replaceChildren();
  if (hits.length && state === 'available') {
    elements.results.append(...hits.map(card));
  } else {
    const messages = {
      loading: ['Loading directory…'],
      not_imported: ['Directory not available yet', 'Support forms and escalation contacts have not been imported yet.'],
      unavailable: ['Directory could not be loaded', 'Try loading the directory again.'],
      available: ['No matching results', 'Try a different search term or clear the filters.'],
      sign_in_required: ['Your internal directory', sessionEnded]
    };
    const [title, description] = messages[state] || messages.unavailable;
    const empty = node('div', 'empty');
    empty.append(node('div', 'empty-icon', '⌕'), node('h3', '', title));
    if (description) empty.append(node('p', '', description));
    elements.results.append(empty);
  }
}

function navigate() {
  const route = location.hash.slice(1);
  if (selectedView === 'batches' && route !== 'batches') {
    clearTimeout(batchSearchTimer);
    batchSearchController?.abort();
    batchRequest++;
  }
  if (selectedView === 'test-series' && route !== 'test-series') {
    clearTimeout(testSeriesTimer);
    testSeriesController?.abort();
  }
  selectedView = ['all', 'forms', 'escalations', 'updates', 'users', 'batches', 'test-series'].includes(route) ? route : 'updates';
  $('#home-quick').hidden = selectedView !== 'updates';
  $('#directory-view').hidden = ['updates','users','batches','test-series'].includes(selectedView);
  $('#batches-view').hidden = selectedView !== 'batches';
  $('#test-series-view').hidden = selectedView !== 'test-series';
  $('#updates-view').hidden = selectedView !== 'updates';
  $('#users-view').hidden = selectedView !== 'users';
  const config = {all: ['Help guides', 'Help guides', 'Find verified forms and escalation references.'],
    forms: ['Forms directory', 'The right form. The right action.', 'Find the source instructions and see who needs to fill the form.'],
    escalations: ['Escalation contacts', 'Find the right contact.', 'Look up category, product and e-commerce contact mappings.'],
    updates: ['Home', 'Help guides', 'Find verified forms and escalation references.'],
    users: ['User access', 'Find the right next step.', 'Look up a form or find an escalation contact, all in one place.'],
    batches: ['Batch details', 'Search the public catalog.', 'Find a batch and check its listed details.'],
    'test-series': ['Test series', 'Test series', 'Find test series and preparation resources from PW.']}[selectedView];
  ['#breadcrumb', '#page-title', '#page-description'].forEach((id, i) => $(id).textContent = config[i]);
  document.querySelectorAll('[data-view]').forEach(a => { if (a.dataset.view === selectedView) a.setAttribute('aria-current', 'page'); else a.removeAttribute('aria-current'); });
  if (selectedView === 'batches') { loadBatches(); loadCatalogStatus(); return; }
  if (selectedView === 'test-series') { if (sessionUser) loadTestSeries(); return; }
  if (['updates','users'].includes(selectedView)) return;
  elements.group.replaceChildren(new Option('All groups', ''));
  const base = selectedView === 'forms' ? directory.forms : selectedView === 'escalations' ? directory.escalations : [...directory.forms, ...directory.escalations];
  [...new Set(base.map(r => r.group))].sort().forEach(group => elements.group.add(new Option(group, group)));
  elements.fill.value = '';
  $('#fill-filter').hidden = selectedView === 'escalations';
  render();
}

elements.search.addEventListener('input', render);
elements.group.addEventListener('change', render);
elements.fill.addEventListener('change', render);
$('#clear').addEventListener('click', () => { elements.search.value = ''; elements.group.value = ''; elements.fill.value = ''; render(); elements.search.focus(); });
$('#close-details').addEventListener('click', () => elements.dialog.close());
elements.dialog.addEventListener('close', () => opener?.focus());
document.addEventListener('keydown', event => {
  const active = document.activeElement;
  if (event.key !== '/' || event.ctrlKey || event.metaKey || event.altKey || elements.dialog.open ||
      active?.isContentEditable || ['INPUT','SELECT','TEXTAREA'].includes(active?.tagName)) return;
  const search = {batches:'#batch-search','test-series':'#test-series-search',
    all:'#search',forms:'#search',escalations:'#search'}[selectedView];
  if (search) {
    event.preventDefault();
    $(search).focus();
  }
});
window.addEventListener('hashchange', navigate);
navigate();

async function loadTestSeries() {
  clearTimeout(testSeriesTimer);
  if (!sessionUser || selectedView !== 'test-series') return;
  testSeriesController?.abort();
  const controller = new AbortController();
  testSeriesController = controller;
  const request = ++testSeriesRequest;
  const results = $('#test-series-results');
  const status = $('#test-series-status');
  const query = $('#test-series-search').value.trim();
  $('#test-series-retry').hidden = true;
  results.replaceChildren();
  status.textContent = 'Loading test series…';
  try {
    const response = await fetch('/api/test-series?' + new URLSearchParams({q: query}), {cache:'no-store',signal:controller.signal});
    if (controller.signal.aborted || request !== testSeriesRequest) return;
    if (response.status === 401) { status.textContent = sessionEnded; return; }
    if (!response.ok) throw new Error('Unavailable');
    const data = await response.json();
    if (request !== testSeriesRequest || selectedView !== 'test-series' || !sessionUser) return;
    if (!Array.isArray(data.items)) throw new Error('Invalid response');
    status.textContent = data.state === 'unavailable' ? 'Test series source unavailable. Please try again.'
      : !data.observedAt ? 'Test series will appear after the first successful collection.'
      : data.items.length ? data.items.length.toLocaleString() + ' results · Source checked ' + observed(data.observedAt)
      : 'No matching test series or resources.';
    if (data.stale) status.textContent += ' Latest refresh failed. Showing the last successful collection.';
    $('#test-series-retry').hidden = data.state !== 'unavailable';
    const isPass = item => item.kind === 'pass' || Boolean(item.key);
    const passes = data.items.filter(isPass);
    const detailsByUrl = data.pageDetails || {};
    for (const [heading, items] of [['NEET test passes', passes.filter(item => item.exam === 'NEET')],
      ['IIT JEE test passes', passes.filter(item => item.exam === 'IIT JEE')],
      ['Other test passes', passes.filter(item => !['NEET','IIT JEE'].includes(item.exam))],
      ['Guides and resources', data.items.filter(item => !isPass(item))]]) {
      if (!items.length) continue;
      const section = node('section', 'test-series-group');
      const cards = node('div', 'batch-results');
      section.append(node('h2', '', heading));
      for (const url of new Set(items.map(item => item.overviewUrl).filter(Boolean))) {
        if (detailsByUrl[url]) section.append(testSeriesDetailsPanel(detailsByUrl[url], 'Exam overview, comparisons and FAQs', url));
      }
      cards.append(...items.map(item => testSeriesCard(item, detailsByUrl[item.sourceUrl])));
      section.append(cards);
      results.append(section);
    }
  } catch {
    if (!controller.signal.aborted && request === testSeriesRequest && selectedView === 'test-series' && sessionUser) {
      status.textContent = 'Test series could not be loaded. Please try again.';
      $('#test-series-retry').hidden = false;
    }
  }
}

function testSeriesDetailsPanel(info, label, sourceUrl) {
  const panel = node('details', 'test-series-details');
  panel.append(node('summary', '', label));
  panel.addEventListener('toggle', () => {
    if (!panel.open || panel.children.length > 1) return;
    const body = node('div', 'test-series-detail-body');
    if (info.stale) body.append(node('p', 'batch-warning', 'Showing details from the last successful refresh.'));
    for (const section of info.sections || []) {
      body.append(node('h4', '', section.title));
      if (section.points.length === 1) body.append(node('p', '', section.points[0]));
      else {
        const list = node('ul');
        for (const point of section.points) list.append(node('li', '', point));
        body.append(list);
      }
    }
    for (const comparison of info.tables || []) {
      const wrapper = node('div', 'test-series-table-wrap');
      wrapper.tabIndex = 0;
      wrapper.setAttribute('aria-label', comparison.title);
      const table = node('table');
      const head = node('thead');
      const header = node('tr');
      for (const value of comparison.headers) {
        const cell = node('th', '', value);
        cell.scope = 'col';
        header.append(cell);
      }
      head.append(header);
      const rows = node('tbody');
      for (const row of comparison.rows) {
        const tr = node('tr');
        for (const cell of row) tr.append(node('td', '', cell));
        rows.append(tr);
      }
      table.append(node('caption', '', comparison.title), head, rows);
      wrapper.append(table);
      body.append(wrapper);
    }
    if (info.faqs?.length) {
      body.append(node('h4', '', 'FAQs'));
      for (const faq of info.faqs) {
        const answer = node('details', 'test-series-faq');
        answer.append(node('summary', '', faq.question), node('p', '', faq.answer));
        body.append(answer);
      }
    }
    body.append(external('Read the full PW page', sourceUrl));
    panel.append(body);
  });
  return panel;
}

function testSeriesCard(item, sourceDetails) {
  const card = node('article', 'batch-card test-series-card');
  card.append(node('h3', '', item.name));
  const context = [item.exam, item.audience].filter(Boolean);
  if (context.length || item.categories?.length)
    card.append(node('p', 'batch-meta', (context.length ? context : item.categories).join(' · ')));
  if (item.summary) card.append(node('p', 'test-series-summary', item.summary));
  if (item.publishedAt && Number.isFinite(Date.parse(item.publishedAt))) {
    const date = new Intl.DateTimeFormat('en-IN', {dateStyle:'medium', timeZone:'Asia/Kolkata'}).format(new Date(item.publishedAt));
    card.append(node('p', 'muted small', 'Published on PW: ' + date));
  }
  const price = item.postDiscountPrice ?? item.price;
  if (price != null) {
    const amount = node('p', 'batch-fee', displayMoney(price, item.currency));
    if (item.price > price) amount.append(node('del', 'muted small', displayMoney(item.price, item.currency)));
    if (item.price > price && item.discountPercent > 0)
      amount.append(node('span', 'test-series-discount', item.discountPercent + '% off'));
    card.append(amount);
  }
  if (item.duration && item.durationType) {
    const unit = item.durationType + (item.duration === 1 ? '' : 's');
    card.append(node('p', 'batch-meta', 'Validity: ' + item.duration + ' ' + unit));
  }
  if (item.offerings?.length) {
    const details = node('details', 'plan-features');
    const list = node('ul', 'plan-feature-list');
    for (const benefit of item.offerings) {
      const row = node('li');
      row.append(node('strong', '', benefit.title));
      if (benefit.detail) row.append(node('span', '', benefit.detail));
      list.append(row);
    }
    details.append(node('summary', '', 'What’s included'), list);
    card.append(details);
  }
  if (sourceDetails && item.overviewUrl !== item.sourceUrl)
    card.append(testSeriesDetailsPanel(sourceDetails, item.kind === 'pass' ? 'Class details and FAQs' : 'Series details and FAQs', item.sourceUrl));
  card.append(external('View on PW', item.sourceUrl));
  return card;
}

$('#test-series-form').addEventListener('submit', event => {
  event.preventDefault();
  loadTestSeries();
});
$('#test-series-search').addEventListener('input', () => {
  clearTimeout(testSeriesTimer);
  testSeriesController?.abort();
  testSeriesRequest++;
  $('#test-series-results').replaceChildren();
  if (sessionUser) testSeriesTimer = setTimeout(loadTestSeries, 350);
});
$('#test-series-retry').addEventListener('click',loadTestSeries);

async function loadBatches() {
  clearTimeout(batchSearchTimer);
  batchSearchController?.abort();
  const controller = new AbortController();
  batchSearchController = controller;
  const request = ++batchRequest;
  $('#batch-retry').hidden = true;
  $('#batch-status').textContent = 'Loading active batches…';
  $('#batch-results').replaceChildren();
  const params = new URLSearchParams({q: $('#batch-search').value.trim(), offset: String(batchOffset)});
  for (const key of catalogFilters) {
    const value = $(`#batch-filter-${key}`).value.trim();
    if (value) params.set(key,value);
  }
  try {
    const response = await fetch(`/api/batches?${params}`, {cache: 'no-store', signal: controller.signal});
    if (request !== batchRequest) return;
    if (response.status === 401) { $('#batch-status').textContent = sessionEnded; return; }
    if (response.status === 400) { $('#batch-status').textContent = 'This search or filter is unsupported. Check the values and retry.'; return; }
    if (!response.ok) throw new Error('Unavailable');
    const data = await response.json();
    if (request !== batchRequest) return;
    if (!Array.isArray(data.items) || !Number.isInteger(data.total)) throw new Error('Invalid response');
    $('#batch-status').textContent = data.state === 'unavailable' ? 'Batch source unavailable. Please try again.'
      : data.state === 'loading' ? 'The first catalog sync is in progress.'
      : data.total ? `${data.total.toLocaleString()} public catalog batches`
      : data.hasSnapshot === false ? 'No catalog snapshot has been imported yet.'
      : 'No matching batches. Try another name, batch code or filter.';
    $('#batch-retry').hidden = data.state !== 'unavailable';
    $('#batch-page').textContent = data.total ? `Showing ${batchOffset + 1}–${Math.min(batchOffset + data.items.length, data.total)} of ${data.total}` : '';
    $('#batch-prev').hidden = batchOffset === 0;
    $('#batch-next').hidden = batchOffset + batchPageSize >= data.total;
    const cards = data.items.map(batch => {
      const article = node('article', 'batch-card');
      article.append(node('h2', '', batch.name));
      const flag = testingFlag(batch.isTestingBatch);
      if (flag) article.append(tag(flag));
      const metadata = metadataParts(batch);
      article.append(node('p', 'batch-meta', metadata.join(' · ') || 'Batch details are limited in the public catalog.'));
      batchIdentity(article,batch);
      const fee = batch.fee || {};
      article.append(node('p', 'batch-fee', `Batch fee: ${displayMoney(fee.total, fee.currency)}`));
      article.append(node('p', 'muted small', `Starts: ${displayDate(batch.startDate)} · Ends: ${displayDate(batch.endDate)}`));
      article.append(node('p', 'muted small', `Registration ends: ${displayDate(batch.registrationEndDate)}`));
      const categories = Array.isArray(batch.categories) ? batch.categories : [];
      const reference = node('details', 'batch-reference');
      reference.append(node('summary', '', 'Source and batch ID'), node('p', 'muted small', `Batch ID: ${batch.batchId}`));
      if (categories.length) reference.append(node('p', 'muted small', `Source categories: ${categories.join(', ')}`));
      if (batch.sourceUrl) reference.append(external('View source record ↗', batch.sourceUrl));
      if (batch.sourceObservedAt) reference.append(node('p', 'muted small', `Catalog snapshot ${observed(batch.sourceObservedAt)}`));
      article.append(reference);
      const details = node('details', 'batch-plan-details');
      details.append(node('summary', '', 'View plan prices and details'));
      const content = node('div', 'batch-plan-content');
      details.append(content);
      let loaded = false;
      let pending;
      async function loadDetails() {
        if (!details.open || loaded || pending || controller.signal.aborted || request !== batchRequest) return;
        const detailController = new AbortController();
        pending = detailController;
        const abort = () => detailController.abort();
        controller.signal.addEventListener('abort', abort, {once:true});
        content.textContent = 'Loading plan details…';
        try {
          const response = await fetch(`/api/batches/detail?id=${encodeURIComponent(batch.batchId)}`, {cache:'no-store',signal:detailController.signal});
          if (!response.ok) throw new Error('Details unavailable');
          const item = await response.json();
          if (detailController.signal.aborted || request !== batchRequest || !sessionUser) return;
          content.replaceChildren();
          const section = (title, open = false) => {
            const wrapper = node('details', 'batch-section');
            wrapper.open = open;
            wrapper.append(node('summary', '', title));
            const body = node('div', 'batch-section-body');
            wrapper.append(body); content.append(wrapper);
            return body;
          };
          const featuresBody=section('Features', true), aboutBody=section('About'), scheduleBody=section('Schedule'),
                teachersBody=section('Teachers'), freeBody=section('Free Content'), moreBody=section('More Details');
          const detail = item.detailSnapshot;
          if (detail?.status === 'stale') moreBody.append(node('p', 'batch-warning', 'Batch details are from an earlier sync; the latest refresh failed.'));
          const source = detail?.data || item;
          const currentFlag = testingFlag(Object.hasOwn(item,'isTestingBatch') ? item.isTestingBatch : batch.isTestingBatch);
          if (currentFlag) moreBody.append(tag(currentFlag));
          batchIdentity(moreBody, {...batch,...item});
          const descriptions = batchDescriptionSections(detail?.sections?.descriptionBlocks,
            [source.shortDescription || item.shortDescription, source.description || item.description]);
          const sectionSubjects = Array.isArray(detail?.sections?.subjects) ? detail.sections.subjects : [];
          const rootSchedules = Array.isArray(detail?.sections?.schedules) ? detail.sections.schedules : [];
          const oldSubjects = Array.isArray(source.subjects) ? source.subjects.map(subject => typeof subject?.name === 'string' ? subject.name.trim() : '').filter(Boolean) : [];
          const subjects = sectionSubjects.map(subject => subject.name).filter(Boolean);
          const overview = node('ul', 'batch-overview');
          if ((subjects.length || oldSubjects.length) && !descriptions.about.some(text => /^Subjects\s*:/i.test(text)))
            descriptions.about.push('Subjects: ' + [...new Set(subjects.length ? subjects : oldSubjects)].join(', '));
          for (const text of descriptions.about) {
            const row = node('li');
            const field = text.match(/^([^:]{1,32}):\s*(.+)$/);
            if (field && !field[2].startsWith('//')) row.append(node('strong', '', field[1]), node('span', '', field[2]));
            else row.append(node('span', '', text));
            overview.append(row);
          }
          if (descriptions.about.length) aboutBody.append(overview);
          for (const link of Array.isArray(source.descriptionLinks) ? source.descriptionLinks : [])
            if (link?.label && link?.url) aboutBody.append(external(link.label, link.url));
          if (!descriptions.about.length) aboutBody.append(node('p','muted small','Batch description is not available in this snapshot.'));
          scheduleBody.append(node('p','',`Batch starts: ${displayDate(batch.startDate)}`), node('p','',`Batch access ends: ${displayDate(batch.endDate)}`), node('p','',`Registration closes: ${displayDate(batch.registrationEndDate)}`));
          let scheduleCount=0;
          for (const entry of rootSchedules) {
            const parts = [['day','Day'],['days','Days'],['startTime','Starts'],['endTime','Ends'],['startDate','Start date'],['endDate','End date'],['timezone','Time zone'],['description','Details']]
              .filter(([key]) => entry[key] !== null && entry[key] !== undefined && entry[key] !== '')
              .map(([key,label]) => `${label}: ${typeof entry[key] === 'string' && /^\d{4}-\d{2}-\d{2}/.test(entry[key]) ? displayDate(entry[key]) : String(entry[key])}`);
            if (parts.length) { scheduleBody.append(node('p','',parts.join(' · '))); scheduleCount++; }
          }
          for (const subject of sectionSubjects) {
            const count = subject.lectureCount;
            if (subject.name && Number.isInteger(count) && count >= 0) {
              const teachers = (subject.teachers || []).map(teacher => teacher.name).filter(Boolean);
              const row = `${subject.name}: ${count} ${count === 1 ? 'lecture' : 'lectures'}`;
              scheduleBody.append(node('p','',teachers.length ? row + ' · ' + teachers.join(', ') : row));
              scheduleCount++;
            }
          }
          for (const subject of sectionSubjects) for (const entry of Array.isArray(subject.schedules) ? subject.schedules : []) {
            const parts = [['day','Day'],['days','Days'],['startTime','Starts'],['endTime','Ends'],['startDate','Start date'],['endDate','End date'],['timezone','Time zone'],['description','Details']]
              .filter(([key]) => entry[key] !== null && entry[key] !== undefined && entry[key] !== '')
              .map(([key,label]) => `${label}: ${typeof entry[key] === 'string' && /^\d{4}-\d{2}-\d{2}/.test(entry[key]) ? displayDate(entry[key]) : String(entry[key])}`);
            if (parts.length) { scheduleBody.append(node('p','',`${subject.name || 'Subject'} · ${parts.join(' · ')}`)); scheduleCount++; }
          }
          if (!scheduleCount) scheduleBody.append(node('p','muted small','Subject lecture counts and a class-by-class timetable were not included in this snapshot.'));
          const teacherKeys = new Set();
          for (const subject of sectionSubjects) for (const teacher of Array.isArray(subject.teachers) ? subject.teachers : []) {
            if (!teacher.name) continue;
            const label = `${teacher.name}${teacher.subject || subject.name ? ` · ${teacher.subject || subject.name}` : ''}`;
            if (!teacherKeys.has(label)) { teachersBody.append(node('p','',label)); teacherKeys.add(label); }
          }
          if (!teacherKeys.size) teachersBody.append(node('p','muted small','Teacher details are not available in this snapshot.'));
          if (descriptions.notes.length) {
            const list=node('ol','batch-description-list');
            for (const paragraph of descriptions.notes) list.append(node('li','',paragraph));
            moreBody.append(list);
          }
          const free=item.freeContentSnapshot;
          if (!free || free.status==='unavailable') freeBody.append(node('p','muted small','Free content is not available in this snapshot.'));
          else {
            if (free.status==='stale') freeBody.append(node('p','batch-warning','Showing a previous snapshot; the latest free content refresh failed.'));
            if (free.observedAt) freeBody.append(node('p','muted small',`Observed ${observed(free.observedAt)}. Open the PW source for viewing availability.`));
            const items=Array.isArray(free.items) ? free.items : [];
            if (!items.length) freeBody.append(node('p','muted small','No free content was returned by the public source.'));
            else {
              const list=node('ul','plan-feature-list');
              for (const entry of items) if (entry?.title) list.append(node('li','',`${entry.title}${entry.subject ? ` · ${entry.subject}` : ''}${entry.teacherName ? ` · ${entry.teacherName}` : ''}${entry.duration ? ` · ${entry.duration}` : ''}`));
              freeBody.append(list);
            }
          }
          for (const [label,value] of [['Board',source.board],['Mode',source.mode],['Validity',source.validTill ? displayDate(source.validTill) : null],['Batch ID',batch.batchId]])
            if (value) moreBody.append(node('p','',`${label}: ${value}`));
          if (item.changedAt) moreBody.append(node('p','muted small',`Last catalog change: ${observed(item.changedAt)}`));
          const snapshot = item.planSnapshot;
          if (!snapshot || snapshot.status === 'unavailable') featuresBody.append(node('p', 'batch-warning', 'Plan details are not available in the latest sync.'));
          else {
            featuresBody.append(node('p', 'muted small', `${snapshot.status === 'stale' ? 'Previous plan data; latest refresh failed.' : 'Public plan snapshot.'}${snapshot.observedAt ? ` Observed ${observed(snapshot.observedAt)}.` : ''} Amounts are rounded to two decimal places. Confirm on the source before advising students.`));
            if (!Array.isArray(snapshot.plans) || !snapshot.plans.length) featuresBody.append(node('p', '', 'No plans were listed in this public response.'));
            for (const plan of Array.isArray(snapshot.plans) ? snapshot.plans : []) {
              if (!plan || typeof plan !== 'object') continue;
              const card = node('section', 'batch-plan');
              card.append(node('h3', '', planName(plan)));
              card.append(node('p', 'plan-price', `Advertised total: ${displayMoney(plan.total, plan.currency)}`));
              if (plan.price !== null && plan.price !== undefined) card.append(node('p', 'muted small', `Listed price: ${displayMoney(plan.price, plan.currency)}`));
              if (conflictingPrice(plan.priceAfterDiscount, plan.total))
                card.append(node('p', 'batch-warning', `Other source price after discount: ${displayMoney(plan.priceAfterDiscount, plan.currency)}. It differs from the advertised total; verify on the source.`));
              if (typeof plan.status === 'string' && plan.status) card.append(node('p', 'muted small', `Source status: ${plan.status}`));
              const features = planFeatures(plan.tableItems);
              if (features.length) {
                const featureDetails=node('details','plan-features'); featureDetails.append(node('summary','',`Plan features (${features.length})`));
                for (const [flag,label] of [[true,'Included'],[false,'Not included'],[null,'Inclusion not specified']]) {
                  const entries=features.filter(feature=>feature.included===flag); if (!entries.length) continue;
                  featureDetails.append(node('h4','',label)); const list=node('ul','plan-feature-list');
                  for (const feature of entries) list.append(node('li','',feature.description ? `${feature.label} — ${feature.description}` : feature.label));
                  featureDetails.append(list);
                }
                card.append(featureDetails);
              }
              const notes=[...new Set([plan.descriptionPointers,plan.description,plan.note,plan.notes,plan.features,plan.benefits,plan.termsAndConditions].flatMap(textNotes))];
              if (notes.length) { const noteDetails=node('details','plan-notes'); noteDetails.append(node('summary','','Plan notes')); const list=node('ul','plan-feature-list'); for (const note of notes) list.append(node('li','',note)); noteDetails.append(list); card.append(noteDetails); }
              featuresBody.append(card);
            }
            if (Array.isArray(snapshot.comparisonTable)) {
              const descriptions=snapshot.comparisonTable.flatMap(group => Array.isArray(group?.offering) ? group.offering : []).filter(entry => sourceText(entry?.displayName) && sourceText(entry?.description));
              if (descriptions.length) { const more=node('details','plan-notes'); more.append(node('summary','','Source feature descriptions')); for (const entry of descriptions) more.append(node('p','',`${sourceText(entry.displayName)}: ${sourceText(entry.description)}`)); featuresBody.append(more); }
            }
          }
          loaded = true;
        } catch {
          if (!detailController.signal.aborted && request === batchRequest) {
            const retry = node('button','secondary-button','Retry loading plan details');
            retry.type = 'button';
            retry.addEventListener('click',loadDetails);
            content.replaceChildren(node('p','muted small','Plan details could not be loaded.'),retry);
          }
        } finally {
          controller.signal.removeEventListener('abort',abort);
          if (pending === detailController) pending = null;
        }
      }
      details.addEventListener('toggle', () => {
        if (details.open) return loadDetails();
        if (pending) {
          pending.abort();
          pending = null;
          content.replaceChildren();
        }
      });
      article.append(details);
      return article;
    });
    $('#batch-results').replaceChildren(...cards);
  } catch {
    if (request === batchRequest && !controller.signal.aborted) {
      $('#batch-status').textContent = 'Batch source unavailable. Please try again.';
      $('#batch-retry').hidden = false;
    }
  }
}
function batchIdentity(target,batch) {
  for (const [label,value] of [['Batch code',batch.batchCode],['Type',batch.type],['Source status',batch.status]]) {
    if (value) target.append(node('p','muted small',label + ': ' + value));
  }
}
async function loadCatalogStatus() {
  const request = ++catalogStatusRequest;
  try {
    const response = await fetch('/api/catalog/status', {cache: 'no-store'});
    if (request !== catalogStatusRequest) return;
    if (!response.ok) throw new Error('Catalog status unavailable');
    const status = await response.json();
    if (request !== catalogStatusRequest) return;
    const last = status.lastSuccess;
    const latest = status.latestAttempt;
    if (!last) {
      $('#catalog-sync-status').textContent = latest?.status === 'failed'
        ? `No successful catalog sync yet. Latest attempt failed (${latest.errorCode || 'see Actions log'}).`
        : 'No successful catalog sync yet. Batch data will appear after the first successful run.';
      return;
    }
    const summary = last.summary || {};
    const count = Number.isInteger(summary.activeBatches) ? summary.activeBatches.toLocaleString() : status.batchCount.toLocaleString();
    const hoursSinceSuccess = (Date.now() - Date.parse(last.finishedAt)) / 3600000;
    const hoursSinceStart = (Date.now() - Date.parse(latest?.startedAt)) / 3600000;
    let note = '';
    if (latest?.status === 'failed') note = ' Latest attempt failed (' + (latest.errorCode || 'see Actions log') + ').';
    if (latest?.status === 'running') note = hoursSinceStart >= 1.5 ? ' Latest attempt appears interrupted.' : ' Refresh in progress.';
    if (hoursSinceSuccess >= 30) note += ' Catalog is overdue for its daily refresh.';
    if (summary.detailSnapshotsUnavailable > 0) note += ' Some batch details could not be refreshed.';
    $('#catalog-sync-status').textContent = `Last successful sync: ${observed(last.finishedAt)} · ${count} active batches.${note}`;
  } catch {
    if (request === catalogStatusRequest) $('#catalog-sync-status').textContent = 'Catalog sync status is temporarily unavailable.';
  }
}
$('#batch-search-button').addEventListener('click', () => { batchOffset = 0; loadBatches(); });
$('#batch-retry').addEventListener('click',loadBatches);
$('#batch-filters').addEventListener('submit', event => { event.preventDefault(); batchOffset = 0; loadBatches(); });
$('#batch-clear-filters').addEventListener('click', () => { $('#batch-filters').reset(); batchOffset = 0; loadBatches(); });
$('#batch-search').addEventListener('input', event => {
  clearTimeout(batchSearchTimer);
  batchRequest += 1;
  batchSearchController?.abort();
  batchOffset = 0;
  $('#batch-results').replaceChildren();
  $('#batch-status').textContent = 'Searching batches…';
  $('#batch-page').textContent = '';
  $('#batch-prev').hidden = $('#batch-next').hidden = true;
  if (!event.isComposing) batchSearchTimer = setTimeout(() => { if (sessionUser) loadBatches(); }, 350);
});
$('#batch-search').addEventListener('compositionend', () => {
  clearTimeout(batchSearchTimer);
  batchSearchTimer = setTimeout(() => { if (sessionUser) loadBatches(); }, 350);
});
window.addEventListener('sst:open-batch', event => {
  if (!sessionUser || typeof event.detail !== 'string' || !/^[0-9a-f]{24}$/.test(event.detail)) return;
  $('#batch-search').value = event.detail;
  $('#batch-filters').reset();
  batchOffset = 0;
  if (location.hash === '#batches') loadBatches();
  else location.hash = '#batches';
});
$('#batch-search').addEventListener('keydown', event => { if (event.key === 'Enter') { event.preventDefault(); batchOffset = 0; loadBatches(); } });
$('#batch-prev').addEventListener('click', () => { batchOffset = Math.max(0, batchOffset - batchPageSize); loadBatches(); });
$('#batch-next').addEventListener('click', () => { batchOffset += batchPageSize; loadBatches(); });
async function loadDirectory() {
const generation=++directoryGeneration;
try {
  const response = await fetch('/api/directory', {cache: 'no-store'});
  if(generation!==directoryGeneration)return;
  if(response.status===401){directory={forms:[],escalations:[]};state='sign_in_required';render();return;}
  if (!response.ok) throw new Error('Unavailable');
  const payload = await response.json();
  if(generation!==directoryGeneration)return;
  if (!Array.isArray(payload.forms) || !Array.isArray(payload.escalations)) throw new Error('Invalid directory');
  directory = payload;
  state = payload.state || 'available';
  $('#observation').textContent = directory.observedAt ? `Source snapshot observed ${observed(directory.observedAt)}` : 'Source observation unavailable';
} catch { if(generation!==directoryGeneration)return;state = 'unavailable'; }
navigate();
}
$('#directory-retry').addEventListener('click',loadDirectory);
window.addEventListener('sst:session',()=>{
  clearTimeout(testSeriesTimer);
  testSeriesController?.abort();
  testSeriesRequest++;
  $('#test-series-results').replaceChildren();
  $('#test-series-status').textContent = '';
  clearTimeout(batchSearchTimer);
  batchSearchController?.abort();
  batchRequest += 1;
  catalogStatusRequest += 1;
  $('#batch-results').replaceChildren();
  $('#batch-status').textContent = '';
  $('#catalog-sync-status').textContent = '';
  $('#batch-prev').hidden = $('#batch-next').hidden = true;
  $('#batch-page').textContent = '';
  if(sessionUser){loadDirectory();return;}
  directoryGeneration+=1;directory={forms:[],escalations:[]};state='sign_in_required';
  if(elements.dialog.open)elements.dialog.close();
  $('#detail-content').replaceChildren();$('#observation').textContent='Source observation unavailable';render();
});
if (sessionUser) await loadDirectory();
else { state = 'sign_in_required'; render(); }
