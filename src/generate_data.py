"""
generate_data.py
----------------
Generates a synthetic portfolio of construction projects and saves it as
CSV files in the project's `data/` folder (one CSV per database table).

All companies and figures are fictional. Any resemblance to real companies
is coincidence.

The data is random, but it is NOT pure noise: a few realistic patterns are
embedded on purpose, so the SQL/Python analysis in later steps has something
real to discover:
  * projects larger than usual for their type tend to run later and over budget;
  * projects exposed to the rainy season suffer more weather delays;
  * a minority of main contractors perform consistently worse;
  * risks that actually occur add both cost and delay.

Usage (from the project root, with the virtual environment active):
    python src/generate_data.py
"""

from __future__ import annotations

from datetime import date, timedelta
from itertools import product
from pathlib import Path

import numpy as np
import pandas as pd

# --------------------------------------------------------------------------
# Settings
# --------------------------------------------------------------------------
SEED = 42                      # same seed -> same dataset (reproducible)
N_PROJECTS = 200
AS_OF = date(2026, 12, 1)      # "today" inside the dataset: nothing is recorded after it
START_RANGE = (date(2021, 1, 1), date(2027, 2, 28))
CANCELLATION_RATE = 0.03
DATA_DIR = Path(__file__).resolve().parents[1] / "data"

rng = np.random.default_rng(SEED)

# --------------------------------------------------------------------------
# Reference data
# --------------------------------------------------------------------------
# city, state, rainy months (used to compute weather exposure)
CITIES = [
    ("Recife", "PE", {4, 5, 6, 7, 8}),
    ("Olinda", "PE", {4, 5, 6, 7, 8}),
    ("Jaboatão dos Guararapes", "PE", {4, 5, 6, 7, 8}),
    ("Caruaru", "PE", {4, 5, 6, 7}),
    ("Salvador", "BA", {4, 5, 6, 7, 8}),
    ("Fortaleza", "CE", {2, 3, 4, 5}),
    ("São Paulo", "SP", {12, 1, 2, 3}),
    ("Belo Horizonte", "MG", {11, 12, 1, 2, 3}),
    ("Curitiba", "PR", {1, 2, 3}),
    ("Porto Alegre", "RS", {5, 6, 9, 10}),
]

# type: (median budget in BRL, (min days, max days), sampling weight)
PROJECT_TYPES = {
    "residential": (4_000_000, (240, 540), 0.30),
    "commercial": (8_000_000, (300, 600), 0.20),
    "infrastructure": (25_000_000, (420, 900), 0.15),
    "industrial": (15_000_000, (300, 700), 0.15),
    "renovation": (1_500_000, (90, 300), 0.20),
}

COST_CATEGORY_SHARE = {
    "materials": 0.38,
    "labor": 0.32,
    "equipment": 0.10,
    "subcontractors": 0.15,
    "permits_admin": 0.05,
}

MILESTONES = [
    ("Foundations", 0.20),
    ("Structure", 0.45),
    ("Envelope and roofing", 0.65),
    ("MEP systems", 0.85),
    ("Finishing and handover", 1.00),
]

RISK_CATEGORIES = [
    "weather",
    "supply_chain",
    "design_change",
    "labor_shortage",
    "regulatory",
    "safety",
]

SUB_SPECIALTIES = ["structural", "electrical", "plumbing", "hvac", "finishing", "earthworks"]

NAME_PREFIXES = [
    "Construtora", "Engenharia", "Obras e Projetos",
    "Edificações", "Empreendimentos", "Serviços Técnicos",
]
NAME_SUFFIXES = [
    "Atlântico", "Horizonte", "Alicerce", "Vértice", "Prumo", "Nordeste",
    "Concreta", "Fundação", "Meridiano", "Esquadro", "Cumeeira", "Travessa",
    "Litoral", "Viaduto", "Arquitrave", "Pórtico", "Batente", "Sapata",
]

N_MAIN_CONTRACTORS = 10
N_SUBCONTRACTORS = 20
N_UNDERPERFORMING_MAIN = 3     # hidden pattern: these main contractors do worse


