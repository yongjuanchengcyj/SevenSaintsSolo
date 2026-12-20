"""Collection reader for a blank, foreground deck editor. No deck mutation."""
import json
from datetime import datetime
from pathlib import Path
from queue import Queue,Empty
from threading import Event,Thread
import deck_import

def key_for(r):
    return r['name'] if r['type']=='角色' else str(r['id'])

def limit(r):
    return 1 if r['type']=='角色' or 'LEGEND' in r['tags'] else 2

def read_stock(folder,rows):
    path=folder/'collection-v18.json'
    entries={}
    legacy=not path.exists()
    file=folder/'deck-stock.json' if legacy else path
    if not file.exists(): return entries
    try: raw=json.loads(file.read_text(encoding='utf8'))
    except (ValueError,OSError): return entries
    if not isinstance(raw,dict): return entries
    for r in rows:
        k=key_for(r)
        val=raw.get(k)
        if legacy:
            # Old full limits were implicit. Never interpret them as verified ownership.
            if type(val)==int and 0<=val<limit(r): entries[k]=[val,'旧版限制']
        elif (isinstance(val,list) and len(val)==2 and type(val[0])==int and
              0<=val[0]<=limit(r) and val[1] in ('手动','扫描','牌组','旧版限制','待核对')):
            entries[k]=val
    return entries

def save_stock(folder,entries):
    folder.mkdir(exist_ok=True,parents=True)
    file=folder/'collection-v18.json'
    temp=file.with_suffix('.tmp')
    temp.write_text(json.dumps(entries,ensure_ascii=False),encoding='utf8')
    temp.replace(file)

def availability(entries,rows,strict):
    result={}
    for r in rows:
        key=key_for(r)
        value,source=entries.get(key,(0,'未知'))
        if strict:
            result[key]=value if source in ('手动','扫描','牌组') else 0
        else:
            result[key]=value if source in ('手动','扫描','旧版限制') else limit(r)
    return result

def combine(entries,found,source='扫描'):
    for key,value in found.items():
        previous,kind=entries.get(key,(0,'未知'))
        if kind=='手动': continue
        if source=='牌组' and kind in ('牌组','扫描') and previous>=value: continue
        if value is None:
            if kind in ('未知','待核对'): entries[key]=[0,'待核对']
        elif source=='扫描' and kind in ('扫描','牌组') and previous>value:
            entries[key]=[0,'待核对']
        elif source=='扫描' and kind=='旧版限制' and previous<value:
            entries[key]=[0,'待核对']
        else:
            entries[key]=[value,source]

def merge_seen(seen,observations):
    for key,number in observations:
        if key not in seen: seen[key]=number
        elif seen[key]!=number: seen[key]=None

def feature(im):
    import cv2,numpy as np
    h,w=im.shape[:2]
    x=im[round(h*.19):round(h*.79),round(w*.12):round(w*.88),:3]
    x=cv2.resize(x,(12,17),interpolation=cv2.INTER_AREA).astype(np.float32)
    gray=x.mean(2)
    y=np.concatenate(((gray-gray.mean()).ravel(),(.73*(x-gray[:,:,None])).ravel()))
    return y/max(np.linalg.norm(y),1)

def edges(vectors):
    import numpy as np
    gray=vectors[:,:204].reshape(-1,17,12)
    delta=np.concatenate([np.diff(gray,axis=k).reshape(len(gray),-1) for k in (1,2)],axis=1)
    return delta/np.maximum(np.linalg.norm(delta,axis=1,keepdims=True),1e-8)

class Index:
    def __init__(self,folder,rows):
        import numpy as np
        bank=json.loads((folder/'faces.json').read_text(encoding='utf8'))
        self.groups={}
        self.details={}
        for hero in (True,False):
            group=[r for r in rows if (r['type']=='角色')==hero and str(r['id']) in bank]
            if len(group)<2: raise ValueError('卡面特征库不完整')
            matrix=np.array([bank[str(r['id'])] for r in group],dtype=np.float32)/1000
            self.groups[hero]=group,matrix
            self.details[hero]=edges(matrix)

    def identify(self,crop,hero):
        import numpy as np
        rows,matrix=self.groups[hero]
        query=feature(crop)
        scores=np.einsum('ij,j->i',matrix,query)
        idx=int(scores.argmax())
        top=float(scores[idx])
        scores[idx]=-1
        margin=top-float(scores.max())
        if top<.78: return None,round(top,3)
        if margin<.075:
            # Similar backgrounds need a second check on local luminance changes.
            detail=np.einsum('ij,j->i',self.details[hero],edges(query[None,:])[0])
            own=float(detail[idx])
            detail[idx]=-1
            if top<.93 or own<.83 or own-float(detail.max())<.12:
                return None,round(top,3)
        return rows[idx],round(top,3)

