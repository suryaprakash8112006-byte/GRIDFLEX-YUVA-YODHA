"""GRIDFLEX Yuva Yodha: 11 kV hybrid microgrid power/energy simulation.
Level-1 energy balance only; not an electrical network power-flow model.
"""
from dataclasses import dataclass
import numpy as np
import pandas as pd

DT_H = 0.25
N = 96
H = np.arange(N) * DT_H

# Design basis from the supplied two-page simulation specification.
PV_KWP = 2004.48
PV_AC_KW = 1600.0
HYDRO_KW = 20.0
BATTERY_KWH = 6000.0
PCS_KW = 1500.0
GRID_CAP_KW = 2500.0
SOC_MIN, SOC_MAX = 10.0, 90.0

# Provisional group allocation weights; aggregate profile is calibrated to 3,095 kW coincident peak.
# These allocations are explicit editable assumptions, not measured site data.
GROUPS = [
    ("Hospital / healthcare", 180, 1, 1),
    ("Water supply / pumping", 120, 1, 1),
    ("Emergency & public services", 95, 2, 1),
    ("Residential", 850, 3, 2),
    ("Academic / education", 250, 3, 2),
    ("Commercial", 300, 4, 3),
    ("Small industry", 450, 4, 4),
    ("Large industry", 700, 5, 5),
    ("Street lighting & flexible", 150, 2, 6),
]
assert sum(x[1] for x in GROUPS) == 3095

@dataclass
class Config:
    pv_kwp: float = PV_KWP
    pv_ac_kw: float = PV_AC_KW
    hydro_kw: float = HYDRO_KW
    battery_kwh: float = BATTERY_KWH
    pcs_kw: float = PCS_KW
    grid_cap_kw: float = GRID_CAP_KW
    soc_initial: float = 50.0
    eta_charge: float = 0.95
    eta_discharge: float = 0.95
    hydro_enabled: bool = True
    grid_enabled: bool = True
    battery_enabled: bool = True
    pv_enabled: bool = True
    outage_start: int = 68
    outage_end: int = 80
    fault_feeder: int = 3

def load_profile():
    """Synthetic normalized 96-step group profiles; group allocation weights; aggregate curve is calibrated to 3,095 kW."""
    t = H
    rows = {}
    for name, peak, tier, feeder in GROUPS:
        if "Hospital" in name:
            shape = 0.72 + 0.12*np.sin(2*np.pi*(t-7)/24)**2
        elif "Water" in name:
            shape = np.where((t>=5)&(t<9), 0.85, np.where((t>=17)&(t<21), 0.75, 0.42))
        elif "Emergency" in name:
            shape = 0.62 + 0.10*np.sin(2*np.pi*(t-5)/24)
        elif "Residential" in name:
            shape = 0.48 + 0.42*np.exp(-((t-20)/3.2)**2) + 0.15*np.exp(-((t-7)/2.2)**2)
        elif "Academic" in name:
            shape = np.where((t>=8)&(t<17), 0.92, 0.25)
        elif "Commercial" in name:
            shape = np.where((t>=9)&(t<20), 0.88, 0.30)
        elif "Small industry" in name:
            shape = np.where((t>=7)&(t<19), 0.95, 0.35)
        elif "Large industry" in name:
            shape = np.where((t>=6)&(t<22), 0.90, 0.55)
        else:
            shape = np.where((t>=18)|(t<6), 0.95, 0.20)
        rows[name] = peak * shape
    frame = pd.DataFrame(rows)
    frame *= 3095.0 / float(frame.sum(axis=1).max())
    return frame


def read_power_csv(source):
    """Read NASA POWER CSV, skipping its metadata header."""
    import io
    if isinstance(source, (bytes, bytearray)):
        raw=bytes(source).decode("utf-8", errors="replace")
    elif hasattr(source, "read"):
        raw=source.read()
        if isinstance(raw, bytes): raw=raw.decode("utf-8", errors="replace")
    else:
        with open(source, encoding="utf-8", errors="replace") as f: raw=f.read()
    lines=raw.splitlines()
    end=next(i for i,line in enumerate(lines) if "END HEADER" in line)
    return pd.read_csv(io.StringIO("\n".join(lines[end+1:]))).replace(-999, np.nan)

def solar_15min(hourly_df, cfg):
    """Map hourly NASA POWER irradiance (Wh/m2) to 15-min power, with AC clipping."""
    col = "ALLSKY_SFC_SW_DWN"
    x = hourly_df[col].astype(float).replace(-999, np.nan).interpolate(limit_direction="both").to_numpy()
    # NASA hourly surface shortwave is Wh/m²; PR 0.80 is a transparent engineering assumption.
    p = cfg.pv_kwp * np.maximum(x, 0) / 1000.0 * 0.80
    p = np.minimum(p, cfg.pv_ac_kw)
    return np.repeat(p, 4)[:N]

def hydro_profile(cfg):
    # Constant rated output is an optimistic availability assumption; scenario E toggles it.
    return np.full(N, cfg.hydro_kw if cfg.hydro_enabled else 0.0)

