"""Two-day ETF option audit. Offline; no broker API or third-party packages."""
import argparse
import csv
import json
import re
import sys
from collections import defaultdict
from datetime import date, datetime, timedelta
from math import erf, exp, log, sqrt
from decimal import Decimal as D, InvalidOperation
from pathlib import Path

SYMBOLS = ("510050", "510300", "510500", "588000", "588080",
           "159919", "159922", "159915", "159901")
ALIAS = {
    "date": ("交易日", "trade_date"), "etf": ("标的代码", "underlying_symbol"),
    "code": ("合约编码", "contract_id"), "side": ("认购认沽", "call_put"),
    "expiry": ("到期日", "expiry_date"), "strike": ("行权价", "strike_price"),
    "unit": ("合约单位", "contract_unit"), "volume": ("成交量", "vol"),
    "oi": ("持仓量", "open_interest"), "iv_pct": ("隐含波动率百分数",),
    "iv_method": ("波动率方法",), "asof": ("行情日期",),
    "bid": ("买一价",), "ask": ("卖一价",), "spot": ("标的现价",),
    "quote_ts": ("期权报价时间",), "spot_ts": ("标的报价时间",),
}
REQUIRED = ("date","etf","code","side","expiry","strike","unit","volume","oi")
SIDES = {"C": "C", "CALL": "C", "认购": "C", "购": "C",
         "P": "P", "PUT": "P", "认沽": "P", "沽": "P"}


def dec(s):
    try:
        n = D(s)
    except (InvalidOperation, TypeError, ValueError) as e:
        raise ValueError(f"invalid number: {s!r}") from e
    if not n.is_finite():
        raise ValueError("non-finite number")
    return n


def day(s):
    return date.fromisoformat(s if "-" in s else f"{s[:4]}-{s[4:6]}-{s[6:]}")


def quote_iv(r, dt, expiry):
    """Explicit research convention: European BS r=2%, q=0, matched close quotes only."""
    required = ("bid","ask","spot","quote_ts","spot_ts")
    if not all(r.get(k) for k in required):
        return None
    bid,ask,s = (float(dec(r[k])) for k in required[:3])
    k, days = float(r["strike"]), (expiry-dt).days
    ts = [datetime.fromisoformat(r[key]) for key in required[3:]]
    if any(t.tzinfo is None or t.utcoffset()!=timedelta(hours=8) for t in ts):
        return None
    if any(t.date()!=dt or (t.hour,t.minute)!=(15,0) for t in ts) or abs((ts[0]-ts[1]).total_seconds())>60:
        return None
    if min(bid,ask,s)<=0 or bid>ask or days<2 or not 0.85<k/s<1.15:
        return None
    t=days/365; disc=k*exp(-0.02*t); mid=(bid+ask)/2
    def price(v):
        d1=(log(s/k)+(0.02+v*v/2)*t)/(v*sqrt(t)); d2=d1-v*sqrt(t)
        phi=lambda z:(1+erf(z/sqrt(2)))/2
        return s*phi(d1)-disc*phi(d2) if r["side"]=="C" else disc*phi(-d2)-s*phi(-d1)
    lo,hi=.01,2.
    if not price(lo)<mid<price(hi): return None
    for _ in range(50):
        v=(lo+hi)/2
        if price(v)<mid: lo=v
        else: hi=v
    return D(str((lo+hi)*50))


def load_csv(path, mapping=None):
    out = defaultdict(dict)
    dates = set()
    with open(path, encoding="utf-8-sig", newline="") as stream:
        rd = csv.DictReader(stream)
        fields = rd.fieldnames or []
        if len(fields) != len(set(fields)):
            raise ValueError(f"{path}: duplicate header")
        cols = {}
        for k, aliases in ALIAS.items():
            if mapping and k in mapping:
                if mapping[k] not in fields:
                    raise ValueError(f"{path}: mapped column not found: {mapping[k]}")
                cols[k] = mapping[k]
            else:
                hits = [n for n in (k, *aliases) if n in fields]
                if len(hits) > 1:
                    raise ValueError(f"{path}: ambiguous {k}; specify --col-map")
                if hits:
                    cols[k] = hits[0]
        if set(REQUIRED) - cols.keys() or len(set(cols.values())) != len(cols):
            raise ValueError(f"{path}: missing required columns or conflicting mapping: {set(REQUIRED)-cols.keys()}")
        for line, raw in enumerate(rd, 2):
            try:
                if None in raw:
                    raise ValueError("extra CSV values")
                r = {k: (raw.get(v) or "").strip() for k, v in cols.items()}
                dt, exp = day(r["date"]), day(r["expiry"])
                symbol, code = r["etf"], r["code"]
                if symbol not in SYMBOLS or not re.fullmatch(r"[0-9]{8}", code):
                    raise ValueError("unknown ETF or invalid 8-digit contract code")
                if code in out[symbol] or exp < dt or dt.weekday() > 4:
                    raise ValueError("duplicate code, expired contract or weekend snapshot")
                r["side"] = SIDES[r["side"].upper()]
                r["strike"] = dec(r["strike"])
                for k in ("volume", "oi", "unit"):
                    n = dec(r[k])
                    if n < 0 or n != n.to_integral_value():
                        raise ValueError(f"{k} must be a nonnegative integer")
                    r[k] = int(n)
                if r["unit"] <= 0 or r["strike"] <= 0:
                    raise ValueError("nonpositive unit or strike")
                r["iv"] = dec(r["iv_pct"]) if r.get("iv_pct") else None
                if r["iv"] is not None and not (D(0) < r["iv"] <= D(200)):
                    raise ValueError("iv_pct: expected (0,200] percent, not fraction")
                if r["iv"] is None and r["volume"] and any(r.get(k) for k in ("spot","bid","ask")):
                    r["iv"] = quote_iv(r,dt,exp)
                    r["iv_method"] = "bs-mid-r02-q0-matched-close-v1"
                r["exp"] = exp
                r["stale"] = bool(r.get("asof") and day(r["asof"]) != dt)
                dates.add(dt)
                out[symbol][code] = r
            except (KeyError, ValueError) as e:
                raise ValueError(f"{path}:{line}: {e}") from e
    if len(dates) != 1:
        raise ValueError(f"{path}: expected one nonempty trade date")
    return dates.pop(), out


