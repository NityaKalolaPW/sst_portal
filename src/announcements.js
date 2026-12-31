const $ = selector => document.querySelector(selector);
let user = null;
export {user as sessionUser};
let cursor = null;
let nextBefore = null;
let generation = 0;
let refreshing = false;
let refreshQueued = false;
let lastFeed = '';
let lastUnread = null;
let publication = null;
let searchTimer;
let googleLibrary;
let signInGeneration = 0;
let signInWatchdog;
let signInExpiry;
let sessionCheckInFlight = false;
let batchAlertOffset = 0;
let batchAlertRequest = 0;

function loadGoogleLibrary() {
  if (window.google?.accounts?.id) return Promise.resolve();
  if (!googleLibrary) googleLibrary = new Promise((resolve, reject) => {
    const script = document.createElement('script');
    script.src = 'https://accounts.google.com/gsi/client';
    script.async = true;
    script.referrerPolicy = 'strict-origin-when-cross-origin';
    script.onload = resolve;
    script.onerror = () => { script.remove(); googleLibrary = null; reject(new Error('Google sign-in could not load. Check your connection and retry.')); };
    document.head.append(script);
  });
  return googleLibrary;
}

async function prepareGoogleSignIn() {
  const returnError = new URLSearchParams(location.search).get('error');
  if (returnError === 'DomainNotAllowed' || returnError === 'SignInFailed') history.replaceState(null, '', '/#updates');
  const version = ++signInGeneration;
  clearTimeout(signInWatchdog);
  clearTimeout(signInExpiry);
  if (user) return;
  const status = $('#signin-status'), button = $('#google-signin-button');
  $('#login-layout').hidden = false;
  $('#signin-panel').hidden = false;
  $('#retry-signin').hidden = true;
  button.replaceChildren();
  status.textContent = returnError === 'DomainNotAllowed'
    ? 'Only @pw.live Google accounts are allowed to sign in.'
    : returnError === 'SignInFailed' ? 'Google sign-in could not be completed. Please retry.' : 'Preparing Google sign-in…';
  try {
    if (!returnError) status.textContent = 'Connecting to the workspace. If it was idle, startup may take a minute.';
    let config;
    const connectionStarted = Date.now();
    for (let attempt = 0; attempt < 3; attempt++) {
      try { config = await api('/api/auth/config'); break; }
      catch (error) {
        if (user || version !== signInGeneration) return;
        if (attempt === 2 || Date.now() - connectionStarted >= 65000 || (error.status && ![502,503,504].includes(error.status))) throw error;
        status.textContent = 'Starting the workspace service. Please wait…';
        await new Promise(resolve => setTimeout(resolve, 2500));
      }
    }
    if (user || version !== signInGeneration) return;
    if (!config.googleEnabled) {
      status.textContent = 'PW Google sign-in is not configured yet. Contact your workspace administrator.';
      return;
    }
    const [flow] = await Promise.all([api('/api/auth/google/start', {}), loadGoogleLibrary()]);
    if (user || version !== signInGeneration) return;
    window.google.accounts.id.initialize({client_id: config.googleClientId, nonce: flow.nonce,
      hd: 'pw.live', auto_select: false, ux_mode: 'popup',
      use_fedcm_for_button: true, button_auto_select: false,
      callback: response => {
        if (user || version !== signInGeneration) return;
        clearTimeout(signInWatchdog);
        clearTimeout(signInExpiry);
        status.textContent = 'Finishing Google sign-in…';
        button.hidden = true;
        try {
          if (typeof response.credential !== 'string' || !response.credential) throw new Error('Google did not return a sign-in credential. Please retry.');
          const form = document.createElement('form');
          form.method = 'POST';
          form.action = '/api/auth/google/complete';
          form.hidden = true;
          const credential = document.createElement('input');
          credential.type = 'hidden';
          credential.name = 'credential';
          credential.value = response.credential;
          form.append(credential);
          document.body.append(form);
          form.submit();
        } catch (error) {
          if (version !== signInGeneration) return;
          status.textContent = error.message;
          $('#retry-signin').hidden = false;
        }
      }});
    button.hidden = false;
    window.google.accounts.id.renderButton(button, {
      theme: 'outline', size: 'large', text: 'continue_with', shape: 'rectangular',
      width: String(Math.max(180, Math.min(320, Math.floor(button.getBoundingClientRect().width)))),
      click_listener: () => {
        if (user || version !== signInGeneration) return;
        clearTimeout(signInWatchdog);
        status.textContent = 'Choose your PW account in the Google sign-in dialog.';
        signInWatchdog = setTimeout(() => {
          if (user || version !== signInGeneration) return;
          status.textContent = 'If the account chooser did not open, allow Google sign-in and pop-ups for this site in your browser, then retry.';
          $('#retry-signin').hidden = false;
        }, 20000);
      }
    });
    status.textContent = returnError === 'DomainNotAllowed'
      ? 'Only @pw.live Google accounts are allowed to sign in.'
      : returnError === 'SignInFailed' ? 'Google sign-in could not be completed. Please retry.'
      : 'Only managed @pw.live Google accounts can access this workspace.';
    // Stop accepting clicks before the ten-minute server challenge expires.
    signInExpiry = setTimeout(() => {
      if (user || version !== signInGeneration) return;
      clearTimeout(signInWatchdog);
      button.hidden = true;
      status.textContent = 'This sign-in request has expired. Retry to start a fresh request.';
      $('#retry-signin').hidden = false;
    }, 9 * 60000);
  } catch (error) {
    if (version !== signInGeneration || user) return;
    status.textContent = error.message;
    $('#retry-signin').hidden = false;
  }
}

