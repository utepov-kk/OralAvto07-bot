import bot,sqlite3
bot.db=sqlite3.connect(':memory:')
bot.db.execute('create table jobs(id text primary key,status text,caption text,n int)')
bot.owner='1'
bot.live=True
bot.tg=lambda *a,**kw:None
sent=[]
def fake(key,*args):
    sent.append(key)
    return '123'
bot.publish=fake
for k,a in [('1','y'),('2','n'),('demo','y')]:
    bot.db.execute("insert into jobs values(?,'pending','test',1)",(k,))
    for user in [2,1,1]:
        bot.decide(dict(id='q',data=a+k,message=dict(text='Публикация в @oralavto07',chat=dict(id=1),message_id=1),**{'from':dict(id=user)}))
        if user==2:assert k not in sent
assert sent==['1']
print('OK')
from trade import trade_label
from pathlib import Path
assert '<option>Возможен обмен</option>' in Path('template.html').read_text()
for text in ['обмен интересен','ОБМЕН — ИНТЕРЕСЕН','интересует обмен','рассмотрю варианты обмена','обмен на Camry','готов к обмену','обмен с доплатой','возможен обмен','айырбас бар','обмен интересен только на внедорожник']:
    assert trade_label(text)=='Возможен обмен',text
for text in ['обмен не интересен','не интересует обмен','без обмена','обмен не рассматриваю','обмен невозможен','обмен на авто не интересует','обмен не предлагать','обмен?','только продажа','не рассматриваю варианты обмена','обмен неинтересен','обмен на авто. Без обмена','торг у капота']:
    assert not trade_label(text),text
print('Trade OK')
