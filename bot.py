from trade import trade_label
import os,time,json,base64,sqlite3,secrets,threading,re,html
from pathlib import Path
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
from urllib.parse import urlparse
import httpx
from playwright.sync_api import sync_playwright
E=os.getenv
net=httpx.Client(timeout=45,trust_env=False)
db=sqlite3.connect('queue.db',isolation_level=None)
db.execute('create table if not exists jobs(id text primary key,status text,caption text,n int)')
owner=E('ADMIN_ID','')
live=E('LIVE')=='YES'
def tg(method,files=None,**data):
    r=net.post('https://api.telegram.org/bot'+E('BOT_TOKEN')+'/'+method,data=data,files=files).raise_for_status().json()
    return r['result']
def say(s,**kw):
    return tg('sendMessage',chat_id=owner,text=s,**kw)
def render(fields,photos):
    with sync_playwright() as pw:
        b=pw.chromium.launch(executable_path=E('CHROME'))
        p=b.new_page()
        p.goto(Path('template.html').resolve().as_uri())
        result=p.evaluate("""async ([fields,photos])=>{
          for(let k of ['model','price','year','volume','fuel','trade','mileage','city']) $(k).value=fields[k]||'';
          demo=false;
          let out=[];
          for(let [i,src] of photos.entries()){
            img.src='data:image/jpeg;base64,'+src;await img.decode();
            if(!i) draw();
            else {
             let k=Math.min(1080/img.width,1350/img.height);
             x.fillStyle='#111';x.fillRect(0,0,1080,1350);
             x.drawImage(img,(1080-img.width*k)/2,(1350-img.height*k)/2,img.width*k,img.height*k)
            }
            out.push(c.toDataURL('image/jpeg',.92).split(',')[1])
          }
          return out
        }""",[fields,[base64.b64encode(photo).decode() for photo in photos]])
        b.close()
        return list(map(base64.b64decode,result))
def queue(key,fields,photos,caption):
    pics=render(fields,photos)
    if not pics: return
    folder=Path('private')/key
    folder.mkdir(parents=True,exist_ok=True)
    files={f'p{i}':(f'{i}.jpg',pic,'image/jpeg') for i,pic in enumerate(pics)}
    for name,(_,pic,_) in files.items(): (folder/name).write_bytes(pic)
    if len(files)==1: tg('sendPhoto',chat_id=owner,files={'photo':files['p0']},caption=caption)
    else: tg('sendMediaGroup',chat_id=owner,files=files,media=json.dumps([dict(type='photo',media='attach://'+k,caption=caption if k=='p0' else '') for k in files]))
    db.execute("insert or replace into jobs values(?,'pending',?,?)",(key,caption,len(files)))
    preview(key,caption)

def preview(key,caption,mid=None):
    real=live and key.isdecimal()
    label='Публикация в @oralavto07' if real else 'Тест без публикации'
    text=f'{label} • {key}\n\n{caption}\n\nПодтверждай только с разрешения на фото, текст и номер.'
    buttons=[[dict(text='📞 Добавить / изменить номер',callback_data='p'+key)],
             [dict(text='✅ Опубликовать' if real else '✅ Проверить',callback_data='y'+key),
              dict(text='⏭ Пропустить',callback_data='n'+key)]]
    kw=dict(reply_markup=json.dumps(dict(inline_keyboard=buttons)),disable_web_page_preview='true')
    if mid is None: return say(text,**kw)
    return tg('editMessageText',chat_id=owner,message_id=mid,text=text,**kw)

db.execute('create table if not exists prompts(prompt integer primary key, job text unique, mid integer, base text)')
def ask(key,mid,base,error=''):
    prompt=say(error+'Ответь на это сообщение номером продавца для объявления '+key+
               ' с его согласия. Формат +7 XXX XXX XX XX. Отмена /cancel',
               reply_markup=json.dumps(dict(force_reply=True)))
    db.execute('insert or replace into prompts values(?,?,?,?)',(prompt['message_id'],key,mid,base))