$('#retry-signin').addEventListener('click', prepareGoogleSignIn);

function element(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined) node.textContent = text;
  return node;
}

async function api(path, payload) {
  const options = {cache: 'no-store', credentials: 'same-origin'};
  if (path === '/api/session') options.signal = AbortSignal.timeout(8000);
  if (payload !== undefined) Object.assign(options, {method: 'POST', headers: {'Content-Type': 'application/json', 'X-SST-Request': '1'}, body: JSON.stringify(payload)});
  const response = await fetch(path, options);
  const contentType = response.headers.get('content-type') || '';
  if (!contentType.toLowerCase().includes('application/json')) {
    const error = new Error(response.ok ? 'The workspace API returned an invalid response. Please retry.'
      : `The workspace service is temporarily unavailable (HTTP ${response.status}). Please retry.`);
    error.status = response.status;
    throw error;
  }
  let data;
  try { data = await response.json(); }
  catch { throw new Error('The workspace API returned an invalid response. Please retry.'); }
  if (!response.ok) {
    const error = new Error(data.error || 'The request could not be completed. Please retry.');
    error.status = response.status;
    throw error;
  }
  return data;
}

function setUser(next, {deferSignIn=false} = {}) {
  clearTimeout(signInWatchdog);
  clearTimeout(signInExpiry);
  user = next;
  document.body.classList.remove('session-loading');
  $('#workspace-shell').hidden = !user;
  $('#login-layout').hidden = Boolean(user);
  signInGeneration += 1;
  $('#signin-panel').hidden = Boolean(user);
  if (user) $('#google-signin-button').replaceChildren();
  generation += 1;
  cursor = null;
  nextBefore = null;
  lastFeed = '';
  lastUnread = null;
  $('#publish-issue').hidden = user?.role !== 'admin';
  $('#issue-feed-section').hidden = !user;
  $('#access-message').hidden = Boolean(user);
  $('#signed-in-name').hidden = !user;
  $('#signed-in-name').textContent = user ? `${user.name} · ${user.role === 'admin' ? 'Admin' : 'Agent'}` : '';
  $('#sign-out').hidden = !user;
  $('#unread-badge').hidden = true;
  $('#notification-link').setAttribute('aria-label', 'Notifications');
  $('#issue-feed').replaceChildren();
  batchAlertRequest += 1;
  batchAlertOffset = 0;
  $('#batch-alerts-section').hidden = !user;
  $('#batch-alerts-list').replaceChildren();
  $('#batch-alerts-status').textContent = '';
  window.dispatchEvent(new CustomEvent('sst:session', {detail:user}));
  if (user && onUpdates()) refreshBatchAlerts();
  if (!user && !deferSignIn) prepareGoogleSignIn();
}

function alertValue(value) {
  if (!value || value.value === null || value.value === undefined) return 'Not provided';
  const content = typeof value.value === 'object' ? JSON.stringify(value.value, null, 2) : String(value.value);
  return content + (value.truncated ? '… (truncated)' : '');
}

