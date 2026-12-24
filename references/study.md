# Study contract

Start with the layout of [the synthetic example](../examples/toy/). Every structure in one study shares the same force field, gases and protocols. Keep separate studies for incompatible parameter sets. Use UTF-8, case-sensitive names and ordinary JSON numbers. Additional top-level study and force-field keys are rejected.

| Input | Meaning |
| --- | --- |
| `temperature_K`, `cutoff_A` | Positive temperature in K and van der Waals cutoff in Å. Ewald electrostatics and CIF charges are explicit. |
| `feed`, `pressures_Pa` | Map of guest names to positive mole fractions summing to one, plus distinct positive total pressures in Pa. Each pressure generates an independent GCMC task per structure. Use `{}` and `[]` together for Widom only. |
| `widom` | List of distinct guest names. Each creates a separate zero-loading insertion task per structure, independent of the pressure grid. Use `[]` for GCMC only. |
| `cycles`, `initialization_cycles` | Production cycles (integer ≥10) and GCMC initialization cycles (integer ≥0). Widom starts empty with zero initialization. No extra equilibration stage. These bounds do not establish adequate sampling. |
| `max_relative_error` | Positive fraction used to flag reported uncertainty and block drift. Set a study-specific threshold before looking at rankings. |
| `models` | One reference per guest. Give a traceable `source`, ordered pseudo-atom `sites`, and `distances_A` for pairs (0,1), (0,2), …, (1,2), … in that order. A single site uses an empty list. |

## Model provenance

Use an independent reference for each geometry. Generating expected distances from the candidate file makes the check circular. For example, the [NIST TraPPE nitrogen benchmark](https://www.nist.gov/mml/csd/chemical-informatics-group/benchmark-results-trappe-nitrogen) specifies a 1.10 Å N–N separation. Sites ordered N, center, N have distances 0.55, 1.10 and 0.55 Å. The example borrows only that geometry. Its interaction parameters are invented.

Each `GAS.json` supplies rigid `pseudoAtoms` with Cartesian positions in Å, critical temperature and pressure, and an acentric factor. Site names must resolve to non-framework types. The script checks the full distance matrix within 0.000001 Å and molecular neutrality within 0.000001 e. It does not check a model publication or validate the critical constants against a database.

Use `force_field.json` with unique matching `PseudoAtoms` and `SelfInteractions`. Use shifted Lorentz–Berthelot mixing without tails, positive Lennard-Jones parameters (ε/kB in K and σ in Å), or an explicit `none` with two zeros. Review parameter sources and site assignments separately. The generator uses unit fugacity coefficients and ideal gas Rosenbluth weights, an empty starting configuration and fixed move weights. Confirm these assumptions before a production run.

## Structures

Provide one `structures/STEM.cif` per fully expanded P1 cell. The reader accepts a narrow subset with explicit P1 metadata, six cell parameters, an optional identity symmetry loop and one site loop. Use one tag or one complete data row per line. Use plain numeric values without standard uncertainties. Include atom labels, type symbols matching framework types, fractional x/y/z in [0,1), and `_atom_site_charge` in e. Occupancy must be one if present. Supply neutral cells (absolute residual ≤0.001 e) with nonzero site charges. Record charge assignment method, software version and structure provenance separately.

The cell multiplier along each axis is the ceiling of twice the cutoff divided by the corresponding perpendicular height. This accounts for skew angles. Inspect large multipliers for memory cost. The reader does not expand symmetry, resolve disorder, assign atom types or test chemical plausibility of interatomic distances.

## Comparing staged inputs

Run `python3 scripts/workflow.py compare STUDY STEM GCMC_CASE WIDOM_CASE`. Each case needs `framework.cif`, `simulation.json`, `force_field.json` and the guest files it uses. The two simulation specifications must agree with the generator's profile, including explicit `UseChargesFrom` set to `CIF_File`. The input CIF, force field and relevant molecule files must match the study byte for byte. A mismatch may reflect formatting. Inspect differences before deciding on a rerun.


## CO₂/Xe mixture selectivity

For a single GCMC task at a specified pressure, define the CO₂-over-Xe
adsorption selectivity as `S = (q_CO2 / q_Xe) / (y_CO2 / y_Xe)`, where
`q` is the absolute loading in mol/kg-framework and `y` is the dimensionless
feed mole fraction. The resulting selectivity is dimensionless. It is not an
estimate of Xe recovery.

Use `mixture_selectivity(row, feed)` from `scripts/validation.py`. Pass a task
row from `workflow.status` and the audited feed map from that same task's study,
not a feed from another run. The function returns a dictionary with `value`,
`unit`, `Pa`, `state` and a copy of `flags`. Keep the original task and study
with the result to retain its provenance.

Only `checked` and `review` GCMC results are accepted. A review result remains
flagged; the calculation does not establish convergence or propagate loading
uncertainties. Widom and other task states, missing guests, non-matching guest
sets, incompatible loading units, nonpositive or nonfinite CO₂/Xe loadings
and invalid feed fractions raise `ValueError`. No epsilon is added to a zero
loading or feed fraction.

For synthetic loadings `q_CO2 = 2` and `q_Xe = 1` mol/kg-framework, with
`y_CO2 = 0.25` and `y_Xe = 0.75`, the formula gives `2 / (1/3) = 6`.
If Xe loading is zero, selectivity is undefined and the function rejects the
record. This calculation also works with additional guests in the audited feed,
using the CO₂ and Xe pair from the same mixture.
