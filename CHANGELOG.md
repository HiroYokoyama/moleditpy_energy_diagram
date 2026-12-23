# Changelog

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
