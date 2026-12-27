"""One passage read aloud, in a process of its own (voice.py): ``speaks.py <voice> <file>``, with the text on stdin. The file grows as an MP3 while it speaks."""
from pathlib import Path
import sys

import ptts
import soundfile

voice, path = sys.argv[1:]
home = Path(sys.prefix).parent
ptts.set_num_threads(4)
phonon = ptts.TTS(str(home / "model"), lang="en", quant="q8")
phonon.add_voice(voice, str(home / "voices" / f"{voice}.safetensors"))
with soundfile.SoundFile(path, "w", phonon.sample_rate, 1, format="MP3", bitrate_mode="CONSTANT", compression_level=0.5) as sound, phonon.stream(sys.stdin.read(), voice=voice) as speech:
    for piece in speech:
        sound.write(piece)
        sound.flush()
