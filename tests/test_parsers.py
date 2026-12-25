"""Energies from output files: synthetic excerpts here, real outputs when the
sibling result-analyzer checkouts are present."""

import os
from pathlib import Path

import pytest

from energy_diagram import parsers

ORCA = """
                                 *****************
                                 * O   R   C   A *
                                 *****************
FINAL SINGLE POINT ENERGY      -192.895871005924
FINAL SINGLE POINT ENERGY      -192.895872364447
THERMOCHEMISTRY AT 298.15K
Total Enthalpy                    ...   -192.80653710 Eh
Final Gibbs free energy         ...   -192.84077533 Eh
"""

ORCA_END = "                             ****ORCA TERMINATED NORMALLY****\n"

GAUSSIAN = """
 Entering Gaussian System, Link 0=g16
 SCF Done:  E(RB3LYP) =  -232.248600000     A.U. after   10 cycles
 SCF Done:  E(RB3LYP) =  -232.248651275     A.U. after    1 cycles
 Sum of electronic and thermal Enthalpies=            -232.142600
 Sum of electronic and thermal Free Energies=         -232.175391
"""

GAMESS = """
          *         GAMESS VERSION = 30 SEP 2023 (R2)          *
 FINAL RHF ENERGY IS     -230.7031369095 AFTER   6 ITERATIONS
 FINAL RHF ENERGY IS     -230.7031370128 AFTER   4 ITERATIONS
     THERMOCHEMISTRY AT T=  298.15 K
              E         H         G         CV        CP        S
           KJ/MOL    KJ/MOL    KJ/MOL   J/MOL-K   J/MOL-K   J/MOL-K
 TOTAL    293.450   295.929   210.965    64.543    72.857   284.971
              E         H         G         CV        CP        S
         KCAL/MOL  KCAL/MOL  KCAL/MOL CAL/MOL-K CAL/MOL-K CAL/MOL-K
 ELEC.      0.000     0.000     0.000     0.000     0.000     0.000
 TOTAL     70.136    70.729    50.422    15.426    17.413    68.110
"""


def lines(text):
    return text.splitlines()


def test_orca_takes_the_last_energy_and_the_thermochemistry():
    program, values = parsers.energies(lines(ORCA))
    assert program == "ORCA"
    assert values == {"E": -192.895872364447, "H": -192.8065371, "G": -192.84077533}


def test_gaussian():
    program, values = parsers.energies(lines(GAUSSIAN))
    assert program == "Gaussian"
    assert values == {"E": -232.248651275, "H": -232.1426, "G": -232.175391}


def test_gamess_adds_the_kcal_table_to_the_last_energy():
    program, values = parsers.energies(lines(GAMESS))
    assert program == "GAMESS"
    e = -230.7031370128
    assert values["E"] == e
    assert values["H"] == pytest.approx(e + 70.729 / parsers.KCAL_PER_HARTREE)
    assert values["G"] == pytest.approx(e + 50.422 / parsers.KCAL_PER_HARTREE)


def test_a_single_point_has_no_free_energy(tmp_path):
    path = tmp_path / "sp.out"
    path.write_text(
        "* O   R   C   A *\nFINAL SINGLE POINT ENERGY   -1.5\n" + ORCA_END, encoding="utf-8"
    )
    assert parsers.read_energy(str(path), "E") == (-1.5, "ORCA E: sp.out", "")
    with pytest.raises(
        parsers.OutputError, match=r"has no gibbs free energy \(g\); it has Electronic energy"
    ):
        parsers.read_energy(str(path), "G")


def test_other_files_are_refused(tmp_path):
    path = tmp_path / "notes.txt"
    path.write_text("nothing here\n", encoding="utf-8")
    with pytest.raises(parsers.OutputError, match="Not an ORCA"):
        parsers.read_energy(str(path))


def test_program_found_from_its_energy_line_alone():
    assert parsers.detect_program([" SCF Done:  E(UHF) =  -1.0  A.U."]) == "Gaussian"
    assert parsers.detect_program([" FINAL ROHF ENERGY IS  -1.0"]) == "GAMESS"


def test_fortran_exponents():
    _, values = parsers.energies(["* O   R   C   A *", "FINAL SINGLE POINT ENERGY   -1.5D+00"])
    assert values["E"] == -1.5