def pcr(rows, field):
    p = sum(x[field] for x in rows.values() if x["side"] == "P")
    c = sum(x[field] for x in rows.values() if x["side"] == "C")
    return {"put": p, "call": c, "ratio": D(p)/c if c else None}


def buckets(rows):
    groups = defaultdict(lambda: [0, D(0)])
    for r in rows.values():
        if r["iv"] is not None and r["volume"]:
            q = groups[str(r["exp"])]
            q[0] += r["volume"]
            q[1] += r["volume"] * r["iv"]
    total = sum(q[0] for q in groups.values())
    return {m: (D(v)/total, s/v) for m, (v,s) in groups.items()}


def split_iv(a, b):
    common = a.keys() & b.keys()
    level = sum(((a[m][0]+b[m][0])*(b[m][1]-a[m][1])/2 for m in sorted(common)), D(0))
    weights = sum(((b[m][0]-a[m][0])*(b[m][1]+a[m][1])/2 for m in sorted(common)), D(0))
    entry_exit = (sum((b[m][0]*b[m][1] for m in sorted(b.keys()-a.keys())), D(0))
                  - sum((a[m][0]*a[m][1] for m in sorted(a.keys()-b.keys())), D(0)))
    old, new = [sum(w*v for w,v in q.values()) for q in (a,b)]
    assert abs(new-old-level-weights-entry_exit) < D("1e-20")
    return dict(previous=old, current=new, delta=new-old, within=level,
                weights=weights, sample_entry_exit=entry_exit,
                added_months=sorted(b.keys()-a.keys()), lost_months=sorted(a.keys()-b.keys()))


def compare(symbol, d1, a, d2, b, roster=None):
    warn, bad = [], []
    for dt, rows in ((d1,a),(d2,b)):
        if not rows:
            bad.append(f"{dt} 缺少标的快照")
        if roster is not None:
            expected = roster.get(str(dt), {}).get(symbol)
            if not isinstance(expected, list) or len(set(expected)) != len(expected) or set(expected) != set(rows):
                bad.append(f"{dt} 与预期合约名录不符")
    missing = sorted(k for k in a.keys()-b.keys() if a[k]["exp"] >= d2)
    if missing:
        bad.append("未到期合约消失：" + ",".join(missing))
    if any(r["stale"] for r in (*a.values(), *b.values())):
        bad.append("行情日期与快照不符")
    changed = sorted(k for k in a.keys() & b.keys()
                     if any(a[k][j] != b[k][j] for j in ("side","exp")))
    if changed:
        bad.append("相同编码期限或方向冲突：" + ",".join(changed))
    adjusted = sorted(k for k in a.keys() | b.keys() if
        any(q.get(k, {}).get("unit", 10000) != 10000 for q in (a,b)) or
        (k in a and k in b and (a[k]["strike"],a[k]["unit"]) != (b[k]["strike"],b[k]["unit"])))
    if adjusted:
        warn.append("调整合约：PCR仍按原始张数")
    if roster is None:
        warn.append("未提供独立合约名录；无法排除两天共同漏项")
    if any(not r.get("asof") for r in (*a.values(), *b.values())):
        warn.append("部分记录未提供行情日期")
    pcr_days = {}
    for fld in ("volume","oi"):
        x,y = [pcr(q, fld) for q in (a,b)]
        logs = None
        if not bad and min(x["put"], x["call"], y["put"], y["call"]) > 0:
            import math
            logs = {"put": math.log(y["put"]/x["put"]), "call": -math.log(y["call"]/x["call"])}
        pcr_days[fld] = dict(previous=x,current=y,log_contributions=logs)
    iv, coverage = None, []
    methods = set()
    for rows in (a,b):
        selected = [r for r in rows.values() if r["volume"] and r["iv"] is not None]
        methods.update(r.get("iv_method","") for r in selected)
        n = sum(r["volume"] for r in rows.values())
        coverage.append(dict(used=len(selected),all=len(rows),volume_share=D(sum(r["volume"] for r in selected))/n if n else None))
    ga,gb = buckets(a),buckets(b)
    if not bad and ga and gb and len(methods)==1 and "" not in methods:
        iv = split_iv(ga,gb)
    else:
        warn.append("IV 不可比较：数据不全、无有效样本或方法缺失/不一致")
    return dict(symbol=symbol,status="BLOCKED" if bad else "ROSTER_MATCH" if roster is not None else "PROVISIONAL",
                errors=bad,warnings=warn,adjusted=adjusted,pcr=pcr_days,iv_pp=iv,iv_coverage=coverage)


