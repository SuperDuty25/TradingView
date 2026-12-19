"""Búsqueda reproducible de parámetros SMC 5m. Entrenamiento 2024-2025; validación 2026."""
from __future__ import annotations
import json,random,time,datetime,os
from pathlib import Path
from backtest_lab import load,run,summary
ROOT=Path(__file__).resolve().parents[2]
data=load(ROOT/'backtest'/'data'/'BTCUSDT-5m.csv')
t=data[0]
def ms(day): return int(datetime.datetime.fromisoformat(day).replace(tzinfo=datetime.timezone.utc).timestamp()*1000)
START=ms('2024-01-01'); CUT=ms('2026-01-01'); END=ms('2026-12-01'); train_days=(CUT-START)/86400000; valid_days=(END-CUT)/86400000
rng=random.Random(20261219)
base={'chartTf':'5m','apal':50,'comision':0.05,'slipTicks':2,'tick':0.01,'riesgoPct':1.0,'capital':1000.0,'usarKZ':False,'usarBE':False,'dirOp':'Ambas','scanMax':100,'eqTol':0.1,'nSlots':3}
# Semillas: config actual y variantes conocidas; completar con búsqueda aleatoria reproducible.
seeds=[{}, {'htfTf':'15m','intLen':2,'htfLen':2,'reqSweep':False,'reqFvg':False,'soloChoch':False,'usarSesgo':False,'maxEspera':24,'rr':1.5,'minRR':1.0,'maxHoras':12}, {'htfTf':'1h','toque':'Borde'}, {'htfTf':'1h','soloChoch':False,'toque':'Borde','maxUsos':2,'reqSweep':False,'reqFvg':False}]
cands=[]
for s in seeds:
 c=dict(base);c.update({'htfTf':'1h'});c.update(s);cands.append(c)
for _ in range(56):
 c=dict(base); c.update({'htfTf':rng.choice(['15m','30m','1h','2h','4h']),'intLen':rng.choice([2,3,4,5,6]),'htfLen':rng.choice([2,3,4,5]),'reqSweep':rng.choice([True,False]),'reqFvg':rng.choice([True,False]),'soloChoch':rng.choice([True,False]),'usarSesgo':rng.choice([True,False]),'modoZona':rng.choice(['Ninguno','Premium/Discount','OTE (62–79%)']),'toque':rng.choice(['50%','Borde']),'nSlots':rng.choice([1,2,3]),'maxUsos':rng.choice([1,2,3]),'maxEspera':rng.choice([12,24,48,96]),'rr':rng.choice([1.0,1.5,2.0,3.0,4.0]),'minRR':rng.choice([0.5,1.0,1.5,2.0]),'modoTP':rng.choice(['Más conservador','3R fijo','Siguiente liquidez']),'slBuf':rng.choice([0.0,0.1,0.2,0.3,0.5,1.0]),'maxHoras':rng.choice([2,4,8,12,24,48])})
 # algunas combinaciones inválidas de TP no lo son para validate; config fines.
 cands.append(c)
out=[]; t0=time.time()
for i,c in enumerate(cands):
 try:
  r=run(data,c,since_ms=START,until_ms=CUT); s=r['stats']; n=s.get('n',0); score=s.get('netoPct',-100) if n>=20 else -100; out.append({'i':i,'cfg':c,'train':summary(r,train_days),'score':score}); print('TRAIN',i,n,round(s.get('netoPct',0),1),round(s.get('mediaR',0),3),'elapsed',round(time.time()-t0,1),flush=True)
 except Exception as e: print('ERR',i,type(e).__name__,str(e)[:200],flush=True)
out.sort(key=lambda x:x['score'],reverse=True)
print('TOP TRAIN'); best=[]
for x in out[:8]:
 try:
  r=run(data,x['cfg'],since_ms=CUT,until_ms=END); v=summary(r,valid_days); x['valid']=v; best.append(x); print('CAND',x['i'],'train',x['train'],'valid',v)
 except Exception as e: print('VALIDERR',x['i'],str(e)[:150])
p=ROOT/'app'/'var'/'backtest_lab_search5m.json'; p.write_text(json.dumps({'train_days':train_days,'valid_days':valid_days,'results':out,'best':best},ensure_ascii=False,indent=2),encoding='utf-8'); print('SAVED',p,'seconds',round(time.time()-t0,1))