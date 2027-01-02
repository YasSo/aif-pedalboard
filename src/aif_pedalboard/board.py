import select
import re
import os,sys,time,json,fcntl,subprocess as sp,socket,tempfile
from copy import deepcopy
from urllib.parse import unquote,urlsplit
from pathlib import Path
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
from threading import Lock,Thread
import importlib.util
_bt_spec=importlib.util.spec_from_file_location('aifpb_bluetooth_control',Path(__file__).with_name('bluetooth_control.py'))
if _bt_spec is None or _bt_spec.loader is None:raise ImportError('AIFPB Bluetooth controls are unavailable')
bt=importlib.util.module_from_spec(_bt_spec)
_bt_spec.loader.exec_module(bt)
_graph_spec=importlib.util.spec_from_file_location('aifpb_board_graph',Path(__file__).with_name('board_graph.py'))
if _graph_spec is None or _graph_spec.loader is None:raise ImportError('AIFPB pedalboard graph support is unavailable')
graph_model=importlib.util.module_from_spec(_graph_spec)
_graph_spec.loader.exec_module(graph_model)
os.environ["LC_ALL"]="C"
home=Path.home()
cfg=home/'.config/aif-pedalboard/board.json'
config_dir=cfg.parent
preset_dir=config_dir/'presets'
builtin_presets=Path('/usr/local/share/aif-pedalboard/presets.json')
channel_map_file=config_dir/'channel-mapping.json'
midi_settings_file=config_dir/'midi-settings.json'
midi_routing_file=config_dir/'midi-routing.json'
display_settings_file=config_dir/'display-settings.json'
display_reload_file=config_dir/'display-settings.reload'
baseproject=Path(os.environ.get('AIFPB_CARLA_PROJECT',str(config_dir/'default-jack2.carxp'))).expanduser()
pedal_presets_file=cfg.with_name('pedal-presets.json')
runtime=Path('/run/user')/str(os.getuid())
live=runtime/'aif-pedalboard-board.json'
fx_monitor_lock=Lock()
fx_monitor={}
fx_monitor_revision=0
fx_monitor_debug={'udpPackets':0,'tcpConnections':0,'tcpPackets':0,'callbacks':0,'parameters':0,'updates':0,'lastPath':'','lastTags':'','lastAction':None,'lastPlugin':None,'lastParameter':None,'lastError':''}
CARLA_OSC_CALLBACK=5
FX_OUTPUTS={
 'http://two-play.com/plugins/toob-tuner':{0:'FREQ'},
 'http://two-play.com/plugins/toob-looper-one':{1:'record_led',2:'play_led',3:'position',5:'bar_led',6:'beat_led',11:'trigger_led'},
 'http://two-play.com/plugins/toob-looper-four':{3:'record_led1',5:'play_led1',6:'position1',10:'record_led2',12:'play_led2',13:'position2',17:'record_led3',19:'play_led3',20:'position3',24:'record_led4',26:'play_led4',27:'position4',28:'bar_led',29:'beat_led',34:'trigger_led'}
}
entry=Path(__file__).resolve()
blocks=['wah','loop1','loop2','nam','cab','reverb']
def read(p):return json.loads(p.read_text())
def save(p,data):
    p.parent.mkdir(parents=True,exist_ok=True)
    fd,name=tempfile.mkstemp(prefix='.'+p.name+'.',suffix='.tmp',dir=p.parent)
    try:
        with os.fdopen(fd,'w') as f:
            json.dump(data,f,ensure_ascii=False,indent=2)
            f.write('\n');f.flush();os.fsync(f.fileno())
        os.replace(name,p)
        dfd=os.open(p.parent,os.O_RDONLY)
        try:os.fsync(dfd)
        finally:os.close(dfd)
    except BaseException:
        try:os.unlink(name)
        except FileNotFoundError:pass
        raise

def preset_path(k):return preset_dir/(number(int(k))+'.json')
def preset_stamp():
    if not preset_dir.exists():return ()
    return tuple((p.name,p.stat().st_mtime_ns,p.stat().st_size) for p in sorted(preset_dir.glob('[0-9]*.json')) if re.fullmatch(r'\d+\.json',p.name))
def validate_preset(p):
    if not isinstance(p,dict):raise ValueError('Preset must be an object')
    check(p)
    return p
def builtin_bank():
    bank={}
    source=builtin_presets if builtin_presets.exists() else config_dir/'presets.json'
    for pc,item in read(source)['presets'].items():
        p=dict(name=item['name'],ch1='fx',ch2='mute',order=blocks,enabled={k:k!='loop2' and (k!='loop1' or item['loop']) for k in blocks})
        check(p);bank[number(int(pc)+1)]=p
    if '1' not in bank:raise ValueError('Preset 1 is required')
    return bank
def load_bank():
    if not preset_dir.exists():
        if cfg.exists():
            bank=read(cfg)
            if not isinstance(bank,dict):raise ValueError('Preset bank is invalid')
            for k,p in bank.items():validate_preset(p)
        else:bank=builtin_bank()
        preset_dir.mkdir(parents=True,exist_ok=True)
        for k,p in bank.items():save(preset_path(k),p)
    bank={}
    for path in sorted(preset_dir.glob('[0-9]*.json')):
        if not re.fullmatch(r'\d+\.json',path.name):continue
        try:
            k=number(int(path.stem));raw=read(path);p=validate_preset(deepcopy(raw))
            if p!=raw:
                save(path.with_suffix(path.suffix+'.bak'),raw)
                save(path,p)
        except Exception as error:
            backup=path.with_suffix(path.suffix+'.bak')
            try:
                p=validate_preset(read(backup));k=number(int(path.stem));save(path,p)
                print(f'AIFPB: restored preset {k} from its previous copy: {error}',file=sys.stderr)
            except Exception:
                defaults=builtin_bank();k=number(int(path.stem))
                if k not in defaults:
                    print(f'AIFPB: skipping invalid preset file {path.name}: {error}',file=sys.stderr);continue
                p=defaults[k];save(path,p)
                print(f'AIFPB: restored preset {k} from the built-in default: {error}',file=sys.stderr)
        bank[k]=p
    if '1' not in bank:raise ValueError('Preset 1 is required')
    return bank
def save_preset(k,p):
    k=number(int(k));validate_preset(p);path=preset_path(k)
    if path.exists():
        try:validate_preset(read(path))
        except Exception:pass
        else:save(path.with_suffix(path.suffix+'.bak'),read(path))
    save(path,p)
def number(n):
    if type(n)!=int or not 1<=n<=128:raise ValueError('Preset number must be between 1 and 128')
    return str(n)
def check(p):
    p.setdefault('loops',{})
    if not isinstance(p['loops'],dict):raise ValueError('Loop settings must be an object')
    for key in ('loop1','loop2'):
        value=p['loops'].setdefault(key,{'mix':1.0,'return_invert':False})
        if not isinstance(value,dict):
            raise ValueError('Invalid loop settings: '+key)
        if 'mode' in value:
            if (set(value)!={'mode','mix','return_invert'} or
                value['mode'] not in ('insert','send_thru','parallel_mix') or
                type(value['mix']) not in (int,float) or not 0<=value['mix']<=1 or
                type(value['return_invert']) is not bool):
                raise ValueError('Invalid loop settings: '+key)
            mix={'insert':1.0,'send_thru':0.0,'parallel_mix':float(value['mix'])}[value['mode']]
            value={'mix':mix,'return_invert':value['return_invert']}
            p['loops'][key]=value
        if (set(value)!={'mix','return_invert'} or
            type(value['mix']) not in (int,float) or not 0<=value['mix']<=1 or
            type(value['return_invert']) is not bool):
            raise ValueError('Invalid loop settings: '+key)
    if 'fx' in p and (not isinstance(p['fx'],dict) or set(p['fx']) not in (set(defaults),set(defaults)|{'cab'}) or not all(isinstance(n,str) and n for n in p['fx'].values())):raise ValueError('Invalid FX settings')
    if set(p)-{'fx','model','ir','revIR','knobs','loops','graph'}!=set('name ch1 ch2 order enabled'.split()) or type(p['name'])!=str or not 1<=len(p['name'].strip())<=48:raise ValueError('Check the preset name and fields')
    if any(p[k] not in ('fx','mute','thru') for k in ('ch1','ch2')) or any(type(p.get(k,''))!=str for k in ('ir','model','revIR')):raise ValueError('Invalid input settings')
    if not isinstance(p.get('knobs',{}),dict) or any(not isinstance(v,dict) for v in p.get('knobs',{}).values()):raise ValueError('Invalid pedal settings')
    if (not isinstance(p['order'],list) or len(p['order'])>graph_model.MAX_ELEMENTS or
        len(set(p['order']))!=len(p['order']) or any(k not in blocks for k in p['order']) or
        not isinstance(p['enabled'],dict) or set(p['enabled'])!=set(p['order']) or
        not all(type(x) is bool for x in p['enabled'].values())):raise ValueError('Invalid pedal order or duplicate blocks')
    p['graph']=graph_model.from_legacy(p)
def init():
    if cfg.exists():
        bank=read(cfg)
        if not isinstance(bank,dict):raise ValueError('Preset bank is invalid')
        for p in bank.values():
            if 'input' in p:
                i=p.pop('input');p['ch'+str(i)]='fx';p['ch'+str(3-i)]=p.pop('other')
            check(p)
        preset_dir.mkdir(parents=True,exist_ok=True)
        for k,p in bank.items():
            if not preset_path(k).exists():save_preset(k,p)
        load_bank()
        cfg.unlink()
        dfd=os.open(config_dir,os.O_RDONLY)
        try:os.fsync(dfd)
        finally:os.close(dfd)
    load_bank()
def capture_roles():
    return ('unused','input1','input2',*(f'loop{i}_return' for i in range(1,5)),*(f'loop{i}_return_{ch}' for i in range(1,4) for ch in ('l','r')))
def playback_roles():
    return ('unused','main_mono','main_left','main_right',*(f'loop{i}_send' for i in range(1,5)),*(f'loop{i}_send_{ch}' for i in range(1,4) for ch in ('l','r')),'input1_bypass','input2_bypass','input_mix_bypass')
def default_channel_map(captures,playbacks):
    capture={str(n):'unused' for n in captures}
    playback={str(n):'unused' for n in playbacks}
    if captures:capture[str(captures[0])]='input1'
    if len(playbacks)>=4 and len(captures)>=4:
        playback[str(playbacks[0])]='main_left';playback[str(playbacks[1])]='main_right'
        playback[str(playbacks[2])]='loop1_send';playback[str(playbacks[3])]='loop2_send'
        capture[str(captures[1])]='input2';capture[str(captures[2])]='loop1_return';capture[str(captures[3])]='loop2_return'
    elif len(playbacks)>=2 and len(captures)>=3:
        playback[str(playbacks[0])]='main_mono';playback[str(playbacks[1])]='loop1_send'
        capture[str(captures[1])]='input2';capture[str(captures[2])]='loop1_return'
    elif len(playbacks)>=2 and len(captures)>=2:
        playback[str(playbacks[0])]='main_mono';playback[str(playbacks[1])]='loop1_send'
        capture[str(captures[1])]='loop1_return'
    elif playbacks:playback[str(playbacks[0])]='main_mono'
    return {'capture':capture,'playback':playback}
def load_channel_map():
    try:value=read(channel_map_file)
    except FileNotFoundError:return None
    if not isinstance(value,dict) or set(value) not in ({'capture','playback'},{'capture','playback','card'}) or any(not isinstance(value[k],dict) for k in ('capture','playback')):
        raise ValueError('AIF channel mapping file is invalid')
    value.setdefault('card',None)
    if value['card'] is not None and not isinstance(value['card'],str):raise ValueError('AIF channel mapping file is invalid')
    # Migrate the earlier role-to-channel format to per-physical-channel assignments.
    if value['capture'] and all(k in ('input1','input2','loop1_return','loop2_return') for k in value['capture']):
        value={'capture':{str(n):role for role,n in value['capture'].items()},'playback':{str(n):role for role,n in value['playback'].items()},'card':value.get('card')}
        save(channel_map_file,value)
    for direction,roles in (('capture',capture_roles()),('playback',playback_roles())):
        if any(not isinstance(k,str) or not k.isdigit() or not 1<=int(k)<=64 or role not in roles for k,role in value[direction].items()):
            raise ValueError('AIF channel mapping file is invalid')
        assigned=[role for role in value[direction].values() if role!='unused']
        if len(assigned)!=len(set(assigned)):raise ValueError('AIF channel mapping contains duplicate roles')
    return value
channel_map=load_channel_map()
def channel_for(direction,role):
    if not channel_map:return None
    if direction=='playback' and role=='main_left':
        role='main_mono' if 'main_mono' in channel_map['playback'].values() else role
    return next((f'system:{"capture" if direction=="capture" else "playback"}_{n}' for n,value in channel_map[direction].items() if value==role),None)
def cap(i):return channel_for('capture',('input1','input2','loop1_return','loop2_return')[i-1])
def out(i):return channel_for('playback',('main_left','main_right','loop1_send','loop2_send')[i-1])
rev='TooB Convolution Reverb (Stereo):'
pairs={
       'loop1':(out(3),cap(3)),'loop2':(out(4),cap(4)),
       'nam':('TooB Neural Amp Modeler:In','TooB Neural Amp Modeler:Out'),
       'cab':('TooB Cab IR:In','TooB Cab IR:Out')}
main={x for x in (out(1),out(2)) if x}
sends={x for x in (out(3),out(4)) if x}
import xml.etree.ElementTree as ET
defaults={'wah':'ZynAlienWah','reverb':'TooB Convolution Reverb (Stereo)'}
CAB='TooB Cab IR'
def slots(p):
    return dict({'cab':CAB,**defaults},**p.get('fx',{}))
fixed={'TooB Neural Amp Modeler','TooB Cab IR'}
catalog={}
inventory=runtime/'aif-pedalboard-plugins.json'
def names_in_project():
    root=ET.parse(baseproject)
    return {e.text for e in root.findall('.//Plugin/Info/Name')+root.findall('.//Plugin/Name') if e.text} | set(defaults.values())
def ports_for(flags):
    fn=api('get_ports',c.POINTER(S),P,S,S,c.c_ulong)
    ptr=fn(client,None,b'^32 bit float mono audio$',flags)
    result={}
    if ptr:
        try:
            i=0
            while ptr[i]:
                name=ptr[i].decode()
                result.setdefault(name.split(':',1)[0],[]).append(name)
                i+=1
        finally:release(ptr)
    return result
def discover():
    ensure_client()
    ins,outs=ports_for(1),ports_for(2)
    choices=names_in_project()-fixed-{'system','BluetoothBridge','Carla'}
    return {n:[ins[n],outs[n]] for n in sorted(choices) if n in ins and n in outs and 1<=len(ins[n])<=2 and 1<=len(outs[n])<=2}
def configure(cat):
    global catalog,src,dst,main,sends,channel_map
    loaded=load_channel_map()
    if loaded is not None:channel_map=loaded
    catalog=cat
    pairs['loop1']=(out(3),cap(3));pairs['loop2']=(out(4),cap(4))
    main={x for x in (out(1),out(2)) if x};sends={x for x in (out(3),out(4)) if x}
    src={x for x in (cap(1),cap(2)) if x}|{b for a,b in set(pairs.values())|extra if b}|{x for i,o in cat.values() for x in o}
    bypass_outputs={f'system:playback_{n}' for n,role in channel_map['playback'].items() if role in ('input1_bypass','input2_bypass','input_mix_bypass')}
    dst=main|bypass_outputs|{a for a,b in set(pairs.values())|extra if a}|{x for i,o in cat.values() for x in i}
    src|={f'AIFPBLoopDSP:loop{i}_{port}' for i in (1,2) for port in ('send','out')}
    dst|={f'AIFPBLoopDSP:loop{i}_{port}' for i in (1,2) for port in ('in','return')}
def scan():
    cat=discover()
    channel_map_state()
    configure(cat)
    if not inventory.exists() or read(inventory)!=cat:save(inventory,cat)
def channel_map_state():
    ensure_client()
    captures=sorted(int(m.group(1)) for n in ports_for(2).get('system',[]) if (m:=re.fullmatch(r'system:capture_(\d+)',n)))
    playbacks=sorted(int(m.group(1)) for n in ports_for(1).get('system',[]) if (m:=re.fullmatch(r'system:playback_(\d+)',n)))
    global channel_map
    card=os.environ.get('AIFPB_ALSA_CARD_ID','')
    if channel_map is None:channel_map={'capture':{},'playback':{},'card':None}
    main_roles={role for role in channel_map['playback'].values() if role in ('main_mono','main_left','main_right')}
    incomplete=('input1' not in channel_map['capture'].values() or main_roles not in ({'main_mono'},{'main_left','main_right'}))
    if captures and playbacks and ((card and channel_map.get('card')!=card) or incomplete):
        channel_map={**default_channel_map(captures,playbacks),'card':card};save(channel_map_file,channel_map);configure(catalog)
    for direction,channels in (('capture',captures),('playback',playbacks)):
        channel_map[direction]={str(n):channel_map[direction].get(str(n),'unused') for n in channels}
    return dict(card=card,capture=captures,playback=playbacks,mapping=channel_map)
def save_channel_map(value):
    global channel_map
    if not isinstance(value,dict) or set(value)!={'capture','playback'} or any(not isinstance(value[k],dict) for k in value):
        raise ValueError('Invalid AIF channel mapping')
    info=channel_map_state();mapping={'capture':{},'playback':{}}
    for direction,roles in (('capture',capture_roles()),('playback',playback_roles())):
        if set(value[direction])!={str(n) for n in info[direction]}:raise ValueError('Assignments must include every detected channel')
        for channel,role in value[direction].items():
            if type(role) is not str or role not in roles:raise ValueError('Invalid AIF channel role')
            mapping[direction][channel]=role
        assigned=[role for role in mapping[direction].values() if role!='unused']
        if len(assigned)!=len(set(assigned)):raise ValueError('Each function can be assigned to only one channel')
    if 'input1' not in mapping['capture'].values():raise ValueError('Assign a capture channel to Input1')
    main_roles={role for role in mapping['playback'].values() if role in ('main_mono','main_left','main_right')}
    if main_roles not in ({'main_mono'},{'main_left','main_right'}):raise ValueError('Assign Main Output (Mono) or both Main Output (L) and (R)')
    for i in range(1,5):
        send=f'loop{i}_send';ret=f'loop{i}_return'
        send_stereo={f'{send}_{ch}' in mapping['playback'].values() for ch in ('l','r')}
        ret_stereo={f'{ret}_{ch}' in mapping['capture'].values() for ch in ('l','r')}
        mono_send=send in mapping['playback'].values();mono_return=ret in mapping['capture'].values()
        if mono_send!=mono_return or send_stereo!=ret_stereo or (any(send_stereo) and not all(send_stereo)) or (any(ret_stereo) and not all(ret_stereo)) or (mono_send and any(send_stereo)):
            raise ValueError(f'Loop{i} SEND and RETURN must use matching Mono or Stereo assignments')
    mapping['card']=info['card']
    changed=mapping!=channel_map
    save(channel_map_file,mapping)
    channel_map=mapping;configure(catalog)
    return dict(mapping=mapping,restart=changed,message='Assignments saved; audio engine restart requested' if changed else 'Assignments are unchanged')
def load_midi_settings():
    try:value=read(midi_settings_file)
    except FileNotFoundError:return {'channels':list(range(1,17))}
    if (not isinstance(value,dict) or set(value)!={'channels'} or not isinstance(value['channels'],list) or
        not value['channels'] or any(type(n) is not int or not 1<=n<=16 for n in value['channels']) or
        len(set(value['channels']))!=len(value['channels'])):
        raise ValueError('MIDI channel settings are invalid')
    return {'channels':sorted(value['channels'])}
def save_midi_settings(value):
    if not isinstance(value,dict) or set(value)!={'channels'} or not isinstance(value['channels'],list):
        raise ValueError('Invalid MIDI channel settings')
    channels=value['channels']
    if not channels or any(type(n) is not int or not 1<=n<=16 for n in channels) or len(set(channels))!=len(channels):
        raise ValueError('Select at least one MIDI channel from 1 to 16')
    result={'channels':sorted(channels)}
    changed=result!=load_midi_settings()
    save(midi_settings_file,result)
    return dict(settings=result,restart=changed,message='MIDI channels saved; MIDI service restart requested' if changed else 'MIDI channel settings are unchanged')
def jack_midi_ports():
    lines=sp.check_output(['jack_lsp','-A','-p','-t'],text=True,timeout=4).splitlines()
    ports=[];current=None
    def finish(item):
        if not item:return
        item['aliases']=list(dict.fromkeys(item['aliases']))
        if 'midi' in item['type'].lower() and item['direction'] in ('input','output'):
            ports.append(item)
    for line in lines:
        if line and not line[0].isspace():
            finish(current)
            current={'name':line.strip(),'aliases':[],'type':'','direction':''}
            continue
        if current is None:continue
        key,sep,value=line.strip().partition(':')
        if not sep:continue
        key=key.lower().strip();value=value.strip().strip("'\"")
        if key.startswith('alias'):current['aliases'].append(value)
        elif key=='type':current['type']=value
        elif key=='properties':
            properties={x.strip().lower() for x in value.split(',')}
            current['direction']='output' if 'output' in properties else ('input' if 'input' in properties else '')
    finish(current)
    return ports
def load_midi_routing():
    try:value=read(midi_routing_file)
    except FileNotFoundError:return {'routes':[]}
    if not isinstance(value,dict) or set(value)!={'routes'} or not isinstance(value['routes'],list) or len(value['routes'])>32:
        raise ValueError('MIDI routing settings are invalid')
    routes=[];seen=set()
    for route in value['routes']:
        if (not isinstance(route,dict) or set(route)!={'source','sourceAlias','target','targetAlias'} or
            any(not isinstance(route[k],str) or not route[k] or len(route[k])>255 for k in route)):
            raise ValueError('MIDI routing settings are invalid')
        key=(route['sourceAlias'],route['targetAlias'])
        if key in seen:raise ValueError('MIDI routing contains duplicate connections')
        seen.add(key);routes.append(dict(route))
    return {'routes':routes}
def midi_routing_state():
    ports=jack_midi_ports()
    def resolve(name,alias,direction):
        if any(p['name']==name and p['direction']==direction for p in ports):return name
        return next((p['name'] for p in ports if p['direction']==direction and alias in p['aliases']),name)
    routes=[]
    for route in load_midi_routing()['routes']:
        item=dict(route);item['source']=resolve(route['source'],route['sourceAlias'],'output');item['target']=resolve(route['target'],route['targetAlias'],'input');routes.append(item)
    return dict(sources=[p for p in ports if p['direction']=='output'],targets=[p for p in ports if p['direction']=='input'],routes=routes)
