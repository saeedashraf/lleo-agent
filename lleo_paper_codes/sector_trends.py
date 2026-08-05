#!/usr/bin/env python3
"""
sector_trends.py - which sectors / companies improved in *verifiable* disclosure 2023->2025.

Reads the three run results.csv files, assigns each company a GICS-style sector
(author-curated dict + keyword fallback; best-effort), and computes the corroboration
rate (share of analysed claims the imagery corroborates) per sector per year and the
2023->2025 change. Also matches companies across years (normalising name variants) and
reports per-company change. Emits a grouped-bar figure + LaTeX tables + macros.
"""
from __future__ import annotations
import csv, os, re, unicodedata
from collections import defaultdict, Counter
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
RUNS = {"2023": "outputs/claims_run_20260626_140140_055798",
        "2024": "outputs/claims_run_20260620_025010_557572",
        "2025": "outputs/claims_run_20260630_140828_322445"}
YEAR_COLOR = {"2023": "#4c72b0", "2024": "#55a868", "2025": "#c44e52"}

# Curated sector dict for high-volume / well-known firms (substring, lowercase match).
CURATED = {
    "enel": "Utilities", "iberdrola": "Utilities", "engie": "Utilities", "edp": "Utilities",
    "sse": "Utilities", "terna": "Utilities", "enag": "Utilities", "severn trent": "Utilities",
    "national grid": "Utilities", "red electrica": "Utilities", "united utilities": "Utilities",
    "pennon": "Utilities", "ssen": "Utilities", "verbund": "Utilities", "fortum": "Utilities",
    "munich re": "Financials", "aviva": "Financials", "standard chartered": "Financials",
    "kbc": "Financials", "axa": "Financials", "abrdn": "Financials", "admiral": "Financials",
    "sabadell": "Financials", "bbva": "Financials", "santander": "Financials", "bnp": "Financials",
    "allianz": "Financials", "zurich": "Financials", "intesa": "Financials", "lloyds": "Financials",
    "natwest": "Financials", "bankinter": "Financials", "deutsche bank": "Financials",
    "lvmh": "Consumer Discretionary", "inditex": "Consumer Discretionary", "kering": "Consumer Discretionary",
    "mercedes": "Consumer Discretionary", "bmw": "Consumer Discretionary", "volkswagen": "Consumer Discretionary",
    "stellantis": "Consumer Discretionary", "michelin": "Consumer Discretionary", "adidas": "Consumer Discretionary",
    "associated british foods": "Consumer Staples", "ahold": "Consumer Staples", "unilever": "Consumer Staples",
    "campari": "Consumer Staples", "barry callebaut": "Consumer Staples", "orkla": "Consumer Staples",
    "anheuser": "Consumer Staples", "inbev": "Consumer Staples", "diageo": "Consumer Staples",
    "c&c group": "Consumer Staples", "nestle": "Consumer Staples", "danone": "Consumer Staples",
    "bat": "Consumer Staples", "british american tobacco": "Consumer Staples", "imperial brands": "Consumer Staples",
    "equinor": "Energy", "bp": "Energy", "eni": "Energy", "repsol": "Energy", "galp": "Energy",
    "totalenergies": "Energy", "shell": "Energy", "om v": "Energy", "omv": "Energy",
    "hydro": "Materials", "holcim": "Materials", "arcelormittal": "Materials", "upm": "Materials",
    "bhp": "Materials", "boliden": "Materials", "givaudan": "Materials", "solvay": "Materials",
    "ds smith": "Materials", "billerud": "Materials", "mondi": "Materials", "smurfit": "Materials",
    "antofagasta": "Materials", "anglo american": "Materials", "basf": "Materials", "croda": "Materials",
    "heidelberg": "Materials", "stora enso": "Materials",
    "assa abloy": "Industrials", "bureau veritas": "Industrials", "air france": "Industrials",
    "eiffage": "Industrials", "vinci": "Industrials", "ferrovial": "Industrials", "aena": "Industrials",
    "vestas": "Industrials", "acs": "Industrials", "schneider": "Industrials", "maersk": "Industrials",
    "mærsk": "Industrials", "cnh": "Industrials", "andritz": "Industrials", "bae systems": "Industrials",
    "bouygues": "Industrials", "skanska": "Industrials", "siemens": "Industrials", "lufthansa": "Industrials",
    "asml": "Information Technology", "asm international": "Information Technology", "arm holdings": "Information Technology",
    "capgemini": "Information Technology", "sap": "Information Technology", "infineon": "Information Technology",
    "stmicro": "Information Technology", "nxp": "Information Technology", "atos": "Information Technology",
    "astrazeneca": "Health Care", "novo nordisk": "Health Care", "sanofi": "Health Care",
    "novartis": "Health Care", "roche": "Health Care", "gsk": "Health Care", "bayer": "Health Care",
    "telefonica": "Communication Services", "vodafone": "Communication Services", "orange": "Communication Services",
    "tim ": "Communication Services", "telecom italia": "Communication Services", "kpn": "Communication Services",
    "telia": "Communication Services", "telenor": "Communication Services", "bt group": "Communication Services",
    "british land": "Real Estate", "segro": "Real Estate", "vonovia": "Real Estate", "land securities": "Real Estate",
    "barratt": "Real Estate", "bellway": "Real Estate", "persimmon": "Real Estate",
}
KW = [
    (r"\bbank|banco|banca|bbva|santander|sabadell|paribas|lloyds|natwest|intesa|bankinter", "Financials"),
    (r"insur|assicur|\bre\b|reinsur", "Financials"),
    (r"mining|minerals|metals|steel|mittal|smelt|copper|\bmine\b", "Materials"),
    (r"chemic|chemical", "Materials"),
    (r"paper|packag|pulp|carton", "Materials"),
    (r"energy|oil|petrol|\bgas\b|refin", "Energy"),
    (r"util|electric|\bpower\b|grid|water\b|hydropower", "Utilities"),
    (r"pharma|health|biotech|medic", "Health Care"),
    (r"food|bever|brew|dairy|snack|confection|spirit|winer", "Consumer Staples"),
    (r"tobacco", "Consumer Staples"),
    (r"airlin|airport|airways|aero|logistic|freight|shipping|rail|transport|cargo", "Industrials"),
    (r"construct|cement|engineering|infrastructur|build", "Industrials"),
    (r"semicond|software|technolog|digital|\bit\b|comput", "Information Technology"),
    (r"telecom|telco|mobile|communicat", "Communication Services"),
    (r"auto|motor|vehicle|tyre|tire", "Consumer Discretionary"),
    (r"retail|fashion|apparel|luxury|cosmet", "Consumer Discretionary"),
    (r"real estate|property|reit|homes|developments", "Real Estate"),
]
CURATED.update({
    "prysmian": "Industrials", "svenska cellulosa": "Materials", "arkema": "Materials",
    "investec": "Financials", "swiss prime": "Real Estate", "evonik": "Materials",
    "k+s": "Materials", "christian dior": "Consumer Discretionary", "crh": "Materials",
    "essilor": "Consumer Discretionary", "georg fischer": "Industrials", "h&m": "Consumer Discretionary",
    "partners group": "Financials", "tenaris": "Energy", "brenntag": "Materials", "ubs": "Financials",
    "lanxess": "Materials", "clariant": "Materials", "ericsson": "Information Technology",
    "endesa": "Utilities", "sainsbury": "Consumer Staples", "temenos": "Information Technology",
    "wartsila": "Industrials", "w\u00e4rtsil\u00e4": "Industrials", "hargreaves": "Industrials",
    "carrefour": "Consumer Staples", "glencore": "Materials", "intertek": "Industrials",
    "recordati": "Health Care", "schroders": "Financials", "intermediate capital": "Financials",
    "carlsberg": "Consumer Staples", "deutsche telekom": "Communication Services", "gecina": "Real Estate",
    "guas de portugal": "Utilities", "dcc plc": "Industrials", "inchcape": "Consumer Discretionary",
    "klepierre": "Real Estate", "kl\u00e9pierre": "Real Estate", "porsche": "Consumer Discretionary",
    "reckitt": "Consumer Staples", "swatch": "Consumer Discretionary", "ackermans": "Financials",
    "dassault": "Industrials", "helvetia": "Financials", "tele2": "Communication Services",
    "nokia": "Information Technology", "sap": "Information Technology", "vivendi": "Communication Services",
    "publicis": "Communication Services", "wpp": "Communication Services", "saint-gobain": "Materials",
    "akzonobel": "Materials", "umicore": "Materials", "johnson matthey": "Materials",
    "smith": "Materials", "mondi": "Materials", "billerud": "Materials", "stora": "Materials",
})
KW = KW + [
    (r"capital|invest|asset manage|wealth|sicav|holdings? group|private equity", "Financials"),
    (r"chemie|chimie|specialty chem|coatings|polymer", "Materials"),
    (r"immobil|properties|gecina|reit|real-estate", "Real Estate"),
    (r"telekom|telecom|ericsson|nokia|telco", "Communication Services"),
    (r"semiconduct|electronics|instruments", "Information Technology"),
]