# --------------------------------------------------------------------------
# Helpers
# --------------------------------------------------------------------------
def rainy_exposure(start: date, days: int, rainy_months: set[int]) -> float:
    """Fraction of the planned period that falls inside the city's rainy months."""
    n_steps = max(1, days // 15)
    hits = 0
    for i in range(n_steps):
        month = (start + timedelta(days=i * 15)).month
        hits += month in rainy_months
    return hits / n_steps


def random_date(lo: date, hi: date) -> date:
    return lo + timedelta(days=int(rng.integers(0, (hi - lo).days + 1)))


def make_contractors() -> tuple[pd.DataFrame, list[int], list[int], set[int]]:
    """Builds the contractors table and returns ids of main/sub contractors
    plus the (hidden) set of underperforming main contractors."""
    combos = [f"{p} {s}" for p, s in product(NAME_PREFIXES, NAME_SUFFIXES)]
    names = rng.choice(combos, size=N_MAIN_CONTRACTORS + N_SUBCONTRACTORS, replace=False)

    rows = []
    for i, name in enumerate(names, start=1):
        if i <= N_MAIN_CONTRACTORS:
            specialty = "general_contractor"
        else:
            specialty = SUB_SPECIALTIES[(i - N_MAIN_CONTRACTORS - 1) % len(SUB_SPECIALTIES)]
        rows.append({"contractor_id": i, "name": name, "specialty": specialty})

    main_ids = list(range(1, N_MAIN_CONTRACTORS + 1))
    sub_ids = list(range(N_MAIN_CONTRACTORS + 1, N_MAIN_CONTRACTORS + N_SUBCONTRACTORS + 1))
    bad_ids = set(rng.choice(main_ids, size=N_UNDERPERFORMING_MAIN, replace=False).tolist())
    return pd.DataFrame(rows), main_ids, sub_ids, bad_ids


# --------------------------------------------------------------------------
# Main generation
# --------------------------------------------------------------------------
def main() -> None:
    contractors, main_ids, sub_ids, bad_ids = make_contractors()
    sub_specialty = dict(zip(contractors["contractor_id"], contractors["specialty"]))

    type_names = list(PROJECT_TYPES)
    type_weights = np.array([PROJECT_TYPES[t][2] for t in type_names])

    projects, links, milestones, costs, risks = [], [], [], [], []
    cost_id = risk_id = milestone_id = 0

    for project_id in range(1, N_PROJECTS + 1):
        # ---- basic attributes ------------------------------------------------
        ptype = rng.choice(type_names, p=type_weights / type_weights.sum())
        median_budget, (dur_lo, dur_hi), _ = PROJECT_TYPES[ptype]
        city, state, rainy_months = CITIES[int(rng.integers(0, len(CITIES)))]

        size_z = float(rng.normal(0, 1))                       # how big vs. its type
        budget = float(np.clip(median_budget * np.exp(0.5 * size_z), 300_000, 120_000_000))
        budget = round(budget, 2)

        planned_days = int(rng.uniform(dur_lo, dur_hi) * (budget / median_budget) ** 0.15)
        planned_days = max(60, planned_days)
        planned_start = random_date(*START_RANGE)
        planned_end = planned_start + timedelta(days=planned_days)
        rain = rainy_exposure(planned_start, planned_days, rainy_months)

        # ---- contractors -----------------------------------------------------
        main_contractor = int(rng.choice(main_ids))
        is_bad = main_contractor in bad_ids
        links.append({"project_id": project_id, "contractor_id": main_contractor,
                      "role": "main_contractor"})
        n_subs = int(rng.integers(1, 4))
        for sub in rng.choice(sub_ids, size=n_subs, replace=False):
            links.append({"project_id": project_id, "contractor_id": int(sub),
                          "role": sub_specialty[int(sub)]})

        # ---- risks (some of them actually happen) ----------------------------
        n_risks = int(rng.integers(2, 6))
        cats = list(rng.choice(RISK_CATEGORIES, size=n_risks, replace=False))
        if rain > 0.3 and "weather" not in cats:
            cats[0] = "weather"
        risk_cost_total = 0.0
        risk_delay_ratio = 0.0
        for cat in cats:
            probability = 0.10 + 0.50 * rain if cat == "weather" else float(rng.uniform(0.05, 0.45))
            probability = round(min(probability, 0.95), 2)
            impact = int(rng.integers(1, 6))
            occurred = bool(rng.random() < probability)
            cost_impact = 0.0
            if occurred:
                cost_impact = round(budget * impact * float(rng.uniform(0.004, 0.012)), 2)
                risk_cost_total += cost_impact
                risk_delay_ratio += impact * 0.006
            risk_id += 1
            risks.append({"risk_id": risk_id, "project_id": project_id, "category": cat,
                          "probability": probability, "impact_level": impact,
                          "occurred": occurred, "cost_impact": cost_impact})

        # ---- how late / how much over budget ---------------------------------
        delay_ratio = (rng.normal(0.06, 0.07) + 0.03 * size_z + 0.12 * rain
                       + (0.15 if is_bad else 0.0) + risk_delay_ratio)
        overrun_ratio = (rng.normal(0.04, 0.05) + 0.04 * size_z
                         + (0.10 if is_bad else 0.0) + risk_cost_total / budget)
        delay_ratio = max(-0.05, float(delay_ratio))
        overrun_ratio = float(np.clip(overrun_ratio, -0.08, 0.60))

        # ---- actual dates and status -----------------------------------------
        start_slip = int(max(0, rng.normal(7, 10)))
        actual_start_full = planned_start + timedelta(days=start_slip)
        actual_days = int(round(planned_days * (1 + delay_ratio)))
        actual_end_full = actual_start_full + timedelta(days=actual_days)
        cancelled = bool(rng.random() < CANCELLATION_RATE)

        record_limit = AS_OF                    # last date we may record facts for
        if actual_start_full > AS_OF:
            status, actual_start, actual_end = "planned", None, None
            record_limit = None
        elif cancelled:
            cancel_date = actual_start_full + timedelta(days=int(actual_days * rng.uniform(0.2, 0.7)))
            if cancel_date > AS_OF:                # cannot cancel in the future
                cancelled = False
        if cancelled and record_limit:
            status, actual_start, actual_end = "cancelled", actual_start_full, cancel_date
            record_limit = min(AS_OF, cancel_date)
        elif record_limit:
            actual_start = actual_start_full
            if actual_end_full <= AS_OF:
                status, actual_end = "completed", actual_end_full
            else:
                status, actual_end = "in_progress", None

        projects.append({
            "project_id": project_id,
            "name": f"{ptype.capitalize()} project {project_id:03d} - {city}",
            "project_type": ptype, "city": city, "state": state, "budget": budget,
            "planned_start": planned_start, "planned_end": planned_end,
            "actual_start": actual_start, "actual_end": actual_end, "status": status,
        })

        if record_limit is None:                  # planned project: no history yet
            continue

        # ---- milestones ------------------------------------------------------
        previous = actual_start_full
        for name, frac in MILESTONES:
            planned_date = planned_start + timedelta(days=round(frac * planned_days))
            noise = 0 if frac == 1.0 else int(rng.normal(0, 5))
            actual_date = actual_start_full + timedelta(days=round(frac * actual_days) + noise)
            actual_date = max(actual_date, previous)
            previous = actual_date
            milestone_id += 1
            milestones.append({
                "milestone_id": milestone_id, "project_id": project_id, "name": name,
                "planned_date": planned_date,
                "actual_date": actual_date if actual_date <= record_limit else None,
            })

        # ---- costs (periodic entries per category) ---------------------------
        n_periods = max(3, round(planned_days / 60))
        shares = rng.dirichlet(np.array(list(COST_CATEGORY_SHARE.values())) * 60)
        for category, share in zip(COST_CATEGORY_SHARE, shares):
            planned_each = budget * float(share) / n_periods
            for k in range(n_periods):
                pos = (k + 0.5) / n_periods
                cost_date = actual_start_full + timedelta(days=round(pos * actual_days))
                if cost_date > record_limit:
                    continue
                noise = max(0.5, float(rng.normal(1.0, 0.10)))
                cost_id += 1
                costs.append({
                    "cost_id": cost_id, "project_id": project_id, "category": category,
                    "planned_amount": round(planned_each, 2),
                    "actual_amount": round(planned_each * (1 + overrun_ratio) * noise, 2),
                    "cost_date": cost_date,
                })

    # ---- save ---------------------------------------------------------------
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    tables = {
        "contractors": contractors,
        "projects": pd.DataFrame(projects),
        "project_contractors": pd.DataFrame(links),
        "milestones": pd.DataFrame(milestones),
        "costs": pd.DataFrame(costs),
        "risks": pd.DataFrame(risks),
    }
    for name, df in tables.items():
        df.to_csv(DATA_DIR / f"{name}.csv", index=False)

    # ---- quick sanity report ------------------------------------------------
    print(f"Files written to: {DATA_DIR}\n")
    for name, df in tables.items():
        print(f"{name:<22}{len(df):>7} rows")
    p = tables["projects"]
    print("\nProjects by status:")
    print(p["status"].value_counts().to_string())
    done = p[p["status"] == "completed"].copy()
    done["delay_days"] = (pd.to_datetime(done["actual_end"]) - pd.to_datetime(done["planned_end"])).dt.days
    print(f"\nCompleted projects: average delay = {done['delay_days'].mean():.0f} days")


if __name__ == "__main__":
    main()