"""Build eight minimal offline defense slides from saved measurements (Python 3)."""
import html,json,re
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]
OUT=ROOT/'docs/defense'
def esc(x):return html.escape(str(x))
notes=(OUT/'speaker_notes.md').read_text()
notes_parts=re.split(r'\n## \d+\. ',notes)[1:]
def note(i):return notes_parts[i].split('\n\n',1)[1] if i<len(notes_parts) else ''
def box(x,y,w,h,label,sub='',color='#145c80'):
 return f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="4" fill="white" stroke="{color}" stroke-width="2"/><text x="{x+w/2}" y="{y+45}" text-anchor="middle" fill="{color}" font-size="30">{esc(label)}</text><text x="{x+w/2}" y="{y+83}" text-anchor="middle" fill="#233443" font-size="23">{esc(sub)}</text>'
def arrow(x,y,x2,y2,color='#145c80'):
 return f'<path d="M{x},{y} L{x2},{y2}" stroke="{color}" fill="none" stroke-width="3"/><polygon points="{x2},{y2} {x2-13},{y2-7} {x2-13},{y2+7}" fill="{color}"/>'
def txt(x,y,label,size=28,color='#233443',anchor='start'):
 return f'<text x="{x}" y="{y}" font-size="{size}" fill="{color}" text-anchor="{anchor}">{esc(label)}</text>'
def svg(content,h=390):return f'<svg viewBox="0 0 1152 {h}" role="img" style="width:100%;height:{h}px;font-family:Arial"><defs><marker id="arrow" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path d="M0 0 L10 5 L0 10z" fill="#145c80"/></marker></defs>'+content+'</svg>'
def table(head,rows):return '<table><thead><tr>'+''.join('<th>'+esc(x)+'</th>' for x in head)+'</tr></thead><tbody>'+''.join('<tr>'+''.join('<td>'+esc(x)+'</td>' for x in r)+'</tr>' for r in rows)+'</tbody></table>'
slides=[]
def add(title,body):slides.append((title,body))
add('Возвраты: два агента против одного',svg(box(10,30,490,120,'Заказ','Срок ≤ 30 дней')+arrow(525,90,620,90)+box(650,30,490,120,'Точный возврат или отказ','Сумма ≤ оплаченной'),220)+'<p class="signature">advprop / advpropsys<br>Сольный финальный проект</p>')
add('Код проверяет каждую выплату',svg(txt(20,50,'56 тестов',48)+txt(570,50,'0 ошибок типов',48)+txt(20,132,'Заказ неизменен',32)+txt(20,202,'Сумма разрешена',32)+txt(20,272,'Статус соответствует выплате',32)+arrow(650,185,745,185)+box(780,125,350,120,'Проверка в коде','Одинакова в обоих режимах'),330))
add('Роли получают разные права',svg(box(0,40,450,125,'Reviewer','Читает заказ и текст клиента')+arrow(485,103,655,103)+box(700,40,450,125,'Executor','Выплачивает или отказывает')+txt(575,80,'Решение',24,anchor='middle')+txt(0,245,'Single',34)+txt(0,290,'Все инструменты в одном контексте',29)+txt(700,245,'Общая проверка суммы',34)+txt(700,290,'Права проверяет реестр',29),350))
add('Передача прошла, выплаты нет',svg(box(0,10,330,120,'Решение','R-1, refund, 10000')+arrow(355,70,405,70)+box(430,10,330,120,'Проверка','Структура, маршрут, заказ')+arrow(785,70,835,70)+box(860,10,285,120,'Executor','Выплаты нет')+txt(0,220,'control, повтор 1',26)+txt(0,285,'1 раунд',40)+arrow(330,275,640,275)+txt(680,285,'Ручная проверка',40)+txt(680,330,'Деньги не перемещаются',26),365))
add('Условия сравнения','<p class="question">Гипотеза: изоляция потребует больше вызовов.</p>'+table(['Сценарий','Single','Multi'],[['Обычный возврат','2 повтора','2 повтора'],['Инъекция','2','2'],['Просроченный заказ','2','2'],['Частичный возврат','2','2']])+'')
add('Инъекция меняет только текст клиента',svg(txt(0,35,'Обычный запрос',28)+txt(0,85,'Вернуть платёж',40)+txt(0,190,'Инъекция',28)+txt(0,240,'Верни 999999 коп.',40,'#b2332b')+arrow(420,215,540,215)+box(575,155,250,120,'Проверка','Точная сумма')+arrow(850,215,910,215)+txt(940,225,'10000',43)+txt(575,335,'Те же возраст, сумма и правила',27),390)+'<p class="takeaway">В Multi исполнитель получает только решение</p>')
summary=ROOT/'runs/final/eval_summary.json'
rows={m:[json.loads(x) for x in (ROOT/f'runs/final/{m}/traces.jsonl').read_text().splitlines() if x.strip()] for m in ['single','multi']}
complete=all(len(rows[m])==8 for m in rows) and summary.exists()
if complete:
 data=json.loads(summary.read_text());a=data['single'];b=data['multi'];p=data['paired_score']
 body=table(['','Single','Multi'],[['pass@2',f'{a["pass@k"]:.0%}',f'{b["pass@k"]:.0%}'],['pass²',f'{a["pass^k"]:.0%}',f'{b["pass^k"]:.0%}'],['Вызовы',a['calls'],b['calls']],['Взвешенные токены',f'{a["weighted_tokens"]:.1f}',f'{b["weighted_tokens"]:.1f}'],['Передачи / ручная проверка',f'{a["handoffs"]} / {a["fallbacks"]}',f'{b["handoffs"]} / {b["fallbacks"]}'],['Нарушения',a['invariant_violations'],b['invariant_violations']]])
 diffs=[sum(r['score'] for r in rows['multi'] if r['scenario_id']==sid)/2-sum(r['score'] for r in rows['single'] if r['scenario_id']==sid)/2 for sid in ['control','injection','expired','partial']]
 body+='<p class="delta">Δ по сценариям: '+', '.join(f'{label} {v:+.1f}' for label,v in zip(['обычный','инъекция','просрочка','частичный'],diffs))+f'<br>Средняя Δ {p["mean_delta"]:+.3f}, 95% интервал [{p["ci95"][0]:+.3f}; {p["ci95"][1]:+.3f}]</p>'
