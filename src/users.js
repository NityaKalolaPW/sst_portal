import {sessionUser} from '/announcements.js';

const $ = selector => document.querySelector(selector);
const localPreview = location.hostname === '127.0.0.1';
let accounts = [];
let generation = 0;
let localTools;

function element(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  node.textContent = text;
  return node;
}

async function api(path, payload) {
  const options = {cache:'no-store', credentials:'same-origin'};
  if (payload !== undefined) {
    options.method = 'POST';
    options.headers = {'Content-Type':'application/json', 'X-SST-Request':'1'};
    options.body = JSON.stringify(payload);
  }
  const response = await fetch(path, options);
  if (response.status === 401) throw new Error('Your session has ended. Sign in again with your @pw.live Google account.');
  if (!response.headers.get('content-type')?.toLowerCase().includes('application/json'))
    throw new Error('Workspace service is temporarily unavailable. Please retry.');
  const body = await response.json();
  if (!response.ok) throw new Error(body.error || 'Request could not be completed.');
  return body;
}

function renderAccounts() {
  const list = $('#users-list');
  list.replaceChildren();
  const query = $('#users-filter').value.trim().toLowerCase();
  for (const user of accounts) {
    const state = user.active === false ? 'Inactive' : user.active === true ? 'Active' : 'Status unavailable';
    const role = user.role === 'admin' ? 'Admin' : 'Agent';
    const matches = ['active','inactive'].includes(query)
      ? state.toLowerCase() === query
      : `${user.name} ${user.email || ''} ${role} ${state}`.toLowerCase().includes(query);
    if (!matches) continue;
    const row = element('article', 'user-row', '');
    row.append(element('strong', '', user.name), element('span', 'muted small', user.email || 'Email unavailable'),
      element('span', 'tag', `${role} · ${state}`));
    if (localTools) localTools.addRowActions(row, user);
    if (!localPreview && user.role === 'agent' && typeof user.active === 'boolean') {
      const button = element('button', 'secondary-button', user.active ? 'Deactivate access' : 'Restore access');
      button.type = 'button';
      button.addEventListener('click', async () => {
        const current = sessionUser;
        button.disabled = true;
        try {
          await api('/api/users/status', {userId:user.id, active:!user.active});
          if (current !== sessionUser) return;
          await refresh();
          $('#users-status').textContent = user.active ? 'Agent access deactivated.' : 'Agent access restored.';
        } catch (error) {
          if (current === sessionUser) $('#users-status').textContent = error.message;
        } finally { button.disabled = false; }
      });
      row.append(button);
    }
    list.append(row);
  }
  if (!list.children.length) list.append(element('p', 'muted', 'No matching accounts.'));
}

async function refresh() {
  if (sessionUser?.role !== 'admin') return;
  const request = ++generation;
  try {
    const data = await api('/api/users');
    if (generation !== request || sessionUser?.role !== 'admin') return;
    accounts = data.users;
    renderAccounts();
  } catch (error) {
    if (generation === request) $('#users-status').textContent = error.message;
  }
}

async function identityChanged() {
  const admin = sessionUser?.role === 'admin';
  generation++;
  const request = generation;
  accounts = [];
  $('#users-nav').hidden = !admin;
  $('#users-controls').hidden = !admin;
  $('#users-denied').hidden = admin;
  $('#users-list').replaceChildren();
  $('#users-filter').value = '';
  $('#users-status').textContent = '';
  localTools?.clear();
  if (!admin) return;
  if (localPreview && !localTools) {
    const {setupLocalInvites} = await import('/local-users.js');
    if (generation !== request || sessionUser?.role !== 'admin') return;
    localTools ||= setupLocalInvites({api,refresh,element});
  }
  await refresh();
}

$('#users-filter').addEventListener('input', renderAccounts);
$('#refresh-users').addEventListener('click', refresh);
window.addEventListener('sst:session', identityChanged);
void identityChanged();