def sector_of(name):
    n = name.lower()
    for key, sec in CURATED.items():
        if key in n:
            return sec
    for pat, sec in KW:
        if re.search(pat, n):
            return sec
    return "Other / Diversified"

def norm_company(name):
    n = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode().lower()
    n = re.sub(r"[^a-z0-9 ]", " ", n)
    n = re.sub(r"\b(plc|sa|nv|ab|ag|se|spa|s a|n v|a s|group|holdings?|corporation|corp|company|co|the|inc|ltd|limited|sme)\b", " ", n)
    return re.sub(r"\s+", " ", n).strip()

def load():
    data = {}
    for y, d in RUNS.items():
        try:
            csv.field_size_limit(10_000_000)
        except OverflowError:
            csv.field_size_limit(2**31 - 1)
        data[y] = list(csv.DictReader(open(os.path.join(HERE, d, "results.csv"), encoding="utf-8")))
    return data

def corro_by(rows, keyfn):
    """key -> (n_analysed, n_true)."""
    agg = defaultdict(lambda: [0, 0])
    for r in rows:
        if r["claim_true"] not in ("TRUE", "FALSE", "UNCERTAIN"):
            continue
        k = keyfn(r)
        agg[k][0] += 1
        if r["claim_true"] == "TRUE":
            agg[k][1] += 1
    return agg

