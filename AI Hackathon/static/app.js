const io=new IntersectionObserver(es=>es.forEach(e=>{if(e.isIntersecting){e.target.classList.add('in');io.unobserve(e.target)}}),{threshold:.12});
document.querySelectorAll('.reveal').forEach(el=>io.observe(el));
document.querySelectorAll('[data-count]').forEach(el=>{const t=+el.dataset.count;let n=0;const s=Math.max(1,Math.ceil(t/40));
const id=setInterval(()=>{n=Math.min(t,n+s);el.textContent=n;if(n>=t)clearInterval(id)},25)});
