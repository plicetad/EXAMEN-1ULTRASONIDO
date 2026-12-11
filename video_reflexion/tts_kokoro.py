import sys, soundfile as sf
from kokoro_onnx import Kokoro
K=Kokoro("kokoro.onnx","voices.bin")
print([v for v in K.get_voices() if v[:2] in("em","ef")])
T="Cuando le pisas la cola al perro, no te enojes por su reacción. Piensa antes de intencionalmente molestar a los demás."
for v in ("em_alex","em_santa"):
    s,sr=K.create(T,voice=v,speed=0.88,lang="es")
    sf.write(f"{v}.wav",s,sr); print(v,len(s)/sr,sr)
