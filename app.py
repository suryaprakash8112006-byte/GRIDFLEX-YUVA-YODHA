"""GRIDFLEX | Yuva Yodha — 11 kV hybrid microgrid simulation dashboard.
Run: python -m streamlit run app.py
"""
import io, os
import numpy as np
import pandas as pd
import plotly.graph_objects as go
import streamlit as st
import gridflex_engine as ge

st.set_page_config(page_title="GRIDFLEX | Yuva Yodha", page_icon="⚡", layout="wide")
NAVY, TEAL, AMBER, RED = "#17365D", "#159A8C", "#E6A23C", "#C0392B"
st.markdown("""<style>
.main .block-container{padding-top:1.2rem}
.hero{padding:1.25rem 1.5rem;border-radius:14px;background:linear-gradient(110deg,#102b4e,#176b73);color:white}
.hero h1{color:white;margin:0;font-size:2.2rem}.hero p{color:#e7f3f5;margin:.25rem 0 0}
.small-note{font-size:.88rem;color:#64748b}
</style>""", unsafe_allow_html=True)
st.markdown('<div class="hero"><h1>⚡ GRIDFLEX</h1><p>YUVA YODHA · 11 kV Hybrid Microgrid Digital Twin</p></div>', unsafe_allow_html=True)
st.caption("Mangalam design adaptation | 15-minute energy-balance simulation | research prototype, not live grid control")

@st.cache_data(show_spinner=False)
def read_csv_bytes(b):
    return ge.read_power_csv(b)

hourly_path="data/POWER_Point_Hourly_20260101_20261019_011d10N_077d27E_LST.csv"
daily_path="data/POWER_Point_Daily_20260101_20261019_011d10N_077d27E_LST.csv"
with st.sidebar:
    st.title("Yuva Yodha")
    st.caption("GRIDFLEX control room")
    st.subheader("Solar resource")
    uploaded=st.file_uploader("Replace NASA POWER hourly CSV",type=["csv"])
    st.subheader("Design settings")
    pv=st.number_input("PV capacity (kWp)",500.0,5000.0,ge.PV_KWP,10.0)
    inverter=st.number_input("PV AC inverter limit (kW)",100.0,4000.0,ge.PV_AC_KW,10.0)
    hydro=st.number_input("Pico-hydro limit (kW)",0.0,500.0,ge.HYDRO_KW,1.0)
    batt=st.number_input("Battery capacity (kWh)",500.0,30000.0,ge.BATTERY_KWH,100.0)
    pcs=st.number_input("Battery converter (kW)",100.0,10000.0,ge.PCS_KW,50.0)
    cap=st.number_input("Grid import limit (kW)",100.0,10000.0,ge.GRID_CAP_KW,50.0)
    initial=st.slider("Initial battery SOC (%)",10,90,50)
    st.caption("SOC operating window: 10–90%")
    scenario=st.selectbox("Operating scenario",["Normal operation","Night peak","Grid outage","Battery unavailable","Low solar","Hydro sensitivity","Feeder fault"])
    st.caption("Scenario B outage window: 17:00–20:00. Scenario F disconnects feeder 3.")

if uploaded:
    raw=uploaded.getvalue()
elif os.path.exists(hourly_path):
    raw=open(hourly_path,"rb").read()
else:
    st.error("NASA POWER hourly CSV is missing. Upload the source file in the sidebar.")
    st.stop()
hourly=read_csv_bytes(raw)
required={"YEAR","MO","DY","HR","ALLSKY_SFC_SW_DWN"}
if not required.issubset(hourly.columns):
    st.error("CSV is missing required NASA POWER columns: "+", ".join(sorted(required-set(hourly.columns))))
    st.stop()
