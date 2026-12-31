// Served only by the loopback server. The hosted asset allowlist excludes this file.
export function setupLocalInvites({api, refresh, element}) {
  const status = document.querySelector('#users-status');
  const panel = document.createElement('div');
  panel.innerHTML = `<form class="search-panel"><h2>Add an agent</h2>
    <label>Display name <input name="agentName" maxlength="100" required></label>
    <button class="publish-button" type="submit">Create access link</button></form>
    <div class="search-panel" hidden><label>Private single-use access link <input readonly></label>
    <button class="secondary-button" type="button">Hide link</button></div>`;
  status.before(panel);
  const form = panel.querySelector('form');
  const output = panel.querySelector('div');
  const link = output.querySelector('input');
  let sequence = 0;
  const clear = () => { sequence++; form.reset(); link.value = ''; output.hidden = true; };
  const create = async payload => {
    const request = ++sequence;
    try {
      const result = await api('/api/users/access', payload);
      if (request !== sequence) return;
      link.value = result.accessUrl;
      output.hidden = false;
      link.focus();
      link.select();
      await refresh();
    } catch (error) {
      if (request === sequence) status.textContent = error.message;
    }
  };
  form.addEventListener('submit', event => {
    event.preventDefault();
    void create({name:form.elements.agentName.value.trim()});
  });
  output.querySelector('button').addEventListener('click', clear);
  return {clear, addRowActions(row,user) {
    if (user.role !== 'agent' || user.active === false) return;
    const button = element('button', 'secondary-button', 'New access link');
    button.type = 'button';
    button.addEventListener('click', () => create({userId:user.id}));
    row.append(button);
  }};
}