def centers(frame):
    # Use the paired gold edges rather than assuming the list snaps to whole cards.
    import numpy as np
    roi=frame[620:824].astype(np.int16)
    b,g,r=roi.transpose(2,0,1)
    gold=((r>162)&(g>145)&(b>104)&(r>=b-5)&(r-b<113)).mean(axis=0)
    border=np.maximum.reduce([np.roll(gold,k) for k in range(-3,4)])
    matches=[]
    for x in range(164,1760):
        val=min(border[x-82],border[x+82])
        if val>.48: matches.append((val,x))
    result=[]
    for val,x in sorted(matches,key=lambda p:(-p[0],abs(p[1]-211)%187)):
        if all(abs(x-z)>138 for z in result): result.append(x)
    return sorted(result)

def quantity(frame,x,vision):
    import cv2,numpy as np
    # Badge center lies below the frame. Never read the cost in the upper left.
    box=frame[836:868,x-23:x+24]
    b,g,r=box.astype(np.int16).transpose(2,0,1)
    pale=(r>145)&(g>125)&(b>78)&(r-b>17)&(r-b<125)
    yy,xx=np.where(pale)
    if len(xx)<100: return None
    mid=x-23+int(round(np.median(xx)))
    tile=frame[840:857,mid-9:mid+10]
    gray=cv2.cvtColor(tile,cv2.COLOR_BGR2GRAY)
    if gray.std()<16: return None
    gray=cv2.resize(gray,None,fx=5,fy=5,interpolation=cv2.INTER_CUBIC)
    digit=cv2.convertScaleAbs(gray,alpha=1.15)
    votes=[]
    for im in (digit,cv2.threshold(gray,128,255,cv2.THRESH_BINARY)[1]):
        im=cv2.copyMakeBorder(im,8,8,18,18,cv2.BORDER_CONSTANT,value=240)
        rgb=cv2.cvtColor(im,cv2.COLOR_GRAY2BGR)
        for label,conf in vision.read_text(rgb,(0,0,rgb.shape[1],rgb.shape[0]),line=True):
            if float(conf)>=.18 and label.strip() in ('1','2'): votes.append((int(label.strip()),float(conf)))
    if votes and len({v for v,_ in votes})==1:
        number=votes[0][0]
        if max(c for _,c in votes)>=.83: return number
        # With low confidence, require two independent preprocessing passes
        # and check for the diagonal stem of "2" versus the vertical stem of "1".
        mask=gray<116
        occupied=np.flatnonzero(mask.sum(axis=1)>5)
        if len(votes)==2 and len(occupied)>32:
            stem=mask[occupied[0]:occupied[-1]+1]
            h=len(stem)
            def position(a,b):
                coords=np.where(stem[int(h*a):int(h*b)])[1]
                return float(np.median(coords)) if len(coords)>20 else None
            hi,lo=position(.32,.49),position(.61,.76)
            if hi is not None and lo is not None:
                if number==2 and hi-lo>7: return 2
                if number==1 and abs(hi-lo)<4: return 1
    return None

def parse(frame,index,hero,vision):
    results=[]
    for x in centers(frame):
        row,score=index.identify(frame[582:836,x-84:x+84],hero)
        amount=None
        if row:
            amount=1 if hero else quantity(frame,x,vision)
            if amount is not None: amount=min(amount,limit(row))
        results.append(dict(x=x,key=key_for(row) if row else None,count=amount,score=score))
    return results

def is_hero(frame):
    import numpy as np
    def bar(x):
        b,g,r=frame[77:93,x-39:x+40].astype(np.int16).transpose(2,0,1)
        return float(((r>165)&(g>142)&(b>85)&(r-b>15)).mean(axis=1).max())
    a,b=bar(912),bar(1008)
    if max(a,b)<.6 or abs(a-b)<.35: raise ValueError('未确认角色或行动牌标签')
    return a>b

def blank(frame,vision):
    rows=deck_import.editor_rows(vision,frame)
    counts=deck_import.top_counts(rows)
    hint=any('加入牌组' in s and 160<y<420 for s,x,y in rows)
    if (not (deck_import.empty(rows) or (hint and all(n in (0,None) for n in counts)
            and not any(x>1460 and y<108 and '/' in s and any(c.isdigit() and c!='0'
                        for c in s.split('/')[0]) for s,x,y in rows)
            and not deck_import.forbidden(rows))) or deck_import.dialog(rows)):
        raise ValueError(f'请打开空白牌组并关闭弹窗。识别计数 {counts}，编辑页 {deck_import.editor(rows)}，空白提示 {hint}')
    return is_hero(frame)

def wheel(game,direction):
    import ctypes
    game.move((980,757))
    game.delay(.09)
    if game.current_client()!=game.last_client: raise ValueError('窗口位置变化，已停止')
    ctypes.windll.user32.mouse_event(0x0800,0,0,direction*120,0)
    game.delay(.22)
    game.move((960,475))
    game.delay(.49)