dates=pd.to_datetime(dict(year=hourly.YEAR,month=hourly.MO,day=hourly.DY))
unique_dates=sorted(dates.unique())
day_options=[pd.Timestamp(x) for x in unique_dates]
chosen=st.sidebar.selectbox("Solar day",day_options,index=min(0,len(day_options)-1),format_func=lambda x:x.strftime("%d %b %Y"))
day_df=hourly.loc[dates==chosen].sort_values("HR")
cfg=ge.Config(pv_kwp=pv,pv_ac_kw=inverter,hydro_kw=hydro,battery_kwh=batt,pcs_kw=pcs,grid_cap_kw=cap,soc_initial=initial)
solar=ge.solar_15min(day_df,cfg)
# Align a selected solar day to a 24-hour 96-step simulation.
if len(solar)<96: solar=np.pad(solar,(0,96-len(solar)))
solar=solar[:96]
if scenario=="Night peak":
    solar=np.zeros(96)
result=ge.run_simulation(solar,cfg,scenario)
m=result["metrics"]
tabs=st.tabs(["Overview","Dispatch","Priority & feeders","Scenario analysis","Design basis & validation"])

with tabs[0]:
    st.subheader("System performance")
    cards=st.columns(4)
    cards[0].metric("Coincident peak design","3,095 kW")
    cards[1].metric("Maximum grid import",f"{m['Maximum grid import (kW)']:,.0f} kW",f"Limit {cap:,.0f} kW")
    cards[2].metric("Critical-load service",f"{m['Critical-load service (%)']:.1f}%")
    cards[3].metric("Unserved energy",f"{m['Unserved energy (MWh)']:.2f} MWh")
    st.markdown("### Power balance")
    fig=go.Figure()
    fig.add_trace(go.Scatter(x=ge.H,y=result["total"],name="Demand",line=dict(color=NAVY,width=3)))
    fig.add_trace(go.Scatter(x=ge.H,y=result["served_total"],name="Served load",line=dict(color=TEAL,width=3)))
    fig.add_trace(go.Scatter(x=ge.H,y=result["pv"],name="Solar PV",line=dict(color=AMBER)))
    fig.add_trace(go.Scatter(x=ge.H,y=result["hydro"],name="Pico-hydro",line=dict(color="#6B8E23")))
    fig.add_trace(go.Scatter(x=ge.H,y=result["grid"],name="Grid import",line=dict(color="#6C63A8")))
    fig.add_hline(y=cap,line_dash="dash",line_color=RED,annotation_text="Grid import cap")
    fig.update_layout(template="plotly_white",height=410,xaxis_title="Hour",yaxis_title="Power (kW)",legend_orientation="h")
    st.plotly_chart(fig,use_container_width=True)
    st.info("The nine-group demand profile is synthetic and normalized to the 3,095 kW coincident-peak design basis. Replace it with measured 15-minute feeder data before treating results as site predictions.")

with tabs[1]:
    st.subheader("Battery and grid dispatch")
    f=go.Figure()
    f.add_trace(go.Bar(x=ge.H,y=result["charge"],name="Battery charge"))
    f.add_trace(go.Bar(x=ge.H,y=-result["discharge"],name="Battery discharge"))
    f.add_trace(go.Scatter(x=ge.H,y=result["soc"],name="SOC (kWh)",yaxis="y2",line=dict(color=NAVY,width=3)))
    f.update_layout(template="plotly_white",height=390,barmode="relative",xaxis_title="Hour",yaxis_title="Power (kW)",yaxis2=dict(title="SOC (kWh)",overlaying="y",side="right",range=[0,batt]))
    st.plotly_chart(f,use_container_width=True)
    st.dataframe(pd.DataFrame({"Hour":ge.H,"Demand (kW)":result["total"],"PV (kW)":result["pv"],"Hydro (kW)":result["hydro"],"Grid (kW)":result["grid"],"Charge (kW)":result["charge"],"Discharge (kW)":result["discharge"],"SOC (kWh)":result["soc"],"Curtailment (kW)":result["curtail"]}).round(2),hide_index=True)
    csv=pd.DataFrame({"Hour":ge.H,"Demand_kW":result["total"],"Served_kW":result["served_total"],"PV_kW":result["pv"],"Hydro_kW":result["hydro"],"Grid_kW":result["grid"],"Charge_kW":result["charge"],"Discharge_kW":result["discharge"],"SOC_kWh":result["soc"],"Curtailment_kW":result["curtail"]}).to_csv(index=False).encode()
    st.download_button("Download 15-minute dispatch CSV",csv,"yuva_yodha_dispatch.csv","text/csv")

