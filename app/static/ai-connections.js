(() => {
  const presets = JSON.parse(document.getElementById('ai-provider-presets').textContent);
  const provider = document.getElementById('id_provider');
  document.querySelectorAll('input[name="operations"]').forEach(checkbox => {
    const section = document.getElementById(`models-${checkbox.value}`);
    checkbox.setAttribute('aria-controls', section.id);
    const update = () => {
      section.hidden = !checkbox.checked;
      checkbox.setAttribute('aria-expanded', String(checkbox.checked));
      section.querySelectorAll('input, textarea, select').forEach(field => {
        field.disabled = !checkbox.checked;
        if (field.name.endsWith('_remote_model') || field.name.endsWith('_logical_model')) field.required = checkbox.checked;
      });
    };
    checkbox.addEventListener('change', update);
    update();
  });
  provider.addEventListener('change', () => {
    const url = document.getElementById('id_base_url');
    if (presets[provider.value]) url.value = presets[provider.value];
    document.getElementById('id_local_endpoint').checked = provider.value === 'ollama';
    document.getElementById('id_api_key').value = '';
  });
})();