def main():
    D = load()
    # ---- sector-level ----
    sec_year = {y: corro_by(D[y], lambda r: sector_of(r["company"])) for y in D}
    sectors = sorted({s for y in sec_year for s in sec_year[y]})
    # keep sectors with >=15 analysed claims in both 2023 and 2025 for the trend
    keep = [s for s in sectors
            if sec_year["2023"].get(s, [0,0])[0] >= 15 and sec_year["2025"].get(s, [0,0])[0] >= 8]
    def rate(y, s):
        n, t = sec_year[y].get(s, [0, 0])
        return 100 * t / n if n else float("nan")
    keep.sort(key=lambda s: rate("2025", s) - rate("2023", s), reverse=True)

    # figure: grouped bars, sectors x years
    x = np.arange(len(keep)); w = 0.26
    fig, ax = plt.subplots(figsize=(max(8, 1.4*len(keep)), 4.8))
    for j, y in enumerate(["2023", "2024", "2025"]):
        vals = [rate(y, s) for s in keep]
        ax.bar(x + (j-1)*w, vals, w, color=YEAR_COLOR[y], label=y)
    ax.set_xticks(x, [s.replace(" / ", "/\n").replace(" ", "\n", 1) for s in keep], fontsize=8)
    ax.set_ylabel("Corroborated (% of analysed)")
    ax.set_title("Corroboration rate by sector and reporting year")
    ax.legend(title="Year", frameon=False)
    plt.rcParams.update({"axes.spines.top": False, "axes.spines.right": False})
    out = os.path.join(HERE, "outputs", "comparison")
    os.makedirs(out, exist_ok=True)
    for ext in ("png", "pdf"):
        fig.savefig(os.path.join(out, f"sector_trends.{ext}"), dpi=300, bbox_inches="tight")
    plt.close(fig)

    # sector table (LaTeX)
    rows_tex = []
    for s in keep:
        r23, r25 = rate("2023", s), rate("2025", s)
        rows_tex.append((s, sec_year["2023"][s][0], r23, sec_year["2025"][s][0], r25, r25-r23))
    L = [r"\begin{table}[H]", r"\centering\small",
         r"\begin{tabular}{@{}lrrrrr@{}}", r"\toprule",
         r"Sector & $n_{23}$ & 2023 (\%) & $n_{25}$ & 2025 (\%) & $\Delta$ (pp) \\", r"\midrule"]
    for s, n23, r23, n25, r25, d in rows_tex:
        L.append(f"{s} & {n23} & {r23:.1f} & {n25} & {r25:.1f} & {d:+.1f} \\\\")
    L += [r"\bottomrule", r"\end{tabular}",
          r"\caption{Corroboration rate (share of analysed claims corroborated by satellite imagery) "
          r"by sector, 2023 vs.\ 2025. Sectors with at least 15 analysed claims in 2023 and 8 in 2025; "
          r"sector assignment is author-curated and best-effort.}",
          r"\label{tab:sector}", r"\end{table}", ""]
    open(os.path.join(out, "sector_table.tex"), "w").write("\n".join(L))

    # ---- company-level (firms in both 2023 and 2025) ----
    comp = {y: corro_by(D[y], lambda r: norm_company(r["company"])) for y in ("2023", "2025")}
    name_for = {}
    for y in ("2023", "2025"):
        for r in D[y]:
            name_for.setdefault(norm_company(r["company"]), r["company"].strip())
    both = [c for c in comp["2023"] if c in comp["2025"]
            and comp["2023"][c][0] >= 4 and comp["2025"][c][0] >= 4]
    comp_rows = []
    for c in both:
        n23, t23 = comp["2023"][c]; n25, t25 = comp["2025"][c]
        comp_rows.append((name_for[c], n23, 100*t23/n23, n25, 100*t25/n25, 100*t25/n25 - 100*t23/n23))
    comp_rows.sort(key=lambda r: r[5], reverse=True)

    print(f"[sector_trends] sectors plotted: {keep}")
    print("[sector_trends] sector corroboration 2023 -> 2025:")
    for s, n23, r23, n25, r25, d in rows_tex:
        print(f"   {s:28} {r23:5.1f}% -> {r25:5.1f}%  (delta {d:+.1f} pp; n23={n23}, n25={n25})")
    print(f"\n[sector_trends] companies in both 2023 & 2025 with >=4 claims each: {len(comp_rows)}")
    for nm, n23, r23, n25, r25, d in comp_rows[:12]:
        print(f"   {nm[:30]:30} {r23:5.1f}% -> {r25:5.1f}%  (delta {d:+.1f} pp)")

    # macros
    if rows_tex:
        top = max(rows_tex, key=lambda r: r[5])
        M = ["% sector trend macros (sector_trends.py)",
             f"\\newcommand{{\\sectorTopName}}{{{top[0]}}}",
             f"\\newcommand{{\\sectorTopDelta}}{{{top[5]:+.1f}}}"]
        open(os.path.join(out, "sector_stats.tex"), "w").write("\n".join(M)+"\n")
    print("\n[sector_trends] wrote sector_trends.{png,pdf}, sector_table.tex, sector_stats.tex")

if __name__ == "__main__":
    main()