def save_midi_routing(value):
    if not isinstance(value,dict) or set(value)!={'routes'} or not isinstance(value['routes'],list) or len(value['routes'])>32:
        raise ValueError('Select up to 32 MIDI routes')
    ports=jack_midi_ports();sources={p['name']:p for p in ports if p['direction']=='output'};targets={p['name']:p for p in ports if p['direction']=='input'}
    routes=[];seen=set()
    for item in value['routes']:
        if not isinstance(item,dict) or set(item)!={'source','target'} or item['source'] not in sources or item['target'] not in targets:
            raise ValueError('Choose an available MIDI output and Carla MIDI input')
        source=sources[item['source']];target=targets[item['target']]
        source_alias=source['aliases'][0] if source['aliases'] else source['name']
        target_alias=target['aliases'][0] if target['aliases'] else target['name']
        key=(source_alias,target_alias)
        if key in seen:raise ValueError('MIDI route is already listed')
        seen.add(key);routes.append(dict(source=source['name'],sourceAlias=source_alias,target=target['name'],targetAlias=target_alias))
    save(midi_routing_file,dict(routes=routes))
    return dict(routes=routes,message='MIDI routes saved; active routes update automatically')
def midi_routing_worker():
    active=set()
    while True:
        try:
            ports=jack_midi_ports();by_name={p['name']:p for p in ports}
            def resolve(name,alias,direction):
                if name in by_name and by_name[name]['direction']==direction:return name
                return next((p['name'] for p in ports if p['direction']==direction and alias in p['aliases']),None)
            wanted=set()
            for route in load_midi_routing()['routes']:
                source=resolve(route['source'],route['sourceAlias'],'output')
                target=resolve(route['target'],route['targetAlias'],'input')
                if source and target:wanted.add((source,target))
            for source,target in active-wanted:
                sp.run(['jack_disconnect',source,target],stdout=sp.DEVNULL,stderr=sp.DEVNULL,timeout=3)
            links=set()
            current=''
            for line in sp.check_output(['jack_lsp','-c'],text=True,timeout=4).splitlines():
                if line.startswith((' ','\t')):links.add((current,line.strip()))
                else:current=line.strip()
            for source,target in wanted-links:
                sp.run(['jack_connect',source,target],stdout=sp.DEVNULL,stderr=sp.DEVNULL,timeout=3)
            active=wanted
        except Exception as error:print('AIFPB MIDI routing:',error,file=sys.stderr)
        time.sleep(2)
def load_display_settings():
    try:value=read(display_settings_file)
    except FileNotFoundError:return {'enabled':True,'rows':0,'cols':0}
    if (not isinstance(value,dict) or set(value)!={'enabled','rows','cols'} or type(value['enabled']) is not bool or
        type(value['rows']) is not int or type(value['cols']) is not int or
        (value['rows']==0)!=(value['cols']==0) or (value['rows'] and not 10<=value['rows']<=100) or
        (value['cols'] and not 40<=value['cols']<=256)):
        raise ValueError('TUI display settings are invalid')
    return value
def save_display_settings(value):
    if not isinstance(value,dict) or set(value)!={'enabled','rows','cols'} or type(value['enabled']) is not bool or type(value['rows']) is not int or type(value['cols']) is not int:
        raise ValueError('Invalid TUI display settings')
    if (value['rows']==0)!=(value['cols']==0) or (value['rows'] and not 10<=value['rows']<=100) or (value['cols'] and not 40<=value['cols']<=256):
        raise ValueError('Use Auto for both dimensions, or rows 10–100 and columns 40–256')
    changed=value!=load_display_settings()
    save(display_settings_file,value)
    if changed:display_reload_file.write_text(str(time.time_ns())+'\n',encoding='ascii')
    return dict(settings=value,restart=changed,message='TUI settings saved; the display service is restarting.' if changed else 'TUI display settings are unchanged')
def boot():
    live.unlink(missing_ok=True)
    (runtime/'aif-pedalboard-active.json').unlink(missing_ok=True)
    previous=None
    for _ in range(160):
        try:
            if not ready.exists():raise RuntimeError('starting')
            pool=read(ready)
            scan()
            choose(pool,match(pool,pool['base']))
            graph()
            if previous==catalog:break
            previous=catalog
        except RuntimeError:previous=None
        time.sleep(.4)
    else:raise RuntimeError('Carla ports unavailable')
    time.sleep(2)
    action(dict(op='select',n=1,fallback=True))
    time.sleep(1)
    action(dict(op='select',n=1,fallback=True))
def plan(p):
    check(p)
    result={(cap(i),x) for i in (1,2) if cap(i) and p['ch'+str(i)]=='thru' for x in main}
    for role,inputs in (('input1_bypass',(1,)),('input2_bypass',(2,)),('input_mix_bypass',(1,2))):
        target=channel_for('playback',role)
        if target:result.update((cap(i),target) for i in inputs if cap(i))
    signals=[cap(i) for i in (1,2) if cap(i) and p['ch'+str(i)]=='fx']
    fx=slots(p)
    chosen=[fx[k] for k in p['order'] if k in fx and p['enabled'][k]]
    if len(set(chosen))!=len(chosen):raise ValueError('A plugin cannot be used in more than one slot')
    if 'reverb' in p['order'] and fx['reverb']==CAB:raise ValueError('Use Cab IR in FX1 or FX2')
    if not signals:return result
    for n in chosen:
        if n!=CAB and n not in catalog:raise ValueError('FX is not loaded: '+n)
    # Stereo links. Two instrument inputs are a mono mix, not an L/R pair.
    stereo=False
    for k in p['order']:
        if not p['enabled'][k]:continue
        if k in ('loop1','loop2'):
            i=1 if k=='loop1' else 2
            if not out(i+2) or not cap(i+2):raise ValueError(k+' SEND and RETURN are not assigned')
            result.update((signal,f'AIFPBLoopDSP:loop{i}_in') for signal in signals)
            result.add((f'AIFPBLoopDSP:loop{i}_send',out(i+2)))
            result.add((cap(i+2),f'AIFPBLoopDSP:loop{i}_return'))
            signals=[f'AIFPBLoopDSP:loop{i}_out']
            stereo=False
            continue
        if k in fx and fx[k]!=CAB:
            inputs,outputs=catalog[fx[k]]
        else:
            a,b=pairs['cab' if k in fx else k]
            inputs,outputs=[a],[b]
        if stereo:
            result.update(zip(signals,inputs))
        else:
            result.update((a,b) for a in signals for b in inputs)
        signals=outputs
        stereo=len(outputs)==2
    if stereo and len(main)>1:result.update(zip(signals,[out(1),out(2)]))
    else:result.update((a,b) for a in signals for b in main)
    return result
import ctypes as c
lib=c.CDLL('libjack.so.0')
P,S,I=c.c_void_p,c.c_char_p,c.c_int
def api(name,result,*args):
    f=getattr(lib,'jack_'+name)
    f.restype,f.argtypes=result,args
    return f
open_client=api('client_open',P,S,I,P)
close_client=api('client_close',I,P)
port=api('port_by_name',P,P,S)
get_links=api('port_get_all_connections',c.POINTER(S),P,P)
release=api('free',None,P)
shutdown=api('on_shutdown',None,P,P,P)
client=None
dead=False
retry=0
@c.CFUNCTYPE(None,P)
def lost(_):
    global dead
    dead=True
def ensure_client():
    global client,dead,retry
    if dead:
        if client: close_client(client)
        client=None
        dead=False
    if not client:
        if time.monotonic()<retry: raise RuntimeError('Waiting for JACK')
        retry=time.monotonic()+2
        client=open_client(b'aif-pedalboard-route',1,None)
        if not client: raise RuntimeError('JACK unavailable')
        shutdown(client,lost,None)
    return client
def peers(name):
    ensure_client()
    p=port(client,name.encode())
    if not p: raise RuntimeError(name)
    ptr=get_links(client,p)
    result=set()
    if ptr:
        try:
            i=0
            while ptr[i]:
                result.add(ptr[i].decode())
                i+=1
        finally: release(ptr)
    return result
add=api('connect',I,P,S,S)
remove=api('disconnect',I,P,S,S)
def graph():
    edges=set()
    for b in dst:
        incoming=peers(b)
        if b not in main and incoming-src:raise RuntimeError('Unexpected existing connection: '+b+str(incoming-src))
        edges.update((a,b) for a in incoming&src)
    for a in src:
        unmanaged=peers(a)-dst
        if unmanaged:raise RuntimeError('Unexpected unmanaged connection: '+a+' -> '+', '.join(sorted(unmanaged)))
    return edges
def change(old,new):
    # Open both sends before rewiring, restore sends last.
    for a,b in sorted(old-new,key=lambda x:x[1] not in sends):
        if remove(client,a.encode(),b.encode()):raise RuntimeError('Failed to disconnect: '+b)
    for a,b in sorted(new-old,key=lambda x:x[1] in sends):
        if add(client,a.encode(),b.encode()):raise RuntimeError('Failed to connect: '+b)
    deadline=time.monotonic()+.75
    last_error=None
    while time.monotonic()<deadline:
        try:
            if graph()==new:return
        except RuntimeError as error:last_error=error
        time.sleep(.02)
    if last_error:raise RuntimeError('Route verification failed: '+str(last_error))
    raise RuntimeError('Route verification failed: JACK connection graph did not settle')
def set_loop_dsp(p):
    payload=''.join(f"{i} {p['loops'][f'loop{i}']['mix']:.6f} {int(p['loops'][f'loop{i}']['return_invert'])}\n" for i in (1,2)).encode()
    with socket.socket(socket.AF_INET,socket.SOCK_DGRAM) as sock:sock.sendto(payload,('127.0.0.1',38865))
def route(p):
    new=plan(p)
    old=graph()
    previous=read(live)['preset'] if live.exists() else None
    set_loop_dsp(p)
    try:change(old,new)
    except Exception:
        try:change(graph(),old)
        except Exception as rollback_error:print('AIFPB route rollback failed:',rollback_error,file=sys.stderr)
        if previous:set_loop_dsp(previous)
        raise
def preview_loops(values):
    if not isinstance(values,dict) or not values or set(values)-{'loop1','loop2'}:
        raise ValueError('Invalid loop preview')
    with (runtime/'aif-pedalboard-loop.lock').open('a') as f:
        fcntl.flock(f,fcntl.LOCK_EX)
        scan()
        current=read(live)['preset']
        p=dict(current)
        p['loops']={k:dict(v) for k,v in current.get('loops',{}).items()}
        for key,value in values.items():
            if (not isinstance(value,dict) or set(value)!={'mix','return_invert'} or
                type(value['mix']) not in (int,float) or not 0<=value['mix']<=1 or
                type(value['return_invert']) is not bool):
                raise ValueError('Invalid loop preview: '+key)
            p['loops'][key]=dict(value)
        check(p)
        old=graph();new=plan(p)
        set_loop_dsp(p)
        try:change(old,new)
        except Exception:
            try:change(graph(),old)
            finally:set_loop_dsp(current)
            raise
generated=baseproject.with_name(baseproject.stem+'-generated.carxp')
wanted=runtime/'aif-pedalboard-wanted.json'
ready=runtime/'aif-pedalboard-loaded.json'
tags={'model':'http://two-play.com/plugins/toob-nam#modelFile','ir':'http://two-play.com/plugins/toob-cab-ir#impulseFile'}
dirs={'model':home/'Carla/TooB Neural Amp Modeler','ir':home/'Carla/TooB Cab IR'}
tags['revIR']='http://two-play.com/plugins/toob-impulse#impulseFile'
dirs['revIR']=home/'Carla/TooB Convolution Reverb (Stereo)'
asset_root=Path(os.environ.get('AIFPB_ASSET_DIR','/var/lib/aif-pedalboard/assets')).expanduser()
asset_dirs={'model':asset_root/'NeuralAmpModels','ir':asset_root/'CabIR','revIR':asset_root/'ReverbImpulseFiles'}
def files(allow_factory=()):
    # Keep Factory IRs out of the general IR picker unless already referenced.
    # NAM files under NeuralAmpModels are all available, including Factory Models.
    allow_factory={os.path.realpath(value) for value in allow_factory if value}
    result={}
    for key,folder in dirs.items():
        suffix='.nam' if key=='model' else '.wav'
        roots=[folder,home/'Carla'/('Models' if key=='model' else 'IR'),asset_dirs[key]]
        if key=='revIR':roots=[asset_dirs[key],home/'Carla/ReverbIR',folder,Path('/usr/lib/lv2/ToobAmp.lv2/impulseFiles/reverb')]
        if key=='ir':roots.append(Path('/usr/lib/lv2/ToobAmp.lv2/impulseFiles/CabIR'))
        choices={}
        if key=='model':roots=[roots[2],roots[1],roots[0]]
        for root in roots:
            if not root.is_dir():continue
            for path in root.rglob('*'):
                if path.suffix.lower()!=suffix or not path.is_file():continue
                real=path.resolve()
                factory=bool({'Factory Models','Factory IRs'} & (set(path.parts)|set(real.parts)))
                if key!='model' and factory and str(real) not in allow_factory:continue
                if path.name.startswith('aif-pedalboard-') and path.is_symlink():continue
                label=path.relative_to(root).as_posix()
                if key=='model' and root!=roots[0]:label='~/Carla/'+root.name+'/'+label
                choices.setdefault(str(real),label)
        result[key]=choices
    return result
import math
from functools import lru_cache
def lv_ranges():
    # Run in an isolated process. Only read LV2 metadata, never instantiate plugins.
    L=c.CDLL('liblilv-0.so.0')
    def fn(name,r,*args):
        f=getattr(L,'lilv_'+name); f.restype=r;f.argtypes=args;return f
    world=fn('world_new',P)()
    if not world:return {}
    fn('world_load_all',None,P)(world)
    pool=fn('world_get_all_plugins',P,P)(world)
    uri=fn('new_uri',P,P,S)
    lookup=fn('plugins_get_by_uri',P,P,P)
    count=fn('plugin_get_num_ports',c.c_uint,P)
    get=fn('plugin_get_port_by_index',P,P,c.c_uint)
    symbol=fn('port_get_symbol',P,P,P)
    string=fn('node_as_string',S,P)
    istype=fn('port_is_a',c.c_bool,P,P,P)
    has=fn('port_has_property',c.c_bool,P,P,P)
    ranges=fn('plugin_get_port_ranges_float',None,P,P,P,P)
    control,inp,tog,integer=[uri(world,b'http://lv2plug.in/ns/lv2core#'+t) for t in (b'ControlPort',b'InputPort',b'toggled',b'integer')]
    info={}
    for elem in ET.parse(baseproject).findall('.//Plugin/Info'):
        u=elem.findtext('URI')
        if not u or elem.findtext('Type')!='LV2':continue
        node=uri(world,u.encode())
        plugin=lookup(pool,node) if node else None
        if not plugin:continue
        n=count(plugin)
        a,b=(c.c_float*n)(),(c.c_float*n)()
        ranges(plugin,a,b,None)
        info[u]={}
        for i in range(n):
            port=get(plugin,i)
            if not istype(plugin,port,control) or not istype(plugin,port,inp):continue
            name=string(symbol(plugin,port)).decode()
            if math.isfinite(a[i]) and math.isfinite(b[i]) and a[i]<b[i]:
                info[u][name]=[float('%.7g'%a[i]),float('%.7g'%b[i]),bool(has(plugin,port,tog) or has(plugin,port,integer))]
    return info
@lru_cache(maxsize=2)
def metadata(stamp):
    try:return json.loads(sp.check_output([sys.executable,'-I',str(entry),'ranges'],timeout=8,stderr=sp.DEVNULL))
    except Exception:return {}
def describe(root):
    limits=metadata(baseproject.stat().st_mtime_ns)
    result={}
    for plugin in root.findall('Plugin'):
        name=plugin.findtext('Info/Name')
        data=plugin.find('Data')
        if not name or data is None:continue
        controls={}
        for host,label in [('DryWet','Dry / Wet'),('Volume','Volume')]:
            value=float(data.findtext(host,'1'))
            controls[host]=[label,value,0,max(1,value),False]
        u=plugin.findtext('Info/URI','')
        for par in data.findall('Parameter'):
            try:v=float(par.findtext('Value'))
            except (ValueError,TypeError):continue
            if not math.isfinite(v):continue
            sym=par.findtext('Symbol','')
            key='p:'+(sym or par.findtext('Index',''))
            bounds=limits.get(u,{}).get(sym)
            if not bounds and name=='ZynAlienWah' and 0<=v<=127:bounds=[0,127,True]
            if not bounds:continue
            label=par.findtext('Name') or sym
            if sym:label+=' · '+sym
            controls[key]=[label,v,*bounds]
        result[name]=controls
    return result
def write_knobs(root,knobs):
    if not knobs:return
    schema=describe(root)
    for name,changes in knobs.items():
        plugins=[x for x in root.findall('Plugin') if x.findtext('Info/Name')==name]
        if len(plugins)!=1:raise ValueError('Cannot identify pedal: '+name)
        data=plugins[0].find('Data')
        for key,value in changes.items():
            if key not in schema[name]:raise ValueError('Unsupported parameter: '+key)
            label,base,lo,hi,integer=schema[name][key]
            if type(value) not in (int,float) or not lo<=value<=hi or (integer and not float(value).is_integer()):raise ValueError('Out of range: '+label)
            if key in ('DryWet','Volume'):
                field=data.find(key)
                if field is None:
                    field=ET.Element(key);data.insert(1,field)
            else:
                field=next(x.find('Value') for x in data.findall('Parameter') if 'p:'+(x.findtext('Symbol') or x.findtext('Index',''))==key)
            field.text=format(value,'.10g')
def store_pedal_preset(req):
    plugin=req.get('plugin');name=req.get('name');op=req.get('action')
    if not isinstance(plugin,str) or not isinstance(name,str) or not name.strip() or len(name.strip())>48:
        raise ValueError('Enter a pedal preset name')
    name=name.strip()
    schema=describe(ET.parse(baseproject).getroot())
    if plugin not in schema:raise ValueError('Unknown pedal: '+plugin)
    bank=read(pedal_presets_file) if pedal_presets_file.exists() else {}
    if not isinstance(bank,dict):raise ValueError('Pedal preset file is invalid')
    rows=bank.setdefault(plugin,{})
    if not isinstance(rows,dict):raise ValueError('Pedal preset list is invalid')
    if op=='save':
        values=req.get('values')
        if not isinstance(values,dict) or set(values)!=set(schema[plugin]):
            raise ValueError('Pedal settings are incomplete')
        for key,value in values.items():
            _,_,lo,hi,integer=schema[plugin][key]
            if (type(value) not in (int,float) or not math.isfinite(value) or not lo<=value<=hi or
                (integer and not float(value).is_integer())):raise ValueError('Out of range: '+key)
        rows[name]=values
    elif op=='delete':
        if name not in rows:raise ValueError('Pedal preset not found')
        del rows[name]
        if not rows:del bank[plugin]
    else:raise ValueError('Unknown pedal preset action')
    save(pedal_presets_file,bank)
    return bank

def selected(p):
    # Keep assets for elements that are actually on this board. The Carla
    # project still contains dormant NAM/Cab slots for pool compatibility.
    sel={}
    for key,element in (('model','nam'),('ir','cab'),('revIR','reverb')):
        if element in p['order'] and p.get(key):sel[key]=p[key]
    configured=slots(p)
    active=fixed | {configured[k] for k in p['order'] if k in configured}
    sel['_fx']=sorted(active-fixed)
    overrides={k:v for k,v in p.get('knobs',{}).items() if k in active and v}
    if overrides:sel['knobs']=overrides
    return sel
import struct
preload=cfg.with_name('preload.json')
types={'model':('nam','TooB Neural Amp Modeler'),'ir':('cab','TooB Cab IR')}
PRELOAD_FILE_LIMIT=12
def order():
    ids=read(preload) if preload.exists() else [1,2,3,4]
    if not isinstance(ids,list):raise ValueError('preload.json must contain an array of preset numbers')
    return list(dict.fromkeys(number(n) for n in ids))
def profile(s):
    result={}
    for name in s.get('_fx',[]):
        values=dict(s.get('knobs',{}).get(name,{}))
        values.pop('DryWet',None)
        result[name]=[s.get('revIR','') if name==defaults['reverb'] else '',values]
    return result
def reason(pool,s):
    for name,(ir,_) in profile(s).items():
        oldir,_=pool.get('profiles',{}).get(name,['',{}])
        if oldir!=ir:return name+' IR'
    return ''
def combine(pool,sel,s):
    extra={k:v for k,v in profile(s).items() if k not in pool['profiles']}
    if not extra:return None
    profiles={**pool['profiles'],**extra}
    combined=dict(sel)
    knobs=dict(sel.get('knobs',{}))
    for name,(ir,settings) in profiles.items():
        if settings and name not in knobs:knobs[name]=settings
        if ir:combined['revIR']=ir
    combined['knobs']=knobs
    root=render(combined)
    pool['profiles']=profiles
    return root
def levels(pool,s):
    values={}
    for name,(i,base) in pool['wet'].items():
        v=s.get('knobs',{}).get(name,{}).get('DryWet',base)
        if type(v) not in (float,int) or not 0<=v<=1:raise ValueError('DryWet Out of range: '+name)
        values[str(i)]=float(v)
    return values
def variant(s,k):
    return s.get(k,'')
def match(pool,s):
    if reason(pool,s):return None
    result={}
    for k in types:
        row=next((r for r in pool[k] if r['v']==variant(s,k)),None)
        if not row:return None
        result[k]=row
    return result
def preload_reason(pool,s):
    if not pool:return 'Carla is not ready'
    cause=reason(pool,s)
    if cause:return cause.replace('TooB ','')
    for key,(_,name) in types.items():
        if not any(row['v']==variant(s,key) for row in pool[key]):
            return 'NAM model not preloaded' if key=='model' else 'Cab IR not preloaded'
    return 'FX variant not loaded'
def listing():
    pool=read(ready) if ready.exists() else None
    bank=load_bank()
    for n in sorted(set(bank)|set(order()),key=int):
        p=bank.get(n)
        state='Not registered' if not p else 'Loaded' if pool and match(pool,selected(p)) else 'Not loaded'
        if state=='Not loaded' and pool:
            sel=selected(p)
            state+='（'+(reason(pool,sel) or 'NAM or Cab IR is not in the preload set')+'）'
        print('*' if n in order() else ' ',n,state,p['name'] if p else '',*(Path(p.get(k,'')).name or 'Default' for k in types) if p else ())
