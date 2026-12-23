"""Final energies from ORCA, Gaussian and GAMESS output files, in Hartree.

Only the last value of each kind is taken: an optimisation prints one per
step, and the converged structure's comes last. A correlated method prints its
own energy after the SCF one it starts from; that one is taken, never the SCF
energy in its place. The patterns follow the ones the MoleditPy result
analyzers use for the same programs.
"""

from __future__ import annotations

import hashlib
import os
import re
import unicodedata

KCAL_PER_HARTREE = 627.5094740631

QUANTITY_E = "E"
QUANTITY_H = "H"
QUANTITY_G = "G"
QUANTITIES = {
    QUANTITY_E: "Electronic energy (E)",
    QUANTITY_H: "Enthalpy (H)",
    QUANTITY_G: "Gibbs free energy (G)",
}

_FLOAT = r"(-?\d+\.\d+(?:[eEdD][-+]?\d+)?)"

# A wave function that is not converged is noted on this line, before or after the number.
_ORCA_E = re.compile(r"^\s*FINAL SINGLE POINT ENERGY\s+(?:\([^()]*\)\s*)?" + _FLOAT)
_ORCA_H = re.compile(r"^\s*Total Enthalpy\s+\.\.\.\s+" + _FLOAT + r"\s+Eh")
_ORCA_G = re.compile(r"^\s*Final Gibbs free energy\s+\.\.\.\s+" + _FLOAT + r"\s+Eh")

_GAUSSIAN_E = re.compile(r"^\s*SCF Done:\s+E\((\S+)\)\s+=\s+" + _FLOAT)
_GAUSSIAN_H = re.compile(r"^\s*Sum of electronic and thermal Enthalpies=\s+" + _FLOAT)
_GAUSSIAN_G = re.compile(r"^\s*Sum of electronic and thermal Free Energies=\s+" + _FLOAT)
_G_VALUE = r"\s*(-?\d*\.\d+(?:[eEdD][-+]?\d+)?)"
# The total energies of the methods beyond the SCF, as (name, value). A higher
# method prints those it builds on first, so the last one is the job's own.
_GAUSSIAN_METHODS = (
    re.compile(r"\bEU(MP[23])\s*=" + _G_VALUE),
    re.compile(r"\bU(MP4\(\w+\))\s*=" + _G_VALUE),
    re.compile(r"\bE2\([^()]+\)\s*=.*\bE\(([^()]+)\)\s*=" + _G_VALUE),  # double hybrids
    re.compile(r"Wavefunction amplitudes converged\. E\((Corr)\)=" + _G_VALUE),
    re.compile(r"^\s*((?:CCSD|QCISD|BD)\(T\w*\))\s*=" + _G_VALUE),
)
_GAUSSIAN_EXCITED = re.compile(r"^\s*Total Energy, E\(([^()]+)\)\s*=" + _G_VALUE)
# Whole-system energies of jobs whose SCF energies are those of layers or fragments.
_GAUSSIAN_WHOLE = re.compile(
    r"^\s*(ONIOM|Counterpoise)(?:: extrapolated| corrected) energy\s*=" + _G_VALUE
)
_GAUSSIAN_PARTS = re.compile(r"\b(?:ONIOM|Counterpoise)\b", re.IGNORECASE)
# The summary of a composite method (G4, CBS-QB3, W1 ...); its 0 K energy has the ZPE in it.
_COMPOSITE_ZPE = re.compile(r"^\s*E\(ZPE\)=" + _G_VALUE)
_COMPOSITE_0K = re.compile(r"^\s*(\S+)\s*\(0 K\)=" + _G_VALUE)
_COMPOSITE_HG = re.compile(
    r"^\s*(\S+)\s+Enthalpy=" + _G_VALUE + r"\s+\S+\s+Free Energy=" + _G_VALUE
)

