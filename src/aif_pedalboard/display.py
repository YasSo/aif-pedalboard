#!/usr/bin/env python3
import curses, json, os, time, subprocess, datetime, sys
from pathlib import Path
STATE=f"/run/user/{os.getuid()}/aif-pedalboard-board.json"
def display_settings(home=None):
    path=Path(home or Path.home())/'.config/aif-pedalboard/display-settings.json'
    try:value=json.loads(path.read_text(encoding='utf-8'))
    except (OSError,ValueError):return {'enabled':True,'rows':0,'cols':0}
    if (not isinstance(value,dict) or type(value.get('enabled')) is not bool or
        type(value.get('rows')) is not int or type(value.get('cols')) is not int or
        (value['rows']==0)!=(value['cols']==0) or (value['rows'] and not 10<=value['rows']<=100) or
        (value['cols'] and not 40<=value['cols']<=256)):
        return {'enabled':True,'rows':0,'cols':0}
    return value
SEG={'0':set('abcdef'),'1':set('bc'),'2':set('abdeg'),'3':set('abcdg'),
     '4':set('bcfg'),'5':set('acdfg'),'6':set('acdefg'),'7':set('abc'),
     '8':set('abcdefg'),'9':set('abcdfg'),'-':set('g')}
PIXEL_DIGITS={
 '0':('00111100','01100110','01101110','01110110','01100110','01100110','00111100','00000000'),
 '1':('00011000','00111000','00011000','00011000','00011000','00011000','00111100','00000000'),
 '2':('00111100','01100110','00000110','00001100','00110000','01100000','01111110','00000000'),
 '3':('00111100','01100110','00000110','00011100','00000110','01100110','00111100','00000000'),
 '4':('00001100','00011100','00101100','01001100','01111110','00001100','00001100','00000000'),
 '5':('01111110','01100000','01111100','00000110','00000110','01100110','00111100','00000000'),
 '6':('00111100','01100000','01111100','01100110','01100110','01100110','00111100','00000000'),
 '7':('01111110','01100110','00000110','00001100','00011000','00011000','00011000','00000000'),
 '8':('00111100','01100110','01100110','00111100','01100110','01100110','00111100','00000000'),
 '9':('00111100','01100110','01100110','00111110','00000110','00001100','00111000','00000000'),
 '-':('00000000','00000000','00000000','01111110','00000000','00000000','00000000','00000000')}
def big_digit_line(number,row):
    return '  '.join(''.join('█' if bit=='1' else ' ' for bit in PIXEL_DIGITS.get(ch,PIXEL_DIGITS['-'])[row]) for ch in number)
def glyph(ch, sx=4):
    m=SEG.get(ch,SEG['-']); H='━'; V='┃'; side=' '*sx; bar='━'*(3*sx)
    return [side+(bar if 'a' in m else ' '*len(bar))+side,
            (V*sx if 'f' in m else side)+' '*(3*sx)+(V*sx if 'b' in m else side),
            side+(bar if 'g' in m else ' '*len(bar))+side,
            (V*sx if 'e' in m else side)+' '*(3*sx)+(V*sx if 'c' in m else side),
            side+(bar if 'd' in m else ' '*len(bar))+side]
def getstate():
    try:
        with open(STATE,encoding='utf-8') as f: return json.load(f)
    except (OSError,ValueError): return {}
def service(name):
    try: return subprocess.check_output(['systemctl','--user','is-active',name],stderr=subprocess.DEVNULL,text=True,timeout=.4).strip()=='active'
    except Exception: return False
def audio_config():
    card_id=os.environ.get('AIFPB_ALSA_CARD_ID','K6')
    paths=[Path('/proc/asound')/card_id/'pcm0p/sub0/hw_params']
    try:
        for card in Path('/proc/asound').glob('card[0-9]*'):
            if (card/'id').read_text().strip()==card_id: paths.append(card/'pcm0p/sub0/hw_params')
    except OSError: pass
    for path in paths:
        try:
            data={line.split(':',1)[0].strip():line.split(':',1)[1].strip() for line in path.read_text().splitlines() if ':' in line}
            if data.get('rate') and data.get('period_size'):
                rate=data['rate'].split()[0]
                return f"{int(rate)//1000}kHz / {data['period_size']}"
        except OSError: pass
    def query(cmd):
        try: return subprocess.check_output([cmd],stderr=subprocess.DEVNULL,text=True,timeout=.4).strip()
        except Exception: return ''
    rate=query('jack_samplerate'); size=query('jack_bufsize')
    return f"{int(rate)//1000 if rate.isdigit() else '--'}kHz / {size or '--'}"