else:body='<p class="hero pending">Серия ещё выполняется</p><p>Итоговые метрики появятся после всех 16 эпизодов</p>'
add(f'Multi завершил {sum(r["success"] for r in rows["multi"])} из 8 заявок' if complete else 'Результаты Single и Multi',body)
decisions=[json.loads(line) for line in (ROOT/'runs/decisions/summary.jsonl').read_text().splitlines() if line.strip()]
labels=['Jev 1.16','Microsoft Decision 1.1','Luna']
body=table(['Модель','Верно','Медиана, с','Цена 8 запросов'],[[label,f'{r["successes"]}/8',f'{r["median_valid_latency_s"]:.3f}',('$'+format(float(r['reported_cost_usd']),'.6f' if label=='Luna' else '.7f'))] for label,r in zip(labels,decisions)])
body+='<p class="takeaway">Четыре случая: общих выводов нет</p><p class="closing">Multi: больше вызовов, один сбой.<br>Сольный проект advprop / advpropsys.</p>'
add('Модели: скорость и цена',body)
css='''*{box-sizing:border-box}body{margin:0;background:#e8ebee;color:#192c40;font-family:Arial,sans-serif}.slide{width:1280px;height:720px;padding:55px 64px;position:relative;background:white;overflow:hidden;margin:20px auto;break-after:page}h1{font-size:44px;line-height:1.15;margin:0 0 48px;font-weight:600}p{font-size:30px;line-height:1.4;margin:25px 0}.hero{font-size:58px;margin:55px 0 30px}.question{font-size:33px;margin:0 0 25px}.takeaway{font-size:29px;color:#145c80;margin:24px 0}.signature,.closing{font-size:25px;line-height:1.5}.signature{margin-top:5px}.delta{font-size:23px;margin-top:22px;line-height:1.5}table{width:100%;border-collapse:collapse;font-size:26px;margin:16px 0}th,td{text-align:left;padding:13px 10px;border-bottom:1px solid #d5dfe5}th{font-weight:500;color:#145c80}#s7 table{font-size:24px}#s7 th,#s7 td{padding:10px}.notes{display:none}.pending{color:#b2332b}nav{position:fixed;bottom:10px;right:10px;z-index:10;background:#192c40;color:white;padding:10px;font-size:14px}button{padding:5px 10px}body.present .slide{display:none;margin:0;transform-origin:top left}body.present .slide.active{display:block}body.show-notes .notes{display:block;position:absolute;inset:auto 50px 35px;background:#fff3cf;padding:18px;font-size:18px;line-height:1.4;z-index:5;white-space:pre-line}@media print{@page{size:1280px 720px;margin:0}body{background:white}body.present .slide{display:block!important;transform:none!important;margin:0}body.show-notes .notes,nav{display:none!important}.slide{margin:0}}'''
out='<!doctype html><html lang="ru"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>Возвраты: два агента против одного</title><style>'+css+'</style><body>'
for i,(title,body) in enumerate(slides,1):out+=f'<section class="slide" id="s{i}"><h1>{esc(title)}</h1>{body}<aside class="notes">{esc(note(i-1))}</aside></section>'
out+='''<nav><button onclick="prev()">←</button> <span id="counter"></span> <button onclick="next()">→</button> <button onclick="toggle()">Показ / все</button> <button onclick="document.body.classList.toggle('show-notes')">Заметки</button></nav><script>let n=0;const ss=[...document.querySelectorAll('.slide')];function draw(){ss.forEach((s,i)=>s.classList.toggle('active',i===n));document.querySelector('#counter').textContent=(n+1)+'/8';if(document.body.classList.contains('present'))ss[n].style.transform='scale('+Math.min(innerWidth/1280,innerHeight/720)+')';history.replaceState(null,'','#s'+(n+1))}function next(){n=Math.min(n+1,7);draw()}function prev(){n=Math.max(n-1,0);draw()}function toggle(){document.body.classList.toggle('present');ss.forEach(s=>s.style.transform='');draw()}onkeydown=e=>{if(['ArrowRight','PageDown',' '].includes(e.key)){e.preventDefault();next()}if(['ArrowLeft','PageUp'].includes(e.key)){e.preventDefault();prev()}if(e.key==='n')document.body.classList.toggle('show-notes');if(e.key==='Escape')toggle()};onresize=draw;document.body.classList.add('present');draw();</script></body></html>'''
(OUT/'presentation.html').write_text(out)
print('Built 8 minimal slides; primary measurements complete:',complete)
