/* Draw directly from the server's accessible tables. No simulation or aggregation. */
(() => {
  'use strict';
  if (!window.Chart) return;
  const palette = ['#1a634b', '#477da3', '#ac6f2d'];
  const levels = ['#17634a', '#63a78e', '#e5c05b', '#d68448', '#a34136'];
  const reduced = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
  document.querySelectorAll('.mc-figure').forEach(section => {
    const {kind, unit, axis, goal} = section.dataset;
    const box = section.querySelector('.chart-box');
    const table = section.querySelector('table');
    const rows = Array.from(table.tBodies[0].rows);
    const stacked = kind === 'stack';
    const bars = kind === 'bars';
    const band = kind === 'band';
    const labels = rows.map(row => row.cells[0].textContent);
    const datasets = Array.from(table.tHead.rows[0].cells).slice(1).map((header, i) => {
      const color = stacked ? levels[i] : palette[i % 3];
      const series = {
        label: header.textContent, data: rows.map(row => Number(row.cells[i + 1].dataset.value)),
        borderColor: color, backgroundColor: color, pointRadius: rows.length === 1 ? 3 : 0,
        borderWidth: bars || stacked ? 0 : 2, fill: stacked ? 'origin' : false,
      };
      if (band) {
        series.borderColor = palette[0];
        series.borderWidth = i === 2 ? 2.5 : 0;
        series.fill = i === 4 ? 0 : i === 3 ? 1 : false;
        series.backgroundColor = i === 2 ? palette[0] : i === 3 ? '#32886a59' : '#32886a26';
      }
      return series;
    });
    if (goal !== undefined) datasets.push({
      label: 'Final goal', data: labels.map(() => Number(goal)), borderColor: '#9d672b',
      borderWidth: 2, borderDash: [6, 5], pointRadius: 0
    });
    box.hidden = false;
    const ranges = bars && axis.startsWith('USD');
    new Chart(box.querySelector('canvas'), {
      type: bars ? 'bar' : 'line',
      data: {labels, datasets},
      options: {
        locale: 'en-US', responsive: true, maintainAspectRatio: false, animation: reduced ? false : {duration: 180},
        interaction: {mode: 'index', intersect: false},
        scales: {
          x: {grid: {display: false}, title: {display: true, text: axis},
            ticks: {maxTicksLimit: 11, maxRotation: 0, callback: function(value) {
              const label = this.getLabelForValue(value);
              return ranges ? label.split(' – ')[0] : label;
            }}},
          y: {stacked, beginAtZero: true, title: {display: true, text: unit},
            ticks: {precision: unit === 'Paths' ? 0 : undefined, maxTicksLimit: 7}}
        },
        plugins: {
          legend: {display: datasets.length > 1, onClick: () => {}, labels: {boxWidth: 13, boxHeight: 9}},
          tooltip: {callbacks: {label: ctx => {
            const cell = rows[ctx.dataIndex].cells[ctx.datasetIndex + 1];
            return ctx.dataset.label + ': ' + (cell ? cell.textContent : ctx.formattedValue);
          }}}
        }
      }
    });
    section.querySelector('details').open = false;
  });
})();