def capture_series(game,vision,index,dest,auto,emit):
    import numpy as np,cv2
    dest.mkdir(exist_ok=False,parents=True)
    seen={}
    report=[]
    def snap():
        frame=game.capture()
        if not 1.58<=game.last_client.width/game.last_client.height<=1.62:
            raise ValueError('请使用 16:10 游戏窗口，例如 1440 × 900')
        return frame
    def stamp(frame): return cv2.resize(frame[585:833,93:1828],(300,45)).astype(np.int16)
    def move(direction,hero):
        before=snap()
        if is_hero(before)!=hero: raise ValueError('页面改变，扫描已停止')
        wheel(game,direction)
        after=snap()
        if is_hero(after)!=hero: raise ValueError('标签已改变，扫描已停止')
        return np.abs(stamp(after)-stamp(before)).mean()>4
    initial=snap()
    try: first=blank(initial,vision)
    except ValueError:
        import contextlib
        with contextlib.suppress(ValueError):
            label='角色' if is_hero(initial) else '行动牌'
            if len(centers(initial))>=3:
                cv2.imencode('.png',initial[565:886,74:1844])[1].tofile(str(dest/(label+'-待检查.png')))
        raise
    for hero in ([True,False] if auto else [first]):
        frame=snap() if auto else initial
        if auto and blank(frame,vision)!=hero:
            game.click((912 if hero else 1008,43))
            game.delay(.35)
            game.move((960,475))
            game.delay(.65)
            if blank(snap(),vision)!=hero: raise ValueError('标签切换未生效')
        label='角色' if hero else '行动牌'
        if auto:
            emit('正在定位'+label+'列表起点')
            for _ in range(110):
                if not move(1,hero) and not move(1,hero): break
            else: raise ValueError('未确认列表起点')
        for page in range(125):
            frame=snap() if auto else initial
            if is_hero(frame)!=hero: raise ValueError('画面变化，已停止')
            if auto and page%6==0: blank(frame,vision)
            cards=parse(frame,index,hero,vision)
            if not cards or not any(c['key'] for c in cards):
                cv2.imencode('.png',frame[565:886,74:1844])[1].tofile(str(dest/(label+'-待检查.png')))
                raise ValueError('未识别到可靠卡面，已保留列表局部图用于排查')
            merge_seen(seen,[(c['key'],c['count']) for c in cards if c['key']])
            name=label+f'-{page+1:03d}'
            cv2.imencode('.jpg',frame[565:886,74:1844])[1].tofile(str(dest/(name+'.jpg')))
            report.append(dict(page=name,cards=cards))
            (dest/'scan.json').write_text(json.dumps(report,ensure_ascii=False),encoding='utf8')
            emit(f'{label}第 {page+1} 屏，已读到 {len(seen)} 种，数量待核对 {sum(v is None for v in seen.values())} 种')
            if not auto: break
            if not move(-1,hero) and not move(-1,hero): break
        else: raise ValueError('翻页超过上限，已停止')
    return seen,report

def launch(app,ui,win,root,rows,auto,notify,accept):
    if ui.deck_busy or ui.worker is not None: raise ValueError('请先停止对局或导入')
    messages=Queue()
    stop=Event()
    dest=app.DATA/'收藏采集'/datetime.now().strftime('%Y%m%d-%H%M%S-%f')
    def run():
        game=None
        try:
            game=app.WindowsGame(stop)
            game.delay(4)
            if auto: deck_import.check_game(game)
            else: game.current_client()
            index=Index(root,rows)
            vision=app.Vision(app.ASSETS)
            seen,report=capture_series(game,vision,index,dest,auto,lambda s:messages.put(('progress',s)))
            messages.put(('done',(seen,report)))
        except app.RunStopped: messages.put(('error','已停止，未写入收藏'))
        except Exception as exc:
            if dest.is_dir():
                try: (dest/'status.txt').write_text(str(exc),encoding='utf8')
                except OSError: pass
            messages.put(('error',str(exc)))
        finally:
            if game: game.close()
    def poll():
        if not win.winfo_exists(): stop.set()
        try:
            while True:
                kind,val=messages.get_nowait()
                if kind!='progress': ui.deck_busy=False
                if not win.winfo_exists():
                    if kind!='progress': return
                    continue
                if kind=='done': accept(*val)
                else: notify(val)
                if kind!='progress': return
        except Empty: app_root.after(200,poll)
    app_root=win.master
    ui.deck_busy=True
    notify('4 秒内切回原神空白牌组，保持前台。F8 停止。只保存卡牌列表局部。')
    Thread(target=run,daemon=True).start()
    app_root.after(200,poll)