def generate(sel):
    root=render(sel)
    pool={'base':sel,'wet':{},'profiles':profile(sel)}
    for i,plugin in enumerate(ET.parse(baseproject).getroot().findall('Plugin')):
        name=plugin.findtext('Info/Name')
        if name not in fixed:
            pool['wet'][name]=[i,float(plugin.findtext('Data/DryWet','1'))]
    plugins=root.findall('Plugin')
    for key,(slot,name) in types.items():
        idx,=[i for i,e in enumerate(plugins) if e.findtext('Info/Name')==name]
        plugins[idx].find('Data/Active').text='Yes'
        pool[key]=[dict(id=idx,name=name,v=variant(sel,key))]
    bank=load_bank()
    try:ids=order()
    except (ValueError,OSError) as e:
        print('preload.json:',e);ids=[]
    for n in ids:
        if n not in bank:continue
        s=selected(bank[n])
        try:
            updated=combine(pool,sel,s)
            if updated is not None:
                root=updated
                for plug in root.findall('Plugin'):
                    if plug.findtext('Info/Name') in fixed:plug.find('Data/Active').text='Yes'
                newplugins=root.findall('Plugin')
                for clone in plugins[len(newplugins):]:
                    root.insert(list(root).index(newplugins[-1])+1,clone)
                    newplugins.append(clone)
                plugins=newplugins
        except (ValueError,OSError) as error:
            print('skip FX',n,error)
        if reason(pool,s):continue
        for key,(slot,name) in types.items():
            rows=pool[key]
            v=variant(s,key)
            if len(rows)>=PRELOAD_FILE_LIMIT or any(r['v']==v for r in rows):continue
            alias='AIFPB'+slot.upper()+str(len(rows)+1)
            try:
                candidate=render({key:v})
                plug=candidate.findall('Plugin')[rows[0]['id']]
                folder=home/'Carla'/alias
                folder.mkdir(parents=True,exist_ok=True)
                for data in plug.findall('Data/CustomData'):
                    if data.findtext('Key','').split('#')[-1] not in ('modelFile','impulseFile','impulseFile2','impulseFile3'):continue
                    value=data.findtext('Value')
                    if not value or Path(value).is_absolute():continue
                    srcfile=(dirs[key]/value).resolve(strict=True)
                    if Path(value).name!=value:raise ValueError(value)
                    link=folder/value
                    if not link.exists():link.symlink_to(srcfile)
                    if link.resolve()!=srcfile:raise ValueError('Unexpected file: '+value)
                    # Carla can keep resolving a relative LV2 state path against the
                    # canonical plugin folder after an instance is renamed. Store the
                    # asset target directly on preloaded clones so NAM and IR instances
                    # cannot silently open the base plugin's file instead.
                    data.find('Value').text=str(srcfile)
            except (ValueError,OSError) as e:
                print('skip',n,key,e);continue
            if any(e.findtext('Info/Name')==alias for e in plugins):raise ValueError(alias)
            plug.find('Info/Name').text=alias
            plug.find('Data/Active').text='No'
            root.insert(list(root).index(plugins[-1])+1,plug)
            rows.append(dict(id=len(plugins),name=alias,v=v))
            plugins.append(plug)
    write_project(root)
    return pool
def choose(pool,rows):
    global extra
    extra=set()
    for key,(slot,name) in types.items():
        for r in pool[key]:
            extra.add((r['name']+':In',r['name']+':Out'))
        name=rows[key]['name']
        pairs[slot]=(name+':In',name+':Out')
    configure(catalog)
extra=set()
def osc(i,value,method="set_active",fmt="i",sock=None):
    def string(s):
        b=s.encode()
        return b+bytes(4-len(b)%4)
    msg=string('/Carla/%d/%s'%(int(i),method))+string(','+fmt)+struct.pack('>'+fmt,value)
    if sock:sock.sendto(msg,('127.0.0.1',22752))
    else:
        with socket.socket(socket.AF_INET,socket.SOCK_DGRAM) as sock:sock.sendto(msg,('127.0.0.1',22752))
def osc_parameter(plugin_id,parameter_id,value,sock=None):
    def string(s):
        b=s.encode()
        return b+bytes(4-len(b)%4)
    msg=(string('/Carla/%d/set_parameter_value'%int(plugin_id))+string(',if')+
         struct.pack('>if',int(parameter_id),float(value)))
    if sock:sock.sendto(msg,('127.0.0.1',22752))
    else:
        with socket.socket(socket.AF_INET,socket.SOCK_DGRAM) as sock:sock.sendto(msg,('127.0.0.1',22752))
def reverb_parameters(p):
    name=defaults['reverb']
    if 'reverb' not in p.get('order',()) or name not in slots(p).values():return None
    root=ET.parse(baseproject).getroot()
    changes=p.get('knobs',{}).get(name,{})
    if changes:write_knobs(root,{name:changes})
    schema=describe(root).get(name,{})
    for plugin_id,plugin in enumerate(root.findall('Plugin')):
        if plugin.findtext('Info/Name')!=name:continue
        values={}
        for parameter in plugin.findall('Data/Parameter'):
            idx=parameter.findtext('Index');symbol=parameter.findtext('Symbol','')
            key='p:'+(symbol or idx or '')
            if idx is None or key not in schema:continue
            try:value=float(parameter.findtext('Value'))
            except (TypeError,ValueError):continue
            values[str(int(idx))]=[value,bool(schema[key][4])]
        return plugin_id,values
    return None
def live_parameters(p,rows):
    root=ET.parse(baseproject).getroot()
    configured=slots(p)
    active=fixed | {configured[k] for k in p['order'] if k in configured}
    changes={name:values for name,values in p.get('knobs',{}).items() if name in active}
    if changes:write_knobs(root,changes)
    schema=describe(root);params={};volumes={}
    for plugin_id,plugin in enumerate(root.findall('Plugin')):
        name=plugin.findtext('Info/Name')
        if name not in active:continue
        data=plugin.find('Data')
        if data is None:continue
        target_id=(rows['model']['id'] if name==types['model'][1] else
                   rows['ir']['id'] if name==types['ir'][1] else plugin_id)
        try:volumes[str(target_id)]=float(data.findtext('Volume','1'))
        except (TypeError,ValueError):pass
        for parameter in data.findall('Parameter'):
            idx=parameter.findtext('Index');symbol=parameter.findtext('Symbol','')
            key='p:'+(symbol or idx or '')
            if idx is None or key not in schema.get(name,{}):continue
            try:value=float(parameter.findtext('Value'))
            except (TypeError,ValueError):continue
            params[f'{target_id}:{int(idx)}']=[value,bool(schema[name][key][4])]
    return params,volumes
def verify(pool):
    pid=pool['pid']
    fds=set()
    for f in Path('/proc',str(pid),'fd').iterdir():
        try:fds.add(os.readlink(f))
        except FileNotFoundError:pass
    if not any(x[1].endswith(':58E0') and 'socket:['+x[9]+']' in fds for x in (line.split() for line in Path('/proc/net/udp').read_text().splitlines()[1:])):
        raise RuntimeError('Cannot verify Carla OSC UDP port 22752')
def generated_assets_match(sel,pool):
    rows=match(pool,sel)
    if not rows or not generated.exists():return False
    try:plugins=ET.parse(generated).getroot().findall('Plugin')
    except (OSError,ET.ParseError):return False
    indices={key:rows[key]['id'] for key in types}
    if sel.get('revIR'):
        name=defaults['reverb']
        matches=[i for i,plugin in enumerate(plugins) if plugin.findtext('Info/Name')==name]
        if len(matches)!=1:return False
        indices['revIR']=matches[0]
    for key,index in indices.items():
        expected=sel.get(key,'')
        if not expected:continue
        if not 0<=index<len(plugins):return False
        custom=next((item for item in plugins[index].findall('Data/CustomData')
                     if item.findtext('Key','')==tags[key]),None)
        if custom is None:return False
        value=custom.findtext('Value','')
        if not value:return False
        if not Path(value).is_absolute():return False
        target=Path(value).expanduser()
        try:
            if target.resolve(strict=True)!=Path(expected).expanduser().resolve(strict=True):return False
        except (OSError,RuntimeError):return False
    return True
def switch_pool(p,pool,rows):
    choose(pool,rows)
    old=graph()
    new=plan(p)
    active={r['id'] for r in rows.values()}
    prev=runtime/'aif-pedalboard-active.json'
    current=read(prev) if prev.exists() else {}
    wet=levels(pool,selected(p))
    params,volumes=live_parameters(p,rows)
    marker=dict(pid=pool['pid'],ids=sorted(active),wet=wet,params=params,volumes=volumes)
    if current==marker:return route(p)
    verify(pool)
    same_engine=current.get('pid')==pool['pid']
    previous_ids=set(current.get('ids',[])) if same_engine else {pool[key][0]['id'] for key in types}
    previous_wet=current.get('wet',{}) if same_engine else {}
    previous_params=current.get('params',{}) if same_engine else {}
    previous_volumes=current.get('volumes',{}) if same_engine else {}
    wet_defaults={str(plugin_id):base for _,(plugin_id,base) in pool['wet'].items()}
    wet_changes=[]
    for i,value in wet.items():
        start=float(previous_wet.get(i,wet_defaults[i]))
        if not math.isclose(start,value,rel_tol=1e-7,abs_tol=1e-7):wet_changes.append((i,start,value))
    param_changes=[]
    for key,(value,integer) in params.items():
        previous_value=previous_params.get(key)
        if previous_value is None:param_changes.append((key,value,value,integer,False));continue
        start=float(previous_value[0])
        if not math.isclose(start,value,rel_tol=1e-7,abs_tol=1e-7):param_changes.append((key,start,value,integer,not integer))
    volume_changes=[]
    for plugin_id,value in volumes.items():
        previous_value=previous_volumes.get(plugin_id)
        if previous_value is None:volume_changes.append((plugin_id,value,value,False));continue
        start=float(previous_value)
        if not math.isclose(start,value,rel_tol=1e-7,abs_tol=1e-7):volume_changes.append((plugin_id,start,value,True))
    steps=1 if wet_changes or param_changes or volume_changes else 0
    try:
      with socket.socket(socket.AF_INET,socket.SOCK_DGRAM) as control:
        for key in types:
            for row in pool[key]:
                if row['id'] in previous_ids and row['id'] not in active:osc(row['id'],0,sock=control)
        for i in active-previous_ids:osc(i,1,sock=control)
        for _ in range(steps):
            for i,_,value in wet_changes:
                osc(int(i),value,'set_drywet','f',control)
            for target_key,_,value,_,_ in param_changes:
                plugin_id,parameter_id=map(int,target_key.split(':'))
                osc_parameter(plugin_id,parameter_id,value,control)
            for plugin_id,_,value,_ in volume_changes:
                osc(int(plugin_id),value,'set_volume','f',control)
        set_loop_dsp(p)
        change(old,new)
        save(prev,marker)
    except Exception:
        try:
            old_ids=set(current.get('ids',[])) if current.get('pid')==pool['pid'] else {r['id'] for k in types for r in pool[k][:1]}
            for key in types:
                for row in pool[key]:osc(row['id'],int(row['id'] in old_ids))
            if current.get('pid')==pool['pid']:
                for i,v in current.get('wet',{}).items():osc(int(i),float(v),'set_drywet','f')
                for target_key,(value,_) in current.get('params',{}).items():
                    plugin_id,parameter_id=map(int,target_key.split(':'));osc_parameter(plugin_id,parameter_id,value)
                for i,v in current.get('volumes',{}).items():osc(int(i),float(v),'set_volume','f')
            if live.exists():set_loop_dsp(read(live)['preset'])
            change(graph(),old)
        except Exception as rollback_error:
            print('Preset switch rollback failed:',rollback_error,file=sys.stderr,flush=True)
        raise

def preview_pedal(req):
    with (runtime/'aif-pedalboard-loop.lock').open('a') as f:
        fcntl.flock(f,fcntl.LOCK_EX)
        current=read(live)
        n=int(number(req.get('n')))
        if current.get('stamp')!=req.get('stamp') or current.get('n')!=n:
            raise ValueError('The active preset changed; reopen the editor to preview settings')
        name=req.get('plugin');key=req.get('key');value=req.get('value')
        p=current['preset']
        if not isinstance(name,str) or not isinstance(key,str):raise ValueError('Invalid pedal parameter')
        pool=read(ready)
        allowed=fixed | set(slots(p).values()) | set(pool.get('profiles',{}))
        if name not in allowed:raise ValueError('This pedal is not loaded in the current preview pool')
        rows=match(pool,selected(p))
        if not rows:raise ValueError('This preset is not loaded yet')
        root=ET.parse(baseproject if name in fixed else generated).getroot()
        schema=describe(root).get(name,{})
        if key not in schema:raise ValueError('Unknown pedal parameter')
        _,_,lo,hi,integer=schema[key]
        if (type(value) not in (int,float) or not math.isfinite(value) or value<lo or value>hi or
            (integer and not float(value).is_integer())):raise ValueError('Out of range')
        if name==types['model'][1]:plugin_id=rows['model']['id']
        elif name==types['ir'][1]:plugin_id=rows['ir']['id']
        else:plugin_id=None
        plugin=next((x for i,x in enumerate(root.findall('Plugin')) if x.findtext('Info/Name')==name),None)
        if plugin_id is None and plugin is not None:
            plugin_id=next(i for i,x in enumerate(root.findall('Plugin')) if x.findtext('Info/Name')==name)
        if plugin is None:raise ValueError('Pedal is not present in the active Carla project')
        if key=='DryWet':osc(plugin_id,value,'set_drywet','f')
        elif key=='Volume':osc(plugin_id,value,'set_volume','f')
        else:
            parameter=next((x for x in plugin.findall('Data/Parameter')
                            if 'p:'+(x.findtext('Symbol') or x.findtext('Index',''))==key),None)
            if parameter is None or parameter.findtext('Index') is None:raise ValueError('Cannot identify pedal parameter')
            osc_parameter(plugin_id,int(parameter.findtext('Index')),value)

def preview_board(req):
    with (runtime/'aif-pedalboard-loop.lock').open('a') as f:
        fcntl.flock(f,fcntl.LOCK_EX)
        current=read(live)
        n=int(number(req.get('n')))
        if current.get('stamp')!=req.get('stamp') or current.get('n')!=n:
            raise ValueError('The active preset changed; reopen the editor to preview pedal states')
        enabled=req.get('enabled')
        order=req.get('order',current['preset']['order'])
        if (not isinstance(order,list) or len(order)>graph_model.MAX_ELEMENTS or len(set(order))!=len(order) or
            any(k not in blocks for k in order) or not isinstance(enabled,dict) or set(enabled)!=set(order) or
            not all(type(v) is bool for v in enabled.values())):
            raise ValueError('Invalid pedal states')
        p=dict(current['preset']);p['order']=list(order);p['enabled']=dict(enabled)
        if 'fx' in req:p['fx']=req['fx']
        for key in ('model','ir','revIR','order','loops'):
            if key in req:p[key]=req[key]
        check(p)
        scan()
        pool=read(ready);rows=match(pool,selected(p))
        if not rows:raise ValueError('The selected NAM, Cab IR, or reverb IR is not in the current preview pool')
        switch_pool(p,pool,rows)

def render(sel):
    tree=ET.parse(baseproject)
    root=tree.getroot()
    write_knobs(root,sel.get('knobs',{}))
    available=files(sel.get(k,'') for k in tags) if any(sel.get(k) for k in tags) else {}
    for key in tags:
        value=sel.get(key,'')
        if not value:continue
        if value not in available[key]:raise ValueError('File not found: '+str(value))
        nodes=[e.find('Value') for e in root.findall('.//CustomData') if e.findtext('Key')==tags[key]]
        if len(nodes)!=1 or nodes[0] is None:raise ValueError('Target not found in Carla settings: '+key)
        target=Path(value).expanduser().resolve(strict=True)
        nodes[0].text=str(target)
    for patch in root.findall('ExternalPatchbay'):
        for e in patch.findall('Connection'):patch.remove(e)
    return root
def write_project(root):
    raw=ET.tostring(root,encoding='utf-8',short_empty_elements=False)
    fd,name=tempfile.mkstemp(prefix='.'+generated.name+'.',suffix='.tmp',dir=generated.parent)
    try:
        with os.fdopen(fd,'wb') as tmp:
            tmp.write(b"<?xml version='1.0' encoding='UTF-8'?>\n<!DOCTYPE CARLA-PROJECT>\n"+raw)
            tmp.flush();os.fsync(tmp.fileno())
        os.replace(name,generated)
        dfd=os.open(generated.parent,os.O_RDONLY)
        try:os.fsync(dfd)
        finally:os.close(dfd)
    except BaseException:
        try:os.unlink(name)
        except FileNotFoundError:pass
        raise
def launch(sel):
    pool=generate(sel)
    child=sp.Popen(['/usr/bin/carla','--no-gui',str(generated)])
    save(ready,dict(pool,pid=child.pid))
    return child
def supervise():
    ready.unlink(missing_ok=True)
    wanted.unlink(missing_ok=True)
    initial=selected(load_bank()['1'])
    try:child=launch(initial)
    except ValueError:
        child=launch(dict(model='',ir=''))
    while child.poll() is None:
        time.sleep(.1)
        if not wanted.exists():continue
        sel=read(wanted)
        wanted.unlink()
        generate(sel)
        ready.unlink(missing_ok=True)
        child.terminate()
        try:child.wait(8)
        except sp.TimeoutExpired:child.kill();child.wait()
        child=launch(sel)
    sys.exit(1)
def ensure_files(p,force=False):
    oldpid=read(ready)["pid"] if ready.exists() else None
    sel=selected(p)
    pool=read(ready) if ready.exists() else None
    if not force and pool and match(pool,sel) and generated_assets_match(sel,pool):return
    generate(sel)
    live.unlink(missing_ok=True)
    save(wanted,sel)
    for _ in range(320):
        time.sleep(.2)
        if not wanted.exists() and ready.exists() and read(ready)["pid"]!=oldpid and match(read(ready),sel):
            try:
                pool=read(ready)
                scan()
                choose(pool,match(pool,sel))
                graph()
                if any(p['enabled'].get(k,False) and n!=CAB and n not in catalog for k,n in slots(p).items()):continue
                time.sleep(.6)
                scan()
                return
            except RuntimeError:pass
    raise RuntimeError('Timed out waiting for Carla to reload')

def action(req):
    with (runtime/'aif-pedalboard-loop.lock').open('a') as f:
        fcntl.flock(f,fcntl.LOCK_EX)
        bank=load_bank()
        op=req['op']
        if op=='preload':
            ids=req.get('ids')
            if not isinstance(ids,list) or len(ids)>128 or any(number(n) not in bank for n in ids) or len(set(ids))!=len(ids):
                raise ValueError('Select unique preset numbers that are registered')
            if req.get('before')!=[int(x) for x in order()]:raise ValueError('This was changed in another window. Reopen the editor.')
            if req.get('reload'):
                current=read(live)
                k=number(current['n'])
                p=current['preset']
            save(preload,ids)
            if not req.get('reload'):return
        else:k=number(req['n'])
        if op=='preload':pass
        elif op=='save':
            if bank.get(k)!=req.get('before'):raise ValueError('This was changed in another window. Reload the editor.')
            p=req['preset']
            check(p)
        elif op=='select':
            if k not in bank:raise ValueError('Not registered '+k)
            p=bank[k]
        elif op=='switch':
            current=read(live)
            if current['stamp']!=req['stamp'] or current['n']!=int(k):raise ValueError('The selected preset changed')
            p=current['preset']
            key=req['key']
            if key in ('ch1','ch2'):p[key]=req['value']
            elif key in p['enabled']:p['enabled'][key]=req['value']
            else:raise ValueError('Unknown operation')
        else:raise ValueError('Unknown operation')
        fast_select=(op=='select' and bool(catalog) and not req.get('fallback') and ready.exists() and match(read(ready),selected(p)))
        if not fast_select:scan()
        if req.get('fallback') and op=='select':
            if ready.exists() and not match(read(ready),selected(p)):
                p.pop('knobs',None)
                p.update({key:v for key,v in read(ready)['base'].items() if key!='_fx'})
                p.update(ch1='mute',ch2='mute')
            missing=[k for k,n in slots(p).items() if n!=CAB and n not in catalog]
            for slot in missing:
                if slot in p['enabled']:p['enabled'][slot]=False
        plan(p)
        if op!='preload' and 'fx' not in (p['ch1'],p['ch2']):
            pool=read(ready)
            choose(pool,{k:pool[k][0] for k in types})
            route(p)
        else:
            ensure_files(p,force=op=='preload')
            pool=read(ready)
            switch_pool(p,pool,match(pool,selected(p)))
        save(live,dict(n=int(k),preset=p,stamp=time.time_ns().__str__()))
        if op=='save':
            bank[k]=p
            save_preset(k,p)
        print(k,p['name'])
def find_spy():
    rows = sp.check_output(['aseqdump','-l'],text=True,timeout=4).splitlines()
    ids = [r.split()[0] for r in rows if r.split()[1:] == ['SPY','SPY','MIDI','1']]
    return ids[0] if len(ids)==1 else None

def listen(p, address, delay, channels):
    pending = None
    buf = b''
    check = time.monotonic()+5
    while True:
        now = time.monotonic()
        if pending is not None and now >= due:
            try:
                apply(pending)
            except Exception as error:
                print(error, file=sys.stderr)
            pending = None
        if now >= check:
            if find_spy()!=address:
                return
            check = now+5
        end = check if pending is None else min(check,due)
        if not select.select([p.stdout],[],[],max(0,end-time.monotonic()))[0]:
            continue
        data = os.read(p.stdout.fileno(),8192)
        if not data:
            return
        *lines, buf = (buf+data).split(b'\n')
        for line in lines:
            m = re.search(rb'Program change\s+(\d+),\s*program\s+(\d+)',line)
            if m and int(m[1])+1 in channels:
                pending = int(m[2])
                due = time.monotonic()+delay

def apply(pc):
    if str(pc+1) in load_bank():action(dict(n=pc+1,op='select'))
    else:print('SPY: preset is not registered',pc+1,flush=True)
def osc_string(value):
    raw=value.encode()+b'\0';return raw+bytes((-len(raw))%4)
def osc_read_string(packet,offset):
    end=packet.find(b'\0',offset)
    if end<0:raise ValueError('invalid OSC string')
    value=packet[offset:end].decode(errors='replace')
    return value,end+1+((4-(end+1-offset)%4)%4)
def carla_plugin_uris():
    path=generated if generated.exists() else baseproject
    try:
        return [plugin.findtext('Info/URI','') for plugin in ET.parse(path).getroot().findall('Plugin')]
    except (OSError,ET.ParseError):return []
