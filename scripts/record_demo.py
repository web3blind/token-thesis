"""Opt-in actual CLI screencast on a separate local X display; never captures the user's browser."""
import json
import os
from pathlib import Path
import subprocess
import time

ROOT=Path(__file__).resolve().parents[1]


def main():
    state=ROOT/'state';state.mkdir(exist_ok=True)
    out=ROOT/'submission';out.mkdir(exist_ok=True)
    for name in ['demo.ready','demo.start','demo-error.txt']:(state/name).unlink(missing_ok=True)
    display=next(':'+str(n) for n in range(184,200) if not Path('/tmp/.X11-unix/X'+str(n)).exists())
    owned=[]
    try:
        xv=subprocess.Popen(['Xvfb',display,'-screen','0','1280x720x24','-nolisten','tcp'],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL);owned.append(xv)
        until=time.monotonic()+10
        while not Path('/tmp/.X11-unix/X'+display[1:]).exists():
            if time.monotonic()>until:raise RuntimeError('X display did not start.')
            time.sleep(.1)
        env=os.environ.copy();env['DISPLAY']=display
        with (state/'demo-gui.log').open('w') as gui_log,(state/'demo-video.log').open('w') as video_log:
            gui=subprocess.Popen([str(ROOT/'.venv/bin/python'),'scripts/demo_session.py'],cwd=ROOT,env=env,stdout=gui_log,stderr=gui_log);owned.append(gui)
            until=time.monotonic()+15
            while not (state/'demo.ready').exists():
                if gui.poll() is not None or time.monotonic()>until:raise RuntimeError('Demo GUI failed to start. See private state log.')
                time.sleep(.1)
            video=subprocess.Popen(['ffmpeg','-hide_banner','-loglevel','warning','-y','-f','x11grab','-draw_mouse','0','-framerate','15','-video_size','1280x720','-i',display,'-c:v','libx264','-preset','veryfast','-crf','20','-pix_fmt','yuv420p','-threads','1','-movflags','+faststart',str(out/'token-thesis-demo.mp4')],stdin=subprocess.PIPE,stdout=subprocess.DEVNULL,stderr=video_log,text=True);owned.append(video)
            time.sleep(1);(state/'demo.start').write_text('recording')
            gui.wait(timeout=180)
            video.stdin.write('q\n');video.stdin.flush();video.wait(timeout=15)
            if gui.returncode or video.returncode or (state/'demo-error.txt').exists():raise RuntimeError('Actual demo failed; no replacement results generated. See private state logs.')
        probe=json.loads(subprocess.check_output(['ffprobe','-v','error','-show_entries','format=duration,size','-show_entries','stream=codec_name,width,height','-of','json',str(out/'token-thesis-demo.mp4')],text=True))
        if float(probe['format']['duration'])>180:raise RuntimeError('Video exceeds competition limit.')
        print(json.dumps(probe,indent=2))
    finally:
        for p in reversed(owned):
            if p.poll() is None:
                p.terminate()
                try:p.wait(timeout=5)
                except subprocess.TimeoutExpired:p.kill();p.wait()


if __name__=='__main__':main()