def phone(m):
    if str(m.get('chat',{}).get('id'))!=owner or str(m.get('from',{}).get('id'))!=owner:return False
    pid=m.get('reply_to_message',{}).get('message_id')
    row=db.execute("select job,mid,base from prompts join jobs on job=jobs.id where prompt=? and status='pending'",(pid,)).fetchone()
    if not row:return False
    key,mid,base=row
    raw=m.get('text','').strip()
    if raw=='/cancel':
        db.execute('delete from prompts where prompt=?',(pid,))
        say('Ввод отменён. Подпись сохранена.')
        return True
    digits=re.sub(r'[\s()\-]','',raw)
    if not re.fullmatch(r'(?:\+?7|8)[0-9]{10}',digits):
        ask(*row,error='Проверь цифры. ')
        return True
    d=digits[-10:]
    cap=base+f'\n\n📞 +7 {d[:3]} {d[3:6]} {d[6:8]} {d[8:]}'
    old=db.execute('select caption from jobs where id=?',(key,)).fetchone()[0]
    if old!=cap:
        preview(key,cap,mid)
        db.execute('update jobs set caption=? where id=?',(cap,key))
    db.execute('delete from prompts where prompt=?',(pid,))
    say('Номер в подписи. Проверь карточку выше.',reply_parameters=json.dumps({'message_id':mid}))
    return True
links={}
class Photo(BaseHTTPRequestHandler):
    def log_message(self,*args): pass
    def do_GET(self):
        data=links.get(self.path)
        if not data: return self.send_error(404)
        self.send_response(200)
        self.send_header('Content-Type','image/jpeg')
        self.send_header('Content-Length',str(len(data)))
        self.end_headers()
        if self.command=='GET': self.wfile.write(data)
    do_HEAD=do_GET
def graph(path,post=False,**kw):
    url='https://graph.instagram.com/'+os.environ['GRAPH_VERSION']+'/'+path
    r=net.request('POST' if post else 'GET',url,headers={'Authorization':'Bearer '+os.environ['IG_TOKEN']},**({'data':kw} if post else {'params':kw}))
    return r.raise_for_status().json()
def publish(key,caption,n):
    account=os.environ['IG_ID']
    if graph(account,fields='username')['username'].lower()!='oralavto07': raise ValueError()
    def create(**args):
        cid=graph(account+'/media',True,**args)['id']
        for _ in range(60):
            state=graph(cid,fields='status_code')['status_code']
            if state=='FINISHED': return cid
            if state!='IN_PROGRESS': break
            time.sleep(3)
        raise RuntimeError()
    ids=[]
    try:
        for i in range(n):
            path='/'+secrets.token_urlsafe(32)+'.jpg'
            links[path]=(Path('private')/key/f'p{i}').read_bytes()
            ids.append(create(image_url=os.environ['PUBLIC_URL'].rstrip('/')+path,**({'is_carousel_item':'true'} if n>1 else {'caption':caption})))
        cid=create(media_type='CAROUSEL',children=','.join(ids),caption=caption) if n>1 else ids[0]
        return graph(account+'/media_publish',True,creation_id=cid)['id']
    finally: links.clear()
def decide(q):
    if str(q['from']['id'])!=owner or str(q.get('message',{}).get('chat',{}).get('id'))!=owner:return
    action,key=q['data'][:1],q['data'][1:]
    if action=='p':
        row=db.execute("select caption from jobs where id=? and status='pending'",(key,)).fetchone()
        tg('answerCallbackQuery',callback_query_id=q['id'],text='Введите номер' if row else 'Уже обработано')
        if row: ask(key,q['message']['message_id'],re.sub(r'\n\n📞 \+7 [0-9 ]+$','',row[0]))
        return
    if action not in ('y','n'):return
    ok=db.execute("update jobs set status='locked' where id=? and status='pending'",(key,)).rowcount
    try: tg('answerCallbackQuery',callback_query_id=q['id'],text='Принято' if ok else 'Уже обработано')
    except Exception: pass
    if not ok:return
    status='skipped';msg='Пропущено'
    if action=='y':
        status='test';msg='Тест пройден. В Instagram ничего не отправлено.'
        if live and key.isdecimal() and q['message'].get('text','').startswith('Публикация в @oralavto07'):
            try:
                mid=publish(key,*db.execute('select caption,n from jobs where id=?',(key,)).fetchone())
                status='sent:'+mid;msg='Опубликовано • '+mid
            except Exception:
                status='check';msg='Проверь Instagram вручную. Повтор заблокирован во избежание дубля.'
    db.execute('update jobs set status=? where id=?',(status,key))
    tg('editMessageText',chat_id=owner,message_id=q['message']['message_id'],text=key+' • '+msg)
