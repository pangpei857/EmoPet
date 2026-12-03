"""Offline sigh diagnostics for a user supplied PCM WAV; no audio is saved."""
import argparse
import json
from pathlib import Path
import sys
import wave

import numpy as np

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from study_pet.audio_sensing import (HOP_SECONDS,WINDOW_SECONDS,SighGate,YAMNet,
                                     acoustic_sigh_profile)


def decode(data,width,channels):
    if width==1:x=np.frombuffer(data,dtype=np.uint8).astype(np.float32)/128.-1.
    elif width==2:x=np.frombuffer(data,dtype='<i2').astype(np.float32)/32768.
    elif width==4:x=np.frombuffer(data,dtype='<i4').astype(np.float32)/2147483648.
    else:raise ValueError('仅支持 8/16/32 位 PCM WAV。')
    return x.reshape(-1,channels).mean(axis=1) if channels>1 else x


def evaluate(path,sensitivity='balanced'):
    results=[];gate=SighGate();model=YAMNet()
    try:
        with wave.open(str(path),'rb') as wav:
            if wav.getcomptype()!='NONE' or wav.getframerate() not in (16000,44100):
                raise ValueError('请使用 16 kHz 或 44.1 kHz 的未压缩 PCM WAV。')
            rate=wav.getframerate();frames=round(rate*WINDOW_SECONDS);hop=round(rate*HOP_SECONDS)
            for start in range(0,max(0,wav.getnframes()-frames+1),hop):
                wav.setpos(start);x=decode(wav.readframes(frames),wav.getsampwidth(),wav.getnchannels())
                cue=acoustic_sigh_profile(x,rate)
                scores=model.scores(x,rate) if cue.breath_like else {}
                timestamp=(start+frames)/rate
                candidate=gate.observe(scores,timestamp,acoustic=cue,sensitivity=sensitivity)
                if candidate:
                    results.append({'seconds':round(timestamp,2),'score':round(candidate.score,3),
                        'rms':round(cue.rms,5),'crest_factor':round(cue.crest_factor,2),
                        'zcr':round(cue.zcr,3),'spectral_flatness':round(cue.spectral_flatness,3)})
    finally:model.close()
    return results


def main():
    parser=argparse.ArgumentParser(description='本地 WAV 叹气检测诊断，不保存原始音频。')
    parser.add_argument('wav',type=Path)
    parser.add_argument('--sensitivity',choices=['conservative','balanced','sensitive'],default='balanced')
    args=parser.parse_args()
    print(json.dumps(evaluate(args.wav,args.sensitivity),ensure_ascii=False,indent=2))


if __name__=='__main__':main()
