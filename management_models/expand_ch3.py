#!/usr/bin/env python3
"""Reproduce supplementary scenario calculations for Chapter 3, v3.
Usage: python3 expand_ch3.py /path/to/ch3_results.json --out ./results
All model alternatives, thresholds, hours and examples are illustrative, not company observations.
No third-party packages, network or writes to manuscript.
"""
import argparse, csv, itertools, json, math
from pathlib import Path

SC = ['песимістичний','базовий умовний','оптимістичний']
# Multipliers of each original benefit B1–B4, one-time costs and annual costs.
# Scenario assumptions; chosen to compare configurations, NOT measured cost ratios.
ALT = {
    '0': {'name':'Незмінний стан', 'b':[0,0,0,0], 'one':0,'rec':0},
    '1': {'name':'Регламентоване сховище без ШІ','b':[.60,.55,.55,.70],'one':.50,'rec':.50},
    '2': {'name':'Обмежене впровадження з ШІ','b':[.65,.65,.60,.65],'one':.60,'rec':.60},
    '3': {'name':'Повна конфігурація механізму','b':[1,1,1,1],'one':1,'rec':1},
}
W = dict(S=.2,D=.2,P=.15,H=.15,F=.15,G=.15)

def npv(flows,r): return sum(f/(1+r)**t for t,f in enumerate(flows))

def alt_npv(e,s,a,r,mode):
    h=len(e['fin'])-1
    ramp=(s['ramp']+[s['ramp'][-1]]*h)[:h]
    b=[e[f'b{i+1}']*a['b'][i] for i in range(4)]
    cash=mode=='fin'
    gross=(s['rho'] if cash else 1)*sum(b[:3])+b[3]
    one=e['one_cash' if cash else 'one']*a['one']
    rec=e['rec_cash' if cash else 'rec']*a['rec']
    return npv([-one]+[gross*x-rec for x in ramp],r)

def common_fixed(qs,pi):
    # qs unconditional marginals; independence conditional on no common event.
    if not qs or not 0<=pi<=min(qs) or pi>=1: raise ValueError('infeasible marginals/common shock')
    u=[(q-pi)/(1-pi) for q in qs]
    return pi+(1-pi)*math.prod(u)

def readiness_bounds(scores):
    vals=[]
    for c,w in W.items():
        a=[scores.get(f'{c}{i}') for i in range(1,5)]
        vals.append((w*sum(v or 0 for v in a)/4, w*sum(1 if v is None else v for v in a)/4))
    lo,hi=[sum(v[i] for v in vals) for i in [0,1]]
    gates={k: ('невідомо' if scores.get(k) is None else 'закрито' if scores[k]==0 else 'попередньо відкрито') for k in ('G1','G3')}
    return lo,hi,gates

def irt_bounds(rows):
    groups={}
    for row in rows:groups.setdefault(row['group'],[]).append(row['r'])
    out={g:(sum(x or 0 for x in a)/len(a),sum(1 if x is None else x for x in a)/len(a)) for g,a in groups.items()}
    return out,[sum(v[i] for v in out.values())/len(out) for i in [0,1]]

def write_csv(out,name,rows):
    with (out/name).open('w',encoding='utf-8-sig',newline='') as f:
        w=csv.DictWriter(f,fieldnames=list(rows[0]));w.writeheader();w.writerows(rows)