@pytest.mark.parametrize(
    ("path", "name"),
    [
        ("/x/TS-1 (opt).out", "TS_1__opt_"),
        ("2-butene.log", "c_2_butene"),
        ("cat.out", "cat"),
        ("遷移.out", "遷移"),
        ("cafe\u0301.out", "caf\u00e9"),
        ("int+.out", "int_"),
    ],
)
def test_compound_names_fit_expressions(path, name):
    assert parsers.compound_name(path) == name


# Short excerpts of real outputs: water, formaldehyde and ethanol samples of the
# result analyzers. The SCF energy always comes first.
G16 = " Entering Gaussian System, Link 0=g16\n"
G16_END = " Normal termination of Gaussian 16 at Wed Dec 23 00:31:46 2026.\n"
G16_STEP = " #P Geom=AllCheck Guess=TCheck SCRF=Check "
RULE = " ----------\n"

G16_MP2 = """ SCF Done:  E(RHF) =  -76.0097717063     A.U. after   10 cycles
 E2 =    -0.1870759287D+00 EUMP2 =    -0.76196847634946D+02
"""
G16_CCSDT = (
    G16_MP2
    + """ E3=       -0.58515858D-02        EUMP3=      -0.76202699221D+02
 E4(DQ)=   -0.21787457D-02        UMP4(DQ)=   -0.76204877966D+02
 E4(SDQ)=  -0.28021892D-02        UMP4(SDQ)=  -0.76205501410D+02
 DE(Corr)= -0.19615122     E(CORR)=     -76.205922924     Delta=-4.56D-08
 Wavefunction amplitudes converged. E(Corr)=     -76.205922924
"""
)
G16_TRIPLES = " CCSD(T)= -0.76207842972D+02\n"
G16_B2PLYP = """ SCF Done:  E(RB2PLYP) =  -76.2749115799     A.U. after   10 cycles
 E2(B2PLYP) =    -0.5997931296D-01 E(B2PLYP) =    -0.76334890892898D+02
"""
G16_ONIOM = """ SCF Done:  E(RPM6) = -0.892994980664E-01 A.U. after   12 cycles
 SCF Done:  E(RB3LYP) =  -115.713310949     A.U. after   11 cycles
 SCF Done:  E(RPM6) = -0.759815599424E-01 A.U. after   12 cycles
 ONIOM: extrapolated energy =    -115.726628887012
"""
G16_COUNTERPOISE = """ SCF Done:  E(RB3LYP) =  -152.814919518     A.U. after   10 cycles
 SCF Done:  E(RB3LYP) =  -76.3956626186     A.U. after    9 cycles
 Counterpoise corrected energy =    -152.813174427068
"""
G16_TD = """ SCF Done:  E(RB3LYP) =  -114.486426262     A.U. after    7 cycles
 Total Energy, E(TD-HF/TD-DFT) =  -114.362268293
"""
G16_THERMO = """ Sum of electronic and thermal Enthalpies=             -76.171593
 Sum of electronic and thermal Free Energies=          -76.193038
"""


def g16(route, text):
    return G16 + RULE + f" {route}\n" + RULE + text + G16_END


def g16_step(route, text):
    """A later step of the same job, whose route Gaussian writes."""
    return RULE + G16_STEP + route + "\n" + RULE + text + G16_END


def read(tmp_path, text, quantity="E"):
    path = tmp_path / "job.log"
    path.write_text(text, encoding="utf-8")
    return parsers.read_energy(str(path), quantity)[:2]


@pytest.mark.parametrize(
    ("route", "text", "energy", "method"),
    [
        ("#p MP2/6-31G(d)", G16_MP2, -76.196847634946, "MP2"),
        ("#p CCSD(T)/6-31G(d)", G16_CCSDT + G16_TRIPLES, -76.207842972, "CCSD(T)"),
        ("#p CCSD/6-31G(d)", G16_CCSDT, -76.205922924, "CCSD"),
        ("#p B2PLYP/6-31G(d)", G16_B2PLYP, -76.334890892898, "B2PLYP"),
        ("#p ONIOM(B3LYP/6-31G(d):PM6)", G16_ONIOM, -115.726628887012, "ONIOM"),
        (
            "#p B3LYP/6-31G(d) Counterpoise=2",
            G16_COUNTERPOISE,
            -152.813174427068,
            "Counterpoise",
        ),
        (
            "#p TD=(NStates=3) B3LYP/6-31G(d) Opt",
            G16_TD,
            -114.362268293,
            "TD-HF/TD-DFT excited state",
        ),
        # A single point lists the excited states of a ground-state structure.
        ("#p TD=(NStates=3) B3LYP/6-31G(d)", G16_TD, -114.486426262, "RB3LYP"),
    ],
)
def test_gaussian_takes_the_energy_of_the_method_not_the_scf_one(
    tmp_path, route, text, energy, method
):
    value, source = read(tmp_path, g16(route, text))
    assert value == pytest.approx(energy, abs=1e-10)
    assert source == f"Gaussian E ({method}): job.log"


