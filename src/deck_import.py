"""Foreground-only deck import. Stop on ambiguous UI. Never save or overwrite decks."""
import re
from threading import Event,Thread
from queue import Queue,Empty

def read(vision,frame):
    rows,_=vision.ocr(frame,text_score=.65)
    result=[]
    for box,text,score in rows or []:
        try: score=float(score)
        except (ValueError,TypeError): continue
        if not .70<=score<=1: continue
        x,y=[round(sum(k)/len(k)) for k in zip(*box)]
        result.append((re.sub(r'\s+','',str(text)),x,y))
    return result

def find(rows,words):
    points=[(x,y) for s,x,y in rows if s in words]
    return points[0] if len(points)==1 else None

def forbidden(rows):
    return any(any(w in text for w in ('覆盖','替换当前','删除','购买','消耗','不足','未拥有','兑换','无法导入','缺少','已满'))
               for text,_,_ in rows)

def dialog(rows):
    center=[r for r in rows if 480<r[1]<1440 and 245<r[2]<820]
    return (not forbidden(center) and any(('分享码导入牌组' in s or s=='导入牌组') and y<400 for s,x,y in center)
            and bool(find([r for r in center if r[1]<950 and r[2]>650],['粘贴','黏贴'])))

def check_clipboard(code):
    import ctypes as c
    u=c.windll.user32
    kernel=c.windll.kernel32
    u.GetClipboardData.restype=c.c_void_p
    kernel.GlobalLock.argtypes=[c.c_void_p]
    kernel.GlobalLock.restype=c.c_void_p
    kernel.GlobalUnlock.argtypes=[c.c_void_p]
    if not u.OpenClipboard(None): raise ValueError('剪贴板忙，请稍后重试')
    try:
        handle=u.GetClipboardData(13)
        p=kernel.GlobalLock(handle) if handle else None
        if not p: raise ValueError('找不到分享码')
        try:
            if c.wstring_at(p)!=code: raise ValueError('剪贴板内容已改变，停止导入')
        finally: kernel.GlobalUnlock(handle)
    finally: u.CloseClipboard()

def check_levels(own,target):
    if own is False and target is True:
        raise PermissionError('原神为管理员，助手为普通权限。Windows 会阻止点击。可直接点游戏内的粘贴和导入，或关闭后用相同权限启动助手。')
    if own is None or target is None:
        raise PermissionError('无法核实窗口权限，已停止自动操作。可手动粘贴分享码。')

def check_game(game):
    import windows_game as windows
    client=game.current_client()
    check_levels(windows.process_elevation(windows._current_process()),windows.window_elevation(client.hwnd))
    return client

def start(app,ui,root,win,code,msg):
    if ui.deck_busy or ui.worker is not None: raise ValueError('请先结束当前任务')
    if not re.fullmatch('[A-Za-z0-9+/]{68}',code): raise ValueError('无效的分享码')
    win.clipboard_clear()
    win.clipboard_append(code)
    win.update_idletasks()
    stopped=Event()
    answers=Queue()
    def run():
        game=None
        try:
            game=app.WindowsGame(stopped)
            game.delay(4)
            check_game(game)
            vision=app.Vision(app.ASSETS)
            result=transfer(game,vision,code)
        except app.RunStopped: result='导入已停止'
        except Exception as exc: result='导入已停止，分享码已复制。'+str(exc)
        finally:
            if game: game.close()
        answers.put(result)
    def poll():
        try: result=answers.get_nowait()
        except Empty:
            if not win.winfo_exists(): stopped.set()
            root.after(200,poll)
            return
        ui.deck_busy=False
        ui.report(result)
        if win.winfo_exists(): msg(result)
    ui.deck_busy=True
    msg('已复制分享码，4 秒后检查原神前台。请切回空白牌组编辑页，按 F8 可停止。')
    Thread(target=run,daemon=True).start()
    root.after(200,poll)

def top_counts(rows):
    def count(start,end,total):
        values=set()
        for s,x,y in rows:
            if start<x<end and y<108:
                m=re.fullmatch(r'[^0-9]*([0-9]{1,2})/'+str(total),s.replace('／','/'))
                if m: values.add(int(m.group(1)))
        if len(values)==1: return values.pop()
    return count(1460,1580,3),count(1600,1720,30)

def editor(rows):
    return any('保存' in s and x>1450 and y>920 for s,x,y in rows) and any(
        '牌组外观' in s or ('筛选' in s and y>920) or ('加入牌组' in s and 160<y<420) for s,x,y in rows)

