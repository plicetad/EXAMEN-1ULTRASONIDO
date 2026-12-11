#!/usr/bin/env bash
# Pipeline: recorte + cierre con voz en off. Requiere ffmpeg/ffprobe y voz_raw.wav (ver tts_kokoro.py)
set -euo pipefail
cd "$(dirname "$0")"
SRC=clip_original.mp4
CUT=24.35        # fin de los gritos (24.0 s) + ~0.35 s de silencio; la voz en off cortada empieza en 25.65 s
LEAD=0.40        # respiro antes de la voz
TAIL=1.00        # respiro final pedido
SLOW_SRC=2.0     # segundos finales del clip que se ralentizan
SLOW_X=2.0       # factor de ralentización

# 1) voz: tono cálido (realce graves, leve recorte de agudos), normalizada
ffmpeg -y -v error -i voz_raw.wav -af "highpass=f=70,equalizer=f=180:t=q:w=1:g=2.5,lowpass=f=9000,loudnorm=I=-16:TP=-1.5:LRA=7,aresample=48000,aformat=channel_layouts=stereo" voz.wav
VD=$(ffprobe -v error -show_entries format=duration -of csv=p=0 voz.wav)
CLOSE=$(python3 -c "print(round($LEAD+$VD+$TAIL,3))")
SLOWD=$(python3 -c "print($SLOW_SRC*$SLOW_X)")
FREEZE=$(python3 -c "print(round($CLOSE-$SLOWD,3))")
echo "voz=$VD  cierre=$CLOSE  (slow=$SLOWD + freeze/zoom=$FREEZE)"

# 2) escena1+2+3 recortada (el clip ya trae las 3 escenas continuas), normalizada
ffmpeg -y -v error -i $SRC -t $CUT \
  -vf "scale=1280:720:force_original_aspect_ratio=decrease,pad=1280:720:(ow-iw)/2:(oh-ih)/2,fps=24,format=yuv420p,setsar=1" \
  -af "afade=t=out:st=$(python3 -c "print($CUT-0.12)"):d=0.12,loudnorm=I=-16:TP=-1.5:LRA=7,aresample=48000,aformat=channel_layouts=stereo" \
  -c:v libx264 -crf 18 -preset medium -c:a aac -b:a 192k -ar 48000 -video_track_timescale 24000 escenas_1_2_3_recortada.mp4

# 3) cierre visual: últimos 2 s en cámara lenta (interpolada) + último fotograma congelado con zoom/paneo lento
ffmpeg -y -v error -ss $(python3 -c "print($CUT-$SLOW_SRC)") -t $SLOW_SRC -i $SRC -an \
  -vf "scale=1280:720,fps=24,setpts=${SLOW_X}*PTS,minterpolate=fps=24:mi_mode=mci:mc_mode=aobmc:vsbmc=1,format=yuv420p,setsar=1" -c:v libx264 -crf 18 slow.mp4
ffmpeg -y -v error -sseof -0.1 -i slow.mp4 -frames:v 1 -update 1 last.png
N=$(python3 -c "print(int(round($FREEZE*24)))")
ffmpeg -y -v error -loop 1 -i last.png -vf "scale=2560:1440,zoompan=z='1+0.00045*on':x='iw/2-(iw/zoom/2)+on*0.35':y='ih/2-(ih/zoom/2)':d=$N:s=1280x720:fps=24,format=yuv420p,setsar=1" -frames:v $N -c:v libx264 -crf 18 freeze.mp4
printf "file 'slow.mp4'\nfile 'freeze.mp4'\n" > l.txt
ffmpeg -y -v error -f concat -i l.txt -i voz.wav -filter_complex "[1:a]adelay=$(python3 -c "print(int($LEAD*1000))"):all=1,apad=whole_dur=$CLOSE,afade=t=in:st=0:d=0.05[a]" \
  -map 0:v -map "[a]" -t $CLOSE -c:v libx264 -crf 18 -video_track_timescale 24000 -c:a aac -b:a 192k -ar 48000 cierre.mp4

# 4) unión final
printf "file 'escenas_1_2_3_recortada.mp4'\nfile 'cierre.mp4'\n" > l2.txt
ffmpeg -y -v error -f concat -i l2.txt -c:v libx264 -crf 18 -preset medium -pix_fmt yuv420p -r 24 -c:a aac -b:a 192k -ar 48000 -movflags +faststart video_final_reflexion.mp4
ffprobe -v error -show_entries format=duration:stream=codec_type,width,height,r_frame_rate,sample_rate -of default=nw=1 video_final_reflexion.mp4

# 5) sellos animados sincronizados con la voz (genera sellos_frames/ y video_final_reflexion_sellos.mp4)
python3 -I sellos.py
ffmpeg -y -v error -i video_final_reflexion.mp4 -framerate 24 -i sellos_frames/%04d.png \
  -filter_complex "[1:v]format=rgba,setpts=PTS+$(python3 -c "print($CUT+$LEAD)")/TB[ov];[0:v][ov]overlay=eof_action=pass:format=auto,format=yuv420p[v]" \
  -map "[v]" -map 0:a -c:v libx264 -crf 18 -preset medium -c:a copy -movflags +faststart video_final_reflexion_sellos.mp4
rm -rf sellos_frames
