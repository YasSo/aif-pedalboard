import os, subprocess as sp, sys, time
from pathlib import Path
os.environ['JACK_NO_START_SERVER']='1'
def output(*args):
    return sp.run(args,stdout=sp.PIPE,stderr=sp.DEVNULL,text=True,timeout=4).stdout
def wait_for(check, name):
    for _ in range(100):
        if check(): return
        time.sleep(.3)
    sys.exit('Timeout: '+name)
def ports():
    return set(output('jack_lsp').splitlines())
def links():
    found=set()
    current=''
    for line in output('jack_lsp','-c').splitlines():
        if line.startswith((' ','\t')):
            found.add((current,line.strip()))
        else:
            current=line.strip()
    return found
def connect(pairs):
    for a,b in pairs:
        if (a,b) not in links():
            sp.run(['jack_connect',a,b],timeout=4,check=True)
    wait_for(lambda: set(pairs)<=links(),'JACK links')
mode=sys.argv[1]
if mode=='card':
    card_id=os.environ.get('AIFPB_ALSA_CARD_ID','K6')
    card=Path('/proc/asound')/card_id
    wait_for(lambda: (card/'pcm0p').exists() and (card/'pcm0c').exists(),'configured audio interface')
elif mode=='jack':
    wait_for(lambda: {'system:capture_1','system:playback_1'}<=ports(),'JACK')
elif mode=='route':
    wah='ZynAlienWah:'
    nam='TooB Neural Amp Modeler:'
    cab='TooB Cab IR:'
    rev='TooB Convolution Reverb (Stereo):'
    send='system:playback_3'
    pairs=[('system:capture_1',wah+'input_1'),
           (wah+'output_1',nam+'In'),(nam+'Out',cab+'In'),
           (cab+'Out',rev+'InL'),(cab+'Out',rev+'InR'),
           (rev+'OutL','system:playback_1'),(rev+'OutR','system:playback_2'),
           (wah+'output_1',send)]
    wait_for(lambda: {p for pair in pairs for p in pair}<=ports(),'Carla ports')
    time.sleep(2)

    # 外部ループの戻りを解除
    if ('system:capture_3',nam+'In') in links():
        sp.run(['jack_disconnect',
                'system:capture_3',nam+'In'],
               timeout=4,check=True)

    existing=links()
    for a,b in pairs:
        if b.startswith('system:playback_') and b!=send: continue
        unexpected=[x for y,x in existing if y==b and x!=a]
        if unexpected: sys.exit('Unexpected connection: '+b+' <- '+str(unexpected))
    connect(pairs)
    time.sleep(1)
    if ('system:capture_3',nam+'In') in links():
        sp.run(['jack_disconnect',
                'system:capture_3',nam+'In'],
               timeout=4,check=True)
    sp.run([sys.executable,str(Path(__file__).with_name('board.py')),'loop','off'],
           timeout=5,check=True)
    print('CH3 LOOP OFF, stereo outputs connected')
elif mode=='bridge':
    sink='bluetooth_jack_sink'
    def visible():
        return any(row.split()[1:2]==[sink] for row in output('pactl','list','short','sinks').splitlines())
    wait_for(lambda: bool(output('pactl','info')),'PipeWire Pulse')
    if visible(): sys.exit('Existing BluetoothBridge: quit manual pw-cli first')
    p=sp.Popen(['pw-cli'],stdin=sp.PIPE,text=True,stdout=sp.DEVNULL)
    try:
        p.stdin.write('load-module libpipewire-module-jack-tunnel { jack.client-name = BluetoothBridge jack.connect = true tunnel.mode = sink audio.channels = 2 audio.position = [ FL FR ] sink.props = { node.name = bluetooth_jack_sink node.description = Bluetooth-JACK } }\n')
        p.stdin.flush()
        wait_for(visible,sink)
        sp.run(['pactl','set-sink-volume',sink,'80%'],check=True)
        sp.run(['pactl','set-default-sink',sink],check=True)
        connect([('BluetoothBridge:playback_FL','system:playback_1'),('BluetoothBridge:playback_FR','system:playback_2')])
        print('BluetoothBridge ready',flush=True)
        while p.poll() is None and visible(): time.sleep(10)
        sys.exit('BluetoothBridge stopped')
    finally:
        if p.poll() is None: p.terminate()
