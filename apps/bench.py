"""Create an offline H.264 benchmark fixture. It contains test patterns only."""
import re,struct,subprocess,sys
from pathlib import Path
cmd=['ffmpeg','-loglevel','error','-f','lavfi','-i','testsrc2=size=1280x720:rate=25','-t','12','-an',
     '-c:v','libx264','-threads','4','-preset','veryfast','-b:v','1700k','-bf','0','-g','50',
     '-x264-params','aud=1','-f','h264','-']
raw=subprocess.check_output(cmd)
idx=[m.start() for m in re.finditer(b'\x00\x00\x00\x01\x09',raw)]+[len(raw)]
assert len(idx)==301
with Path(sys.argv[1]).open('xb') as f:
    for a,b in zip(idx,idx[1:]):f.write(struct.pack('<I',b-a)+raw[a:b])