def active_monitor_plugins(p):
    if not p:return []
    path=generated if generated.exists() else baseproject
    try:plugins=ET.parse(path).getroot().findall('Plugin')
    except (OSError,ET.ParseError):return []
    configured=slots(p)
    active={name for key,name in configured.items() if p.get('enabled',{}).get(key)}
    return [i for i,plugin in enumerate(plugins)
            if plugin.findtext('Info/URI','') in FX_OUTPUTS and plugin.findtext('Info/Name','') in active]
def carla_monitor_packet(packet):
    global fx_monitor_revision
    try:
        address,offset=osc_read_string(packet,0);tags,offset=osc_read_string(packet,offset)
        with fx_monitor_lock:
            fx_monitor_debug['lastPath']=address;fx_monitor_debug['lastTags']=tags;fx_monitor_debug['lastAt']=time.time()
        if address.endswith('/param') and tags==',iif' and len(packet)>=offset+12:
            plugin_id,param_index,value=struct.unpack_from('>iif',packet,offset)
            with fx_monitor_lock:fx_monitor_debug.update(parameters=fx_monitor_debug['parameters']+1,lastPlugin=plugin_id,lastParameter=param_index)
        elif address.endswith('/ctrl/cb') and tags==',iiiiifs' and len(packet)>=offset+24:
            action,plugin_id,param_index,value2,value3,value=struct.unpack_from('>iiiiif',packet,offset)
            with fx_monitor_lock:
                fx_monitor_debug.update(lastAction=action,lastPlugin=plugin_id,lastParameter=param_index)
                if action==CARLA_OSC_CALLBACK:fx_monitor_debug['callbacks']+=1
            if action!=CARLA_OSC_CALLBACK:return
        else:return
        uris=carla_plugin_uris()
        uri=uris[plugin_id] if 0<=plugin_id<len(uris) else ''
        port=FX_OUTPUTS.get(uri,{}).get(param_index)
        if port:
            with fx_monitor_lock:
                item=fx_monitor.setdefault(str(plugin_id),{'uri':uri,'values':{}})
                value=float(value)
                if item['values'].get(port)!=value:
                    item['values'][port]=value;item['updated']=time.time();fx_monitor_revision+=1;fx_monitor_debug['updates']+=1
    except (ValueError,UnicodeError,struct.error,IndexError) as error:
        with fx_monitor_lock:fx_monitor_debug['lastError']=str(error)
        return
def carla_monitor_tcp(sock):
    sock.listen(4)
    while True:
        conn,_=sock.accept()
        with fx_monitor_lock:fx_monitor_debug['tcpConnections']+=1
        with conn:
            while True:
                try:
                    header=b''
                    while len(header)<4:
                        chunk=conn.recv(4-len(header))
                        if not chunk:break
                        header+=chunk
                    if len(header)!=4:break
                    size=struct.unpack('>I',header)[0]
                    if not 0<size<=65536:break
                    packet=b''
                    while len(packet)<size:
                        chunk=conn.recv(size-len(packet))
                        if not chunk:break
                        packet+=chunk
                    if len(packet)!=size:break
                    with fx_monitor_lock:fx_monitor_debug['tcpPackets']+=1
                    carla_monitor_packet(packet)
                except OSError:break
def carla_monitor():
    udp=socket.socket(socket.AF_INET,socket.SOCK_DGRAM);udp.setsockopt(socket.SOL_SOCKET,socket.SO_REUSEADDR,1)
    tcp=socket.socket(socket.AF_INET,socket.SOCK_STREAM);tcp.setsockopt(socket.SOL_SOCKET,socket.SO_REUSEADDR,1)
    try:
        udp.bind(('127.0.0.1',22753));tcp.bind(('127.0.0.1',22753))
    except OSError as error:
        print('AIFPB FX monitor cannot bind OSC callback port:',error,file=sys.stderr);return
    Thread(target=carla_monitor_tcp,args=(tcp,),daemon=True,name='aifpb-carla-monitor-tcp').start()
    udp.settimeout(1);last_register=0
    while True:
        if time.monotonic()-last_register>2:
            try:
                message=osc_string('/register')+osc_string(',s')
                udp.sendto(message+osc_string('osc.udp://127.0.0.1:22753/AIFPB'),('127.0.0.1',22752))
                with socket.create_connection(('127.0.0.1',22752),timeout=1) as client:
                    packet=message+osc_string('osc.tcp://127.0.0.1:22753/AIFPB')
                    client.sendall(struct.pack('>I',len(packet))+packet)
            except OSError:pass
            last_register=time.monotonic()
        try:packet,_=udp.recvfrom(65535)
        except socket.timeout:continue
        except OSError as error:
            print('AIFPB FX monitor OSC receive:',error,file=sys.stderr);time.sleep(1);continue
        with fx_monitor_lock:fx_monitor_debug['udpPackets']+=1
        carla_monitor_packet(packet)
def midi():
    Thread(target=midi_routing_worker,daemon=True,name='aifpb-midi-routing').start()
    delay=float(read(cfg.with_name('presets.json')).get('wait_ms',50))/1000
    channels=set(load_midi_settings()['channels'])
    while True:
        addr=find_spy()
        if addr:
            print('SPY connected',addr,flush=True)
            with sp.Popen(['stdbuf','-oL','aseqdump','-p',addr],stdout=sp.PIPE) as p:
                try:listen(p,addr,delay,channels)
                finally:
                    if p.poll() is None:p.terminate()
        time.sleep(2)
def project_assets():
    result={}
    try:
        root=ET.parse(baseproject)
        for k,tag in tags.items():
            v=next((x.findtext('Value') for x in root.findall('.//CustomData') if x.findtext('Key')==tag),None)
            if v:
                file=(dirs[k]/v).resolve()
                result[k]=dict(path=str(file),label=file.name if file.is_file() else 'Missing: '+file.name)
    except (OSError,ET.ParseError,RuntimeError):pass
    return result
def state():
    bank=load_bank()
    try:pool=read(ready)
    except FileNotFoundError:pool=None
    loaded=[];load_reasons={}
    for k,v in bank.items():
        if pool and match(pool,selected(v)):loaded.append(int(k))
        else:load_reasons[k]=preload_reason(pool,selected(v))
    current=read(live) if live.exists() else None
    with fx_monitor_lock:monitor=json.loads(json.dumps(fx_monitor));monitor_debug=json.loads(json.dumps(fx_monitor_debug))
    loop_availability={key:bool(channel_for('capture',key+'_return') and channel_for('playback',key+'_send')) for key in ('loop1','loop2')}
    return dict(preload=[int(x) for x in order()],loaded=loaded,loadReasons=load_reasons,project=project_assets(),plugins=read(inventory) if inventory.exists() else {},bank=bank,live=current,pedalPresets=read(pedal_presets_file) if pedal_presets_file.exists() else {},loopAvailability=loop_availability,fxMonitor=monitor,fxMonitorEnabled=active_monitor_plugins(current['preset'] if current else None),fxMonitorDebug=monitor_debug)
def fx_available():
    helper=entry.with_name('fx.py')
    result=sp.run(['/usr/bin/python3','-I',str(helper),'list-json'],capture_output=True,text=True,timeout=60,check=True)
    plugins=json.loads(result.stdout)
    if not isinstance(plugins,list):raise ValueError('Invalid LV2 plugin list')
    return plugins
def add_fx(name):
    if not isinstance(name,str) or not name or len(name)>100:raise ValueError('Choose an FX plugin')
    match=next((p for p in fx_available() if p.get('name')==name),None)
    if not match:raise ValueError('The selected FX plugin is not installed or is not compatible')
    if match.get('loaded'):raise ValueError('This FX plugin is already available')
    result=sp.run(['/usr/bin/python3','-I',str(entry.with_name('fx.py')),'add',name],capture_output=True,text=True,timeout=180)
    if result.returncode:raise RuntimeError((result.stderr or result.stdout or 'Could not add the FX plugin').strip()[-1000:])
    return dict(name=name,inputs=match['inputs'],outputs=match['outputs'],message=result.stdout.strip())
def upload_asset(handler):
    parts=urlsplit(handler.path).path.split('/',3)
    if len(parts)!=4 or parts[1]!='upload':raise ValueError('Invalid upload path')
    kind=parts[2];name=unquote(parts[3])
    suffix={'model':'.nam','cab':'.wav'}.get(kind)
    if not suffix:raise ValueError('Choose NAM or Cab IR')
    if not name or name in ('.','..') or '/' in name or '\\' in name or len(name)>180 or Path(name).suffix.lower()!=suffix:
        raise ValueError('Use a simple filename ending in '+suffix)
    size=int(handler.headers.get('Content-Length','0'))
    if not 1<=size<=1024*1024*1024:raise ValueError('Upload must be between 1 byte and 1 GiB')
    target_dir=asset_dirs[kind]
    target_dir.mkdir(parents=True,exist_ok=True)
    target=target_dir/name
    fd,temp_name=tempfile.mkstemp(prefix='.aifpb-upload-',suffix='.tmp',dir=target_dir)
    head=bytearray();remaining=size
    try:
        with os.fdopen(fd,'wb') as out:
            while remaining:
                chunk=handler.rfile.read(min(1024*1024,remaining))
                if not chunk:raise ValueError('Upload ended before the complete file arrived')
                if len(head)<16:head.extend(chunk[:16-len(head)])
                out.write(chunk);remaining-=len(chunk)
            out.flush();os.fsync(out.fileno())
        if kind=='model' and not bytes(head).lstrip().startswith(b'{'):
            raise ValueError('NAM files must be JSON text')
        if kind=='cab' and not (bytes(head[:4]) in (b'RIFF',b'RF64') and bytes(head[8:12])==b'WAVE'):
            raise ValueError('Cab IR files must be WAV audio')
        os.chmod(temp_name,0o644)
        os.link(temp_name,target)
        os.unlink(temp_name)
        dfd=os.open(target_dir,os.O_RDONLY)
        try:os.fsync(dfd)
        finally:os.close(dfd)
    except BaseException:
        try:os.unlink(temp_name)
        except FileNotFoundError:pass
        raise
    return dict(name=name,path=str(target),kind=kind)
class Handler(BaseHTTPRequestHandler):
    def log_request(self,*a):pass
    def reply(self,obj,code=200):
        raw=page.encode() if obj is None else json.dumps(obj).encode()
        self.send_response(code)
        self.send_header('Content-Type',('text/html' if obj is None else 'application/json')+'; charset=utf-8')
        self.send_header('Cache-Control','no-store')
        self.send_header('X-Frame-Options','DENY')
        self.send_header('Content-Length',str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)
    def valid(self):
        host=self.headers.get('Host','').lower()
        names={'localhost','localhost:8080','127.0.0.1','127.0.0.1:8080','[::1]','[::1]:8080'}
        machine_names={socket.gethostname(),socket.getfqdn()}
        short=socket.gethostname().split('.')[0]
        machine_names.add(short+'.local')
        for name in machine_names:
            if name:
                names.update((name.lower(),name.lower()+':8080'))
                try:
                    for result in socket.getaddrinfo(name,None):
                        address=result[4][0].lower()
                        names.update((address,address+':8080'))
                except OSError:pass
        names.update(x.strip().lower() for x in os.environ.get('AIFPB_ALLOWED_HOSTS','').split(',') if x.strip())
        return host in names
    def do_GET(self):
        if not self.valid():return self.send_error(403)
        if self.path=='/':return self.reply(None)
        if self.path=='/channel-map':
            try:return self.reply(channel_map_state())
            except Exception as e:return self.reply(dict(error=str(e)),409)
        if self.path=='/midi-settings':
            try:return self.reply(load_midi_settings())
            except Exception as e:return self.reply(dict(error=str(e)),409)
        if self.path=='/midi-routing':
            try:return self.reply(midi_routing_state())
            except Exception as e:return self.reply(dict(error=str(e)),409)
        if self.path=='/display-settings':
            try:return self.reply(load_display_settings())
            except Exception as e:return self.reply(dict(error=str(e)),409)
        if self.path=='/bluetooth':
            try:return self.reply(bt.state())
            except Exception as e:return self.reply(dict(error=str(e)),409)
        if self.path=='/fx-available':
            try:return self.reply(dict(plugins=fx_available()))
            except Exception as e:return self.reply(dict(error=str(e)),409)
        if self.path=='/files':
            referenced=(p.get(k,'') for p in load_bank().values() for k in tags)
            return self.reply(dict(files(referenced),controls=describe(ET.parse(baseproject).getroot())))
        if self.path=='/status':return self.reply(state())
        if self.path!='/events':return self.send_error(404)
        self.send_response(200)
        self.send_header('Content-Type','text/event-stream')
        self.send_header('Cache-Control','no-cache')
        self.end_headers()
        last=None
        beat=0
        try:
            while True:
                key=(live.stat().st_mtime_ns if live.exists() else 0,preset_stamp(),preload.stat().st_mtime_ns if preload.exists() else 0,fx_monitor_revision)
                if key!=last or time.monotonic()>beat:
                    self.wfile.write(b'data: refresh\n\n')
                    self.wfile.flush()
                    last=key
                    beat=time.monotonic()+12
                time.sleep(.09)
        except OSError:pass
    def do_POST(self):
        if not self.valid() or self.path not in ('/apply','/preview-loop','/preview-pedal','/preview-board','/pedal-presets','/fx-add','/channel-map','/midi-settings','/midi-routing','/display-settings','/bluetooth') or self.headers.get('X-AIFPB')!='1' or self.headers.get('Origin')!='http://'+self.headers['Host']:return self.send_error(403)
        try:
            self.connection.settimeout(60 if self.path=='/bluetooth' else 6)
            size=int(self.headers.get('Content-Length','0'))
            if not 1<=size<=65536:raise ValueError('Invalid size')
            req=json.loads(self.rfile.read(size))
            if self.path=='/bluetooth':return self.reply(bt.manage(req))
            elif self.path=='/preview-loop':preview_loops(req.get('loops'))
            elif self.path=='/preview-pedal':preview_pedal(req)
            elif self.path=='/preview-board':preview_board(req)
            elif self.path=='/pedal-presets':return self.reply(dict(pedalPresets=store_pedal_preset(req)))
            elif self.path=='/fx-add':return self.reply(dict(added=add_fx(req.get('name'))))
            elif self.path=='/channel-map':
                result=save_channel_map(req.get('mapping'))
                self.reply(result)
                if result['restart']:
                    sp.Popen(['/usr/bin/systemctl','--user','restart','aif-pedalboard.service'],stdout=sp.DEVNULL,stderr=sp.DEVNULL,start_new_session=True)
                return
            elif self.path=='/midi-settings':
                result=save_midi_settings(req.get('settings'))
                self.reply(result)
                if result['restart']:
                    sp.Popen(['/usr/bin/systemctl','--user','restart','aif-pedalboard-midi.service'],stdout=sp.DEVNULL,stderr=sp.DEVNULL,start_new_session=True)
                return
            elif self.path=='/midi-routing':
                return self.reply(save_midi_routing(req.get('settings')))
            elif self.path=='/display-settings':
                return self.reply(save_display_settings(req.get('settings')))
            else:action(req)
            self.reply(state())
        except Exception as e:self.reply(dict(error=str(e)),409)
    def do_PUT(self):
        if not self.valid() or not urlsplit(self.path).path.startswith('/upload/') or self.headers.get('X-AIFPB')!='1' or self.headers.get('Origin')!='http://'+self.headers['Host']:return self.send_error(403)
        try:
            self.connection.settimeout(120)
            result=upload_asset(self)
            self.reply(result,201)
        except Exception as e:self.reply(dict(error=str(e)),409)