def main():
    ap=argparse.ArgumentParser();ap.add_argument('baseline',type=Path);ap.add_argument('--out',type=Path,required=True);args=ap.parse_args();args.out.mkdir(parents=True,exist_ok=True)
    R=json.loads(args.baseline.read_text()); p=R['economics']['params'];r=p['RATE'];h=p['T'];O={}; alt_rows=[]; regret_rows=[]; grid=[]; cost_thresholds=[]
    for arch,es in R['economics']['results'].items():
        m={a:{} for a in ALT}
        for a,al in ALT.items():
            for sc in SC:
                e=es[sc];s=p['SCEN'][sc]; fin=alt_npv(e,s,al,r,'fin');eco=alt_npv(e,s,al,r,'eco')
                m[a][sc]=fin
                alt_rows.append(dict(arch=arch,alternative=a,scenario=sc,npv_fin=fin,npv_eco=eco))
                if a=='3':
                    assert abs(fin-e['npv_fin'])<1e-7 and abs(eco-e['npv_eco'])<1e-7
                if a=='0':assert fin==eco==0
        best={sc:max(m[a][sc] for a in ALT) for sc in SC}
        for a in ALT:
            rg=[best[sc]-m[a][sc] for sc in SC]
            regret_rows.append(dict(arch=arch,alternative=a,worst_npv=min(m[a].values()),regret_pess=rg[0],regret_base=rg[1],regret_opt=rg[2],max_regret=max(rg)))
        # Threshold of recurring cash cost for break-even with one-time cost fixed.
        e=es[SC[1]];s=p['SCEN'][SC[1]];ramp=(s['ramp']+[s['ramp'][-1]]*h)[:h]
        for a,al in ALT.items():
            if a=='0':continue
            b=[e[f'b{i+1}']*al['b'][i] for i in range(4)]
            pv_b=npv([0]+[(s['rho']*sum(b[:3])+b[3])*v for v in ramp],r)
            cap=(pv_b-e['one_cash']*al['one'])/sum(1/(1+r)**t for t in range(1,h+1))
            cost_thresholds.append(dict(arch=arch,alternative=a,actual_assumed_rec_cash=e['rec_cash']*al['rec'],max_rec_cash_for_zero_npv=cap))
        # exact original base formula re-computed on two-dimensional rho/alpha grid
        for alpha in [0,.25,.5,.75,1]:
            for rho in [0,.25,.4,.5,.75,1]:
                pp=p['ARCH'][arch];cm=s['cost_mult']
                one=(pp['setup']+pp['devices']+alpha*e['capture0'])*cm
                rec=(pp['platform']+alpha*(e['coord']+e['hold']))*cm
                fin=npv([-one]+[rho*e['tv'][t]+e['cash4'][t]-rec for t in range(1,h+1)],r)
                if alpha==s['alpha'] and rho==s['rho']:assert abs(fin-e['npv_fin'])<1e-7
                grid.append(dict(arch=arch,alpha=alpha,rho=rho,npv_fin=fin))
    # Marginal-consistent common event; no holders stays current deficit, not a risk probability.
    corr=[];b5=0
    for j,k in enumerate(R['knowledge'],1):
        if not k['qs']:continue
        q=k['qs'];pi=.05;prob=common_fixed(q,pi)
        assert max(0,sum(q)-len(q)+1)-1e-12<=prob<=min(q)+1e-12
        r0=(1-k['e0'])*prob;r1=(1-k['e1'])*prob
        b5+=(r0-r1)*k['Lk']
        corr.append(dict(id=j,probability=prob,R0=r0,R1=r1,previous_R0=k['R0']['common_event'],previous_R1=k['R1']['common_event'],avoided_conditional_value=(r0-r1)*k['Lk']))
    # Hypothetical portfolio of protection actions on disjoint objects. Z3 mandatory; Z6 separate restoration.
    hours={1:12,2:16,3:20,4:8,5:12}; benefits={j:k['V']*(k['e1']-k['e0'])*min(k['qs']) for j,k in enumerate(R['knowledge'],1) if k['qs']}
    portfolios=[]
    for budget in [16,20,32,40,56,68]:
        feasible=[]
        for n in range(len(hours)+1):
            for ids in itertools.combinations(hours,n):
                used=sum(hours[x] for x in ids)
                if 3 in ids and used<=budget:feasible.append((sum(benefits[x] for x in ids),-used,ids))
        if not feasible:portfolios.append(dict(budget=budget,selected='Немає допустимого портфеля',hours='',score=''));continue
        score,neg,ids=max(feasible); portfolios.append(dict(budget=budget,selected=';'.join('З'+str(x) for x in ids),hours=-neg,score=score))
    g,irt=irt_bounds(R['effectiveness']['rows']);O.update(irt_available=R['effectiveness']['irt'],irt_full_bounds=irt,irt_group_bounds=g,common_b5=b5)
    # Deliberately incomplete illustrative B profile: remove three indicators.
    profile={'S1':1,'S2':.5,'S3':1,'S4':.5,'D1':.5,'D2':.5,'D3':.5,'D4':.5,'P1':.5,'P2':1,'P3':.5,'P4':.5,'H1':.5,'H2':.5,'H3':.5,'H4':None,'F1':1,'F2':.5,'F3':.5,'F4':0,'G1':None,'G2':0,'G3':None,'G4':.5}
    lo,hi,gates=readiness_bounds(profile);O.update(readiness_example={'profile':profile,'lower':lo,'upper':hi,'gates':gates},unknown_all=readiness_bounds({}))
    assert abs(lo-.49375)<1e-9 and abs(hi-.60625)<1e-9
    assert abs(common_fixed([.25],.05)-.25)<1e-12
    assert all(x>=0 for x in benefits.values())
    O['alternative_parameters']=ALT;O['portfolio_hours']=hours;O['portfolio_benefits']=benefits
    O['note']='Всі нові сценарні коефіцієнти та години умовні. Не емпіричні дані, не прогноз.'
    for name,rows in [('alternatives.csv',alt_rows),('regret.csv',regret_rows),('two_factor_sensitivity.csv',grid),('recurring_cost_thresholds.csv',cost_thresholds),('common_event_corrected.csv',corr),('portfolio.csv',portfolios)]:write_csv(args.out,name,rows)
    (args.out/'summary.json').write_text(json.dumps(O,ensure_ascii=False,indent=2)+'\n')
    print('PASS: 12 full configuration comparisons, 12 no-change checks, marginal bounds, grid checkpoints, missing data bounds.')
    print(json.dumps(O,ensure_ascii=False,indent=2))
if __name__=='__main__':main()