def run_simulation(solar_kw, cfg, scenario="Normal operation"):
    demand = load_profile()
    pv = np.asarray(solar_kw if cfg.pv_enabled else np.zeros(N), float)
    hydro = hydro_profile(cfg)
    if scenario == "Low solar":
        pv = pv * 0.25
    if scenario == "Hydro sensitivity":
        hydro = hydro * 0.0
    grid_available = np.ones(N, dtype=bool) if cfg.grid_enabled else np.zeros(N, dtype=bool)
    if scenario == "Grid outage":
        grid_available[cfg.outage_start:cfg.outage_end] = False
    battery_available = cfg.battery_enabled and scenario != "Battery unavailable"
    fault = cfg.fault_feeder if scenario == "Feeder fault" else None
    if fault is not None:
        for name, _, _, feeder in GROUPS:
            if feeder == fault:
                demand[name] = 0.0

    soc = cfg.battery_kwh * cfg.soc_initial / 100
    soc_min = cfg.battery_kwh * SOC_MIN / 100
    soc_max = cfg.battery_kwh * SOC_MAX / 100
    cols = list(demand.columns)
    served = pd.DataFrame(0.0, index=range(N), columns=cols)
    shed = pd.DataFrame(0.0, index=range(N), columns=cols)
    grid = np.zeros(N); charge = np.zeros(N); discharge = np.zeros(N); soc_trace = np.zeros(N)
    curtail = np.zeros(N); loss = np.zeros(N)
    tiers = {name: tier for name, _, tier, _ in GROUPS}
    for k in range(N):
        available = pv[k] + hydro[k]
        # Dispatch priority: renewables first, then grid up to cap, then BESS.
        residual = max(0.0, demand.iloc[k].sum() - available)
        g = min(residual, cfg.grid_cap_kw) if grid_available[k] else 0.0
        residual -= g
        d = 0.0
        if battery_available and residual > 1e-9:
            d = min(residual, cfg.pcs_kw, max(0.0, soc-soc_min)*cfg.eta_discharge/DT_H)
            soc -= d*DT_H/cfg.eta_discharge
            residual -= d
        # If surplus, charge battery before curtailment.
        surplus = max(0.0, available - demand.iloc[k].sum())
        c = 0.0
        if battery_available and surplus > 0:
            c = min(surplus, cfg.pcs_kw, max(0.0, soc_max-soc)/(cfg.eta_charge*DT_H))
            soc += c*DT_H*cfg.eta_charge
            surplus -= c
        curtail[k] = surplus
        # Allocate served power by ascending tier. Remaining available supply is shared within tier pro-rata.
        supply = min(demand.iloc[k].sum(), available + g + d - c)
        remaining = max(0.0, supply)
        for tier in sorted(set(tiers.values())):
            names = [n for n in cols if tiers[n] == tier]
            req = float(demand.iloc[k][names].sum())
            take = min(req, remaining)
            if req > 0:
                served.loc[k, names] = demand.iloc[k][names] * (take/req)
            remaining -= take
        shed.iloc[k] = demand.iloc[k] - served.iloc[k]
        grid[k], charge[k], discharge[k], soc_trace[k] = g, c, d, soc
        loss[k] = c*(1-cfg.eta_charge) + d*(1/cfg.eta_discharge-1)
    total = demand.sum(axis=1).to_numpy()
    served_total = served.sum(axis=1).to_numpy()
    unserved_kwh = float(shed.to_numpy().sum()*DT_H)
    critical_names = [n for n,_,tier,_ in GROUPS if tier <= 2]
    critical_demand = float(demand[critical_names].to_numpy().sum()*DT_H)
    critical_served = float(served[critical_names].to_numpy().sum()*DT_H)
    renewable = float((pv+hydro).sum()*DT_H)
    renewable_used = float(np.minimum(pv+hydro, total).sum()*DT_H)
    energy_residual = (pv+hydro+grid+discharge-charge-served_total-curtail)
    return {
        "demand": demand, "served": served, "shed": shed, "pv":pv, "hydro":hydro,
        "grid":grid, "charge":charge, "discharge":discharge, "soc":soc_trace,
        "curtail":curtail, "loss":loss, "total":total, "served_total":served_total,
        "metrics": {
            "Total demand (MWh)": float(total.sum()*DT_H/1000),
            "Served energy (MWh)": float(served_total.sum()*DT_H/1000),
            "Unserved energy (MWh)": unserved_kwh/1000,
            "Critical-load service (%)": 100*critical_served/critical_demand if critical_demand else 100,
            "Renewable utilisation (%)": 100*renewable_used/renewable if renewable else 0,
            "Maximum grid import (kW)": float(grid.max()),
            "Battery minimum SOC (%)": float(soc_trace.min()/cfg.battery_kwh*100),
            "Battery maximum SOC (%)": float(soc_trace.max()/cfg.battery_kwh*100),
            "Battery discharge (MWh)": float(discharge.sum()*DT_H/1000),
            "Renewable curtailment (MWh)": float(curtail.sum()*DT_H/1000),
            "Energy-balance max residual (kW)": float(np.max(np.abs(energy_residual))),
            "Priority violations": int(any(
                shed[[n for n,_,t,_ in GROUPS if t==tier]].to_numpy().sum() > 1e-6 and
                served[[n for n,_,t,_ in GROUPS if t>tier]].to_numpy().sum() > 1e-6
                for tier in range(1,5))),
        }
    }

def feeder_loading(served):
    out=[]
    for f in range(1,7):
        names=[n for n,_,_,feeder in GROUPS if feeder==f]
        kw=served[names].sum(axis=1) if names else pd.Series(0,index=served.index)
        # 11 kV, PF=0.9 assumption; apparent power estimate only.
        kva=kw/0.9
        out.append({"Feeder":f,"Peak served (kW)":kw.max(),"Peak apparent power (kVA)":kva.max()})
    return pd.DataFrame(out)
