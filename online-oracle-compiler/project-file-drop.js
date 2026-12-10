(() => {
  const zone = document.getElementById('projectFileDropZone');
  const input = document.getElementById('file');
  const message = document.getElementById('projectFileDropMessage');
  if (!zone || !input || !message) return;
  let depth = 0;
  const isFileDrag = event => Array.from(event.dataTransfer?.types || []).includes('Files');
  const reset = () => { depth = 0; zone.classList.remove('is-dragging'); };
  zone.addEventListener('dragenter', event => {
    if (!isFileDrag(event) || input.disabled) return;
    event.preventDefault();
    depth++;
    zone.classList.add('is-dragging');
  });
  zone.addEventListener('dragover', event => {
    if (!isFileDrag(event)) return;
    event.preventDefault();
    event.dataTransfer.dropEffect = input.disabled ? 'none' : 'copy';
  });
  zone.addEventListener('dragleave', () => {
    if (--depth <= 0) reset();
  });
  zone.addEventListener('drop', event => {
    if (!isFileDrag(event)) return;
    event.preventDefault();
    reset();
    if (input.disabled) return;
    const files = Array.from(event.dataTransfer.files);
    let error = '';
    if (!files.length) error = 'Drop .sql or .txt files, not folders.';
    else if (files.length > 20) error = 'Choose no more than 20 files.';
    else if (files.some(file => !/\.(sql|txt)$/i.test(file.name))) error = 'Choose only .sql or .txt files.';
    else if (Number(input.dataset.maxFileBytes) && files.some(file => file.size > Number(input.dataset.maxFileBytes))) error = 'Each file must be no larger than 256 KB.';
    else if (files.reduce((total, file) => total + file.size, 0) > 1024 * 1024) error = 'Selected files must total no more than 1 MB.';
    if (error) { message.textContent = error; return; }
    try {
      const transfer = new DataTransfer();
      files.forEach(file => transfer.items.add(file));
      input.files = transfer.files;
    } catch {
      message.textContent = 'Unable to drop files in this browser. Use Choose Files instead.';
      return;
    }
    input.dispatchEvent(new Event('change', {bubbles: true}));
  });
  input.addEventListener('change', () => {
    reset();
    message.textContent = input.files.length ? `${input.files.length} file${input.files.length === 1 ? '' : 's'} selected.` : '';
  });
  window.addEventListener('dragend', reset);
})();