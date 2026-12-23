# Changelog

## [0.3.4] - 2026-12-23

### Wrong results

- Two different files of one name (`reactant/opt.out` and `TS1/opt.out`, two names in Japanese of equal length, or `int+.out` and `int-.out`) became one compound with the energy of the file read last. They are separate compounds now (`opt` and `opt_TS1`); reading the same file again still updates its compound. **Check the Source and energies of diagrams made from files with such names, and read those files again.** A name now keeps letters of any script. The diagram stores a fingerprint of the file's location, not the location itself; for a compound from an older diagram the plugin asks.
- An output of a calculation that failed or did not converge was read like a good one. The plugin warns now, and the Source column carries the note, for a job without its normal end, an SCF or a geometry optimization that is not converged (ORCA, Gaussian, GAMESS). GAMESS writes 0 for an SCF that did not converge; it is no longer taken as the energy. **Check diagrams made from outputs you did not look at.**
- A barrier was drawn from an earlier level when the one right before the transition state had no usable energy, which gave a wrong value on the figure. No barrier is drawn then.

### Fixed

- Structures were drawn 1.39 times larger than the size set, and larger still on screen when zoomed or on a HiDPI screen. **Figures with structures come out smaller than before; multiply "Structure size" by 1.39 to get the old size.**
- A project's own diagram was lost with the next save after "No" to replacing the open diagram. The project keeps it now.
- "Store in the MoleditPy Project File" stayed on after File > New, so the diagram of one project was written into the next. It goes off when another document is opened, unless the diagram has not been saved in a project yet. The diagram itself stays open as before.
- Changes to a diagram stored in the project mark the project as modified, so MoleditPy asks before closing.
- Numbers on the energy axis were cut to 6 digits, so absolute energies looked equal or like "-1.47151e+06".

## [0.3.3] - 2026-12-23

- Fixed: *E* read from a Gaussian output file was the plain SCF energy for MP2, MP4, CCSD(T), QCISD(T), BD(T), CISD and double-hybrid jobs, one layer's energy for ONIOM and one fragment's for counterpoise jobs, and the ground-state energy for an excited-state (TD, CIS, EOM-CCSD) optimization. The energy of the method itself is read now. **Read such files again** and check diagrams made with *E* from them; *H* and *G* of ordinary frequency jobs were right.
- Fixed: composite Gaussian jobs (G4, CBS-QB3, W1, ...) gave the HF energy of their last step as *E* and low-level *H* and *G*. The composite energies are read now, with *E* as the 0 K energy without its zero-point energy. A file without the final composite energies is refused. **Read such files again.**
- Fixed: *E*, *H* and *G* read from GAMESS MP2 and coupled-cluster output files were built on the Hartree-Fock energy. **Read such files again.**
- Fixed: GAMESS jobs with a numerical hessian or gradient, and Raman jobs, used the energy of a displaced geometry or of a molecule in an electric field. The differences are usually below 0.1 kcal/mol, but reached 1 kcal/mol for Raman.
- *H* and *G* from a GAMESS file with several calculations go with the energy of the structure they were calculated for, not with the last energy in the file.
- A correlated job that stopped before its own energy was printed is refused instead of giving the Hartree-Fock energy or the one of a lower method (MP2 in a CCSD(T) job).
- The Source column names the method of the energy, for example `Gaussian E (CCSD(T)): water.log`.

## [0.3.2] - 2026-12-14

- Metadata release: README Zenodo DOI badge and CITATION.cff added. No code or behaviour changes.

## [0.3.1] - 2026-12-14

- Metadata release: Zenodo DOI archiving enabled. No code or behaviour changes.