def editor_rows(vision,frame):
    rows=read(vision,frame)
    for total,left,right in ((3,1494,1555),(30,1628,1708)):
        for pad in (0,5):
            for text,conf in vision.read_text(frame,(left-pad,24-pad,right+pad,64+pad),line=True):
                if float(conf)>=.78:
                    rows.append((re.sub(r'\s+','',text),(left+right)//2,43))
            if top_counts(rows)[int(total==30)] is not None: break
    if not editor(rows):
        for left,right in ((132,218),(1685,1783)):
            for text,conf in vision.read_text(frame,(left,1001,right,1052),line=True):
                if float(conf)>=.78: rows.append((text.replace(' ',''),(left+right)//2,1026))
    return rows

def menu(rows):
    return find([r for r in rows if r[1]>1200 and r[2]<700],
        ('使用分享码导入牌组','使用分享码导入','导入牌组','导入','使用分享码','导入分享码','使用牌组分享码','通过分享码导入','分享码导入'))

def empty(rows):
    return editor(rows) and top_counts(rows)==(0,0) and not forbidden(rows)

def transfer(game,vision,code,send=check_clipboard):
    def observe():
        frame=game.capture()
        return editor_rows(vision,frame)
    def click(point):
        game.click(point)
        game.delay(.9)
        return observe()
    rows=observe()
    blank=empty(rows)
    if not blank and top_counts(rows)==(0,0) and dialog(rows) and not forbidden(rows): blank=True
    if not blank: raise ValueError('未确认 0/3 和 0/30，停止导入。请使用新的空白牌组。')
    if not dialog(rows):
        if not menu(rows): rows=click((1756,43))
        if not dialog(rows):
            pos=menu(rows)
            if not pos or forbidden([r for r in rows if '删除牌组' not in r[0]]): raise ValueError('未识别导入菜单，请打开分享码输入框后重试。')
            rows=click(pos)
    if not dialog(rows): raise ValueError('未识别分享码输入框，未继续点击。')
    return fill_dialog(rows,code,click,send)

def fill_dialog(rows,code,click,verify):
    def control(rows,left):
        return find([r for r in rows if 665<r[2]<810 and
                     ((640<r[1]<900) if left else (1030<r[1]<1340))],
                     ['粘贴','黏贴'] if left else ['导入'])
    point=control(rows,True)
    if not point or forbidden(rows): raise ValueError('未找到粘贴按钮。')
    verify(code)
    rows=click(point)
    point=control(rows,False)
    if not point or not dialog(rows) or forbidden(rows):
        raise ValueError('未确认粘贴后的导入按钮，请检查输入框。')
    if not any(540<x<1380 and 410<y<655 and re.search('[A-Za-z0-9+/]{8}',s)
               for s,x,y in rows):
        raise ValueError('输入框未检测到分享码，未继续导入。')
    verify(code)
    rows=click(point)
    if forbidden(rows): return '游戏提示缺牌或需要确认，请查看原神。未保存或覆盖。'
    if editor(rows) and top_counts(rows)==(3,30):
        return '已在游戏中检测到 3 名角色和 30 张行动牌，请核对后保存。'
    return '已点击导入，请在原神检查预览、缺牌提示和保存选项。'

def check_import():
    check_levels(False,False)
    check_levels(True,True)
    for a,b in [(False,True),(None,True),(False,None)]:
        try: check_levels(a,b)
        except PermissionError: pass
        else: raise AssertionError('unsafe input allowed')
    blank=[('0/3',1523,43),('0/30',1667,43),('更改牌组外观',1650,180),('保存',1730,1030)]
    assert empty(blank) and not empty(blank[1:])
    assert not empty([('1/3',1523,43),*blank[1:]])
    assert not empty([('1/3',1523,43),*blank])
    assert not empty([*blank,('覆盖已有牌组',960,420)])
    assert menu([('导入牌组',1620,185)])==(1620,185)
    assert not menu([('保存',1600,250)])
    assert not dialog([('输入分享码',760,430),('确认',1190,720)])

    popup=[('使用分享码导入牌组',960,324),('粘贴',770,735),('导入',1180,735)]
    assert dialog(popup) and not dialog([*popup,('覆盖',960,500)])
    filled=[*popup,('ABCD1234abcd',950,510)]
    done=[('3/3',1523,43),('30/30',1667,43),*blank[2:]]
    calls=[]
    def click(point):
        calls.append(point)
        return filled if len(calls)==1 else done
    assert '已在游戏' in fill_dialog(popup,'x',click,lambda _:None)
    assert calls==[(770,735),(1180,735)]
    try: fill_dialog(popup,'x',lambda _:popup,lambda _:None)
    except ValueError: pass
    else: raise AssertionError('empty field accepted')

    class Fake:
        def __init__(self,frames):
            self.frames=iter(frames)
            self.pressed=[]
        def capture(self): return next(self.frames)
        def click(self,point): self.pressed.append(point)
        def delay(self,seconds): pass
        def read_text(self,*args,**kwargs): return []
        def ocr(self,rows,text_score):
            return [([(x,y)]*4,s,'0.99') for s,x,y in rows]+[([(0,0)]*4,'覆盖',v)
                    for v in ('nan','0.1','bad',None)],0
    example=Fake([blank,blank+[('使用分享码导入牌组',1590,155)],popup,filled,done])
    assert '30 张' in transfer(example,example,'test',lambda _:None)
    assert example.pressed==[(1756,43),(1590,155),(770,735),(1180,735)]
    full=Fake([done])
    try: transfer(full,full,'test',lambda _:None)
    except ValueError: pass
    else: raise AssertionError('nonempty deck accepted')
    assert not full.pressed