def bt_connected():
    try:
        out=subprocess.check_output(['wpctl','status','-n'],stderr=subprocess.DEVNULL,text=True,timeout=.7)
        return 'bluez_input.' in out or 'bluez_output.' in out
    except Exception: return False
def mode(v): return {'fx':'EFFECT','effect':'EFFECT','thru':'BYPASS','bypass':'BYPASS','mute':'MUTE'}.get(str(v).lower(),'WAIT')
def main(s):
    curses.curs_set(0); curses.start_color(); curses.use_default_colors()
    if curses.COLORS >= 256: bright,dark=46,22
    else: bright,dark=curses.COLOR_GREEN,curses.COLOR_GREEN
    curses.init_pair(1,bright,curses.COLOR_BLACK); curses.init_pair(2,dark,curses.COLOR_BLACK)
    # Active pedals use bright green text over a subdued dark green fill.
    # Text-mode terminals do not support alpha transparency; this is the closest
    # low-intensity green panel while keeping the lettering visibly green.
    if curses.COLORS >= 256: curses.init_pair(3,bright,dark)
    else: curses.init_pair(3,curses.COLOR_GREEN,curses.COLOR_BLACK)
    s.nodelay(True)
    screen=s
    while True:
        screen.bkgd(' ',curses.color_pair(1))
        screen.erase()
        screen_h,screen_w=screen.getmaxyx()
        # Use the real screen window when the terminal is exactly the panel
        # size. Creating an equally-sized child window can be positioned
        # inconsistently by some framebuffer/console combinations.
        if screen_w>100 and screen_h>30:
            s=curses.newwin(30,100,(screen_h-30)//2,(screen_w-100)//2)
        else:
            s=screen
        # newwin() creates a fresh window with blocking input by default.
        # Keep the refresh loop non-blocking so time and live state keep updating.
        s.nodelay(True)
        h,w=s.getmaxyx()
        # The 800x480 panel visibly fits 100x30 cells. The tty may report a
        # larger virtual canvas (for example 128x48), which gets cropped.
        visible_w,visible_h=min(w,100),min(h,30)
        width=max(40,visible_w); inner=width-3
        s.bkgd(' ',curses.color_pair(1)); s.erase()
        st=getstate(); p=st.get('preset',{}) if isinstance(st,dict) else {}; n=st.get('n','---') if isinstance(st,dict) else '---'
        n=f'{n:03d}' if isinstance(n,int) else str(n).zfill(3)[-3:]
        jack=service('aif-pedalboard'); bt=bt_connected()
        def put(y,x,text,reverse=False,bold=False,highlight=False):
            if not (0<=y<h and 0<=x<width): return
            if highlight: attrs=curses.A_BOLD
            elif reverse: attrs=curses.A_DIM
            else: attrs=curses.A_BOLD if bold else 0
            pair=3 if highlight else (2 if reverse or not bold else 1)
            try: s.addnstr(y,x,str(text),max(0,width-1-x),curses.color_pair(pair)|attrs)
            except curses.error: pass
        def rule(y,left='├',right='┤'):
            put(y,0,left+'─'*inner+right,bold=True)
        def header(y,title):
            prefix='┌─ '+title+' '; tail='─┐'
            put(y,0,prefix+'─'*max(0,width-1-len(prefix)-len(tail))+tail,bold=True)
        def refresh():
            screen.noutrefresh()
            if s is not screen: s.noutrefresh()
            curses.doupdate()
        keys=['wah','loop1','loop2','nam','cab','reverb']; titles=['FX1','LOOP 1','LOOP 2','NAM','FX2','FX3']
        title_by_key=dict(zip(keys,titles))
        enabled=p.get('enabled',{}) if isinstance(p,dict) else {}
        preset_order=p.get('order',keys) if isinstance(p,dict) else keys
        if not isinstance(preset_order,list) or len(set(preset_order))!=len(preset_order) or any(k not in keys for k in preset_order): preset_order=keys
        fx=p.get('fx',{}) if isinstance(p,dict) else {}
        if not isinstance(fx,dict): fx={}
        if not isinstance(enabled,dict): enabled={}
        details={'wah':fx.get('wah','Effect'),'loop1':'CH3 SEND/RETURN','loop2':'CH4 SEND/RETURN',
                 'nam':Path(str(p.get('model',''))).name or 'No model',
                 'cab':Path(str(p.get('ir','') or fx.get('cab',''))).name or str(fx.get('cab','Effect')),
                 'reverb':Path(str(p.get('revIR',''))).name or str(fx.get('reverb','Effect'))}
        if width <= 100 or visible_h <= 30:
            # Boxed 100x30 layout for the physical 800x480 panel.
            right=width-2
            def hline(y,left='├',rightcap='┤',title=''):
                text=left+'─'*(width-3)+rightcap
                if title:
                    text=left+'─ '+title+' '+'─'*max(0,width-len(title)-6)+rightcap
                put(y,0,text,bold=True)
            def sides(y):
                put(y,0,'│',bold=True); put(y,right,'│',bold=True)
            title='AIF Pedalboard'
            put(0,0,'┌─ '+title+' '+'─'*max(0,width-len(title)-6)+'┐',bold=True)
            status='JACK '+('ACTIVE' if jack else 'WAIT')+'  '+audio_config()+'  BT '+('CONNECTED' if bt else 'WAIT')
            put(1,2,status[:max(0,width-16)],reverse=not jack,bold=True)
            active_count=sum(bool(enabled.get(k,False)) for k in preset_order) if p else 0
            put(1,width-14,datetime.datetime.now().strftime('%m/%d %H:%M'),bold=True)
            sides(1); hline(2)
            hline(3,title='PRESET '+n)
            compact_digits=[big_digit_line(n,r) for r in range(7)]
            dx=4
            for r,line in enumerate(compact_digits):
                sides(4+r); put(4+r,dx,line,bold=True)
            name=str(p.get('name','WAITING FOR PRESET')) if isinstance(p,dict) else 'WAITING FOR PRESET'
            sides(11)
            sides(12); put(12,4,name[:max(0,width-6)],bold=True)
            c1=mode(p.get('ch1')) if p else 'WAIT'; c2=mode(p.get('ch2')) if p else 'WAIT'
            side=width//2-12
            room=width-side-2
            for row,key in enumerate(preset_order,start=4):
                active=bool(enabled.get(key,False)) if p else False
                state='ON' if active else ('OFF' if p else 'WAIT')
                detail=str(details.get(key,''))
                if key=='loop1': detail='CH3 SEND/RETURN'
                elif key=='loop2': detail='CH4 SEND/RETURN'
                line=f'{title_by_key[key]:<6} {state:<4} {detail}'
                if len(line)>room: line=line[:room-1]+'~'
                put(row,side,line,reverse=not active,bold=active)
            hline(13)
            put(14,0,'├─ INPUT CH1 '+'─'*max(1,width//2-14)+'┬─ INPUT CH2 '+'─'*max(1,width//2-14)+'┤',bold=True)
            left_input=('│  CH1 ['+c1+']').ljust(width//2-1)
            right_input=('  CH2 ['+c2+']').ljust(width//2-2)
            put(15,0,left_input+'│'+right_input+'│',bold=True)
            hline(16)
            hline(17,title='SIGNAL CHAIN  (RIGHT TO LEFT)')
            cell=14; gap=2; total=len(preset_order)*cell+max(0,len(preset_order)-1)*gap; start=max(1,(width-total)//2)
            chain_keys=list(reversed(preset_order))
            chain_titles=[title_by_key[key] for key in chain_keys]
            for i,(key,title) in enumerate(zip(chain_keys,chain_titles)):
                x=start+i*(cell+gap); active=bool(enabled.get(key,False)) if p else False
                put(18,x,'┌'+'─'*(cell-2)+'┐',reverse=not active,bold=True,highlight=active)
                put(19,x,'│'+title.center(cell-2)[:cell-2]+'│',reverse=not active,bold=True,highlight=active)
                put(20,x,'│'+('ON' if active else ('OFF' if p else 'WAIT')).center(cell-2)+'│',reverse=not active,bold=True,highlight=active)
                detail=str(details.get(key,''))
                if key=='loop1': detail='CH3 SEND'
                elif key=='loop2': detail='CH4 SEND'
                limit=cell-2
                first=detail[:limit]; second=detail[limit:2*limit]
                if len(detail)>2*limit: second=second[:limit-1]+'~'
                put(21,x,'│'+first.center(limit)+'│',reverse=not active,highlight=active)
                put(22,x,'│'+second.center(limit)+'│',reverse=not active,highlight=active)
                put(23,x,'└'+'─'*(cell-2)+'┘',reverse=not active,bold=True,highlight=active)
                if i<len(chain_keys)-1: put(20,x+cell,'←',bold=True)
            for y in range(18,24): sides(y)
            hline(24)
            hline(25,title='OUTPUT')
            put(26,2,'OUT 1/2   ·   STEREO',bold=True); put(26,55,'ACTIVE PEDALS  '+str(active_count)+'/6')
            sides(26); hline(27)
            put(28,2,'READY  ·  LIVE STATUS' if p else 'WAITING FOR PRESET STATE',bold=True); sides(28)
            hline(29,left='└',rightcap='┘')
            refresh()
            if s.getch() in (ord('q'),ord('Q')): break
            time.sleep(.5)
            continue
        header(0,'AIF Pedalboard')
        put(1,3,'JACK '+('● ACTIVE' if jack else '○ WAIT')+'   '+audio_config(),reverse=not jack,bold=True)
        put(1,76,'BLUETOOTH '+('● CONNECTED' if bt else '○ WAIT'),reverse=not bt,bold=True)
        put(1,width-13,f'{w} x {h}',bold=True)
        rule(2)
        put(3,4,'PRESET',bold=True)
        digits=[big_digit_line(n,r) for r in range(8)]
        dx=max(4,(width-len(digits[0]))//2); dy=4; sy=2
        for r,line in enumerate(digits): put(dy+r,dx,line,bold=True)
        name=p.get('name','WAITING FOR PRESET') if isinstance(p,dict) else 'WAITING FOR PRESET'
        put(15,max(4,(width-len(str(name)))//2),str(name)[:inner-4],bold=True)
        rule(18)
        c1=mode(p.get('ch1')) if p else 'WAIT'; c2=mode(p.get('ch2')) if p else 'WAIT'
        put(20,8,'INPUT  CH1',bold=True); put(22,8,'[ '+c1+' ]',bold=True)
        put(20,68,'INPUT  CH2',bold=True); put(22,68,'[ '+c2+' ]',bold=True)
        rule(25)
        put(27,4,'SIGNAL CHAIN',bold=True); put(27,20,'←  RIGHT TO LEFT  ←',bold=True)
        chain=list(preset_order)
        gap=1; cell=max(10,min(19,(width-8-max(0,len(chain)-1)*gap)//max(1,len(chain))))
        total=len(chain)*cell+max(0,len(chain)-1)*gap; start=max(4,(width-total)//2)
        for i,key in enumerate(chain):
            title=title_by_key[key]
            x=start+i*(cell+gap); active=bool(enabled.get(key,False)) if p else False
            put(30,x+(cell-len(title))//2,title,bold=True)
            status=('● ON' if active else '○ OFF') if p else '○ WAIT'
            put(32,x+(cell-len(status))//2,status,reverse=not active,bold=True)
            detail=str(details.get(key,''))
            if len(detail)>cell: detail=detail[:cell-1]+'…'
            put(34,x+(cell-len(detail))//2,detail)
            if i<5: put(32,x+cell,'←',bold=True)
        rule(35)
        put(38,4,'INPUT 1/2',bold=True); put(38,width-16,'OUT 1/2',bold=True)
        put(39,17,'─'*max(1,width-36)+'→',bold=True)
        put(42,4,'AIFPB  ·  48 kHz ENGINE',bold=True)
        put(42,width-31,'PRESET '+n+'  ·  '+str(name)[:18],bold=True)
        put(h-3,4,'READY  ·  LIVE STATUS',reverse=True,bold=True)
        footer='└─ Q  QUIT  ·  LIVE STATUS '+'─'*max(0,width-1-len('└─ Q  QUIT  ·  LIVE STATUS ')-1)+'┘'
        put(h-1,0,footer,bold=True)
        refresh()
        if s.getch() in (ord('q'),ord('Q')): break
        time.sleep(.5)
def prepare(home, username):
    settings=display_settings(home)
    current=subprocess.check_output(['/usr/bin/stty','-F','/dev/tty2','size'],text=True).split()
    Path('/run/aif-pedalboard-display-'+username+'.size').write_text(' '.join(current),encoding='ascii')
    subprocess.run(['/usr/bin/systemctl','stop','getty@tty2.service'],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,check=False)
    if settings['rows'] and settings['cols']:
        subprocess.run(['/usr/bin/stty','-F','/dev/tty2','rows',str(settings['rows']),'cols',str(settings['cols'])],check=True)
    subprocess.run(['/usr/bin/chvt','2'],check=True)
def restore(username):
    path=Path('/run/aif-pedalboard-display-'+username+'.size')
    try:rows,cols=path.read_text(encoding='ascii').split()
    except (OSError,ValueError):return
    subprocess.run(['/usr/bin/stty','-F','/dev/tty2','rows',rows,'cols',cols],check=False)
    path.unlink(missing_ok=True)
    subprocess.run(['/usr/bin/systemctl','start','getty@tty2.service'],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,check=False)
if __name__=='__main__':
    command_mode=sys.argv[1] if len(sys.argv)>1 else 'display'
    home=sys.argv[2] if len(sys.argv)>2 else None
    if command_mode=='condition':sys.exit(0 if display_settings(home)['enabled'] else 1)
    if command_mode=='prepare':prepare(home,sys.argv[3])
    elif command_mode=='restore':restore(sys.argv[2])
    else:curses.wrapper(main)