def test_gaussian_mp3_and_mp4():
    mp4 = G16_CCSDT.split(" DE(Corr)")[0]
    for route, energy in (("#p MP3/6-31G(d)", -76.202699221), ("#p MP4(SDQ)", -76.205501410)):
        _, values = parsers.energies(lines(g16(route, mp4)))
        assert values["E"] == pytest.approx(energy, abs=1e-10)


def test_gaussian_mp2_opt_freq_keeps_its_own_enthalpies():
    text = g16("#p MP2/6-31G(d) Opt Freq", G16_MP2) + g16_step(
        "GenChk RMP2(FC)/6-31G(d) Freq", G16_MP2 + G16_THERMO
    )
    _, values = parsers.energies(lines(text))
    assert values == {"E": pytest.approx(-76.196847634946), "H": -76.171593, "G": -76.193038}


def test_gaussian_linked_jobs_use_the_last_ones_level(tmp_path):
    scf = " SCF Done:  E(RB3LYP) =  -76.4090000000     A.U. after    9 cycles\n"
    mp2 = g16("#p MP2/6-31G(d)", G16_MP2)
    dft = g16("#p B3LYP/6-31G(d) Geom=Check", scf)
    assert read(tmp_path, mp2 + dft) == (-76.409, "Gaussian E (RB3LYP): job.log")
    assert read(tmp_path, dft + mp2)[1] == "Gaussian E (MP2): job.log"


def test_gaussian_correlated_job_stopped_after_its_scf(tmp_path):
    scf = G16_MP2.splitlines()[0] + "\n"
    with pytest.raises(parsers.OutputError, match="does not have the energy of the correlated"):
        read(tmp_path, g16("#p MP2/6-31G(d)", scf))
    # The freq step of a finished optimization: its energy is there already.
    text = g16("#p MP2/6-31G(d) Opt Freq", G16_MP2) + g16_step("GenChk RMP2(FC)/6-31G(d) Freq", scf)
    assert read(tmp_path, text)[1] == "Gaussian E (MP2): job.log"


@pytest.mark.parametrize(
    ("route", "text"),
    [
        ("#p CCSD(T)/6-31G(d)", G16_CCSDT),
        ("#p QCISD(T,E4T)/6-31G(d)", G16_MP2),
        # The first iteration lists the MP3 and MP4 energies.
        ("#p CCSD/6-31G(d)", G16_CCSDT.split(" DE(Corr)")[0]),
        ("#p MP4SDQ/6-31G(d)", G16_MP2),
        ("#p MP4SDQ/6-31G(d)", G16_MP2.splitlines()[0]),
    ],
)
def test_gaussian_correlated_job_stopped_at_a_lower_method(tmp_path, route, text):
    with pytest.raises(parsers.OutputError, match="does not have the energy of the correlated"):
        read(tmp_path, g16(route, text))


def test_gaussian_optimization_stopped_inside_a_point_uses_the_point_before(tmp_path):
    text = G16_CCSDT + G16_TRIPLES + G16_CCSDT
    value, source = read(tmp_path, g16("#p CCSD(T)/6-31G(d) Opt", text))
    assert (value, source) == (-76.207842972, "Gaussian E (CCSD(T)): job.log")


def test_gaussian_ccsd_options_do_not_ask_for_triples(tmp_path):
    source = read(tmp_path, g16("#p CCSD(T1Diag)/6-31G(d) Test", G16_CCSDT))[1]
    assert source == "Gaussian E (CCSD): job.log"


