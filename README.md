# GRIDFLEX | Yuva Yodha

An adapted Streamlit dashboard for the supplied **GRIDFLEX Hybrid Microgrid – Simulation Blocks and Expected Outputs** design.

## Run locally
```bash
python -m venv .venv
# Windows: .venv\Scripts\activate
# macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
python -m streamlit run app.py
```
Open the local URL printed by Streamlit (normally http://localhost:8501).

## Design basis implemented
- 11 kV system; 3,095 kW coincident peak demand
- 2,004.48 kWp PV and 1,600 kW AC inverter clipping
- 20 kW pico-hydro
- 6,000 kWh battery, 1,500 kW converter, 10–90% SOC window
- 2,500 kW maximum grid import
- 15-minute time step (96 steps/day)
- Nine load groups, five priority tiers, six feeder estimates
- Normal reference plus six operating cases: night peak, grid outage, battery unavailable, low solar, hydro sensitivity, feeder fault

## Important limitations
The uploaded specification does not supply measured 15-minute load profiles, nine-group peak allocations, feeder-to-transformer mapping, 13 transformer ratings, or a hydro-flow series. The group allocation weights and load shapes in `gridflex_engine.py` are explicitly provisional synthetic assumptions; the aggregate profile is calibrated to a 3,095 kW coincident peak. Hydro is provisionally treated as continuously available at its rated limit. Replace these assumptions with measured/site-approved data before presenting the results as a real Mangalam feeder prediction.

This is a Level-1 power/energy balance model. It is **not** an 11 kV power-flow, protection, fault-current, harmonic, voltage-stability or islanded-frequency simulation. No physical equipment is controlled.

## Naming
The project identity is **GRIDFLEX | Yuva Yodha**. 
