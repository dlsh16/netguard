(() => {
  'use strict';
  const form = document.getElementById('report-filters');
  const status = document.getElementById('status-filter');
  const search = document.getElementById('report-search');
  const rows = Array.from(document.querySelectorAll('#mainTable tbody tr'));
  const index = rows.map(row => row.textContent.toLocaleLowerCase());
  function filter() {
    const query = search.value.trim().toLocaleLowerCase();
    let visible = 0;
    rows.forEach((row, i) => {
      row.hidden = !((status.value === 'all' || row.dataset.status === status.value) && index[i].includes(query));
      if (!row.hidden) visible++;
    });
    document.getElementById('result-count').textContent = `${visible} / ${rows.length}건`;
    document.getElementById('no-results').hidden = visible !== 0;
  }
  form.addEventListener('submit', event => event.preventDefault());
  form.addEventListener('input', filter);
  form.addEventListener('change', filter);
  form.addEventListener('reset', () => setTimeout(filter, 0));
  document.getElementById('print-report').addEventListener('click', () => window.print());
})();