G16_COMPOSITE_STEPS = g16(
    "#p CBS-QB3", " SCF Done:  E(RB3LYP) =  -76.4474480000     A.U. after    9 cycles\n"
) + g16_step(
    "B3LYP/CBSB7 Freq",
    " Sum of electronic and thermal Enthalpies=             -76.422355\n"
    " Sum of electronic and thermal Free Energies=          -76.443781\n",
)
G16_COMPOSITE_LAST = """ SCF Done:  E(RHF) =  -76.0564649664     A.U. after   10 cycles
 E2 =    -0.2584530749D+00 EUMP2 =    -0.76314918041309D+02
"""
# The layout of the summary as in the Gaussian manual.
G16_COMPOSITE_SUMMARY = """ E(ZPE)=                      0.021044 E(Thermal)=                    0.023880
 CBS-QB3 (0 K)=             -76.337451 CBS-QB3 Energy=               -76.334615
 CBS-QB3 Enthalpy=          -76.333671 CBS-QB3 Free Energy=          -76.355097
"""


def test_gaussian_composite_energies(tmp_path):
    last = G16_COMPOSITE_LAST + G16_COMPOSITE_SUMMARY
    text = G16_COMPOSITE_STEPS + g16_step("MP2/CBSB3 CBSExtrap=(NMin=10,MinPop)", last)
    value, source = read(tmp_path, text)
    assert value == pytest.approx(-76.337451 - 0.021044)
    assert source == "Gaussian E (CBS-QB3 without ZPE): job.log"
    assert read(tmp_path, text, "H") == (-76.333671, "Gaussian H (CBS-QB3): job.log")
    assert read(tmp_path, text, "G") == (-76.355097, "Gaussian G (CBS-QB3): job.log")


def test_gaussian_composite_summaries_of_other_methods():
    summary = """ E(ZPE)=                .020511   E(Thermal)=            .023346
 G1(0 K)=            -76.328339   G1 Energy=          -76.325503
 G1 Enthalpy=        -76.324559   G1 Free Energy=     -76.303182
 G2(0 K)=            -76.332054   G2 Energy=          -76.329219
 G2 Enthalpy=        -76.328274   G2 Free Energy=     -76.306897
"""
    _, values = parsers.energies(lines(g16("#p G2", G16_MP2 + summary)))
    assert values == {"E": pytest.approx(-76.352565), "H": -76.328274, "G": -76.306897}
    summary = """ E(ZPE)=            0.020965   E(Thermal)= 0.023800
 W1 (0 K)=        -76.462067   W1   Energy= -76.459231
 W1 Enthalpy=     -76.458287   W1   Free Energy= -76.479709
"""
    _, values = parsers.energies(lines(g16("#p W1U", G16_MP2 + summary)))
    assert values == {"E": pytest.approx(-76.483032), "H": -76.458287, "G": -76.479709}


@pytest.mark.parametrize("quantity", ["E", "H", "G"])
def test_gaussian_composite_job_without_its_result_is_refused(tmp_path, quantity):
    text = G16_COMPOSITE_STEPS + g16_step("MP2/CBSB3 CBSExtrap", G16_COMPOSITE_LAST)
    with pytest.raises(parsers.OutputError, match="does not have the final CBS-QB3 energies"):
        read(tmp_path, text, quantity)


def test_basis_sets_are_not_composite_methods():
    text = " SCF Done:  E(RB3LYP) =  -76.4     A.U. after    9 cycles\n"
    for route in ("#p B3LYP/G3Large", "#p B3LYP/CBSB7", "#p B3LYP/6-31G(d) Freq"):
        assert parsers.energies(lines(g16(route, text))) == ("Gaussian", {"E": -76.4})


GMS = "          *         GAMESS VERSION = 15 JUL 2024 (R2 Patch 1)          *\n"
GMS_LEVEL = " MPLEVL=       {}     CITYP =NONE         CCTYP ={:<13}VBTYP =NONE\n"
GMS_THERMO = """     THERMOCHEMISTRY AT T=  298.15 K
              E         H         G         CV        CP        S
         KCAL/MOL  KCAL/MOL  KCAL/MOL CAL/MOL-K CAL/MOL-K CAL/MOL-K
 TOTAL     15.637    16.230     2.384     6.006     7.993    46.438
"""


GMS_END = " EXECUTION OF GAMESS TERMINATED NORMALLY Wed Dec 23 00:31:46 2026\n"