# Keywords in the route. "/" before a name means it is a basis set.
_KEYWORD = r"(?<![\w/=+*-])"
_ROUTE_COMPOSITE = re.compile(
    _KEYWORD + r"((?:RO)?CBS-\w+|G[1-4](?:MP[23]|B3)*|W1(?:U|BD|RO)?)(?![\w-])", re.IGNORECASE
)
_ROUTE_CORRELATED = re.compile(
    _KEYWORD + r"(?:RO|R|U)?(?:(?:EOM)?CCSD|CCD|QCISD|CISD|CID|BD|MP[2-5](?:S?DT?Q)?|\w*2PLYP\w*"
    r"|DSDPBEP86\w*|PBE0DH\w*|PBEQIDH\w*)(?![A-Z])",
    re.IGNORECASE,
)
_ROUTE_CLUSTER = re.compile(r"QCISD|CISD|CCSD|CCD|CID|BD", re.IGNORECASE)
_ROUTE_TRIPLES = re.compile(
    _KEYWORD + r"(?:RO|R|U)?(?:CCSD|QCISD|BD)=?\((?:[^()]*,)?\s*TQ?\s*[,)]", re.IGNORECASE
)
_ROUTE_ITERATIVE = re.compile(
    _KEYWORD + r"(?:RO|R|U)?(?:(?:EOM)?CCSD|CCD|QCISD|CISD|CID|BD)(?![A-Z])", re.IGNORECASE
)
_ROUTE_BEYOND_MP2 = re.compile(_KEYWORD + r"(?:RO|R|U)?MP[345](?:S?DT?Q)?(?![A-Z])", re.IGNORECASE)
_ROUTE_MOVES = re.compile(r"\b(?:[fp]?opt|freq|force|irc)\b", re.IGNORECASE)
# What Gaussian writes itself in the later steps of one job (Opt Freq, G4 ...).
_ROUTE_GENERATED = re.compile(r"Geom=AllCheck Guess=TCheck SCRF=Check", re.IGNORECASE)

_GAMESS_E = re.compile(r"^\s*FINAL\s+(\S+)\s+ENERGY IS\s+" + _FLOAT)
_GAMESS_LEVEL = re.compile(r"^\s*MPLEVL=\s*(\d+)\s+CITYP\s*=.*\bCCTYP\s*=\s*(\S+)")
_GAMESS_MP2 = re.compile(r"^\s*E\((MP2)\)=\s*" + _FLOAT)
_GAMESS_SCS = re.compile(r"^\s*(SCS-MP2)=\s*" + _FLOAT)
_GAMESS_CC = re.compile(r"^\s*COUPLED-CLUSTER ENERGY E\(\s*(.+?)\s*\)\s*=\s*" + _FLOAT)
_GAMESS_NUMERICAL_HESSIAN = re.compile(r"^\s*METHOD=(?:SEMINUM|NUMERIC|FULLNUM)\b")
# Runs over many structures, where the first energy is not the one of the last structure.
_GAMESS_PATH = re.compile(r"\bRUNTYP\s*=\s*(?:IRC|DRC|MD|MEX|SURFACE)\b")
_GAMESS_THERMO = re.compile(r"THERMOCHEMISTRY AT T=")
_GAMESS_ROW = re.compile(r"^\s*TOTAL\s+(-?\d+\.\d+)\s+(-?\d+\.\d+)\s+(-?\d+\.\d+)")


# What the programs print about how a calculation went, by program:
# (normal end, SCF failed, SCF converged, geometry failed, geometry converged).
# An SCF note stands before the energy it belongs to.
_ENDINGS = {
    "ORCA": (
        re.compile(r"ORCA TERMINATED NORMALLY"),
        re.compile(
            r"SCF NOT CONVERGED|FINAL SINGLE POINT ENERGY.*not fully converged", re.IGNORECASE
        ),
        re.compile(r"SCF CONVERGED AFTER", re.IGNORECASE),
        re.compile(r"OPTIMIZATION DID NOT CONVERGE", re.IGNORECASE),
        re.compile(r"HURRAY|OPTIMIZATION HAS CONVERGED", re.IGNORECASE),
    ),
    "Gaussian": (
        re.compile(r"^ Normal termination of Gaussian"),
        re.compile(r"Convergence criterion not met"),
        None,
        re.compile(r"^\s*Optimization stopped\."),
        re.compile(r"Optimization completed\.|Stationary point found"),
    ),
    "GAMESS": (
        re.compile(r"EXECUTION OF GAMESS TERMINATED NORMALLY"),
        re.compile(r"SCF IS UNCONVERGED"),
        None,
        re.compile(r"FAILURE TO LOCATE STATIONARY POINT|GEOMETRY SEARCH IS NOT CONVERGED"),
        re.compile(r"EQUILIBRIUM GEOMETRY LOCATED|SADDLE POINT LOCATED"),
    ),
}
_ENERGY_LINES = {"ORCA": _ORCA_E, "Gaussian": _GAUSSIAN_E, "GAMESS": _GAMESS_E}
_JOB_STARTS = re.compile(
    r"Entering Gaussian System|Proceeding to internal job step|GAMESS VERSION|"
    r"GEOMETRY OPTIMIZATION CYCLE"
)