page=r'''
<!doctype html><html lang=en><meta charset=utf-8><meta name="viewport" content="width=device-width,initial-scale=1"><title>AIF Pedalboard</title>
<style>
*{box-sizing:border-box}body{margin:auto;max-width:1024px;background:#101418;color:#f2f6f7;font:15px system-ui;padding:14px}header,.bar,.row{display:flex;align-items:center;gap:8px;flex-wrap:wrap}header{justify-content:space-between;color:#90a4ad;font:bold 13px monospace;letter-spacing:2px}button,input,select{border:1px solid #37434d;font:inherit;font-weight:600;background:#202830;color:inherit;border-radius:9px;min-height:43px;padding:8px 12px;max-width:100%}button{cursor:pointer;touch-action:manipulation}button:disabled{opacity:.35}button:active{transform:scale(.96)}button.active,.go{color:#092621;background:#79e5c2;border-color:transparent}h1{font-size:23px;margin:10px 0}small{color:#a3b6bf}#rack,#editrack{display:grid;grid-template-columns:repeat(6,1fr);gap:7px;margin:12px 0}.pedal{border-top:4px solid var(--t);background:#242c34;border-radius:10px;min-width:0;padding:6px;text-align:center}.pedal button{width:100%;padding:4px;font-size:14px}.pedal .lit{background:var(--t);color:#111923}.ar{display:flex;gap:4px;margin-top:5px}.ar button{min-width:0;padding:0}#bank{display:grid;grid-template-columns:repeat(auto-fit,minmax(135px,1fr));gap:6px;margin:10px 0}#bank button{text-align:left;font-size:14px;overflow-wrap:anywhere}#bank b{display:block;font:700 13px monospace}#hint{color:#ffcb86;min-height:20px;margin:6px 0}#name{flex:1;min-width:100px}#num{width:83px}hr{border:0;border-top:1px solid #364048;margin:14px 0}#title{overflow-wrap:anywhere}label{display:flex;align-items:center;gap:6px}#editrack .pedal:last-child{display:grid;align-content:center}
@media(max-width:650px){#rack,#editrack{grid-template-columns:repeat(3,1fr)}body{padding:10px}.bar{gap:5px}button,select{padding:6px 9px}#bank{grid-template-columns:1fr 1fr}}
.element-tools{display:flex;gap:8px;align-items:center;margin:8px 0}.element-tools select{flex:1;min-width:0}
#channels,#edchannels{column-gap:32px;row-gap:18px;margin-block:12px}
:is(#channels,#edchannels) .row{display:grid;grid-template-columns:38px repeat(3,1fr);gap:5px;flex:1 1 320px;font:bold 14px system-ui}
button[data-mode]{padding:6px 4px;letter-spacing:.02em}
button.active[data-mode=fx]{background:#65e4a3;color:#082319}
button.active[data-mode=thru]{background:#78bdff;color:#071e35}
button.active[data-mode=mute]{background:#ff8186;color:#350a10}
@media(max-width:380px){:is(#channels,#edchannels) .row{font-size:12px}}
dialog{background:#161e25;border:1px solid #43515f;border-top:4px solid var(--accent);color:white;border-radius:15px;width:min(660px,96vw);padding:14px;max-height:94dvh}dialog::backdrop{background:#000b}dialog header{position:sticky;top:-14px;background:#161e25;z-index:2;padding:6px 0;color:var(--accent);letter-spacing:0}dialog header span{max-width:72%}dialog header .bar{flex-wrap:nowrap}.editor-heading{justify-content:flex-end;margin:0 0 8px}.editor-heading h1{margin-right:auto}.param{display:grid;grid-template-columns:1fr 1fr 98px 44px;align-items:center;gap:8px;padding:6px 0;border-bottom:1px solid #354452;font-size:14px}.param input{min-width:0;width:100%;padding:3px;accent-color:var(--accent)}.param span{overflow-wrap:anywhere}.pedal .settings{margin-top:5px;border:0;background:#182129;color:#b7cadb;min-height:36px;font-size:13px}@media(max-width:550px){.param{grid-template-columns:1fr 90px 44px}.param span{grid-column:1/-1}.editor-heading{gap:5px}.editor-heading button{padding:7px}}
.param.toggle-param{grid-template-columns:minmax(0,1fr) 44px 44px}.param.toggle-param input{width:22px;height:22px;justify-self:center}
.param.disabled-param>span,.param.disabled-param>small{color:#707985}.param.disabled-param input{opacity:.28;filter:grayscale(1)}.param.disabled-param{color:#707985}
.pedal-preset-manager{display:grid;gap:8px;margin-top:14px;padding-top:12px;border-top:1px solid #354452}.pedal-preset-row{display:flex;align-items:center;gap:7px;min-width:0}.pedal-preset-row select,.pedal-preset-row input{flex:1;min-width:0}.pedal-preset-row button{min-height:38px;padding:5px 10px;white-space:nowrap}.pedal-preset-note{color:#ffca81;min-height:0}
@media(max-width:550px){.param.toggle-param{grid-template-columns:minmax(0,1fr) 44px 44px}.pedal-preset-row{flex-wrap:wrap}.pedal-preset-row select,.pedal-preset-row input{flex-basis:100%}}
:root{color-scheme:dark;--green:#63e6aa;--blue:#76baff;--red:#ff8186}
body{background:#101216;max-width:1460px;padding:0 clamp(10px,2vw,32px) 16px;color:#edf1f5}
[hidden]{display:none!important}
.mast{height:60px;border-bottom:1px solid #31363d;letter-spacing:1px}
.mast{justify-content:flex-start;gap:12px}.mast #menu-open{min-width:44px;font-size:22px;padding:3px 8px}.mast #conn{margin-left:auto}
.mast strong{font:900 19px system-ui;color:white}
#conn{color:var(--green);font-size:12px}
#hint{position:fixed;z-index:9;top:6px;left:50%;transform:translateX(-50%);background:#493319;padding:10px;border-radius:8px;pointer-events:none}#hint:empty{display:none}
#play{display:grid;grid-template-columns:minmax(0,1fr) clamp(204px,22vw,290px);gap:22px}
.top{min-height:74px;flex-wrap:nowrap}.top h1{flex:1;font-size:24px}.top button{font-size:13px;white-space:nowrap}
.preset-nav,.preset-nav #step10,.preset-nav #step10-right{display:flex;align-items:center;gap:4px}.preset-nav #step10[hidden],.preset-nav #step10-right[hidden]{display:none}.preset-nav button{min-width:38px;padding:5px;font-size:21px;line-height:1}
.menudlg{width:min(360px,92vw)}.menudlg>button{width:100%;text-align:left}.menu-option{margin-top:10px;padding:8px 4px}.menu-option input{min-height:22px;width:22px;accent-color:var(--green)}
.channel-map-grid{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:18px}.channel-map-grid h3{margin:8px 0}.channel-row{display:flex;align-items:center;justify-content:space-between;gap:8px;padding:6px 0;border-bottom:1px solid #354452}.channel-row select{min-width:100px}
.bt-device{display:flex;align-items:center;gap:8px;border-bottom:1px solid #354452;padding:9px 0;flex-wrap:wrap}.bt-device-info{flex:1 1 220px;min-width:0}.bt-device-info b,.bt-device-info small{display:block;overflow-wrap:anywhere}.bt-device-actions{display:flex;gap:5px;flex-wrap:wrap}.bt-device-actions button{min-height:36px;padding:5px 9px;font-size:13px}#bluetooth-msg{color:#ffca81;min-height:22px;margin:8px 0}
.midi-channel-grid{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:8px;margin:14px 0}.midi-channel-grid label{justify-content:flex-start;padding:8px;background:#202830;border-radius:8px}.midi-channel-grid input{accent-color:var(--green)}
.midi-route-controls label{display:grid;gap:5px;flex:1 1 220px;min-width:0}.midi-route-controls select{width:100%;min-width:0}.midi-route-row{display:flex;align-items:center;justify-content:space-between;gap:8px;padding:6px 0;border-bottom:1px solid #354452;overflow-wrap:anywhere}.midi-route-row span{min-width:0}.midi-route-row button{min-height:34px;padding:4px 10px;flex:none}
.display-size-row{display:flex;align-items:center;gap:10px;flex-wrap:wrap;margin:12px 0}.display-size-row input{width:100px}
aside{border-left:1px solid #32363c;padding:60px 0 16px 18px;height:auto;min-height:0;margin-top:-60px;display:flex;flex-direction:column;position:sticky;top:0;align-self:stretch}
aside header{min-height:68px;color:#dae1ea}#count{color:#91a0b2}
#bank{display:flex;flex:1;min-height:0;flex-direction:column;overflow:auto;margin:0;gap:6px;padding:2px}
#bank button{display:grid;grid-template-columns:38px minmax(0,1fr);grid-template-rows:auto auto;align-items:center;background:#1b1f25;border:1px solid #2a3039;padding:9px 8px;gap:3px 7px;min-height:70px;line-height:1.2}
#bank button span{grid-column:2;grid-row:1;display:block;min-width:0;overflow-wrap:anywhere;white-space:normal}
#bank b{grid-column:1;grid-row:1/3;align-self:center;font:700 16px monospace;color:#92a0af;text-align:center}
#bank small{grid-column:2;grid-row:2;display:block;min-width:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;font:11px/1.1 monospace;letter-spacing:.2px}
#bank .active{background:#19342d;border-color:#56ce9c;color:white}
#bank .active b,#bank .active small{color:var(--green)}
#openbank,#closebank{display:none}
.stage{position:relative;isolation:isolate;background:radial-gradient(#303641 .8px,transparent 1px) 0 0/16px 16px,#161a20;border:1px solid #30353e;border-radius:16px;padding:18px 4% 16px;margin-bottom:12px;container-type:inline-size}
.wires{position:absolute;inset:0;pointer-events:none;z-index:-1}
#channels,#edchannels{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:32px;margin:0!important}
:is(#channels,#edchannels) .row{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));padding:8px;background:#20262e;border:1px solid #3a414c;border-radius:11px;font:700 12px monospace}
.row strong{grid-column:1/-1;letter-spacing:1px;padding:2px 4px 5px}
.row button{font:700 clamp(10px,1.6cqw,13px) monospace;min-height:37px;background:#13181e;color:#afbac7;padding:0;letter-spacing:0}
#rack,#editrack{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:54px 5%;margin:54px 0 40px}
.pedal{position:relative;display:flex!important;flex-direction:column;border:1px solid #343a43;background:#191d23;box-shadow:0 4px 0 #0b0e12;border-radius:12px;text-align:left;padding:0;color:#9aa3ad}
.pedal:not(.on){filter:saturate(.55)}.pedal:not(.on) .face{opacity:.62}
.pedal.on{border-color:var(--t);background:linear-gradient(135deg,color-mix(in srgb,var(--t) 23%,#1b1f26),#202630);box-shadow:0 0 0 1px color-mix(in srgb,var(--t) 35%,transparent),0 5px 0 #0b0e12,0 0 18px color-mix(in srgb,var(--t) 16%,transparent);color:#f1f5f7}
.pedal .face{display:flex;flex-direction:column;align-items:start;text-align:left;flex:1;border:none;background:none;padding:14px;gap:7px;min-height:148px;overflow:hidden}
.face strong{font-size:clamp(16px,2.6cqw,22px);letter-spacing:-.5px}
.face span{font-size:13px;font-weight:500;color:#c5ced8;overflow-wrap:anywhere;white-space:pre-line}
.face span.io{font-size:11px;line-height:1.2;letter-spacing:-.2px}
.face small{font:700 11px monospace;letter-spacing:1px;display:flex;align-items:center;gap:7px;margin-top:auto}
.face small:before{content:'';width:8px;height:8px;border-radius:50%;background:#717983}
.on .face small:before{background:var(--t);box-shadow:0 0 9px var(--t)}
.on .face small,.on .face svg{color:var(--t)}
.face svg{color:#8994a1;width:28px;height:23px}
.pedal .settings{position:absolute;right:3px;top:2px;margin:0;width:42px;height:42px;background:transparent;color:#c7d0da;font:22px system-ui}
.ar{margin:0 4px 4px}.ar button{font-size:12px}
.foot{display:flex;justify-content:space-between;align-items:center}.foot b{width:30%;background:#232a33;border:1px solid #485464;text-align:center;padding:12px 0;border-radius:10px;font:700 14px monospace}
.foot small{color:var(--green);font:11px monospace}.foot .bypass{color:var(--blue)}.foot u{color:var(--red);text-decoration:none}
#editor{max-width:1000px;margin:auto}#editor label,#original{min-width:0;max-width:100%}
#editor .stage{margin:16px 0}
@media(max-width:900px){#play{gap:10px;grid-template-columns:minmax(0,1fr) 177px}aside{padding-left:7px}#bank button{grid-template-columns:30px minmax(0,1fr);padding:8px 5px;min-height:66px}#bank b{font-size:14px}#bank button span{font-size:13px}#bank small{font-size:10px}}
@media(max-width:740px){#play{display:block}aside{display:none;position:fixed;inset:0 0 0 auto;width:min(84vw,320px);z-index:5;background:#14181e;height:100dvh;margin:0;padding:12px;box-shadow:0 0 0 100vw #0009}aside.open{display:flex}#openbank,#closebank{display:block}.top h1{font-size:17px}.top button{font-size:12px;padding:5px}.mast{height:46px}.top{min-height:60px;flex-wrap:wrap;justify-content:flex-start}.top h1{min-width:calc(100% - 150px);flex:1}.preset-nav{gap:2px}.preset-nav button{min-width:32px}.channel-map-grid{grid-template-columns:1fr}}
@container(max-width:625px){
 #channels,#edchannels{gap:10px}
 :is(#channels,#edchannels) .row{padding:4px;gap:2px}
 .row button{font-size:clamp(8px,2.55cqw,11px);letter-spacing:-.4px;padding:0}
 .pedal .face{padding:8px 6px;min-height:145px;gap:6px}
 .face span{font-size:11px;display:-webkit-box;-webkit-line-clamp:5;-webkit-box-orient:vertical;overflow:hidden}
 .face svg{width:21px}.pedal .settings{right:0;top:0;width:34px;font-size:19px}
 .foot small{font-size:clamp(8px,2.6cqw,11px);letter-spacing:-.4px}.foot b{font-size:11px}
 #rack,#editrack{margin:44px 0 34px;row-gap:44px}.ar{gap:2px}.ar button{font-size:11px}
}
.ar button{white-space:nowrap;padding:0;font-size:clamp(10px,2.5cqw,13px)}
@container(max-width:360px){.ar{margin-inline:0;gap:0}.ar button{font-size:9px;letter-spacing:-.6px}}
#edit{font:23px system-ui;min-width:44px;height:44px;padding:0}
.foot small{display:flex;gap:6px;flex-wrap:wrap;justify-content:flex-end;max-width:68%}
.foot b{display:grid;gap:3px}.foot b span{font:10px monospace;color:var(--green)}
.face .io{font:10px monospace;color:#b6c9cf}
.top h1{min-width:0}
 .foot small{align-items:center;line-height:1.25}
.foot small>*{display:inline-flex;align-items:center;gap:4px;font:inherit}
.foot .mono:before,.foot .stereo:before,.foot .bypass:before{content:"";width:12px;border-top:2px solid currentColor}
.foot .stereo:before{height:3px;border-bottom:2px solid currentColor}
#manage{margin:0 0 10px;font-size:13px}
#pooldlg{--accent:var(--green);width:min(480px,95vw)}
#poolrows{max-height:49dvh;overflow:auto;margin:12px 0}
.entry{display:flex;align-items:center;gap:6px;padding:5px 0;border-bottom:1px solid #37434d}
.entry label{display:flex;align-items:center;gap:8px;flex:1 1 150px;min-width:0}
.entry label span{display:block;min-width:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.entry input{accent-color:var(--green);width:19px;flex:none;margin:2px}
.entry button{padding:4px;width:36px;flex:none}
.entry small{flex:0 1 145px;min-width:0;overflow:hidden;text-overflow:ellipsis;text-align:right;font-size:11px;white-space:nowrap}
.entry .yes{color:var(--green)}
#poolmsg{color:#ffca81;font-size:13px;min-height:22px}
.fx-monitor{display:flex;gap:8px;flex-wrap:wrap;margin:8px 0}.fx-monitor-card{background:#182129;border:1px solid #34434d;border-left:3px solid var(--green);border-radius:8px;padding:7px 10px;min-width:150px}.fx-monitor-card b{display:block;font:12px monospace;color:var(--green);margin-bottom:3px}.fx-monitor-card span{font:13px monospace}
</style>
<header class="mast"><button id="menu-open" aria-label="Open menu" title="Menu">☰</button><strong>AIF Pedalboard</strong><span id="conn">CONNECTING</span></header>
<div id="hint" role="status"></div>
<main id="play">
<article><div class="bar top"><h1 id="title">—</h1><button id="save-live" class="go" title="Save current preset" hidden>Save</button><div class="preset-nav"><span id="step10" hidden><button id="prev10" title="Back ten presets">≪</button></span><button id="prev-preset" title="Previous preset">‹</button><button id="next-preset" title="Next preset">›</button><span id="step10-right" hidden><button id="next10" title="Forward ten presets">≫</button></span></div><button id="edit" aria-label="Edit or duplicate" title="Edit or duplicate">⚙︎</button><button id="openbank">☰ Presets</button></div><div id="fx-monitor" class="fx-monitor" aria-live="polite" hidden></div>
<div class="stage"><div class="bar" id="channels"></div><div id="rack"></div><div class="foot"><b>OUT 1 / 2</b><small><span class="mono">MONO</span><span class="stereo">STEREO</span><span class="bypass">BYPASS</span><u>⊥ MUTE</u></small></div></div></article>
<aside><header>PRESETS <span id="count"></span><button id="closebank">Close</button></header><button id="manage">Preload presets</button><div id="bank"></div></aside></main>
<section id="editor" hidden>
<div class="bar editor-heading"><h1>Edit preset</h1><button id="cancel-top">Back</button><button id="save-top" class="go">Save and apply</button></div><label>Copy from<select id="original"></select></label>
<div class="bar"><label>Preset #<input id="num" type=number min=1 max=128></label><input id="name" maxlength=48 aria-label="Preset name"></div>

<small>Setting both inputs to EFFECT mixes them into the same effect chain.</small>
<div class="bar" style="margin:8px 0"><label id="namfolder">NAM</label><label>Model<select id="model" style="max-width:min(310px,72vw)"></select></label><label>Cab IR<select id="ir" style="max-width:min(310px,72vw)"></select></label></div>
<small>Preloaded NAM and Cab IR files switch quickly. Other selections restart Carla.</small>
<div class="bar" style="margin-top:9px"><label>FX1<select id="fx1" style="max-width:255px"></select></label><label>FX2<select id="fx2" style="max-width:255px"></select></label><label>FX3<select id="fx3" style="max-width:255px"></select></label></div>
<small>Stereo is preserved when the next enabled input has two channels. Mono inputs receive output 1 only. A plugin cannot be enabled in two slots at once.</small>
<div class="stage"><div id="edchannels"></div><div id="editrack"></div><div class="foot"><b>OUT 1 / 2</b><small><span class="mono">MONO</span><span class="stereo">STEREO</span><span class="bypass">BYPASS</span><u>⊥ MUTE</u></small></div></div>
<small>Pedal on/off and parameter changes preview live when editing the active preset. Back restores the sound; Save and apply keeps the changes. ← Next moves toward the output; Previous → moves toward the input. FX3 stays last. Saving to another number overwrites that preset with a copy.</small>
<hr><div class="bar"><button id="cancel">Back</button><button id="save" class="go">Save and apply</button></div></section>
<select hidden id="revIR"></select><dialog id="pooldlg"><header>Preload presets<button id="poolclose">Close</button></header>
<small>Items are prioritized from top to bottom. Up to twelve distinct NAM models and twelve distinct Cab IRs can be preloaded, including the current preset. Presets sharing files use the same slots. FX parameter values are changed live and do not use extra plugin slots. A different reverb IR may need another instance; its reason is shown beside the preset.</small>
<div id="poolrows"></div><div id="poolmsg" role="status"></div>
<div class="bar"><button id="poolstore">Save only</button><button class="go" id="poolreload">Save and reload</button></div>
<small>Save only takes effect the next time Carla starts or reloads. Audio will stop briefly during reload.</small></dialog>
<dialog id="adddlg"><header><span>Add assets and FX</span><button id="addclose">Close</button></header>
<p>Upload a NAM model or Cab IR, or register an installed compatible LV2 effect in Carla.</p>
<div class="bar"><input hidden id="namupload" type="file" accept=".nam,application/json"><button id="choose-nam">Upload NAM (.nam)</button><input hidden id="irupload" type="file" accept=".wav,audio/wav"><button id="choose-ir">Upload Cab IR (.wav)</button></div>
<small>Uploads are stored in AIFPB_ASSET_DIR. With OverlayFS enabled, use a persistent asset directory if the files must survive reboot. Existing files are never overwritten.</small>
<hr><label>Installed FX<select id="fxavailable" style="min-width:min(420px,70vw)"></select></label>
<div class="bar"><button id="register-fx" class="go">Add FX to Carla</button></div>
<small>Only already-installed LV2 plugins with supported mono/stereo ports are listed. Adding an FX restarts Carla briefly.</small><div id="addmsg" role="status"></div></dialog>
<dialog id="menudlg" class="menudlg"><header><span>MENU</span><button id="menu-close">Close</button></header>
<button id="menu-assets">Manage Assets and FX</button><button id="menu-channel-map">AIF Channel Assignments</button><button id="menu-midi">MIDI Settings</button><button id="menu-bluetooth">Bluetooth Audio</button><button id="menu-display">TUI Display Settings</button>
<label class="menu-option"><input id="show-ten-steps" type="checkbox"> Show ±10 preset buttons</label></dialog>
<dialog id="channeldlg"><header><span>AIF CHANNEL ASSIGNMENTS</span><button id="channels-close">Close</button></header>
<p id="channel-summary">Detecting the connected AIF…</p>
<div class="channel-map-grid"><section><h3>Capture inputs</h3><div id="capture-map"></div></section><section><h3>Playback outputs</h3><div id="playback-map"></div></section></div>
<small>Assign a function to each detected physical channel. Input1 is required. Main output must be Mono or both L and R. Each Loop SEND must be paired with its RETURN. Bypass outputs are always connected, even when the preset input mode is Mute. The current audio engine supports up to two mono Loops; additional channels can remain unused. Saving assignments restarts the audio engine and Carla. With OverlayFS enabled, save this configuration on persistent storage if it must survive reboot.</small>
<div class="bar"><button id="save-channel-map" class="go">Save assignments</button></div><div id="channel-msg" role="status"></div></dialog>
<dialog id="mididlg"><header><span>MIDI SETTINGS</span><button id="midi-close">Close</button></header>
<p>Accept MIDI Program Change messages on these channels.</p><div class="bar"><button id="midi-all">Select all</button><button id="midi-none">Clear all</button></div>
<div id="midi-channels" class="midi-channel-grid"></div><div id="midi-msg" role="status"></div>
<div class="bar"><button id="save-midi-settings" class="go">Save MIDI settings</button></div>
<hr><h3>MIDI routing to Carla</h3><p>Connect a MIDI controller output to a Carla MIDI input. Add TooB One-Button Looper with Manage Assets and FX first.</p>
<div class="bar midi-route-controls"><label>Controller output<select id="midi-route-source"></select></label><label>Carla MIDI input<select id="midi-route-target"></select></label><button id="midi-route-add">Add route</button></div>
<div id="midi-routes"></div><div id="midi-route-msg" role="status"></div>
<div class="bar"><button id="save-midi-routing" class="go">Save MIDI routing</button></div></dialog>
<dialog id="bluetoothdlg"><header><span>BLUETOOTH AUDIO INPUT</span><button id="bluetooth-close">Close</button></header>
<p>Turn on the switch, then select AIFPB in your phone or tablet's Bluetooth settings. AIFPB becomes discoverable and pairable for three minutes, then turns both off automatically. After pairing, choose AIFPB from the device's audio output picker. Audio is routed through the AIFPB audio service.</p>
<small id="bluetooth-state"></small>
<label class="bluetooth-toggle"><input id="bluetooth-discoverable" type="checkbox"> Allow phone or tablet pairing for 3 minutes</label>
<div id="bluetooth-devices"></div><div id="bluetooth-msg" role="status"></div>
<small>Bluetooth playback latency and dropouts depend on the phone, radio conditions, and audio configuration.</small></dialog>
<dialog id="displaydlg"><header><span>TUI DISPLAY SETTINGS</span><button id="display-close">Close</button></header>
<label><input id="display-enabled" type="checkbox"> Enable on-device TUI</label>
<label class="display-size-row">Terminal size<select id="display-size-mode"><option value="auto">Auto</option><option value="custom">Set rows and columns</option></select></label>
<div class="display-size-row"><label>Rows<input id="display-rows" type="number" min="10" max="100" value="30"></label><label>Columns<input id="display-cols" type="number" min="40" max="256" value="100"></label></div>
<small>Auto uses the terminal size reported by the console. Custom size is applied when the TUI service starts. Saving settings does not restart the system display service.</small>
<div class="bar"><button id="save-display-settings" class="go">Save display settings</button></div><div id="display-msg" role="status"></div></dialog>
<dialog id="pedal"><header><span id="pedaltitle"></span><div class="bar"><button id="pedal-back">Back</button><button id="pedal-save" class="go">Save and apply</button><button id="pedal-done">Done</button></div></header><small id="pedalhelp"></small><div id="controls"></div></dialog>
<script>
const $=id=>document.getElementById(id), names={wah:'FX1',loop1:'Loop1 CH3',loop2:'Loop2 CH4',nam:'NAM',cab:'FX2',reverb:'FX3'},colors={wah:'#e2baff',loop1:'#ffbd7e',loop2:'#ffbd7e',nam:'#79e5c2',cab:'#98c6ff',reverb:'#a7b4ff'};
function elementTitle(k,p){if(k==='loop1'||k==='loop2')return k==='loop1'?'LOOP':'LOOP';if(k==='nam')return 'NAM';if(k==='cab')return 'IR';if(k==='reverb')return 'REV';return ({wah:'WAH'})[k]||p.fx?.[k]||'FX'}
function elementKind(k,p){if(k==='loop1'||k==='loop2')return 'External Loop';if(k==='nam')return 'TooB Neural Amp Modeler';if(k==='cab')return 'TooB Cab IR';return p.fx?.[k]||'Effect'}
let data,draft,snapshot,busy=false,tick=0,events,loopPreviewTimer,loopPreviewQueue=Promise.resolve(),pedalPreviewTimer,pedalPreviewQueue=Promise.resolve(),pedalPreviewOriginal=new Map(),pedalPreviewPending=new Map(),boardPreviewTimer,boardPreviewQueue=Promise.resolve(),boardPreviewPending=null,boardPreviewTouched=false,compareBypassKey=null,editorBaseline='',lastCopySource='',standalonePedal=false,pedalOpenToken=0;
function press(b,fn){
 b.onpointerdown=e=>{if(e.isPrimary&&!e.button&&!b.disabled)fn()};
 b.onclick=e=>{if(!e.detail)fn()}
}
function btn(text,fn){const b=document.createElement('button');b.textContent=text;b.onclick=fn;return b}
function pedalName(k){
 return ({nam:'TooB Neural Amp Modeler',cab:'TooB Cab IR',...draft.fx})[k]
}
function standaloneDraft(){
 if(!data?.live)return false;
 snapshot=data.bank;draft=JSON.parse(JSON.stringify(data.live.preset));
 draft.fx??={wah:'ZynAlienWah',reverb:'TooB Convolution Reverb (Stereo)'};draft.fx.cab??='TooB Cab IR';
 return true
}
function defaultAssetLabel(key){
 const item=data?.project?.[key];
 return key==='revIR'||!item||String(item.label||'').startsWith('Missing:')?'Not selected':item.label
}
function assetEntries(key,current=''){
 const entries=Object.entries(assets?.[key]||{}).sort((a,b)=>a[1].localeCompare(b[1]));
 if(key!=='revIR')return entries;
 const grouped=new Map();
 for(const entry of entries){
  const basename=entry[1].split('/').pop().toLocaleLowerCase(),previous=grouped.get(basename);
  if(!previous||entry[0]===current)grouped.set(basename,entry)
 }
 return [...grouped.values()].sort((a,b)=>a[1].localeCompare(b[1]))
}
function pedalPicker(key){
 if(!standalonePedal)return $(key).cloneNode(true);
 const select=document.createElement('select');let current='';
 if(['model','ir','revIR'].includes(key)){
  current=draft[key]||(key==='model'?data.project?.model?.path:'')||'';
  if(key!=='model')select.add(new Option(defaultAssetLabel(key),''));
  for(const [path,label] of assetEntries(key,current))select.add(new Option(label,path));
  if(current&&!assets?.[key]?.[current])select.add(new Option('Missing: '+current,current));
 }else{
  const slot={fx1:'wah',fx2:'cab',fx3:'reverb'}[key];current=draft.fx[slot]||'';
  const choices={...data.plugins};if(key==='fx2')choices['TooB Cab IR']=[['In'],['Out']];
  for(const [name,[inputs,outputs]] of Object.entries(choices))select.add(new Option(`${name} (${inputs.length}→${outputs.length})`,name));
  if(current&&!Object.prototype.hasOwnProperty.call(choices,current))select.add(new Option('Not loaded · '+current,current));
 }
 select.value=current;return select
}
function folders(sel){
 const box=el('select','');box.setAttribute('aria-label','NAM folder');
 box.style.cssText='width:100%;max-width:320px';
 const opts=Array.from(sel.options);
 sel.allOptions=opts;
 const dir=o=>{const path=assets.model[o.value||data.project?.model?.path]||'';
 return path.slice(0,Math.max(0,path.lastIndexOf('/')))};
 const dirs=new Set();
 for(const o of opts){
 let d=dir(o);
 while(d){dirs.add(d);d=d.slice(0,Math.max(0,d.lastIndexOf('/')))}
 }
 box.add(new Option('NeuralAmpModels / All folders','*'));
 box.add(new Option('NeuralAmpModels / Root folder',''));
 for(const d of [...dirs].sort())box.add(new Option(d,d));
 box.onchange=()=>{
 const d=box.value,now=sel.value;
 const items=opts.filter(o=>d==='*'||dir(o)===d||(d&&dir(o).startsWith(d+'/')));
 sel.replaceChildren();
 if(!items.some(o=>o.value===now)){
 const a=new Option(items.length?'Select a model…':'No matches',now);a.disabled=true;sel.add(a)
 }
 for(const o of items)sel.add(o);
 sel.value=now
 };
 return box
}
function pedalPresetManager(k,name,fields){
 const box=el('section','');box.className='pedal-preset-manager';
 box.append(el('strong','Pedal presets'));
 const saved=data.pedalPresets?.[name]||{},names=Object.keys(saved).sort((a,b)=>a.localeCompare(b));
 const picker=document.createElement('select');picker.setAttribute('aria-label','Saved pedal preset');
 picker.add(new Option(names.length?'Select a saved setting…':'No saved settings yet',''));
 for(const n of names)picker.add(new Option(n,n));
 const load=btn('Load',()=>{
  const values=saved[picker.value];if(!values)return;
  draft.knobs??={};const overrides={};
  for(const [id,[,base]] of Object.entries(fields)){if(values[id]!==base)overrides[id]=values[id];schedulePedalPreview(name,id,values[id]??base,base)}
  if(Object.keys(overrides).length)draft.knobs[name]=overrides;else delete draft.knobs[name];
  openPedal(k)
 });
 const remove=btn('Delete',async()=>{
  if(!picker.value||!confirm('Delete pedal preset “'+picker.value+'”?'))return;
  try{
   const r=await fetch('/pedal-presets',{method:'POST',headers:{'X-AIFPB':'1','Content-Type':'application/json'},body:JSON.stringify({action:'delete',plugin:name,name:picker.value})});
   const d=await r.json();if(!r.ok)throw Error(d.error||'Communication error');
   data.pedalPresets=d.pedalPresets||{};openPedal(k)
  }catch(e){note.textContent=e.message}
 });
 load.disabled=remove.disabled=!names.length;
 const choose=el('div','');choose.className='pedal-preset-row';choose.append(picker,load,remove);box.append(choose);
 const title=document.createElement('input');title.type='text';title.maxLength=48;title.placeholder='Name this setting';title.setAttribute('aria-label','Pedal preset name');
 const saveButton=btn('Save current settings',async()=>{
  const presetName=title.value.trim();if(!presetName){note.textContent='Enter a name for this pedal preset.';return}
  if(saved[presetName]&&!confirm('Overwrite pedal preset “'+presetName+'”?'))return;
  const values=Object.fromEntries(Object.entries(fields).map(([id,[,base]])=>[id,draft.knobs?.[name]?.[id]??base]));
  try{
   const r=await fetch('/pedal-presets',{method:'POST',headers:{'X-AIFPB':'1','Content-Type':'application/json'},body:JSON.stringify({action:'save',plugin:name,name:presetName,values})});
   const d=await r.json();if(!r.ok)throw Error(d.error||'Communication error');
   data.pedalPresets=d.pedalPresets||{};title.value='';openPedal(k)
  }catch(e){note.textContent=e.message}
 });
 const saveRow=el('div','');saveRow.className='pedal-preset-row';saveRow.append(title,saveButton);box.append(saveRow);
 const note=el('small','');note.className='pedal-preset-note';box.append(note);
 return box
}
function openPedal(k){
 const modal=$('pedal'),body=$('controls'),name=pedalName(k);
 $('pedal-back').hidden=!standalonePedal;$('pedal-save').hidden=!standalonePedal;$('pedal-done').hidden=standalonePedal;
 $('pedaltitle').textContent=elementTitle(k,draft)+' / '+((k==='loop1'||k==='loop2')?'External Loop':name);
 $('pedalhelp').textContent=(k==='loop1'||k==='loop2')?'Changes are auditioned immediately. Back discards them; Save and apply stores them in the preset.':'Changes preview immediately when the pedal is available in the current preview pool. Use Bypass for comparison to A/B the sound. Back restores the previous sound.';
 modal.style.setProperty('--accent',colors[k]);body.replaceChildren();
 if(k!=='loop1'&&k!=='loop2'){
  if(compareBypassKey!==null&&compareBypassKey!==k)compareBypassKey=null;
  const row=el('label','Bypass for comparison');row.className='param toggle-param';
  const compare=document.createElement('input');compare.type='checkbox';compare.checked=compareBypassKey===k;compare.setAttribute('aria-label','Bypass for comparison');
  compare.onchange=()=>{compareBypassKey=compare.checked?k:null;scheduleBoardPreview()};row.append(compare);body.append(row)
 }
 if(k==='loop1'||k==='loop2'){
  draft.loops??={};draft.loops[k]??={mix:1,return_invert:false};
  const cfg=draft.loops[k];
  const mixRow=el('div','');mixRow.className='param';
  const mixLabel=el('span','Dry / RETURN mix');
  const mix=document.createElement('input');mix.type='range';mix.min=0;mix.max=100;mix.step=1;mix.value=Math.round(cfg.mix*100);mix.setAttribute('aria-label','Return blend');
  const mixNum=document.createElement('input');mixNum.type='number';mixNum.min=0;mixNum.max=100;mixNum.step=1;mixNum.value=mix.value;mixNum.setAttribute('aria-label','Return blend percent');
  mixRow.append(mixLabel,mix,mixNum,el('span','%'));body.append(mixRow);
  body.append(el('small','0% = original only · 100% = RETURN only'));
  const phaseRow=el('label','Invert return phase');phaseRow.className='param';
  const phase=document.createElement('input');phase.type='checkbox';phase.checked=cfg.return_invert;phase.setAttribute('aria-label','Invert return phase');phaseRow.append(phase);body.append(phaseRow);
  const update=()=>{cfg.mix=Number(mixNum.value)/100;cfg.return_invert=phase.checked;scheduleLoopPreview(k,cfg)};
  mix.oninput=()=>{mixNum.value=mix.value;update()};
  mixNum.oninput=()=>{if(mixNum.validity.valid&&mixNum.value!==''){mix.value=mixNum.value;update()}};
  phase.onchange=update;update();
  if(!modal.open)modal.showModal();return
 }
 const key=({nam:'model',cab:'fx2',wah:'fx1',reverb:'fx3'})[k];
 const picker=pedalPicker(key);
 if(k==='nam'&&!standalonePedal&&$(key).allOptions){
 const master=$(key),previous=master.value;
 master.replaceChildren(...master.allOptions);master.value=previous;
 $('namfolder').querySelector('select').value='*';
 picker.replaceChildren(...master.allOptions.map(o=>o.cloneNode(true)))
 }
 picker.removeAttribute('id');picker.value=standalonePedal?(k==='nam'?draft.model:draft.fx[k]):$(key).value;
 picker.style.maxWidth='100%';picker.style.width='100%';
 picker.onchange=()=>{if(standalonePedal){if(k==='nam')draft.model=picker.value;else draft.fx[k]=picker.value;scheduleBoardPreview()}else{$(key).value=picker.value;$(key).dispatchEvent(new Event('change'))}openPedal(k)};
 if(k==='nam')body.append(folders(picker));
 body.append(picker);
 if(name==='TooB Cab IR'){
 const ir=pedalPicker('ir');ir.removeAttribute('id');ir.value=draft.ir||'';
 ir.style.width='100%';ir.onchange=()=>{if(standalonePedal){draft.ir=ir.value;scheduleBoardPreview()}else $('ir').value=draft.ir=ir.value};
 body.append('Cab IR',ir)
 }
 if(name==='TooB Convolution Reverb (Stereo)'){
 const ir=pedalPicker('revIR');ir.removeAttribute('id');ir.hidden=false;ir.value=draft.revIR||'';
 ir.style.width='100%';ir.onchange=()=>{if(standalonePedal){draft.revIR=ir.value;scheduleBoardPreview()}else $('revIR').value=draft.revIR=ir.value};
 body.append('Reverb IR',ir)
 }
 const val=draft.knobs?.[name]||{};
 const fields=assets?.controls?.[name]||{};
 for(const [id,[label,base,min,max,integer]] of Object.entries(fields)){
 const row=document.createElement('div');row.className='param';
 const text=el('span',label),current=val[id]??base;
 const percent=!integer&&min===0&&max===1,toggle=integer&&min===0&&max===1,whole=!percent&&!toggle;
 if(percent)text.textContent+=' (%)';
 const set=x=>{
 if(!Number.isFinite(x)||x<min||x>max||(integer&&!Number.isInteger(x)))return;
 draft.knobs??={};draft.knobs[name]??={};
 if(x===base)delete draft.knobs[name][id];else draft.knobs[name][id]=x;
 if(!Object.keys(draft.knobs[name]).length)delete draft.knobs[name];
 schedulePedalPreview(name,id,x,base);
 };
 const reset=btn('↺',()=>{delete draft.knobs?.[name]?.[id];schedulePedalPreview(name,id,base,base);openPedal(k)});reset.title='Restore default value';
 if(toggle){
  row.classList.add('toggle-param');
  const input=document.createElement('input');input.type='checkbox';input.checked=Number(current)>=.5;input.setAttribute('aria-label',label);
  input.onchange=()=>set(input.checked?1:0);
  row.append(text,input,reset)
 }else{
  const slider=document.createElement('input'),num=document.createElement('input');
  slider.type='range';num.type='number';
  const display=x=>percent?Math.round(x*100):whole?Math.round(x):x,raw=x=>percent?Number(x)/100:Number(x);
  const wholeMin=whole?Math.ceil(min):min,wholeMax=whole?Math.floor(max):max,wholeFits=!whole||wholeMin<=wholeMax;
  for(const f of [slider,num]){f.min=percent?0:whole&&wholeFits?wholeMin:min;f.max=percent?100:whole&&wholeFits?wholeMax:max;f.step=percent||integer||whole&&wholeFits?'1':'any';f.value=display(current);f.setAttribute('aria-label',text.textContent)}
  slider.oninput=()=>{num.value=slider.value;set(raw(slider.value))};
  num.oninput=()=>{if(num.validity.valid&&num.value!==''){slider.value=num.value;set(raw(num.value))}};
  num.onchange=()=>{num.value=display(draft.knobs?.[name]?.[id]??base);slider.value=num.value};
  row.append(text,slider,num,reset)
 }
 body.append(row)
 }
 if(Object.keys(fields).length)body.append(pedalPresetManager(k,name,fields));
 if(!modal.open)modal.showModal()
}

const icons={wah:'M1 12Q5 -6 10 12T19 12T29 12',loop1:'M3 12V4H25V19H4M10 14L4 19L10 24',loop2:'M3 12V4H25V19H4M10 14L4 19L10 24',nam:'M2 14V8M8 20V2M14 17V6M20 21V3M26 14V8',cab:'M4 2H25V22H4ZM21 12A6.5 6.5 0 1 1 8 12A6.5 6.5 0 1 1 21 12',reverb:'M2 4V20M8 2V22M14 5V19M20 7V17M26 9V15'};
function pedalIcon(k,label,p){
 if(k==='loop1'||k==='loop2')return icons[k];
 const n=(label||'').toLowerCase();
 if(/cab|impulse|speaker/.test(n))return icons.cab;
 if(/reverb|delay|echo/.test(n))return icons.reverb;
 if(/chorus|flanger|phaser|wah|vibrato/.test(n))return icons.wah;
 if(/compress|gate|limiter|level/.test(n))return 'M3 3H27V22H3ZM7 17L11 13L14 16L20 8L24 12';
 if(/drive|distort|fuzz|amp|saturat/.test(n))return 'M2 18L6 18L9 7L12 20L16 4L19 18L22 10L25 18L28 18';
 return icons[k]||icons.wah
}
const el=(tag,text)=>{const x=document.createElement(tag);x.textContent=text;return x};
function buses(p){
 const names={wah:'ZynAlienWah',cab:'TooB Cab IR',reverb:'TooB Convolution Reverb (Stereo)',nam:'TooB Neural Amp Modeler',...p.fx};
 const sizes=p.order.map(k=>data.plugins?.[names[k]]?.map(v=>v.length)||[1,1]);
 let next=2;
 const result=[];
 for(let i=p.order.length-1;i>=0;--i){
  const [ins,outs]=sizes[i],on=p.enabled[p.order[i]];
  const pair=on&&outs===2&&next===2;
  result[i]={ins,outs,pair,on};
  if(on)next=ins
 }
 let lr=false;
 for(const r of result){
  r.inLR=lr;
  if(r.on)lr=r.pair;
  r.lr=lr
 }
 return result
}
function rack(p,editing){
 const root=$(editing?'editrack':'rack');root.replaceChildren();
 p.order.forEach((k,i)=>{
 if(k==='unconfigured'){
  const box=el('div','');box.className='pedal';box.style.setProperty('--t','#8995a2');
  const picker=document.createElement('select');picker.setAttribute('aria-label','Choose FX type');picker.add(new Option('Choose type…',''));
  const labels={wah:'WAH · ZynAlienWah',loop1:'Loop · Mono Loop 1',loop2:'Loop · Mono Loop 2',nam:'NAM · TooB Neural Amp Modeler',cab:'IR · TooB Cab IR',reverb:'REV · TooB Convolution Reverb'};
  for(const key of Object.keys(labels))if(!p.order.includes(key)&&(!key.startsWith('loop')||data.loopAvailability?.[key]))picker.add(new Option(labels[key],key));
  const special=new Set(['ZynAlienWah','TooB Cab IR','TooB Convolution Reverb (Stereo)','TooB Neural Amp Modeler']);
  for(const name of Object.keys(data.plugins||{}).sort())if(!special.has(name))picker.add(new Option(name,'plugin:'+name));
  picker.onchange=()=>{
   if(!picker.value)return;
   let key=picker.value;
   if(key.startsWith('plugin:')){
    const available=['wah','reverb','cab'].find(slot=>!p.order.includes(slot));
    if(!available){$('hint').textContent='Remove or replace an FX slot before adding another plugin.';picker.value='';return}
    key=available;p.fx??={wah:'ZynAlienWah',reverb:'TooB Convolution Reverb (Stereo)',cab:'TooB Cab IR'};p.fx[key]=picker.value.slice(7)
   }
   delete p.enabled.unconfigured;p.order[i]=key;p.enabled[key]=false;rack(p,true)
  };
  box.append(el('strong','Unconfigured'),picker,btn('Remove',()=>{p.order.splice(i,1);delete p.enabled.unconfigured;rack(p,true)}));root.append(box);return
 }
 const box=el('div',''),on=p.enabled[k];box.className='pedal'+(on?' on':'');box.style.setProperty('--t',colors[k]);
 box.style.gridColumn=3-i%3;box.style.gridRow=1+Math.floor(i/3);
 const label=({cab:'TooB Cab IR',wah:'ZynAlienWah',reverb:'TooB Convolution Reverb (Stereo)',...p.fx})[k];
 const key=k==='nam'?'model':label==='TooB Cab IR'?'ir':label==='TooB Convolution Reverb (Stereo)'?'revIR':null;
 const file=key?(p[key]||data.project?.[key]?.label||'Not selected'):'';
 const ports=data.plugins?.[label];
 const bus=buses(p)[i];
 const channelName=n=>n===1?'Mono':n===2?'Stereo':n+' channels';
 const info=channelName(bus.ins)+' in → '+channelName(bus.outs)+' out'+(!on?(bus.lr?' · L/R bypass':' · Bypass'):bus.pair?' · L/R':bus.outs===2?' · OUT 1 only':'');
 const mix=p.knobs?.[label]?.DryWet;
 const loopCfg=p.loops?.[k];
 const loopReady=!k.startsWith('loop')||Boolean(data.loopAvailability?.[k]);
 const desc=k.startsWith('loop')?'External Loop · CH'+(k==='loop1'?3:4)+' · Dry / RETURN '+Math.round((loopCfg?.mix??1)*100)+'%'+(loopCfg?.return_invert?' · Phase inverted':'')+(!loopReady?' · SEND/RETURN not assigned':''): [elementKind(k,p),file.split('/').pop(),mix!=null?'Wet '+Math.round(100*mix)+'%':''].filter(Boolean).join('\n');
 const b=btn('',null);b.className='face';b.title=desc;b.setAttribute('aria-pressed',on);
 b.innerHTML='<svg viewBox="0 0 30 25" fill="none" stroke="currentColor" stroke-width="2" stroke-linejoin="round"><path d="'+pedalIcon(k,label,p)+'"/></svg>';
 const io=el('span',info);io.className='io';b.append(el('strong',elementTitle(k,p)),io,el('span',desc),el('small',on?'ON':'OFF'));
 if(editing)b.onclick=()=>{if(k.startsWith('loop')&&!data.loopAvailability?.[k]&&!on){$('hint').textContent=k==='loop1'?'Assign matching Loop1 SEND and RETURN channels first.':'Assign matching Loop2 SEND and RETURN channels first.';return}p.enabled[k]=!on;rack(p,true);scheduleBoardPreview()};
 else press(b,()=>{if(k.startsWith('loop')&&!data.loopAvailability?.[k]&&!on){$('hint').textContent=k==='loop1'?'Assign matching Loop1 SEND and RETURN channels first.':'Assign matching Loop2 SEND and RETURN channels first.';return}switcher(k,!on)});
 box.append(b);
 const gear=btn('⚙︎',()=>{
  if(editing){standalonePedal=false;openPedal(k);return}
  standalonePedal=true;
  if(!standaloneDraft()){standalonePedal=false;return}
  if(k==='loop1'||k==='loop2'){openPedal(k);return}
  const modal=$('pedal'),body=$('controls'),token=++pedalOpenToken;
  $('pedaltitle').textContent=elementTitle(k,p)+' / '+elementKind(k,p);
  $('pedal-back').hidden=false;$('pedal-save').hidden=false;$('pedal-done').hidden=true;
  $('pedalhelp').textContent='Loading pedal settings…';modal.style.setProperty('--accent',colors[k]);
  body.replaceChildren(el('small','Loading pedal settings…'));
  if(!modal.open)modal.showModal();
  setTimeout(()=>loadAssets().then(()=>{
   if(token===pedalOpenToken&&modal.open&&standalonePedal)openPedal(k)
  }).catch(error=>{
   if(token===pedalOpenToken&&modal.open){$('pedalhelp').textContent='Could not load pedal settings.';body.replaceChildren(el('small',error.message))}
  }),0)
 });
 gear.setAttribute('aria-label',elementTitle(k,p)+' settings');gear.className='settings';box.append(gear)
 if(editing&&p.order.length>1){
 const ar=el('div','');ar.className='ar';
 for(const d of [1,-1]){
 const a=btn(d<0?'Previous →':'← Next',()=>{const j=i+d;[p.order[i],p.order[j]]=[p.order[j],p.order[i]];rack(p,true)});
 a.disabled=i+d<0||i+d>=p.order.length;ar.append(a)}
 box.append(ar)}
 if(editing){
  const remove=btn('Remove',()=>{p.order.splice(i,1);delete p.enabled[k];rack(p,true);scheduleBoardPreview()});
  remove.className='remove-element';box.append(remove)
 }
 root.append(box)})
 if(root.nextElementSibling?.classList.contains('element-tools'))root.nextElementSibling.remove();
 if(editing){
  const tools=document.createElement('div');tools.className='element-tools';
  const add=btn('Add',()=>{
   if(p.order.length>=6){$('hint').textContent='A pedalboard can contain up to six elements.';return}
   p.order.push('unconfigured');p.enabled.unconfigured=false;rack(p,true)
  });
  add.disabled=p.order.length>=6;tools.append(add);root.after(tools)
 }
 schedule()
}
let frame;
function schedule(){cancelAnimationFrame(frame);frame=requestAnimationFrame(draw)}
function draw(){
 const edit=!$('editor').hidden,p=edit?draft:data?.live?.preset;
 const root=$(edit?'editrack':'rack'),stage=root.parentElement;
 stage.querySelector('.wires')?.remove();
 if(!p||!stage.clientWidth)return;
 if(root.children.length!==6){
  const base=stage.getBoundingClientRect(),pos=e=>{const r=e.getBoundingClientRect();return{x:r.left-base.left,y:r.top-base.top,w:r.width,h:r.height,c:r.left-base.left+r.width/2,m:r.top-base.top+r.height/2,b:r.bottom-base.top,r:r.right-base.left}};
  const cards=[...root.children].map(pos),channels=[...stage.querySelectorAll('.row')].map(pos),outNode=stage.querySelector('.foot b');
  if(!outNode)return;
  const out=pos(outNode),green='#63e6aa',blue='#76baff',fx=[p.ch1,p.ch2].includes('fx');let lines='';
  const path=(points,color)=>{lines+='<polyline fill="none" stroke="'+color+'" stroke-width="2.3" stroke-linejoin="round" points="'+points.join(' ')+'"/>'};
  if(cards.length){
   for(const row of channels){
    const mode=p['ch'+(channels.indexOf(row)+1)];
    if(mode==='fx')path([[row.c,row.b],[row.c,row.b+12],[cards[0].c,row.b+12],[cards[0].c,cards[0].y]],green);
   }
   for(let i=0;i<cards.length-1;i++){
    const from=cards[i],to=cards[i+1];
    if(Math.abs(from.m-to.m)<from.h){path([[from.x,to.m],[to.r,to.m]],green)}
    else {const y=(from.b+to.y)/2;path([[from.c,from.b],[from.c,y],[to.c,y],[to.c,to.y]],green)}
   }
   const last=cards[cards.length-1],y=(last.b+out.y)/2;
   path([[last.c,last.b],[last.c,y],[out.c,y],[out.c,out.y]],fx?green:blue)
  }else if(channels.length){
   for(const row of channels)if(p['ch'+(channels.indexOf(row)+1)]==='fx')path([[row.c,row.b],[row.c,out.y-12],[out.c,out.y-12],[out.c,out.y]],green)
  }
  if(lines)stage.insertAdjacentHTML('afterbegin','<svg aria-hidden="true" class="wires" width="100%" height="100%">'+lines+'</svg>');
  return
 }
 const base=stage.getBoundingClientRect(),pos=e=>{const a=e.getBoundingClientRect(),x=a.left-base.left-1,y=a.top-base.top-1;return {x,y,r:x+a.width,b:y+a.height,c:x+a.width/2,m:y+a.height/2}};
 const a=Array.from(root.children,pos),rows=Array.from(stage.querySelectorAll('.row'),pos),out=pos(stage.querySelector('.foot b'));
 const green='#63e6aa',blue='#76baff',gray='#515b69',fx=[p.ch1,p.ch2].includes('fx'),ink=fx?green:gray;
 const bypassRoutes=[];
 let lines='';
 function line(points,c,arrow=true){
 const [x,y]=points.at(-1),[u,v]=points.at(-2),angle=Math.atan2(y-v,x-u)*180/Math.PI;
 lines+='<polyline fill="none" stroke="'+c+'" stroke-width="2.3" stroke-linejoin="round" points="'+points.join(' ')+'"/>';
 if(arrow)lines+='<path fill="'+c+'" transform="translate('+x+' '+y+') rotate('+angle+')" d="M0 0L-8 -4.5V4.5Z"/>'
 }
 rows.forEach(({c,b},i)=>{
 const mode=p['ch'+(i+1)],h=b+10+i*8;
 if(mode==='mute'){line([[c,b],[c,b+13]],'#ff8186',false);line([[c-7,b+13],[c+7,b+13]],'#ff8186',false)}
 else if(mode==='fx'){let x=a[0].c+(i?7:-7);line([[c,b],[c,h],[x,h],[x,a[0].y]],green)}
 else bypassRoutes.push({x:c,y:b})
 });
 if(bypassRoutes.length){
  const trunk=out.x-14,railY=Math.max(...rows.map(r=>r.b))+18,right=Math.max(trunk,...bypassRoutes.map(r=>r.x));
  for(const r of bypassRoutes)line([[r.x,r.y],[r.x,railY]],blue,false);
  line([[trunk,railY],[right,railY]],blue,false);line([[trunk,railY],[trunk,out.m]],blue,false);
  lines+='<circle cx="'+trunk+'" cy="'+railY+'" r="3.2" fill="'+blue+'"/>';
  line([[trunk,out.m],[out.x,out.m]],blue)
 }
 const paths=buses(p);
 for(let i of [0,1,3,4]){
 const u=a[i],v=a[i+1],k=p.order[i+1];
 if(paths[i].lr){
 for(const dy of [-10,10])line([[u.x,u.m+dy],[v.r,v.m+dy]],ink)
 }else if(fx&&paths[i+1].on&&paths[i+1].ins===2){
 const j=v.r+(u.x-v.r)*.59;
 line([[u.x,u.m],[j,u.m]],ink,false);
 for(const dy of [-13,13])line([[j,u.m],[j,v.m+dy],[v.r,v.m+dy]],ink);
 lines+='<circle cx="'+j+'" cy="'+u.m+'" r="3" fill="'+ink+'"/>'
 }else line([[u.x,u.m],[v.r,v.m]],ink)
 }
 const y=(a[2].b+a[3].y)/2;
 if(paths[2].lr){
 for(const d of [-6,6])line([[a[2].c+d,a[2].b],[a[2].c+d,y-d],[a[3].c+d,y-d],[a[3].c+d,a[3].y]],ink)
 }else if(fx&&paths[3].on&&paths[3].ins===2){
 const j=(a[3].c+a[2].c)/2;
 line([[a[2].c,a[2].b],[a[2].c,y],[j,y]],ink,false);
 for(const d of [-6,6])line([[j,y],[j,y-d],[a[3].c+d,y-d],[a[3].c+d,a[3].y]],ink)
 }else line([[a[2].c,a[2].b],[a[2].c,y],[a[3].c,y],[a[3].c,a[3].y]],ink);
 const stereo=paths[5].lr;
 const x=a[5].c,top=a[5].b,mid=(top+out.y)/2;
 if(stereo){
   for(const d of [-7,7])line([[x+d,top],[x+d,out.y]],ink)
 }else{
   line([[x,top],[x,mid]],ink,false);
   for(const d of [-12,12])line([[x,mid],[x+d,mid],[x+d,out.y]],ink)
 }
 const labels=[];
 if(fx)labels.push(stereo?'STEREO':'MONO × 2');
 if([p.ch1,p.ch2].includes('thru'))labels.push('BYPASS');
 const badge=stage.querySelector('.foot b');
 const state=labels.join(' + ')||'MUTE';
 if(badge.dataset.signal!==state){badge.dataset.signal=state;badge.replaceChildren('OUT 1 / 2',el('span',state))}
 a.forEach((r,i)=>{if(!p.enabled[p.order[i]])for(const dy of (paths[i].lr?[0,5]:[0]))lines+='<path d="M'+(r.r-7)+' '+(r.b-10+dy)+'h-'+Math.max(8,r.r-r.x-70)+'" stroke="'+ink+'" stroke-width="2" stroke-dasharray="4 3"/>'});
 stage.insertAdjacentHTML('afterbegin','<svg aria-hidden="true" class="wires" width="100%" height="100%">'+lines+'</svg>')
}
const ro=new ResizeObserver(schedule);document.querySelectorAll('.stage').forEach(e=>ro.observe(e));
const side=document.querySelector('aside');
$('openbank').onclick=()=>{side.classList.add('open');requestAnimationFrame(focusPreset)};
$('closebank').onclick=()=>side.classList.remove('open');
document.addEventListener('keydown',e=>{if(e.key==='Escape')side.classList.remove('open')});
const modes={fx:'EFFECT',thru:'BYPASS',mute:'MUTE'};
function channels(p,edit){
 const root=$(edit?'edchannels':'channels');root.replaceChildren();
 for(const key of ['ch1','ch2']){
 const row=document.createElement('div');row.className='row';row.append(el('strong','INPUT · '+key.toUpperCase()));
 for(const [v,label] of Object.entries(modes)){
 const b=btn(label,null);b.dataset.mode=v;b.setAttribute('aria-pressed',String(p[key]===v));b.className=p[key]===v?'active':'';
 if(edit)b.onclick=()=>{p[key]=v;channels(p,true);schedule()};
 else press(b,()=>switcher(key,v));
 row.append(b)}
 root.append(row)}
}
let assets,assetsPromise,priority,prior;
function loadAssets(){
 if(assets)return Promise.resolve(assets);
 if(!assetsPromise)assetsPromise=fetch('/files').then(async r=>{const d=await r.json();if(!r.ok)throw Error(d.error||'Could not load the file list');assets=d;return d}).catch(e=>{assetsPromise=null;throw e});
 return assetsPromise
}
const dlg=$('pooldlg');
function drawPool(){
 const root=$('poolrows');root.replaceChildren();
 const keys=Object.keys(data.bank).map(Number);
 for(const n of [...priority,...keys.filter(n=>!priority.includes(n))]){
 const row=el('div','');row.className='entry';
 const pos=priority.indexOf(n),label=el('label',''),check=el('input','');
 check.type='checkbox';check.checked=pos>=0;
 check.onchange=()=>{if(check.checked)priority.push(n);else priority.splice(pos,1);drawPool()};
 label.append(check,el('span',n+'　'+data.bank[n].name));
 const loaded=data.loaded.includes(n),reason=data.loadReasons?.[n],summary=reason?reason.split(' p:')[0].split(',')[0]+' settings':'Not loaded';
 const state=el('small',loaded?'Loaded':reason?'Not loaded · '+summary:'Not loaded');
 state.title=reason||'';if(loaded)state.className='yes';row.append(label,state);
 if(pos>=0)for(const dir of [-1,1]){
 const b=btn(dir<0?'↑':'↓',()=>{const j=pos+dir;[priority[j],priority[pos]]=[priority[pos],priority[j]];drawPool()});
 b.disabled=pos+dir<0||pos+dir>=priority.length;row.append(b)}
 root.append(row)
 }
}
$('manage').onclick=()=>{
 prior=data.preload.slice();priority=prior.filter(n=>data.bank[n]);
 $('poolmsg').textContent=prior.length===priority.length?'':'Unregistered presets will be skipped when saving';
 drawPool();dlg.showModal()
};
$('poolclose').onclick=()=>dlg.close();
async function storePool(reload){
 if(busy)return;
 if(reload&&!confirm('Carla will reload and audio will stop for a few seconds. Continue?'))return;
 busy=true;++tick;$('poolmsg').textContent=reload?'Reloading…':'Saving…';
 $('poolrows').inert=true;
 for(const b of dlg.querySelectorAll('button'))b.disabled=true;
 try{
 const r=await fetch('/apply',{method:'POST',headers:{'X-AIFPB':'1','Content-Type':'application/json'},body:JSON.stringify({op:'preload',before:prior,ids:priority,reload})});
 const d=await r.json();if(!r.ok)throw Error(d.error||'Communication error');
 show(d);prior=d.preload.slice();priority=prior.slice();$('poolmsg').textContent=reload?'Reloaded':'Saved. Changes take effect after the next reload.'
 }catch(e){$('poolmsg').textContent=e.message+' Close this dialog and check the settings.'}
 finally{busy=false;$('poolrows').inert=false;for(const b of dlg.querySelectorAll('button'))b.disabled=false;drawPool();refresh()}
}
$('poolstore').onclick=()=>storePool(false);
$('poolreload').onclick=()=>storePool(true);
dlg.oncancel=e=>{if(busy)e.preventDefault()};

function focusPreset(){
 const root=$('bank'),b=root.querySelector('button.active');
 if(b&&root.clientHeight){
 const y=b.getBoundingClientRect().top-root.getBoundingClientRect().top;
 if(y<0||y+b.offsetHeight>root.clientHeight)root.scrollTop+=y-root.clientHeight/2+b.offsetHeight/2
 }
}
function fitPresetColumn(){
 const aside=document.querySelector('#play aside'),main=document.querySelector('#play article');
 if(!aside||!main)return;
 if(window.matchMedia('(max-width:740px)').matches){aside.style.height='';return}
 aside.style.height=Math.ceil(main.getBoundingClientRect().height+60)+'px'
}
if('ResizeObserver' in window){const presetColumnObserver=new ResizeObserver(fitPresetColumn);presetColumnObserver.observe(document.querySelector('#play article'))}
window.addEventListener('resize',fitPresetColumn);
let renderedBankKey='';
function show(d){
 const old=data?.live?.n,scroll=$('bank').scrollTop;
 data=d;let l=d.live;
 renderFxMonitor(d.fxMonitor||{},d.fxMonitorEnabled||[]);
 $('conn').textContent=l?'● ONLINE':'WAITING';
 $('edit').disabled=!l;
 const hasPresets=Object.keys(d.bank).length>1;$('prev-preset').disabled=$('next-preset').disabled=!hasPresets;
 $('prev10').disabled=$('next10').disabled=!hasPresets;
 const changed=!!l&&JSON.stringify(l.preset)!==JSON.stringify(d.bank[l.n]);$('save-live').hidden=!changed;
 $('rack').replaceChildren();
 $('title').textContent=l?'#'+l.n+'  '+l.preset.name+(changed?' *':''):'Select a preset';
 $('channels').replaceChildren();
 if(l){rack(l.preset,false);channels(l.preset,false)}
 $('count').textContent=Object.keys(d.bank).length;
 const bankKey=JSON.stringify(d.bank),root=$('bank');
 if(bankKey!==renderedBankKey){
  root.replaceChildren();
  for(const [n,p] of Object.entries(d.bank)){
   const b=btn('',()=>{if(+b.dataset.preset!==data?.live?.n)post({op:'select',n:+b.dataset.preset})}),num=document.createElement('b');
   b.dataset.preset=n;num.textContent=n.padStart(2,'0');
   b.append(num,el('span',p.name),el('small',modes[p.ch1]+' / '+modes[p.ch2]));root.append(b)
  }
  renderedBankKey=bankKey
 }
 for(const b of root.querySelectorAll('button'))b.classList.toggle('active',Number(b.dataset.preset)===l?.n);
 root.scrollTop=scroll;if(old!==l?.n&&side.classList.contains('open'))requestAnimationFrame(focusPreset)
}
function renderFxMonitor(items,activeIds){
 const root=$('fx-monitor');root.replaceChildren();
 if(!activeIds.length){root.hidden=true;return}
 const activeItems=Object.entries(items).filter(([id])=>activeIds.includes(Number(id)));
 if(!activeItems.length){const card=document.createElement('div'),title=document.createElement('b'),value=document.createElement('span');card.className='fx-monitor-card';title.textContent='FX MONITOR';value.textContent='Waiting for Carla tuner / looper data';card.append(title,value);root.append(card)}
 for(const [,item] of activeItems){
  const v=item.values||{},card=document.createElement('div');card.className='fx-monitor-card';
  if(item.uri==='http://two-play.com/plugins/toob-tuner'){
   const midi=Number(v.FREQ),title=document.createElement('b'),value=document.createElement('span');title.textContent='TUNER';
   if(Number.isFinite(midi)&&midi>=0){const nearest=Math.round(midi),names=['C','C♯','D','D♯','E','F','F♯','G','G♯','A','A♯','B'],note=names[(nearest%12+12)%12],octave=Math.floor(nearest/12)-1,cents=Math.round((midi-nearest)*100),hz=440*Math.pow(2,(midi-69)/12);value.textContent=note+octave+'  '+(cents>0?'+':'')+cents+'  '+hz.toFixed(1)+' Hz'}else value.textContent='No signal';
   card.append(title,value)
  }else{
   const title=document.createElement('b'),value=document.createElement('span');
   if(item.uri==='http://two-play.com/plugins/toob-looper-one'){
    title.textContent='ONE-BUTTON LOOPER';value.textContent=(v.record_led?'REC':'')+(v.play_led?'PLAY':'STOP')+' · '+Math.round((v.position||0)*100)+'%';
   }else if(item.uri==='http://two-play.com/plugins/toob-looper-four'){
    title.textContent='4LOOPER';value.textContent=[1,2,3,4].map(n=>'L'+n+' '+(v['record_led'+n]?'REC':v['play_led'+n]?'PLAY':'STOP')+' '+Math.round((v['position'+n]||0)*100)+'%').join('  ·  ');
   }else continue;
   card.append(title,value)
  }
  root.append(card)
 }
 root.hidden=false
}
function stepPreset(delta){
 const nums=Object.keys(data?.bank||{}).map(Number).sort((a,b)=>a-b);if(nums.length<2||!data?.live)return;
 let i=nums.indexOf(data.live.n);if(i<0)i=0;
 const n=nums[(i+delta%nums.length+nums.length)%nums.length];if(n!==data.live.n)post({op:'select',n})
}
function showTenSteps(value){
 $('show-ten-steps').checked=value;$('step10').hidden=$('step10-right').hidden=!value;
 try{localStorage.setItem('aifpb-show-ten-steps',value?'1':'0')}catch{}
}
let tenSteps=false;try{tenSteps=localStorage.getItem('aifpb-show-ten-steps')==='1'}catch{}
showTenSteps(tenSteps);
$('prev-preset').onclick=()=>stepPreset(-1);$('next-preset').onclick=()=>stepPreset(1);
$('prev10').onclick=()=>stepPreset(-10);$('next10').onclick=()=>stepPreset(10);
function renderChannelChoices(container,direction,available,current,choices){
 container.replaceChildren();
 for(const n of available){
  const row=document.createElement('label');row.className='channel-row';row.append(el('span','CH'+n+(direction==='capture'?' IN':' OUT')));
  const select=document.createElement('select');select.dataset.direction=direction;select.dataset.channel=String(n);
  for(const [role,label] of choices)select.add(new Option(label,role));
  select.value=current[String(n)]||'unused';row.append(select);container.append(row)
 }
}
async function openChannelMap(){
 $('channeldlg').showModal();$('channel-summary').textContent='Detecting the connected AIF…';$('channel-msg').textContent='';$('save-channel-map').disabled=true;
 try{
  const r=await fetch('/channel-map'),d=await r.json();if(!r.ok)throw Error(d.error||'Could not read AIF channels');
  $('channel-summary').textContent=(d.card?'ALSA '+d.card+' · ':'')+'Capture '+d.capture.length+' channels · Playback '+d.playback.length+' channels';
  const captureChoices=[['unused','Unused'],['input1','Input1'],['input2','Input2']],playbackChoices=[['unused','Unused'],['main_mono','Main Output (Mono)'],['main_left','Main Output (L)'],['main_right','Main Output (R)']];
  const inputCount=Math.max(1,Object.values(d.mapping.capture).filter(x=>x==='input1'||x==='input2').length),mainCount=Object.values(d.mapping.playback).includes('main_left')?2:1,loopCapacity=Math.max(0,Math.min(d.capture.length-inputCount,d.playback.length-mainCount));
  const monoCount=Math.min(4,loopCapacity),stereoCount=Math.min(3,Math.max(0,loopCapacity-1));
  for(let i=1;i<=monoCount;i++){captureChoices.push([`loop${i}_return`,`Loop${i} RETURN (Mono)`]);playbackChoices.push([`loop${i}_send`,`Loop${i} SEND (Mono)`])}
  for(let i=1;i<=stereoCount;i++)for(const ch of ['l','r']){captureChoices.push([`loop${i}_return_${ch}`,`Loop${i} RETURN (${ch.toUpperCase()})`]);playbackChoices.push([`loop${i}_send_${ch}`,`Loop${i} SEND (${ch.toUpperCase()})`])}
  playbackChoices.push(['input1_bypass','Input1 Bypass'],['input2_bypass','Input2 Bypass'],['input_mix_bypass','Input1 + Input2 Bypass']);
  renderChannelChoices($('capture-map'),'capture',d.capture,d.mapping.capture,captureChoices);
  renderChannelChoices($('playback-map'),'playback',d.playback,d.mapping.playback,playbackChoices);
  $('save-channel-map').disabled=!d.capture.length||!d.playback.length;
 }catch(e){$('channel-summary').textContent='AIF channel detection failed';$('channel-msg').textContent=e.message}
}
async function saveChannelMap(){
 const mapping={capture:{},playback:{}};
 for(const select of document.querySelectorAll('#channeldlg select'))mapping[select.dataset.direction][select.dataset.channel]=select.value;
 const button=$('save-channel-map');button.disabled=true;$('channel-msg').textContent='Saving assignments…';
 try{
  const r=await fetch('/channel-map',{method:'POST',headers:{'X-AIFPB':'1','Content-Type':'application/json'},body:JSON.stringify({mapping})});
  const d=await r.json();if(!r.ok)throw Error(d.error||'Could not save assignments');
  $('channel-msg').textContent=d.message;
  if(d.restart){button.textContent='Restarting…';setTimeout(()=>location.reload(),5000)}else button.disabled=false;
 }catch(e){$('channel-msg').textContent=e.message;button.disabled=false}
}
$('menu-open').onclick=()=> $('menudlg').showModal();$('menu-close').onclick=()=> $('menudlg').close();
$('menu-assets').onclick=()=>{$('menudlg').close();$('adddlg').showModal();loadFxChoices()};
$('menu-channel-map').onclick=()=>{$('menudlg').close();openChannelMap()};
$('menu-midi').onclick=()=>{$('menudlg').close();openMidiSettings()};
$('menu-bluetooth').onclick=()=>{$('menudlg').close();openBluetooth()};
$('menu-display').onclick=()=>{$('menudlg').close();openDisplaySettings()};
$('show-ten-steps').onchange=e=>showTenSteps(e.target.checked);
$('channels-close').onclick=()=>$('channeldlg').close();$('save-channel-map').onclick=saveChannelMap;
let bluetoothTimer=null;
async function bluetoothRequest(payload){
 const options=payload?{method:'POST',headers:{'X-AIFPB':'1','Content-Type':'application/json'},body:JSON.stringify(payload)}:{};
 const r=await fetch('/bluetooth',options),d=await r.json();if(!r.ok)throw Error(d.error||'Bluetooth request failed');return d
}
function renderBluetooth(d){
 const root=$('bluetooth-devices');root.replaceChildren();
 $('bluetooth-state').textContent=d.powered?'Bluetooth adapter is powered on.':'Bluetooth adapter is off.';
 $('bluetooth-discoverable').checked=!!d.discoverable&&!!d.pairable;
 $('bluetooth-state').textContent+=(d.powered?' Device name: ':' ')+(d.alias||'AIFPB')+'.';
 const devices=[...(d.devices||[])].filter(x=>x.paired||x.connected).sort((a,b)=>a.name.localeCompare(b.name));
 if(!devices.length){root.append(el('small','No paired phones or tablets. Turn on pairing, then select AIFPB in the device Bluetooth settings.'));return}
 for(const device of devices){
  const row=document.createElement('div');row.className='bt-device';
  const info=document.createElement('div');info.className='bt-device-info';
  const audio=device.audio_connected?' · Audio ready':(device.connected&&device.audio_source?' · Connecting audio…':'');
  const name=el('b',device.name||device.address),details=el('small',device.address+' · '+(device.connected?'Connected':'Disconnected')+(device.paired?' · Paired':'')+audio);
  info.append(name,details);row.append(info);
  const actions=document.createElement('div');actions.className='bt-device-actions';
  if(device.connected)actions.append(bluetoothButton('Disconnect',()=>bluetoothAction({op:'disconnect',address:device.address},'Disconnecting…')));
  if(device.paired)actions.append(bluetoothButton('Forget',()=>{if(confirm('Remove pairing for '+(device.name||device.address)+'?'))bluetoothAction({op:'remove',address:device.address},'Removing pairing…')}));
  row.append(actions);root.append(row)
 }
}
function bluetoothButton(label,fn){const b=document.createElement('button');b.textContent=label;b.onclick=fn;return b}
async function refreshBluetooth(){try{renderBluetooth(await bluetoothRequest())}catch(e){$('bluetooth-msg').textContent=e.message}}
async function openBluetooth(){
 $('bluetoothdlg').showModal();$('bluetooth-msg').textContent='';await refreshBluetooth();clearInterval(bluetoothTimer);
 bluetoothTimer=setInterval(()=>{if($('bluetoothdlg').open)refreshBluetooth();else clearInterval(bluetoothTimer)},2500)
}
async function bluetoothAction(payload,message){
 $('bluetooth-msg').textContent=message;
 document.querySelectorAll('.bt-device-actions button,#bluetooth-discoverable').forEach(b=>b.disabled=true);
 try{const d=await bluetoothRequest(payload);renderBluetooth(d);$('bluetooth-msg').textContent=''}
 catch(e){$('bluetooth-msg').textContent=e.message;refreshBluetooth()}
 finally{document.querySelectorAll('.bt-device-actions button,#bluetooth-discoverable').forEach(b=>b.disabled=false)}
}
$('bluetooth-discoverable').onchange=e=>bluetoothAction({op:'discoverable',enabled:e.target.checked},e.target.checked?'Making AIFPB discoverable…':'Turning discoverability off…');
$('bluetooth-close').onclick=()=>$('bluetoothdlg').close();
let midiRoutesDraft=[];
function renderMidiChannels(channels){
 const root=$('midi-channels');root.replaceChildren();
 for(let n=1;n<=16;n++){
  const label=document.createElement('label'),input=document.createElement('input');input.type='checkbox';input.value=String(n);input.checked=channels.includes(n);
  label.append(input,document.createTextNode('Channel '+n));root.append(label)
 }
}
function fillMidiPortSelect(id,ports,emptyLabel){
 const select=$(id),prior=select.value;select.replaceChildren();
 if(!ports.length){const option=document.createElement('option');option.textContent=emptyLabel;option.value='';select.append(option);select.disabled=true;return}
 select.disabled=false;
 for(const port of ports){const option=document.createElement('option');option.value=port.name;option.textContent=port.name;select.append(option)}
 if(ports.some(port=>port.name===prior))select.value=prior
}
function renderMidiRoutes(){
 const root=$('midi-routes');root.replaceChildren();
 midiRoutesDraft.forEach((route,index)=>{
  const row=document.createElement('div'),label=document.createElement('span'),remove=document.createElement('button');row.className='midi-route-row';
  label.textContent=route.source+' → '+route.target;remove.textContent='Remove';remove.onclick=()=>{midiRoutesDraft.splice(index,1);renderMidiRoutes()};row.append(label,remove);root.append(row)
 });
}
async function openMidiSettings(){
 $('mididlg').showModal();$('midi-msg').textContent='Loading MIDI settings…';$('midi-route-msg').textContent='Loading JACK MIDI ports…';$('save-midi-settings').disabled=true;$('save-midi-routing').disabled=true;
 try{
  const [mr,rr]=await Promise.all([fetch('/midi-settings'),fetch('/midi-routing')]),d=await mr.json(),routing=await rr.json();
  if(!mr.ok)throw Error(d.error||'Could not load MIDI settings');if(!rr.ok)throw Error(routing.error||'Could not load JACK MIDI ports');
  renderMidiChannels(d.channels);fillMidiPortSelect('midi-route-source',routing.sources,'No MIDI controller outputs detected');fillMidiPortSelect('midi-route-target',routing.targets,'No Carla MIDI inputs detected');
  midiRoutesDraft=(routing.routes||[]).map(route=>({source:route.source,target:route.target}));renderMidiRoutes();$('midi-msg').textContent='';$('midi-route-msg').textContent='';$('save-midi-settings').disabled=false;$('save-midi-routing').disabled=false;
 }
 catch(e){$('midi-msg').textContent=e.message}
}
async function saveMidiSettings(){
 const channels=[...document.querySelectorAll('#midi-channels input:checked')].map(x=>Number(x.value));
 const button=$('save-midi-settings');button.disabled=true;$('midi-msg').textContent='Saving MIDI settings…';
 try{
  const r=await fetch('/midi-settings',{method:'POST',headers:{'X-AIFPB':'1','Content-Type':'application/json'},body:JSON.stringify({settings:{channels}})});
  const d=await r.json();if(!r.ok)throw Error(d.error||'Could not save MIDI settings');
  $('midi-msg').textContent=d.message;button.disabled=false;
 }catch(e){$('midi-msg').textContent=e.message;button.disabled=false}
}
$('midi-all').onclick=()=>document.querySelectorAll('#midi-channels input').forEach(x=>x.checked=true);
$('midi-none').onclick=()=>document.querySelectorAll('#midi-channels input').forEach(x=>x.checked=false);
$('midi-close').onclick=()=>$('mididlg').close();$('save-midi-settings').onclick=saveMidiSettings;
$('midi-route-add').onclick=()=>{
 const source=$('midi-route-source').value,target=$('midi-route-target').value;
 if(!source||!target){$('midi-route-msg').textContent='Connect a MIDI controller and add a Carla MIDI plugin first.';return}
 if(midiRoutesDraft.some(route=>route.source===source&&route.target===target)){$('midi-route-msg').textContent='That MIDI route is already listed.';return}
 midiRoutesDraft.push({source,target});renderMidiRoutes();$('midi-route-msg').textContent='';
};
$('save-midi-routing').onclick=async()=>{
 const button=$('save-midi-routing');button.disabled=true;$('midi-route-msg').textContent='Saving MIDI routes…';
 try{const r=await fetch('/midi-routing',{method:'POST',headers:{'X-AIFPB':'1','Content-Type':'application/json'},body:JSON.stringify({settings:{routes:midiRoutesDraft}})}),d=await r.json();if(!r.ok)throw Error(d.error||'Could not save MIDI routes');midiRoutesDraft=(d.routes||[]).map(route=>({source:route.source,target:route.target}));renderMidiRoutes();$('midi-route-msg').textContent=d.message}
 catch(e){$('midi-route-msg').textContent=e.message}
 finally{button.disabled=false}
};
function syncDisplaySize(){
 const automatic=$('display-size-mode').value==='auto';$('display-rows').disabled=$('display-cols').disabled=automatic;
}
async function openDisplaySettings(){
 $('displaydlg').showModal();$('display-msg').textContent='Loading display settings…';$('save-display-settings').disabled=true;
 try{
  const r=await fetch('/display-settings'),d=await r.json();if(!r.ok)throw Error(d.error||'Could not load display settings');
  $('display-enabled').checked=d.enabled;$('display-size-mode').value=d.rows&&d.cols?'custom':'auto';
  $('display-rows').value=d.rows||30;$('display-cols').value=d.cols||100;syncDisplaySize();
  $('display-msg').textContent='';$('save-display-settings').disabled=false;
 }catch(e){$('display-msg').textContent=e.message}
}
async function saveDisplaySettings(){
 const automatic=$('display-size-mode').value==='auto';
 const settings={enabled:$('display-enabled').checked,rows:automatic?0:Number($('display-rows').value),cols:automatic?0:Number($('display-cols').value)};
 const button=$('save-display-settings');button.disabled=true;$('display-msg').textContent='Saving display settings…';
 try{
  const r=await fetch('/display-settings',{method:'POST',headers:{'X-AIFPB':'1','Content-Type':'application/json'},body:JSON.stringify({settings})});
  const d=await r.json();if(!r.ok)throw Error(d.error||'Could not save display settings');
  $('display-msg').textContent=d.message;
 }catch(e){$('display-msg').textContent=e.message}
 finally{button.disabled=false}
}
$('display-size-mode').onchange=syncDisplaySize;
$('display-close').onclick=()=>$('displaydlg').close();$('save-display-settings').onclick=saveDisplaySettings;
function switcher(key,value){post({op:'switch',n:data.live.n,stamp:data.live.stamp,key,value})}
$('save-live').onclick=()=>{const n=data?.live?.n;if(n)post({op:'save',n,before:data.bank[n],preset:data.live.preset})};
async function refresh(){
 const t=++tick;
 try{const r=await fetch('/status');const d=await r.json();if(t===tick&&!busy)show(d)}
 catch{$('conn').textContent='OFFLINE'}
}
let queuedPreset=null;
async function post(x){
 if(busy){if(x.op==='select')queuedPreset=x;return false}
 busy=true;++tick;$('hint').textContent='';const applyingTimer=setTimeout(()=>{if(busy)$('hint').textContent='Applying…'},140);
 try{
 if(x.op==='save'){await flushPedalPreview();await flushBoardPreview()}
 const r=await fetch('/apply',{method:'POST',headers:{'X-AIFPB':'1','Content-Type':'application/json'},body:JSON.stringify(x)});
 const d=await r.json();if(!r.ok)throw Error(d.error||'Communication error');
 if(x.op==='save'){pedalPreviewOriginal.clear();boardPreviewTouched=false}
 show(d);$('hint').textContent='';if(x.op==='save')back();if(x.op==='select')side.classList.remove('open');return true
 }catch(e){$('hint').textContent=e.message;return false}
 finally{clearTimeout(applyingTimer);busy=false;const pending=queuedPreset;queuedPreset=null;if(pending)post(pending);else refresh()}
}
$('edit').onclick=beginEdit;
async function loadFxChoices(){
 const select=$('fxavailable');select.replaceChildren();$('register-fx').disabled=true;$('addmsg').textContent='Loading installed LV2 plugins…';
 try{
  const r=await fetch('/fx-available'),d=await r.json();if(!r.ok)throw Error(d.error||'Could not load FX list');
  const choices=(d.plugins||[]).filter(p=>!p.loaded);
  if(!choices.length){select.add(new Option('No additional compatible FX plugins found',''));$('addmsg').textContent='Install an LV2 plugin on the Pi first.';return}
  for(const p of choices)select.add(new Option(`${p.name} (${p.inputs}→${p.outputs})`,p.name));
  $('register-fx').disabled=false;$('addmsg').textContent='';
 }catch(e){$('addmsg').textContent=e.message}
}
async function uploadAsset(kind,file){
 if(!file)return;
 if(file.size>1024*1024*1024){$('addmsg').textContent='The file exceeds the 1 GiB upload limit.';return}
 $('addmsg').textContent='Uploading '+file.name+'…';
 try{
  const r=await fetch('/upload/'+kind+'/'+encodeURIComponent(file.name),{method:'PUT',headers:{'X-AIFPB':'1'},body:file});
  const d=await r.json();if(!r.ok)throw Error(d.error||'Upload failed');
  assets=null;assetsPromise=null;$('addmsg').textContent='Uploaded '+d.name+'. Open the preset editor to select it.';
 }catch(e){$('addmsg').textContent=e.message}
}
$('addclose').onclick=()=>$('adddlg').close();
$('choose-nam').onclick=()=>$('namupload').click();$('choose-ir').onclick=()=>$('irupload').click();
$('namupload').onchange=e=>{uploadAsset('model',e.target.files[0]);e.target.value=''};
$('irupload').onchange=e=>{uploadAsset('cab',e.target.files[0]);e.target.value=''};
$('register-fx').onclick=async()=>{
 const name=$('fxavailable').value;if(!name)return;
 $('register-fx').disabled=true;$('addmsg').textContent='Adding FX and restarting Carla…';
 try{
  const r=await fetch('/fx-add',{method:'POST',headers:{'X-AIFPB':'1','Content-Type':'application/json'},body:JSON.stringify({name})});
  const d=await r.json();if(!r.ok)throw Error(d.error||'Could not add FX');
  $('addmsg').textContent='Added '+d.added.name+'. Carla has restarted.';await loadFxChoices();refresh();
 }catch(e){$('addmsg').textContent=e.message;$('register-fx').disabled=false}
};
async function beginEdit(showEditor=true){
 try{await loadAssets()}catch{alert('Could not load the file list');return}
 if(!data?.live)return;
 snapshot=data.bank;draft=null;editorBaseline='';$('num').value=String(data.live.n);
 const original=$('original');original.replaceChildren();
 for(const [n,p] of Object.entries(snapshot)){
  const changed=+n===data.live.n&&JSON.stringify(data.live.preset)!==JSON.stringify(p);
  original.add(new Option(n+' · '+p.name+(changed?' *':''),n))
 }
 lastCopySource=String(data.live.n);original.value=lastCopySource;
 loadDraft(lastCopySource,snapshot[lastCopySource],showEditor);
 original.onchange=()=>{
  const source=original.value;
  if(editorDirty()&&!confirm('Discard unsaved changes and load the selected preset?')){original.value=lastCopySource;return}
  compareBypassKey=null;restoreBoardPreview();restorePedalPreview();
  const target=$('num').value||String(data.live.n),sourcePreset=snapshot[source];
  loadDraft(target,sourcePreset,showEditor);lastCopySource=source
 };
 return true
}
function editorFingerprint(){return JSON.stringify({preset:{...draft,name:$('name').value}})}
function editorDirty(){return !!draft&&editorFingerprint()!==editorBaseline}
function loadDraft(n,item,showEditor=true){
 draft=JSON.parse(JSON.stringify(item));
 $('num').value=n;$('name').value=draft.name;channels(draft,true);
 for(const key of ['model','ir','revIR']){
 const sel=$(key),base=data.project?.[key];sel.replaceChildren();
 if(!draft[key])sel.add(new Option(defaultAssetLabel(key),''));
 for(const [path,name] of assetEntries(key,draft[key]))if(draft[key]||base?.path!==path)sel.add(new Option(name,path));
 if(draft[key]&&!assets[key][draft[key]])sel.add(new Option('Missing: '+draft[key],draft[key]));
 sel.value=draft[key]||'';sel.onchange=()=>{draft[key]=sel.value;rack(draft,true);if(key==='model'||key==='ir')scheduleBoardPreview()};
 }
 $('namfolder').replaceChildren('NAM',folders($('model')));
 draft.fx??={wah:'ZynAlienWah',reverb:'TooB Convolution Reverb (Stereo)'};
 draft.fx.cab??='TooB Cab IR';
 for(const [key,id] of [['wah','fx1'],['cab','fx2'],['reverb','fx3']]){
 const sel=$(id);sel.replaceChildren();
 const choices={...data.plugins};if(key!=='reverb')choices['TooB Cab IR']=[['In'],['Out']];
 for(const [n,[a,b]] of Object.entries(choices))sel.add(new Option(n+' ('+a.length+'→'+b.length+')',n));
 if(!Object.prototype.hasOwnProperty.call(choices,draft.fx[key]))sel.add(new Option('Not loaded · '+draft.fx[key],draft.fx[key]));
 sel.value=draft.fx[key];sel.onchange=()=>{draft.fx[key]=sel.value;rack(draft,true);scheduleBoardPreview()}
 }
 $('play').hidden=showEditor;$('editor').hidden=!showEditor;rack(draft,true);editorBaseline=editorFingerprint();if(showEditor)scheduleBoardPreview()
}
 $('pedal').onclose=()=>{const restore=compareBypassKey!==null;compareBypassKey=null;if(restore)scheduleBoardPreview();const editing=!$('editor').hidden;const p=editing?draft:data?.live?.preset;if(p)rack(p,editing)};
function queuePedalPreview(item){
 pedalPreviewQueue=pedalPreviewQueue.catch(()=>{}).then(async()=>{
  await flushBoardPreview();
  const r=await fetch('/preview-pedal',{method:'POST',headers:{'X-AIFPB':'1','Content-Type':'application/json'},body:JSON.stringify(item)});
  const d=await r.json();if(!r.ok)throw Error(d.error||'Communication error');
 }).catch(e=>{$('hint').textContent='Pedal preview failed: '+e.message});
}
function queueBoardPreview(item){
 boardPreviewQueue=boardPreviewQueue.catch(()=>{}).then(async()=>{
  const r=await fetch('/preview-board',{method:'POST',headers:{'X-AIFPB':'1','Content-Type':'application/json'},body:JSON.stringify(item)});
  const d=await r.json();if(!r.ok)throw Error(d.error||'Communication error');
 }).catch(e=>{$('hint').textContent='Pedal state preview failed: '+e.message});
}
function flushBoardPreview(){
 clearTimeout(boardPreviewTimer);boardPreviewTimer=null;
 const item=boardPreviewPending;boardPreviewPending=null;
 if(item)queueBoardPreview(item);
 return boardPreviewQueue;
}
function scheduleBoardPreview(){
 const active=data?.live;if(!active||!draft)return;
 boardPreviewTouched=true;
 const enabled={...draft.enabled};if(compareBypassKey)enabled[compareBypassKey]=false;
 boardPreviewPending={n:active.n,stamp:active.stamp,enabled,fx:{...draft.fx},model:draft.model||'',ir:draft.ir||'',revIR:draft.revIR||'',order:[...draft.order],loops:JSON.parse(JSON.stringify(draft.loops))};
 clearTimeout(boardPreviewTimer);boardPreviewTimer=setTimeout(()=>flushBoardPreview(),35)
}
function restoreBoardPreview(){
 clearTimeout(boardPreviewTimer);boardPreviewTimer=null;boardPreviewPending=null;
 const active=data?.live;if(!boardPreviewTouched||!active)return;
 boardPreviewTouched=false;
 queueBoardPreview({n:active.n,stamp:active.stamp,enabled:{...active.preset.enabled},fx:{...active.preset.fx},model:active.preset.model||'',ir:active.preset.ir||'',revIR:active.preset.revIR||'',order:[...active.preset.order],loops:JSON.parse(JSON.stringify(active.preset.loops))})
}
function flushPedalPreview(){
 clearTimeout(pedalPreviewTimer);pedalPreviewTimer=null;
 const items=[...pedalPreviewPending.values()];pedalPreviewPending.clear();
 for(const item of items)queuePedalPreview(item);
 return pedalPreviewQueue;
}
function schedulePedalPreview(plugin,key,value,base){
 const active=data?.live;if(!active)return;
 const fx={wah:'ZynAlienWah',cab:'TooB Cab IR',reverb:'TooB Convolution Reverb (Stereo)',nam:'TooB Neural Amp Modeler',...(active.preset.fx||{}),...(draft?.fx||{})};
 if(!Object.values(fx).includes(plugin))return;
 const id=plugin+'\0'+key;
 if(!pedalPreviewOriginal.has(id))pedalPreviewOriginal.set(id,{n:active.n,stamp:active.stamp,plugin,key,value:active.preset.knobs?.[plugin]?.[key]??base});
 pedalPreviewPending.set(id,{n:active.n,stamp:active.stamp,plugin,key,value});
 clearTimeout(pedalPreviewTimer);
 pedalPreviewTimer=setTimeout(()=>{flushPedalPreview()},35)
}
function restorePedalPreview(){
 clearTimeout(pedalPreviewTimer);pedalPreviewTimer=null;pedalPreviewPending.clear();
 const items=[...pedalPreviewOriginal.values()];pedalPreviewOriginal.clear();
 pedalPreviewQueue=pedalPreviewQueue.catch(()=>{}).then(async()=>{
  await boardPreviewQueue;
  for(const item of items){
   const r=await fetch('/preview-pedal',{method:'POST',headers:{'X-AIFPB':'1','Content-Type':'application/json'},body:JSON.stringify(item)});
   const d=await r.json();if(!r.ok)throw Error(d.error||'Communication error');
  }
 }).catch(e=>{$('hint').textContent='Could not restore pedal settings: '+e.message});
}
function scheduleLoopPreview(k,cfg){
 clearTimeout(loopPreviewTimer);
 const value={[k]:{mix:cfg.mix,return_invert:cfg.return_invert}};
 loopPreviewTimer=setTimeout(()=>{
  loopPreviewQueue=loopPreviewQueue.catch(()=>{}).then(async()=>{
   const r=await fetch('/preview-loop',{method:'POST',headers:{'X-AIFPB':'1','Content-Type':'application/json'},body:JSON.stringify({loops:value})});
   const d=await r.json();if(!r.ok)throw Error(d.error||'Communication error');
  }).catch(e=>{$('hint').textContent='Loop preview failed: '+e.message});
 },45)
}
function restoreLoopPreview(){
 clearTimeout(loopPreviewTimer);
 const loops=data?.live?.preset?.loops;if(!loops)return;
 loopPreviewQueue=loopPreviewQueue.catch(()=>{}).then(async()=>{
  const r=await fetch('/preview-loop',{method:'POST',headers:{'X-AIFPB':'1','Content-Type':'application/json'},body:JSON.stringify({loops})});
  const d=await r.json();if(!r.ok)throw Error(d.error||'Communication error');
 }).catch(e=>{$('hint').textContent='Could not restore loop preview: '+e.message});
}
function back(){compareBypassKey=null;restoreLoopPreview();restoreBoardPreview();restorePedalPreview();standalonePedal=false;draft=null;schedule();$('play').hidden=false;$('editor').hidden=true}
function saveDraft(direct=false){
 const n=direct?Number(data?.live?.n):+$('num').value;
 if(draft){draft.order=draft.order.filter(k=>k!=='unconfigured');delete draft.enabled.unconfigured}
 if(!draft||!Number.isInteger(n)||n<1||n>128||(!direct&&!$('name').value.trim()))return alert('Preset number must be 1–128 and a name is required');
 if(!direct&&snapshot[n]&&!confirm('#'+n+' '+snapshot[n].name+'  will be overwritten. Apply this preset?'))return;
 if(!direct){draft.name=$('name').value.trim();Object.assign(draft,{model:$('model').value,ir:$('ir').value,revIR:$('revIR').value})}
 return post({op:'save',n,before:snapshot[n]||null,preset:draft});
}
$('cancel').onclick=$('cancel-top').onclick=back;
$('save').onclick=$('save-top').onclick=()=>saveDraft(false);
$('pedal-done').onclick=()=>$('pedal').close();
$('pedal-back').onclick=()=>{back();$('pedal').close()};
$('pedal-save').onclick=async()=>{if(await saveDraft(true))$('pedal').close()};
$('pedal').addEventListener('cancel',e=>{if(standalonePedal){e.preventDefault();back();$('pedal').close()}});
function start(){events?.close();if(document.hidden)return;events=new EventSource('/events');events.onmessage=refresh;events.onerror=()=>{$('conn').textContent='Reconnecting'};loadAssets().catch(()=>{});refresh()}
window.onpageshow=start;window.onpagehide=()=>events?.close();document.onvisibilitychange=start;
</script></html>
'''
if __name__=='__main__':
    mode=sys.argv[1] if len(sys.argv)>1 else 'web'
    if mode=='list':listing()
    elif mode=='ranges':print(json.dumps(lv_ranges()))
    elif mode=='init':init()
    elif mode=='engine':supervise()
    elif mode=='boot':boot()
    elif mode=='midi':midi()
    elif mode=='preset':action(dict(n=int(sys.argv[2]),op='select'))
    elif mode=='loop':
        l=read(live)
        k=sys.argv[2] if len(sys.argv)>2 else 'status'
        value=l['preset']['enabled']['loop1']
        if k!='status':
            value={'on':True,'off':False,'toggle':not value}[k]
            action(dict(op='switch',key='loop1',value=value,n=l['n'],stamp=l['stamp']))
        print('LOOP1 CH3 '+('ON' if value else 'OFF'))
    else:
        Thread(target=carla_monitor,daemon=True,name='aifpb-carla-monitor').start()
        if os.getenv('LISTEN_PID')==str(os.getpid()) and os.getenv('LISTEN_FDS')=='1':
            server=ThreadingHTTPServer(('',80),Handler,bind_and_activate=False)
            server.socket.close()
            server.socket=socket.socket(fileno=3)
        else:server=ThreadingHTTPServer(('',8080),Handler)
        server.serve_forever()