def gms(mplevl, cctyp, *parts):
    return GMS + GMS_LEVEL.format(mplevl, cctyp) + "".join(parts) + GMS_END


def gms_mp2(scf, mp2):
    return (
        f" FINAL RHF ENERGY IS      {scf:.10f} AFTER  11 ITERATIONS\n"
        f"                     E(MP2)=       {mp2:.10f}\n"
        f"                    SCS-MP2=       {mp2 + 0.004:.10f}\n"
    )


def gms_cc(scf, cc):
    return (
        f" FINAL RHF ENERGY IS      {scf:.10f} AFTER  11 ITERATIONS\n"
        f"        CCSD    ENERGY:      {cc + 0.0018:.10f}   CORR.E=  -0.1951605725\n"
        f" COUPLED-CLUSTER ENERGY E(   CCSD(T)) =      {cc:.10f}\n"
    )


SEMINUM = "     METHOD=SEMINUM    NVIB  =       2   VIBSIZ= 0.01000\n"
SEARCH = " BEGINNING GEOMETRY SEARCH POINT NSERCH=   1 ...\n"
LOCATED = "      ***** EQUILIBRIUM GEOMETRY LOCATED *****\n"


@pytest.mark.parametrize(
    ("text", "energy", "method"),
    [
        (gms(2, "NONE", SEMINUM, gms_mp2(-76.0105, -76.1966245295)), -76.1966245295, "MP2"),
        (gms(0, "CCSD(T)", SEMINUM, gms_cc(-76.0105, -76.2075320972)), -76.2075320972, "CCSD(T)"),
    ],
)
def test_gamess_correlated_hessian(tmp_path, text, energy, method):
    # The hessian repeats the method at displaced geometries.
    text += gms_mp2(-76.0104153733, -76.1965) if method == "MP2" else gms_cc(-76.0103, -76.2074)
    text += GMS_THERMO + GMS_END
    assert read(tmp_path, text) == (energy, f"GAMESS E ({method}): job.log")
    value, source = read(tmp_path, text, "G")
    assert value == pytest.approx(energy + 2.384 / parsers.KCAL_PER_HARTREE, abs=1e-9)
    assert source == f"GAMESS G ({method}): job.log"
    assert read(tmp_path, text, "H")[0] == pytest.approx(
        energy + 16.230 / parsers.KCAL_PER_HARTREE, abs=1e-9
    )


def test_gamess_mp2_optimization_with_a_hessian_after_it():
    text = gms(
        2,
        "NONE",
        SEARCH,
        gms_mp2(-76.0098, -76.1968477993),
        LOCATED,
        SEMINUM,
        gms_mp2(-76.0097, -76.1968),
        GMS_THERMO,
    )
    _, values = parsers.energies(lines(text))
    assert values["E"] == -76.1968477993
    assert values["G"] == pytest.approx(-76.1968477993 + 2.384 / parsers.KCAL_PER_HARTREE)


def test_gamess_numerical_gradient_uses_the_search_points():
    grid = "     PP    =NONE         LOCAL =NONE         NUMGRD=       T\n"
    points = [
        SEARCH + gms_cc(-76.0105, first) + gms_cc(-76.0106, first + 0.0002)
        for first in (-76.2075, -76.2078)
    ]
    _, values = parsers.energies(lines(gms(0, "CCSD(T)", grid, *points)))
    assert values["E"] == -76.2078


def test_gamess_path_with_numerical_gradients_ends_at_its_last_point():
    path = " SCFTYP=RHF          RUNTYP=IRC          EXETYP=RUN\n     NUMGRD=       T\n"
    points = gms_cc(-76.00, -76.20) + gms_cc(-76.02, -76.22) + gms_cc(-76.04, -76.24)
    _, values = parsers.energies(lines(gms(0, "CCSD(T)", path, points)))
    assert values["E"] == -76.24


def test_gamess_scs_mp2_when_it_is_the_jobs_energy(tmp_path):
    chosen = "          CODE   = DDI       SCSPT  = {}\n"
    point = gms_mp2(-76.0105, -76.1966)
    assert read(tmp_path, gms(2, "NONE", chosen.format("NONE"), point))[0] == -76.1966
    value, source = read(tmp_path, gms(2, "NONE", chosen.format("SCS"), point))
    assert (value, source) == (-76.1926, "GAMESS E (SCS-MP2): job.log")