class OutputError(ValueError):
    """The file holds no energy of the kind asked for."""


def _number(text: str) -> float:
    return float(text.replace("D", "E").replace("d", "e"))


def detect_program(lines: list[str]) -> str:
    head = "\n".join(lines[:400])
    if "O   R   C   A" in head:
        return "ORCA"
    if "Gaussian, Inc." in head or "Entering Gaussian System" in head:
        return "Gaussian"
    if "GAMESS" in head:
        return "GAMESS"
    for line in lines:
        if _ORCA_E.match(line):
            return "ORCA"
        if _GAUSSIAN_E.match(line):
            return "Gaussian"
        if _GAMESS_E.match(line):
            return "GAMESS"
    raise OutputError("Not an ORCA, Gaussian or GAMESS output file.")


def _last(pattern: re.Pattern, lines: list[str]) -> float | None:
    value = None
    for line in lines:
        match = pattern.match(line)
        if match:
            value = _number(match.group(1))
    return value


def _split(lines: list[str], starts: str, ends: str = "") -> list[list[str]]:
    """The jobs of a file: a new one begins at a start line and after an end line."""
    jobs: list[list[str]] = [[]]
    for line in lines:
        if starts in line:
            jobs.append([])
        jobs[-1].append(line)
        if ends and ends in line:
            jobs.append([])
    return [job for job in jobs if job]


def _gaussian_route(job: list[str]) -> str:
    """The route of a job step; Gaussian may break a long one in mid-word."""
    for i, line in enumerate(job):
        if line.startswith(" #"):
            route = []
            for row in job[i:]:
                if row.strip().startswith("---"):
                    break
                route.append(row[1:])
            return "".join(route)
    return ""


def _is_lower_step(name: str, route: str) -> bool:
    """True for a method that a higher one in the route only builds on."""
    if _ROUTE_TRIPLES.search(route):
        return "(T" not in name
    if _ROUTE_ITERATIVE.search(route):
        return name.startswith("MP")
    return name == "MP2" and bool(_ROUTE_BEYOND_MP2.search(route))


def _gaussian_energy(job: list[str], route: str) -> tuple[tuple[float, str] | None, str]:
    """((energy, method) of one job step or None, what is missing when it is not there)."""
    scf = method = excited = whole = None
    for line in job:
        if "=" not in line:
            continue
        if match := _GAUSSIAN_E.match(line):
            scf = _number(match.group(2)), match.group(1)
            continue
        if match := _GAUSSIAN_EXCITED.match(line):
            excited = _number(match.group(2)), match.group(1) + " excited state"
            continue
        if match := _GAUSSIAN_WHOLE.match(line):
            whole = _number(match.group(2)), match.group(1)
            continue
        for pattern in _GAUSSIAN_METHODS:
            if match := pattern.search(line):
                name = match.group(1)
                if name.startswith("MP4") and re.search(r"MP3", route, re.IGNORECASE):
                    break  # a by-product of an MP3 job
                if name == "Corr":
                    cluster = _ROUTE_CLUSTER.search(route)
                    name = cluster.group().upper() if cluster else "coupled cluster"
                if not _is_lower_step(name, route):
                    method = _number(match.group(2)), name
                break
    if whole:
        return whole, ""
    if scf and _GAUSSIAN_PARTS.search(route):
        return None, "ONIOM or counterpoise energy"
    # A single point lists excited states above its ground state; an excited state that
    # is optimised or differentiated is the job's subject.
    if excited and _ROUTE_MOVES.search(route):
        return excited, ""
    if method:
        return method, ""
    if scf and _ROUTE_CORRELATED.search(route):
        return None, "energy of the correlated method"
    return scf, ""


def _gaussian_composite(job: list[str]) -> dict[str, tuple[float, str]]:
    """E, H and G of the summary a composite method ends with, if it is there."""
    found = {}
    zpe = None
    for line in job:
        if match := _COMPOSITE_ZPE.match(line):
            zpe = _number(match.group(1))
        elif (match := _COMPOSITE_0K.match(line)) and zpe is not None:
            name = match.group(1)
            found[QUANTITY_E] = _number(match.group(2)) - zpe, f"{name} without ZPE"
        elif match := _COMPOSITE_HG.match(line):
            name = match.group(1)
            found[QUANTITY_H] = _number(match.group(2)), name
            found[QUANTITY_G] = _number(match.group(3)), name
    return found


