"""One private render in a temporary working directory. Optional Riv GO direction."""
import json
import math
import subprocess as sp
from pathlib import Path

ROOT = Path(__file__).resolve().parent
# Restrict probe and decode to uploaded, self-contained containers.
FORMATS = 'mov,matroska,webm,wav,mp3,flac,ogg,aac,mp4,m4a,3gp,3g2,mj2'
SOURCE = ['-protocol_whitelist','file,pipe','-format_whitelist',FORMATS,'-i','source']
FF = ['ffmpeg','-nostdin','-v','error','-y','-threads','3','-filter_threads','3']

def probe(path):
    return json.loads(sp.check_output(['ffprobe','-v','error','-protocol_whitelist','file,pipe',
        '-format_whitelist',FORMATS,'-show_entries','format=duration:stream=codec_type,width,height,codec_name',
        '-of','json',path],timeout=25))

def transcribe():
    from faster_whisper import WhisperModel
    sp.run(FF+SOURCE+['-vn','-ar','16000','-ac','1','speech.wav'],check=True,timeout=100)
    model=WhisperModel('mobiuslabsgmbh/faster-whisper-large-v3-turbo',device='cuda',
                        compute_type='float16',local_files_only=True,cpu_threads=3)
    segments,_=model.transcribe('speech.wav',word_timestamps=True,beam_size=3,vad_filter=True)
    lines=[]
    for seg in segments:
        group=[]
        for word in seg.words or []:
            group.append(word)
            if len(group)>=6 or word.end-group[0].start>=2.6 or word==seg.words[-1]:
                text=''.join(w.word for w in group).strip()
                if text:
                    lines.append(dict(start=group[0].start,end=word.end,text=text))
                group=[]
    if not lines:
        raise ValueError('No speech detected')
    return lines

def main():
    spec=json.loads(Path('spec.json').read_text())
    riv = spec.get('riv')
    if riv == 'narrate':
        from riv import narration, PrivacyBlocked, VoiceUnavailable
        print('Generating HeyGen Free narration', flush=True)
        try:
            lines = narration(spec['style'], Path('source'))
        except PrivacyBlocked:
            raise SystemExit(41)
        except VoiceUnavailable:
            raise SystemExit(42)
        spec['plan'] = None
    info=probe('source')
    duration=float(info['format']['duration'])
    if not .3<=duration<=300:
        raise ValueError('Recording must be between 0.3 and 300 seconds')
    w,h={'9:16':(1080,1920),'16:9':(1920,1080),'1:1':(1080,1080)}[spec['format']]
    th=spec['style'] in ('th1','th2','th3')
    video=next((s for s in info['streams'] if s['codec_type']=='video'),None)
    if th and (not video or video['width']*video['height']>4096*2160):
        raise ValueError('Use a video up to 4K for talking head')
    if not any(s['codec_type']=='audio' for s in info['streams']):
        raise ValueError('Audio required')
    if riv == 'narrate':
        pass
    elif spec.get('auto'):
        print('Transcribing speech on GPU',flush=True)
        lines=transcribe()
        if riv == 'choose' and th:
            from riv import choose
            spec['style']=choose(lines, spec.get('direction',''))
        spec['plan']=None
    else:
        lines=spec['lines']
        if not 1<=len(lines)<=24 or any(not isinstance(l['text'],str) or not 0<len(l['text'])<=100
            or not 0<=l['start']<duration or (i and l['start']<=lines[i-1]['start']) for i,l in enumerate(lines)):
            raise ValueError('Invalid cues')
    count=math.ceil(duration*30)
    Path('timeline.json').write_text(json.dumps({**spec,'lines':lines,'count':count,'width':w,'height':h}))
    print('Compositing and encoding H.264 on RTX 5050',flush=True)
    decoder=None
    try:
        if th:
            vf=f'fps=30,scale={w}:{h}:force_original_aspect_ratio=increase,crop={w}:{h},setsar=1,tpad=stop_mode=clone:stop_duration=300'
            decoder=sp.Popen(FF+SOURCE+['-an','-vf',vf,'-frames:v',str(count),'-threads','2','-pix_fmt','rgba','-f','rawvideo','-'],stdout=sp.PIPE)
        frames=sp.Popen([str(Path.home()/'node22/bin/node'),str(ROOT/'frames.cjs')],
            stdin=decoder.stdout if decoder else sp.DEVNULL,stdout=sp.PIPE)
        if decoder: decoder.stdout.close()
        try:
            sp.run(FF+['-f','rawvideo','-pixel_format','rgba','-video_size',f'{w}x{h}','-framerate','30','-i','pipe:0']+
                   SOURCE+['-map','0:v','-map','1:a:0','-c:v','h264_nvenc','-preset','p4','-cq','19','-b:v','5M',
                   '-maxrate','9M','-bufsize','12M','-pix_fmt','yuv420p','-c:a','aac','-b:a','160k','-af','loudnorm=I=-16:TP=-1.5:LRA=11',
                   '-ar','48000','-t',str(duration),'-movflags','+faststart','export.mp4'],stdin=frames.stdout,check=True)
            if frames.wait() or (decoder and decoder.wait()):
                raise RuntimeError('Frame pipeline failed')
        finally:
            if frames.poll() is None: frames.kill();frames.wait()
    finally:
        if decoder and decoder.poll() is None: decoder.kill();decoder.wait()
    result=probe('export.mp4')
    if abs(float(result['format']['duration'])-duration)>.2 or {s['codec_name'] for s in result['streams']}!={'h264','aac'}:
        raise RuntimeError('Incomplete render')
    print('Export verified',flush=True)

if __name__=='__main__':
    main()