def scan():
    ads=net.get('https://www.olx.kz/api/partner/adverts',headers={'Authorization':'Bearer '+E('OLX_TOKEN'),'Version':'2.0'},params={'limit':20}).raise_for_status().json()['data']
    for ad in ads:
        key=str(ad['id'])
        if not key.isdecimal() or ad.get('status')!='active' or str(ad['category_id']) not in E('CAR_CATEGORIES','').split(','): continue
        if db.execute('select 1 from jobs where id=?',(key,)).fetchone():continue
        attrs={a['code']:a.get('value') for a in ad.get('attributes',[])}
        price=(ad.get('price') or {}).get('value')
        price=f'{int(price):,}'.replace(',',' ')+' ₸' if price else 'Цена по запросу'
        f=dict(model=ad['title'],price=price,year=str(attrs.get(E('YEAR_CODE','year')) or ''),city=E('CITY',''))
        desc=html.unescape(re.sub('<[^>]*>',' ',ad.get('description') or ''))
        f["trade"]=trade_label(ad["title"]+". "+desc)
        cap=('🚘 '+ad['title']+'\n💰 '+price+'\n'+desc[:750]+'\n'+ad.get('url',''))[:1000]
        pics=[]
        for item in ad['images'][:10]:
            url=item['url'];u=urlparse(url)
            if u.scheme=='https' and (u.hostname or '').endswith(('.olxcdn.com','.olx.kz','.akamaized.net')):
                pics.append(net.get(url).raise_for_status().content)
        if pics: queue(key,f,pics,cap)
        else: raise ValueError('images')
def main():
    assert E('BOT_TOKEN') and owner.isdecimal()
    if live:
        assert all(E(k) for k in ['IG_ID','IG_TOKEN','GRAPH_VERSION','PUBLIC_URL']) and E('PUBLIC_URL').startswith('https://')
        threading.Thread(target=ThreadingHTTPServer(('0.0.0.0',int(E('PORT','8080'))),Photo).serve_forever,daemon=True).start()
    offset=0;next_scan=0
    while True:
        try:
            if E('OLX_TOKEN') and time.time()>=next_scan:
                next_scan=time.time()+600
                try: scan()
                except Exception: say('Не удалось загрузить объявления. Проверь доступ OLX, поля и фото.')
            for update in tg('getUpdates',offset=offset,timeout=20):
                offset=update['update_id']+1
                if 'callback_query' in update: decide(update['callback_query'])
                m=update.get('message',{})
                if phone(m): continue
                if str(m.get('chat',{}).get('id'))==owner and m.get('photo'):
                    path=tg('getFile',file_id=m['photo'][-1]['file_id'])['file_path']
                    pic=net.get('https://api.telegram.org/file/bot'+E('BOT_TOKEN')+'/'+path).raise_for_status().content
                    queue('demo'+secrets.token_hex(4),dict(model='ТЕСТ',city='Уральск',trade=trade_label(m.get('caption',''))),[pic],m.get('caption') or 'Проверка обложки')
                elif str(m.get('chat',{}).get('id'))==owner: say('Пришли фото автомобиля для теста без публикации.')
        except Exception as e:
            print(type(e).__name__,flush=True);time.sleep(5)
if __name__=='__main__':main()
