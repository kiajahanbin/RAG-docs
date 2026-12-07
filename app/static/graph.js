const canvas = document.getElementById('knowledge-graph');
if (canvas) {
  const ns = 'http://www.w3.org/2000/svg';
  fetch(canvas.dataset.source, {credentials: 'same-origin'}).then(response => {
    if (!response.ok) throw new Error('unavailable');
    return response.json();
  }).then(data => {
    const positions = new Map();
    const n = data.nodes.length;
    data.nodes.forEach((node, index) => {
      const angle = index * Math.PI * 2 / Math.max(n, 1);
      positions.set(node.id, [450 + Math.cos(angle) * 300, 270 + Math.sin(angle) * 210]);
    });
    data.edges.forEach(edge => {
      const source = positions.get(edge.source), target = positions.get(edge.target);
      if (!source || !target) return;
      const line = document.createElementNS(ns, 'line');
      line.setAttribute('x1', source[0]); line.setAttribute('y1', source[1]);
      line.setAttribute('x2', target[0]); line.setAttribute('y2', target[1]);
      line.setAttribute('stroke', '#99b8c4');
      if (edge.status === 'PROPOSED') line.setAttribute('stroke-dasharray', '5 5');
      canvas.append(line);
    });
    data.nodes.forEach(node => {
      const [x,y] = positions.get(node.id);
      const group = document.createElementNS(ns, 'g');
      const circle = document.createElementNS(ns, 'circle');
      circle.setAttribute('cx', x); circle.setAttribute('cy', y); circle.setAttribute('r', node.kind === 'document' ? 12 : 8);
      circle.setAttribute('fill', node.kind === 'document' ? '#087e83' : '#b87a25');
      const text = document.createElementNS(ns, 'text');
      text.setAttribute('x', x); text.setAttribute('y', y + 30); text.setAttribute('text-anchor', 'middle');
      text.setAttribute('fill', 'currentColor'); text.setAttribute('font-size', '12');
      text.textContent = node.label.slice(0, 36);
      const title = document.createElementNS(ns, 'title'); title.textContent = node.label;
      group.append(circle, text, title); canvas.append(group);
    });
    document.getElementById('graph-status').textContent = n ? `${n} گره مجاز` : 'هنوز گره‌ای برای نمایش نیست.';
  }).catch(() => { document.getElementById('graph-status').textContent = 'دریافت گراف انجام نشد؛ صفحه را تازه کنید.'; });
}