def test_gamess_correlated_job_without_its_energy_is_refused(tmp_path):
    scf = " FINAL RHF ENERGY IS     -113.8655012743 AFTER  12 ITERATIONS\n"
    text = gms(0, "CCSD(T)", scf)
    with pytest.raises(parsers.OutputError, match=r"does not have the CCSD\(T\) energy"):
        read(tmp_path, text)
    # Nor is the energy of a job before it taken in its place.
    with pytest.raises(parsers.OutputError, match=r"does not have the CCSD\(T\) energy"):
        read(tmp_path, gms(2, "NONE", gms_mp2(-76.0, -76.2)) + text)


def test_gamess_thermochemistry_goes_with_the_energy_of_its_own_job():
    scf = " FINAL R-B3LYP ENERGY IS      -76.4000000000 AFTER  11 ITERATIONS\n"
    text = gms(0, "NONE", scf, GMS_THERMO) + gms(2, "NONE", gms_mp2(-76.0105, -76.1966))
    _, values = parsers.energies(lines(text))
    assert values["E"] == -76.1966
    assert values["G"] == pytest.approx(-76.4 + 2.384 / parsers.KCAL_PER_HARTREE)


def test_gamess_raman_energies_in_an_electric_field_are_left_out():
    first = " SCFTYP=RHF          RUNTYP=RAMAN        EXETYP=RUN\n"
    scf = " FINAL RHF ENERGY IS      {} AFTER   8 ITERATIONS\n"
    text = gms(0, "NONE", first, scf.format("-76.0107465155"), scf.format("-76.0124996048"))
    assert parsers.energies(lines(text))[1] == {"E": -76.0107465155}


SP = "FINAL SINGLE POINT ENERGY      -1.5\n"
G16_SCF = " SCF Done:  E(RHF) =  -76.0     A.U. after   10 cycles\n"
G16_LINK1 = " Link1:  Proceeding to internal job step number  2.\n"
G16_STOPPED = " Optimization stopped.\n    -- Number of steps exceeded,  NStep=   3\n"
GMS_SCF = " FINAL RHF ENERGY IS      -76.0105000000 AFTER  11 ITERATIONS\n"
GMS_ZERO = """ SCF IS UNCONVERGED, TOO MANY ITERATIONS
 FINAL RHF ENERGY IS        0.0000000000 AFTER   9 ITERATIONS
"""
GMS_LOST = " **** THE GEOMETRY SEARCH IS NOT CONVERGED! ****\n"
NO_END = "no normal termination"


@pytest.mark.parametrize(
    ("program", "text", "problem"),
    [
        ("ORCA", SP + ORCA_END, ""),
        ("ORCA", SP, NO_END),
        ("ORCA", SP + ORCA_END + SP, NO_END),  # a second job that stopped
        (
            "ORCA",
            SP.rstrip() + " (Wavefunction not fully converged!)\n" + ORCA_END,
            "SCF not converged",
        ),
        ("ORCA", "* SCF NOT CONVERGED AFTER   6 CYCLES *\n" + SP + ORCA_END, "SCF not converged"),
        (
            "ORCA",
            "* SCF NOT CONVERGED AFTER   6 CYCLES *\n"
            + SP
            + "SCF CONVERGED AFTER 9 CYCLES\n"
            + SP
            + ORCA_END,
            "",
        ),
        (
            "ORCA",
            SP + "The optimization did not converge but reached the maximum\n" + ORCA_END,
            "geometry not converged",
        ),
        ("Gaussian", G16 + G16_SCF + G16_END, ""),
        ("Gaussian", G16 + G16_SCF + " Error termination via Lnk1e in l502.exe\n", NO_END),
        ("Gaussian", G16 + G16_SCF + G16_END + G16_LINK1, NO_END),
        ("Gaussian", G16 + G16_SCF + G16_STOPPED, f"geometry not converged, {NO_END}"),
        ("Gaussian", G16 + G16_SCF + G16_STOPPED + G16 + G16_SCF + G16_END, ""),
        (
            "Gaussian",
            G16 + " >>>>>>>>>> Convergence criterion not met.\n" + G16_SCF + G16_END,
            "SCF not converged",
        ),
        ("GAMESS", GMS_SCF + GMS_END, ""),
        ("GAMESS", GMS_SCF + " EXECUTION OF GAMESS TERMINATED -ABNORMALLY- AT\n", NO_END),
        ("GAMESS", GMS_ZERO + GMS_END, "SCF not converged"),
        ("GAMESS", GMS_SCF + GMS_LOST + GMS_END, "geometry not converged"),
        ("GAMESS", GMS_SCF + GMS_LOST + GMS + GMS_SCF + GMS_END, ""),
    ],
)
def test_calculations_that_did_not_end_well_are_noted(program, text, problem):
    assert parsers.problem(program, lines(text)) == problem


