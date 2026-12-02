"""
Check how loud speech arrives at the laptop microphone used by the *_laptop_mic episode scripts.

Talk normally (from where the children will sit) while it runs. Each line is 0.25 s of audio;
nothing is recorded or saved.

    python utils/mic_check.py          # the microphone the episodes use (LAPTOP_MIC_NAME / LAPTOP_MIC_INDEX in conf/.env)
    python utils/mic_check.py 2        # a specific microphone number
    python utils/mic_check.py list     # show the microphones
"""

import array
import math
import os
import sys
from pathlib import Path

import pyaudio
from dotenv import load_dotenv

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from laptop_mic import describe_laptop_mic, list_input_devices, resolve_laptop_mic_index  # noqa: E402

SECONDS = 10
RATE = int(os.environ.get("LAPTOP_MIC_SAMPLE_RATE", "16000"))  # same as the *_laptop_mic episode scripts
CHUNK = RATE // 4


def rms(data: bytes) -> int:
    samples = array.array("h", data)
    return int(math.sqrt(sum(s * s for s in samples) / max(1, len(samples))))


def main() -> None:
    load_dotenv(Path(__file__).resolve().parent.parent / "conf" / ".env")
    global RATE, CHUNK
    RATE = int(os.environ.get("LAPTOP_MIC_SAMPLE_RATE", "16000")); CHUNK = RATE // 4
    arg = sys.argv[1] if len(sys.argv) > 1 else ""
    if arg == "list":
        for i, name in list_input_devices():
            print("{:3}: {}".format(i, name))
        return

    index = int(arg) if arg else resolve_laptop_mic_index()
    print("Microphone {}".format(describe_laptop_mic(index)))
    p = pyaudio.PyAudio()
    print("Talk normally for {} seconds. Speech should reach roughly 500 or more;".format(SECONDS))
    print("if it stays below ~200, the voice is too quiet for speech recognition.\n")

    stream = p.open(format=pyaudio.paInt16, channels=1, rate=RATE, input=True,
                    input_device_index=index, frames_per_buffer=CHUNK)
    peak = 0
    for _ in range(SECONDS * 4):
        level = rms(stream.read(CHUNK, exception_on_overflow=False))
        peak = max(peak, level)
        print("{:6} {}".format(level, "#" * min(60, level // 50)))
    stream.close()
    p.terminate()
    verdict = "fine" if peak >= 500 else "too quiet: move the microphone closer or pick another one"
    print("\nLoudest moment: {} ({})".format(peak, verdict))


if __name__ == "__main__":
    main()