function alertDate(value) {
  const date = new Date(value ?? NaN);
  return Number.isFinite(date.getTime()) ? date.toLocaleString('en-IN', {
    timeZone:'Asia/Kolkata', dateStyle:'medium', timeStyle:'short'
  }) + ' IST' : '';
}

function alertFieldLabel(value) {
  const subject = value.match(/^details\.sections\.subjects\.(.+)\.(lectureCount|teachers|schedules)$/);
  if (subject) return subject[1] + ' · ' + {
    lectureCount:'Lecture count', teachers:'Teachers', schedules:'Schedule'
  }[subject[2]];
  if (value.startsWith('plans.')) return 'Plan · ' + value.split('.').slice(2).join(' · ').replace(/([a-z])([A-Z])/g, '$1 $2');
  return {postDiscountPrice:'Advertised price', price:'Listed price', duration:'Duration', 'fee.total':'Batch fee',
    registrationEndDate:'Registration deadline', description:'Description', categories:'Categories',
    freeContent:'Free content', name:'Name'}[value] || value;
}

async function refreshBatchAlerts() {
  if (!user) return;
  const request=++batchAlertRequest, offset=batchAlertOffset;
  try {
    const data=await api(`/api/catalog/alerts?offset=${offset}`);
    if (!user || request!==batchAlertRequest) return;
    if (!Array.isArray(data.items)) throw new Error('Invalid response');
    const list=$('#batch-alerts-list');
    list.replaceChildren();
    for (const alert of data.items) {
      const card=element('article','batch-alert');
      const isSeries = alert.catalogType === 'testSeries';
      const title = isSeries ? (alert.kind === 'new' ? 'New test series' : 'Test series updated')
        : (alert.kind === 'new' ? 'New batch' : 'Batch updated');
      card.append(element('h3','',title + ': ' + alert.batchName));
      const time = alertDate(alert.createdAt);
      const baseline = alertDate(alert.baselineAt);
      if (time) card.append(element('p','muted small','Observed ' + time));
      if (baseline && alert.kind === 'changed') card.append(element('p','muted small','Compared with ' + baseline));
      if (isSeries) {
        const link = element('a','secondary-button','View test series catalog');
        link.href = '#test-series';
        card.append(link);
      } else {
        const openBatch=element('button','secondary-button','View batch');
        openBatch.type='button';
        openBatch.addEventListener('click',()=>window.dispatchEvent(new CustomEvent('sst:open-batch',{detail:alert.batchId})));
        card.append(openBatch);
      }
      if (alert.kind === 'changed' && Array.isArray(alert.changes)) {
        const changes=element('details','');
        changes.append(element('summary','',`${alert.changes.length} change${alert.changes.length===1?'':'s'}`));
        for (const change of alert.changes) {
          const entry=element('div','batch-alert-change');
          entry.append(element('strong','',alertFieldLabel(change.field)),element('p','batch-alert-value',`Previous: ${alertValue(change.before)}`),element('p','batch-alert-value',`Current: ${alertValue(change.after)}`));
          changes.append(entry);
        }
        card.append(changes);
      }
      list.append(card);
    }
    $('#batch-alerts-status').textContent=data.items.length ? 'Recent public catalog observations' : 'No batch change alerts yet.';
    $('#batch-alerts-previous').hidden=offset===0;
    $('#batch-alerts-next').hidden=data.nextOffset===null || data.nextOffset===undefined;
  } catch {
    if (user && request===batchAlertRequest) $('#batch-alerts-status').textContent='Batch alerts are temporarily unavailable.';
  }
}
$('#batch-alerts-refresh').addEventListener('click',refreshBatchAlerts);
$('#batch-alerts-previous').addEventListener('click',()=>{batchAlertOffset=Math.max(0,batchAlertOffset-20);refreshBatchAlerts();});
$('#batch-alerts-next').addEventListener('click',()=>{batchAlertOffset+=20;refreshBatchAlerts();});
function onUpdates() {
  return !document.hidden && ['', '#updates'].includes(location.hash);
}
setInterval(()=>{if (onUpdates() && user && batchAlertOffset===0) refreshBatchAlerts();},60000);