def test_the_source_carries_the_note(tmp_path):
    path = tmp_path / "ts.out"
    path.write_text("* O   R   C   A *\n" + SP, encoding="utf-8")
    assert parsers.read_energy(str(path)) == (-1.5, f"ORCA E: ts.out [{NO_END}]", NO_END)


def test_an_orca_note_before_the_energy_does_not_hide_it():
    text = (
        "* O   R   C   A *\n" + SP + "FINAL SINGLE POINT ENERGY (SCF not fully converged!)  -1.25\n"
    )
    assert parsers.energies(lines(text))[1] == {"E": -1.25}


def test_the_zero_of_an_unconverged_gamess_scf_is_no_energy(tmp_path):
    for before in ("", GMS_SCF):
        with pytest.raises(parsers.OutputError, match=r"no energy\. \(SCF not converged\)"):
            read(tmp_path, gms(0, "NONE", before, GMS_ZERO))


def test_file_ids_tell_folders_apart(tmp_path, monkeypatch):
    one, two = tmp_path / "a" / "opt.out", tmp_path / "b" / "opt.out"
    assert parsers.file_id(str(one)) != parsers.file_id(str(two))
    monkeypatch.chdir(tmp_path)
    assert parsers.file_id(os.path.join("a", "opt.out")) == parsers.file_id(str(one))


SIBLINGS = Path(__file__).resolve().parents[2]
REAL = [
    (
        "moleditpy_orca_result_analyzer_plugin/tests/sample_outputs/basic/acetone-opt.out",
        "ORCA",
        {"E", "H", "G"},
    ),
    (
        "moleditpy_gaussian_result_analyzer/tests/sample_outputs/basic/benzene_opt_freq.out",
        "Gaussian",
        {"E", "H", "G"},
    ),
    (
        "moleditpy_gamess_result_analyzer/tests/sample_outputs/basic/benzene_opt_hess.out",
        "GAMESS",
        {"E", "H", "G"},
    ),
    ("moleditpy_gamess_result_analyzer/tests/sample_outputs/basic/hcn_irc.out", "GAMESS", {"E"}),
]
REAL_LEVELS = [
    ("gaussian", "water_mp2.out", -76.196847634946),
    ("gaussian", "water_ccsdt.out", -76.207842972),
    ("gaussian", "water_b2plyp.out", -76.334890892898),
    ("gaussian", "ethanol_oniom.out", -115.726628887012),
    ("gamess", "water_mp2.out", -76.1966245295),
    ("gamess", "water_ccsdt.out", -76.2075320972),
    ("gamess", "water_raman.out", -76.0107465155),
]


@pytest.mark.parametrize(("relative", "program", "kinds"), REAL)
def test_real_outputs_when_the_analyzers_are_checked_out(relative, program, kinds):
    path = SIBLINGS / relative
    if not path.exists():
        pytest.skip(f"{relative} is not checked out beside this repository")
    with open(path, encoding="utf-8", errors="replace") as handle:
        found, values = parsers.energies(handle.read().splitlines())
    assert found == program
    assert set(values) == kinds
    assert all(v < 0 for v in values.values())
    if "G" in values:
        assert values["G"] < values["H"] and values["E"] < values["H"]
    assert os.path.basename(relative)


@pytest.mark.parametrize(("program", "name", "energy"), REAL_LEVELS)
def test_real_correlated_outputs_when_the_analyzers_are_checked_out(program, name, energy):
    path = SIBLINGS / f"moleditpy_{program}_result_analyzer/tests/sample_outputs/basic/{name}"
    if not path.exists():
        pytest.skip(f"{path.name} is not checked out beside this repository")
    _, values = parsers.energies(path.read_text(encoding="utf-8", errors="replace").splitlines())
    assert values["E"] == pytest.approx(energy, abs=1e-9)
