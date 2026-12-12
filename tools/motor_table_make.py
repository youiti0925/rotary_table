"""マスタ/モーター番号表.csv を根拠つきで作り直す（2026-12-12）。docs/モーターのアンプ容量_根拠_20261212.md を参照。
入力: マスタ/モーター番号表.csv（製品データから作った番号・型式・件数）・マスタ/αiD_モーターID_2165.csv（B-65270JA）・
tools/社内の機械_2020_2165.csv（会社PC Documents\\FANUC BASIC の各号機の軸ごとの 2020・2165）。出力: ./モーター番号表.csv
（できたら motor_capacity.write で版の行を付けてマスタへ、nd287_app/motor_capacity_data.py も作り直す）。"""
import csv,collections,re,io
from pathlib import Path
R=str(Path(__file__).resolve().parent.parent/'マスタ')+'/'

AMP={'10':'10A','25':'20A','45':'40A','85':'80A','165':'160A'}
old=list(csv.DictReader(open(R+'モーター番号表.csv',encoding='utf-8-sig')))
dman={}
for r in csv.DictReader(open(R+'αiD_モーターID_2165.csv',encoding='utf-8-sig')):
    dman[r['モーターID(2020)']]=r
# B-65270EN/08 βi (ID: model, amp)
BETA={'260':('βiS0.2/5000','4A'),'261':('βiS0.3/5000','4A'),'280':('βiS0.4/5000','20A'),'281':('βiS0.5/6000','20A'),'282':('βiS1/6000','20A'),
'253':('βiS2/4000','20A'),'254':('βiS2/4000','40A'),'256':('βiS4/4000','20A'),'257':('βiS4/4000','40A'),'258':('βiS8/3000','20A'),'259':('βiS8/3000','40A'),
'269':('βiS12/2000','20A'),'268':('βiS12/2000','40A'),'272':('βiS12/3000','40A'),'477':('βiS12/3000','80A'),'274':('βiS22/2000','40A'),'478':('βiS22/2000','80A'),
'313':('βiS22/3000','80A'),'472':('βiS30/2000','80A'),'474':('βiS40/2000','80A'),
'251':('βiS2/4000HV','10A'),'264':('βiS4/4000HV','10A'),'267':('βiS8/3000HV','10A'),'270':('βiS12/3000HV','20A'),'278':('βiS22/2000HV','20A'),'314':('βiS22/3000HV','40A'),'473':('βiS30/2000HV','40A'),'475':('βiS40/2000HV','40A'),
'483':('βiF4/3000','20A'),'484':('βiF4/3000','40A'),'485':('βiF8/2000','20A'),'486':('βiF8/2000','40A'),'487':('βiF12/2000','20A'),'488':('βiF12/2000','40A'),'489':('βiF22/2000','40A'),'490':('βiF22/2000','80A'),'491':('βiF30/1500','80A')}
amp={'10':'10A','25':'20A','45':'40A','85':'80A','165':'160A'}
obs=collections.defaultdict(lambda: collections.defaultdict(list)); seen=set()
for f,ax,m,a,model,cap in csv.reader(open(Path(__file__).resolve().parent/'社内の機械_2020_2165.csv',encoding='utf-8')):
    u=re.match(r'F(\d+)',f).group(1)
    if (u,ax) in seen: continue
    seen.add((u,ax)); obs[m][amp.get(a,'2165='+a)].append(f'{u}号機{ax}')
def key(s):
    s=str(s).upper().replace('Α','A').replace('Β','B').replace(' ','').replace('-B','')
    m=re.search(r'(\d+(?:\.\d+)?)/(\d+)',s); hv='HV' in s; d=s.endswith('-D')
    return (m.group(1) if m else None, hv, d)
out=[]
byno={r['モーター番号']:r for r in old}
nos=sorted(set(byno)|set(BETA)|set(dman),key=int)
for no in nos:
    o=byno.get(no,{})
    model=o.get('モーター型式','') or (BETA[no][0] if no in BETA else dman[no]['型式'])
    cap='';src='';memo=[]
    if no in dman and key(dman[no]['型式'])[:2]==key(model)[:2] or (no in dman and not o):
        c=amp.get(dman[no]['2165'],'')
        if c: cap=c; src=f"説明書 B-65270JA-11/002 p.{dman[no]['ページ']}"
    elif no in BETA:
        cap=BETA[no][1]; src='説明書 B-65270EN/08（βiはモーターIDがアンプごとに別）'
        if not o: model=BETA[no][0]
    ob=obs.get(no)
    if ob:
        tot=sum(len(v) for v in ob.values()); top=max(ob,key=lambda k:len(ob[k])); n=len(ob[top])
        desc='・'.join(f"{k}:{'/'.join(v)}" for k,v in ob.items())
        if not cap and top.endswith('A') and not top.startswith('2165') and ((tot>=2 and n==tot) or (tot>=3 and n/tot>=0.8)):
            cap=top; src=f'社内の機械のBASIC {n}/{tot}軸'
        memo.append('社内の機械: '+desc)
    if no in dman and o and key(dman[no]['型式'])[:2]!=key(model)[:2]:
        memo.append(f"同じ番号が -D の説明書では {dman[no]['型式']}（2165={dman[no]['2165']}）。サーボソフトの世代で番号の意味が違う")
    if no in BETA and o and key(BETA[no][0])[:2]!=key(model)[:2]:
        memo.append(f"同じ番号が βiの説明書では {BETA[no][0]}（{BETA[no][1]}）")
    if dman.get(no,{}).get('アンプ区分') and src.startswith('説明書 B-65270JA'):
        memo.append(f"説明書で「{dman[no]['アンプ区分']}」と付いた行（標準と別のアンプ用の番号）")
    if o.get('容量') and o['容量']!=cap:
        memo.append(f"前の表は{o['容量']}（番手からの推定）")
    # aliases
    keep=[];drop=[]
    for a in [x for x in (o.get('別名','') or '').split('・') if x]:
        (keep if key(a)[:2]==key(model)[:2] else drop).append(a)
    if drop: memo.append('製品データで型式の字が違っていたもの: '+'・'.join(drop))
    out.append({'モーター番号':no,'モーター型式':model,'容量':cap,'根拠':src,'別名':'・'.join(keep),'製品データ件数':o.get('出典件数','0'),'メモ':' ／ '.join(memo)})
w=csv.DictWriter(open('モーター番号表.csv','w',encoding='utf-8-sig',newline=''),fieldnames=list(out[0]))
w.writeheader(); [w.writerow(r) for r in out]
for r in out: print(r['モーター番号'],r['モーター型式'],r['容量'] or '不明',r['根拠'][:28],'|',r['メモ'][:150])