def number(x):
    return "不适用" if x is None else f"{x:.4f}"


def render(result):
    lines = [f"# 两日变化核验卡 | {result['previous']} → {result['current']}",
             "输入："+result["source"]+"。仅解释指标构成，不是投资建议。"]
    for card in result["cards"]:
        lines += ["",f"## {card['symbol']} · {card['status']}"]
        lines += ["- "+s for s in card["errors"]+card["warnings"]]
        for field,label in (("volume","成交量"),("oi","持仓量")):
            x,y = [card["pcr"][field][k] for k in ("previous","current")]
            lines.append(f"- {label}PCR：{x['put']}/{x['call']} → {y['put']}/{y['call']} 张（{number(x['ratio'])} → {number(y['ratio'])}）")
        iv = card["iv_pp"]
        if iv:
            lines.append(f"- 样本 IV：{number(iv['previous'])}% → {number(iv['current'])}%（变化 {number(iv['delta'])} 个百分点）")
            lines.append(f"- 同到期月样本变化 {number(iv['within'])} + 成交权重漂移 {number(iv['weights'])} + 有效月份进出 {number(iv['sample_entry_exit'])} 个百分点")
        cov=card["iv_coverage"]
        lines.append("- IV入选占成交量比例（0–1）："+ " → ".join(number(q["volume_share"]) for q in cov))
    return "\n".join(lines)+"\n"


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("previous"); p.add_argument("current")
    p.add_argument("--symbol",choices=("all",*SYMBOLS),default="all")
    p.add_argument("--col-map",help="JSON file: canonical field to actual header")
    p.add_argument("--roster",help="JSON: date -> ETF -> expected contract code list")
    p.add_argument("--calendar",help="JSON list of authorized trading sessions; required for gaps beyond a weekend")
    p.add_argument("--sample",action="store_true",help="label inputs synthetic")
    p.add_argument("--json",action="store_true")
    args=p.parse_args()
    def read(path):
        return json.loads(Path(path).read_text(encoding="utf-8")) if path else None
    try:
        mapping, roster = read(args.col_map), read(args.roster)
        if mapping is not None and (not isinstance(mapping,dict) or set(mapping)-ALIAS.keys()):
            raise ValueError("invalid --col-map")
        if roster is not None and not isinstance(roster,dict):
            raise ValueError("invalid --roster")
        d1,first=load_csv(args.previous,mapping); d2,last=load_csv(args.current,mapping)
        if d2<=d1: raise ValueError("expected increasing dates")
        cal=read(args.calendar)
        if cal is not None:
            sessions=sorted(set(day(s) for s in cal))
            if d1 not in sessions or d2 not in sessions or sessions.index(d2)!=sessions.index(d1)+1:
                raise ValueError("dates are not adjacent sessions in calendar")
        elif (d2-d1).days>3 or any((d1+timedelta(days=i)).weekday()<5 for i in range(1,(d2-d1).days)):
            raise ValueError("unexplained gap: provide exchange --calendar")
        cards=[compare(s,d1,first.get(s,{}),d2,last.get(s,{}),roster)
               for s in (SYMBOLS if args.symbol=="all" else (args.symbol,))]
        result=dict(previous=str(d1),current=str(d2),source="虚构样例" if args.sample else "用户提供的本地 CSV",cards=cards)
        print(json.dumps(result,ensure_ascii=False,indent=2,default=str) if args.json else render(result).rstrip("\n"))
        return 2 if any(c["status"]=="BLOCKED" for c in cards) else 0
    except (OSError,ValueError,TypeError,KeyError,InvalidOperation) as e:
        p.exit(2,f"输入无效：{e}\n")
if __name__=="__main__":
    sys.exit(main())