function renderFeed(data) {
  const signature = JSON.stringify(data.items);
  nextBefore = data.nextBefore;
  $('#older-issues').hidden = !nextBefore;
  $('#latest-issues').hidden = cursor === null;
  if (signature === lastFeed) return;
  lastFeed = signature;
  const container = $('#issue-feed');
  container.replaceChildren();
  if (!data.items.length) {
    const empty = element('div', 'empty');
    const filtered = $('#issue-search').value.trim() || $('#only-unread').checked;
    empty.append(element('h3', '', filtered ? 'No matching updates' : cursor ? 'No older updates' : 'No issues published yet'), element('p', '', filtered ? 'Try another search or turn off the unread filter.' : 'Published issues will appear here.'));
    container.append(empty);
    return;
  }
  for (const issue of data.items) {
    const card = element('article', `issue-card${issue.isRead ? '' : ' unread'}`);
    const top = element('div', 'issue-card-top');
    const when = new Intl.DateTimeFormat('en-IN', {dateStyle: 'medium', timeStyle: 'short', timeZone: 'Asia/Kolkata'}).format(new Date(issue.publishedAt));
    top.append(element('small', 'muted', `${issue.authorName} · ${when} IST`), element('span', 'tag', issue.isOwn ? 'Published by you' : issue.isRead ? 'Read' : 'Unread'));
    card.append(top, element('h3', '', issue.title), element('p', 'verbatim issue-body', issue.body));
    if (issue.sourceUrl) {
      const link = element('a', 'source-link', 'Open source ↗');
      const url = new URL(issue.sourceUrl);
      if (url.protocol === 'https:' && !url.username && !url.password) {
        link.href = url.href; link.target = '_blank'; link.rel = 'noopener noreferrer';
        link.setAttribute('aria-label', 'Open issue source (opens in a new tab)');
        card.append(link);
      }
    }
    if (!issue.isRead) {
      const button = element('button', 'secondary-button mark-read', 'Mark as read');
      button.type = 'button';
      button.setAttribute('aria-label', `Mark as read: ${issue.title}`);
      button.addEventListener('click', async () => {
        button.disabled = true;
        try { await api('/api/issues/read', {issueId: issue.id}); await refresh(); }
        catch (error) { $('#issue-live').textContent = error.message; button.disabled = false; }
      });
      card.append(button);
    }
    container.append(card);
  }
}

async function refresh() {
  if (!user) return;
  if (refreshing) { refreshQueued = true; return; }
  const version = generation;
  const requestedCursor = cursor;
  const query = $('#issue-search').value.trim();
  const unreadOnly = $('#only-unread').checked;
  const parameters = new URLSearchParams();
  if (requestedCursor) parameters.set('before', requestedCursor);
  if (query) parameters.set('q', query);
  if (unreadOnly) parameters.set('unread', '1');
  refreshing = true;
  try {
    const data = await api(`/api/issues?${parameters}`);
    if (version !== generation || requestedCursor !== cursor || query !== $('#issue-search').value.trim() || unreadOnly !== $('#only-unread').checked) return;
    const badge = $('#unread-badge');
    badge.textContent = String(data.unreadCount);
    badge.hidden = data.unreadCount === 0;
    $('#notification-link').setAttribute('aria-label', `Notifications, ${data.unreadCount} unread`);
    if (lastUnread !== data.unreadCount) $('#issue-live').textContent = data.unreadCount ? `${data.unreadCount} unread ${data.unreadCount === 1 ? 'update' : 'updates'}.` : 'You have no unread updates.';
    lastUnread = data.unreadCount;
    renderFeed(data);
  } catch (error) {
    if (version !== generation) return;
    if (error.status === 401) setUser(null);
    $('#issue-live').textContent = error.status === 401 ? 'Your session has ended. Sign in again with your @pw.live Google account.' : 'Updates could not be refreshed. Retrying when connected.';
  } finally {
    refreshing = false;
    if (user && (refreshQueued || requestedCursor !== cursor || query !== $('#issue-search').value.trim() || unreadOnly !== $('#only-unread').checked)) { refreshQueued = false; refresh(); }
  }
}