def _read_gaussian(lines: list[str]) -> tuple[dict[str, tuple[float, str]], str]:
    found: dict[str, tuple[float, str]] = {}
    missing = ""
    composite = None  # a composite method whose summary has not come yet
    for job in _split(lines, "Entering Gaussian System", "Normal termination of Gaussian"):
        route = _gaussian_route(job)
        generated = bool(_ROUTE_GENERATED.search(route))
        named = _ROUTE_COMPOSITE.search(route)
        if named:
            composite = named.group(1).upper()
        elif route and not generated:
            composite = None
        summary = _gaussian_composite(job)
        if summary:
            found.update(summary)
            composite, missing = None, ""
            continue
        if composite:
            # The component jobs' energies and thermochemistry are not the method's.
            found.clear()
            missing = f"final {composite} energies"
            continue
        energy, lacks = _gaussian_energy(job, route)
        if energy:
            found[QUANTITY_E] = energy
            missing = ""
        elif lacks and not (generated and QUANTITY_E in found):
            found.pop(QUANTITY_E, None)
            missing = lacks
        for quantity, pattern in ((QUANTITY_H, _GAUSSIAN_H), (QUANTITY_G, _GAUSSIAN_G)):
            value = _last(pattern, job)
            if value is not None:
                found[quantity] = value, ""
    return found, missing


def _gamess_corrections(lines: list[str]) -> tuple[float, float] | None:
    """(H - E, G - E) in Hartree from the kcal/mol TOTAL row below a table's heading."""
    in_kcal = False
    for line in lines:
        if "KCAL/MOL" in line and "CAL/MOL-K" in line:
            in_kcal = True
        elif in_kcal and (match := _GAMESS_ROW.match(line)):
            h, g = float(match.group(2)), float(match.group(3))
            return h / KCAL_PER_HARTREE, g / KCAL_PER_HARTREE
    return None


def _read_gamess_job(job: list[str]) -> tuple[dict[str, tuple[float, str]], str]:
    level = ""  # the job's method beyond the SCF
    scs = any(re.search(r"\bSCSPT\s*=\s*SCS\b", line) for line in job)
    raman = any(re.search(r"\bRUNTYP\s*=\s*RAMAN\b", line) for line in job)
    # Numerical derivatives run the whole method again at displaced geometries (or in
    # electric fields, for Raman). The first energy is the one of the structure itself.
    numerical = raman or (
        any(re.search(r"\bNUMGRD\s*=\s*T\b", line) for line in job)
        and not any(_GAMESS_PATH.search(line) for line in job)
    )
    energy = None
    first_only, seen, skip, located = numerical, False, False, False
    found: dict[str, tuple[float, str]] = {}
    for i, line in enumerate(job):
        if match := _GAMESS_LEVEL.match(line):
            if match.group(1) == "2":
                level = "MP2"
            elif match.group(2) != "NONE":
                level = match.group(2)
        elif match := _GAMESS_E.match(line):
            skip = first_only and seen
            seen = True
            if not float(match.group(2)):
                energy = None  # GAMESS prints 0 for an SCF that did not converge
            elif not skip and not level:
                energy = _number(match.group(2)), match.group(1)
        elif match := (_GAMESS_SCS if scs else _GAMESS_MP2).match(line) or _GAMESS_CC.match(line):
            if not skip and level:
                energy = _number(match.group(2)), match.group(1)
        elif _GAMESS_NUMERICAL_HESSIAN.match(line) and not located:
            first_only, seen = True, False
        elif "BEGINNING GEOMETRY SEARCH POINT NSERCH" in line:
            first_only, seen, located = numerical, False, False
        elif "EQUILIBRIUM GEOMETRY LOCATED" in line or "SADDLE POINT LOCATED" in line:
            # A numerical hessian that follows starts at a displaced geometry at once.
            first_only = seen = located = True
        elif _GAMESS_THERMO.search(line) and energy:
            # GAMESS prints corrections, not totals: they go with the energy of this structure.
            corrections = _gamess_corrections(job[i:])
            if corrections:
                found[QUANTITY_H] = energy[0] + corrections[0], energy[1]
                found[QUANTITY_G] = energy[0] + corrections[1], energy[1]
    if energy:
        found[QUANTITY_E] = energy
    return found, f"{level} energy" if level and seen and not energy else ""