with tabs[2]:
    st.subheader("Load served by priority group")
    demand=result["demand"].sum()*ge.DT_H
    served=result["served"].sum()*ge.DT_H
    df=pd.DataFrame({"Group":demand.index,"Tier":[x[2] for x in ge.GROUPS],"Demand (MWh)":demand.values/1000,"Served (MWh)":served.values/1000})
    df["Service (%)"]=100*df["Served (MWh)"]/df["Demand (MWh)"].replace(0,np.nan)
    st.dataframe(df.round(2),hide_index=True)
    st.subheader("Six-feeder loading estimate")
    st.dataframe(ge.feeder_loading(result["served"]).round(1),hide_index=True)
    st.caption("Feeder apparent power uses an assumed 0.90 power factor. Transformer loading cannot be validated until the 13 transformer ratings and group-to-transformer mapping are supplied.")

with tabs[3]:
    st.subheader("Compare operating scenarios")
    scenarios=["Normal operation","Night peak","Grid outage","Battery unavailable","Low solar","Hydro sensitivity","Feeder fault"]
    rows=[]
    for s in scenarios:
        r=ge.run_simulation(solar,cfg,s)
        rows.append({"Scenario":s,**r["metrics"]})
    st.dataframe(pd.DataFrame(rows).round(2),hide_index=True)
    st.caption("A–F cases map to the supplied specification: night peak, grid outage, battery unavailable, low solar, hydro sensitivity and feeder fault. Normal operation is included as a reference case.")

with tabs[4]:
    st.subheader("Supplied design basis")
    st.table(pd.DataFrame([
        ["Network nominal voltage","11 kV"],
        ["Coincident peak demand","3,095 kW"],
        ["Solar PV","2,004.48 kWp DC / 1,600 kW AC inverter limit"],
        ["Pico-hydro","20 kW maximum"],
        ["Battery","6,000 kWh nominal / 1,500 kW converter"],
        ["Grid import cap","2,500 kW"],
        ["Simulation time step","15 minutes (96 steps/day)"],
        ["SOC operating window","10%–90%"],
        ["Feeder / transformer structure","6 feeders / 13 transformers"],
    ],columns=["Parameter","Design value"]))
    st.subheader("Performance indicators")
    st.dataframe(pd.DataFrame({"Indicator":list(m.keys()),"Current result":list(m.values())}),hide_index=True)
    st.warning("Model scope: Level-1 energy/power balance only. It does not calculate 11 kV bus voltage, feeder voltage drops, fault current, protection coordination, THD or islanded frequency. Those need a separate validated load-flow / dynamic network model.")
    st.markdown("**Improvements included:** 15-minute time resolution; explicit PV DC/AC clipping; priority-tier load allocation; SOC bounds and converter limits; six-feeder estimates; scenario comparison; downloadable dispatch; input validation; and clear separation of sourced design values from synthetic load assumptions.")
    st.markdown("**Important data gap:** the supplied specification names nine consumer groups, six feeders and 13 transformers but does not provide group peak allocations, feeder connectivity, transformer ratings, measured load curves, or a hydro-flow time series. Current allocations/profiles and constant hydro availability are provisional assumptions.")

# footer
st.divider()
st.caption("GRIDFLEX · YUVA YODHA | Academic digital twin | No real equipment is controlled.")