$('#publish-issue').addEventListener('submit', async event => {
  event.preventDefault();
  const content = {title: $('#issue-title').value.trim(), body: $('#issue-body').value.trim(), sourceUrl: $('#issue-source').value.trim() || null};
  if (!content.title || !content.body) { $('#publish-status').textContent = 'Enter the issue title and details.'; return; }
  const fingerprint = JSON.stringify(content);
  if (publication?.fingerprint !== fingerprint) publication = {fingerprint, requestKey: crypto.randomUUID()};
  $('#issue-fields').disabled = true;
  $('#publish-button').textContent = 'Publishing…';
  $('#publish-status').textContent = '';
  try {
    await api('/api/issues', {...content, requestKey: publication.requestKey});
    $('#publish-issue').reset();
    publication = null;
    cursor = null;
    $('#issue-search').value = '';
    $('#only-unread').checked = false;
    lastFeed = '';
    $('#publish-status').textContent = 'Published. This update is available to all workspace users and appears in their unread notifications.';
    await refresh();
  } catch (error) {
    $('#publish-status').textContent = error.status ? error.message : 'Publication could not be confirmed. Retry the same content; it will not create a duplicate.';
  } finally {
    $('#issue-fields').disabled = false;
    $('#publish-button').textContent = 'Publish & notify everyone';
  }
});

$('#sign-out').addEventListener('click', async () => {
  try { await api('/api/logout', {}); window.google?.accounts?.id?.disableAutoSelect(); setUser(null); $('#publish-issue').reset(); publication = null; $('#publish-status').textContent = ''; $('#issue-live').textContent = 'Signed out.'; }
  catch (error) { $('#issue-live').textContent = error.message; }
});
$('#refresh-issues').addEventListener('click', refresh);
$('#issue-search').addEventListener('input', () => { clearTimeout(searchTimer); searchTimer = setTimeout(() => { cursor = null; lastFeed = ''; refresh(); }, 200); });
$('#only-unread').addEventListener('change', () => { cursor = null; lastFeed = ''; refresh(); });
$('#older-issues').addEventListener('click', () => { if (!refreshing && nextBefore) { cursor = nextBefore; lastFeed = ''; refresh(); } });
$('#latest-issues').addEventListener('click', () => { if (!refreshing) { cursor = null; lastFeed = ''; refresh(); } });
async function resumeWorkspace() {
  if (user) { if (onUpdates()) refresh(); return; }
  if (sessionCheckInFlight) return;
  const version = signInGeneration;
  sessionCheckInFlight = true;
  try {
    const session = await api('/api/session');
    if (session.user && !user && version === signInGeneration) {
      setUser(session.user);
      if (onUpdates()) await refresh();
    }
  } catch { /* The sign-in screen remains available if the service is down. */ }
  finally { sessionCheckInFlight = false; }
}
document.addEventListener('visibilitychange', () => { if (!document.hidden) resumeWorkspace(); });
window.addEventListener('focus', resumeWorkspace);
window.addEventListener('hashchange', () => {
  if (user && onUpdates()) {
    refresh();
    refreshBatchAlerts();
  }
});
setInterval(() => { if (onUpdates()) refresh(); }, 10000);

const access = location.hostname === '127.0.0.1' && location.hash.startsWith('#access=') ? location.hash.slice(8) : null;
const completingLogin = new URLSearchParams(location.search).get('login') === 'complete';
if (access !== null || completingLogin) history.replaceState(null, '', '/#updates');
async function recoverCompletedLogin(version) {
  $('#signin-status').textContent = 'Checking your workspace session…';
  for (const delay of [250,500,1000,2000,4000]) {
    await new Promise(resolve => setTimeout(resolve, delay));
    if (user || version !== signInGeneration) return;
    await resumeWorkspace();
  }
  if (!user && version === signInGeneration) {
    $('#signin-status').textContent = 'Google sign-in completed, but the workspace session could not be restored. Retry sign-in from the workspace URL.';
    $('#retry-signin').hidden = false;
  }
}
try {
  const session = access !== null ? await api('/api/access', {token: access}) : await api('/api/session');
  if (!user) setUser(session.user,{deferSignIn:completingLogin});
  if (completingLogin && !user) void recoverCompletedLogin(signInGeneration);
  if (onUpdates()) await refresh();
} catch (error) {
  if (!user) {
    setUser(null,{deferSignIn:completingLogin});
    $('#issue-live').textContent = access !== null ? error.message : 'Sign-in could not be checked. Please retry.';
    if (completingLogin) void recoverCompletedLogin(signInGeneration);
  }
}