def _read_gamess(lines: list[str]) -> tuple[dict[str, tuple[float, str]], str]:
    found: dict[str, tuple[float, str]] = {}
    missing = ""
    for job in _split(lines, "GAMESS VERSION"):
        values, lacks = _read_gamess_job(job)
        if lacks:
            found.clear()  # not another job's energy in place of this one's
        if values or lacks:
            missing = lacks
        found.update(values)
    return found, missing


def _read(lines: list[str]) -> tuple[str, dict[str, tuple[float, str]], str]:
    """(program, {quantity: (Hartree, method)}, an energy the job should have but lacks)."""
    program = detect_program(lines)
    if program == "Gaussian":
        return (program, *_read_gaussian(lines))
    if program == "GAMESS":
        return (program, *_read_gamess(lines))
    patterns = {QUANTITY_E: _ORCA_E, QUANTITY_H: _ORCA_H, QUANTITY_G: _ORCA_G}
    values = {quantity: _last(pattern, lines) for quantity, pattern in patterns.items()}
    return program, {k: (v, "") for k, v in values.items() if v is not None}, ""


def energies(lines: list[str]) -> tuple[str, dict[str, float]]:
    """(program, {quantity: Hartree}) with whatever the file has."""
    program, found, _missing = _read(lines)
    return program, {k: found[k][0] for k in QUANTITIES if k in found}


def problem(program: str, lines: list[str]) -> str:
    """Why the last calculation in the file cannot be trusted, or "" if nothing says so."""
    normal, scf_failed, scf_converged, geometry_failed, geometry_converged = _ENDINGS[program]
    ended = scf_noted = bad_scf = bad_geometry = False
    for line in lines:
        if normal.search(line):
            ended = True
        elif geometry_failed.search(line):
            bad_geometry = True
        elif geometry_converged.search(line):
            bad_geometry = False
        elif scf_converged is not None and scf_converged.search(line):
            scf_noted = False
        elif match := _JOB_STARTS.search(line):
            ended = False
            if match.group() in ("Entering Gaussian System", "GAMESS VERSION"):
                bad_geometry = False  # another output in the same file
        elif scf_failed.search(line):
            scf_noted = True
        if _ENERGY_LINES[program].match(line):
            ended, bad_scf, scf_noted = False, scf_noted, False
    found = []
    if bad_scf or scf_noted:
        found.append("SCF not converged")
    if bad_geometry:
        found.append("geometry not converged")
    if not ended:
        found.append("no normal termination")
    return ", ".join(found)


def read_energy(path: str, quantity: str = QUANTITY_E) -> tuple[float, str, str]:
    """(Hartree, description, problem) of one quantity from an output file.

    The description names the method where the output does, and the problem
    (see ``problem``) of a calculation that did not end well.
    """
    with open(path, encoding="utf-8", errors="replace") as handle:
        lines = handle.read().splitlines()
    program, found, missing = _read(lines)
    trouble = problem(program, lines)
    if quantity not in found:
        name = os.path.basename(path)
        if missing:
            raise OutputError(
                f"{name} ({program}) does not have the {missing}, only energies it builds on."
            )
        have = ", ".join(QUANTITIES[k] for k in QUANTITIES if k in found) or "no energy"
        raise OutputError(
            f"{name} ({program}) has no {QUANTITIES[quantity].lower()}; it has {have}."
            + (f" ({trouble})" if trouble else "")
        )
    value, method = found[quantity]
    kind = f"{quantity} ({method})" if method else quantity
    source = f"{program} {kind}: {os.path.basename(path)}"
    return value, f"{source} [{trouble}]" if trouble else source, trouble


def file_id(path: str) -> str:
    """Tells files apart without writing the folders of this computer into a diagram."""
    full = os.path.normcase(os.path.realpath(path))
    return hashlib.sha256(full.encode("utf-8", "surrogatepass")).hexdigest()[:16]


def compound_name(path: str) -> str:
    """A name usable in level expressions without braces where possible."""
    stem = os.path.splitext(os.path.basename(path))[0]
    # Composed characters: a decomposed accent or voicing mark is not a letter.
    name = re.sub(r"\W", "_", unicodedata.normalize("NFC", stem))
    if not name or name[0].isdigit():
        name = "c_" + name
    return name
