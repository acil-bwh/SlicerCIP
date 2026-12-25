# SlicerCIP technical assessment and roadmap

Baseline: `develop` at `47c90af`, assessed on 2026-12-24 against Slicer 5.12.4 (`4e21c19`, revision 34645: Python 3.12.10, Qt 5.15.18, VTK 9.6.2, NumPy 2.4.6, SimpleITK 2.5.5). This page describes the code *before* the migration. For the current state see [ModuleStatus.md](ModuleStatus.md); for open scientific questions see [KnownIssues.md](KnownIssues.md).

## Summary

1. **The extension has not been published since Slicer 5.6.2** (last package: revision 32448, April 2024). Every nightly build for 5.12 failed, on Linux, macOS and Windows. The cause was one leftover `find_package(Slicer)` in `Scripted/CIP_CalciumScoring/CMakeLists.txt`, not the C++ code.
2. **Every scripted module opened or half-opened in 5.12.4, but almost none could do its job.** Rulers, region-of-interest boxes, the old Editor and several markups calls had been removed from Slicer. `CIP_Calibration` was the only module whose workflow completed, and it could overwrite one CT with another.
3. **Some reported values were wrong, independently of the Slicer version.** Examples: the value labelled RV/LV was LV/RV, results could be saved under another patient's name, and left and right lungs were swapped for some image orientations.
4. **`develop` reaches stable users directly.** The Extensions Index builds both Slicer Stable and Slicer Preview from its tip every day. See [ReleaseProcess.md](ReleaseProcess.md).

## Target release

5.12.4 is the latest stable release: tag `v5.12.4` and the head of Slicer's `5.12` branch are the same commit. Slicer's `main` branch (Preview) has moved to Qt 6 on macOS and Windows, so code has to work with Qt 5.15 and Qt 6.

## Architecture

| Layer | Contents | Depends on |
|---|---|---|
| Scripted modules (`Scripted/CIP_*`) | One panel per phenotype or task | `CIP_`, Slicer Markups, Segment Editor, Volumes |
| Shared Python library (`Scripted/CIP_/CIP`) | `CIP.logic` (scene helpers, geometry XML, lung splitter) and `CIP.ui` (case reports, MIP viewer, pre-processing, PDF) | Slicer, SimpleITK, NumPy |
| Loadable C++ modules (`Loadable/*`) | `AirwayInspector`, `ParticlesDisplay`, `RegionType` | MRML, CTK, Qt, CIP libraries, Teem |
| Chest Imaging Platform (`SuperBuild/External_CIP.cmake`) | C++ libraries and command-line modules, built from `Slicer/ChestImagingPlatform` | ITK, VTK, Teem, SlicerExecutionModel |

Four command-line modules from CIP are needed at run time: `GeneratePartialLungLabelMap`, `GenerateNLMFilteredImage`, `GenerateLesionSegmentation` and `SegmentLungLobes`. They exist only in a built extension.

## Module by module, before the migration

| Module | Built | State in 5.12.4 | Main causes |
|---|---|---|---|
| `CIP_` (library) | yes | Imports; ruler helpers, MIP slabs and parts of the report store broken | Annotations hierarchy removed; slab set on the wrong object; database inside the application folder |
| `CIP_PAARatio` | yes | Opens; no ruler can be placed | Annotations |
| `CIP_RVLVRatio` | yes | Same; ratio inverted | Annotations; formula |
| `CIP_AVRatio` | yes | Same; rows mix ruler sets and volumes | Annotations; report logic |
| `CIP_ParenchymaAnalysis` | yes | CT selector always empty; Segment Editor segmentations crash Slicer; a second Apply gives different numbers | obsolete node filter; segment names used as IDs; label map edited in place |
| `CIP_CalciumScoring` | yes | Panel cannot be built; four successive failures | annotation ROI, `slicer:` image addresses |
| `CIP_Calibration` | yes | Works; can overwrite the wrong CT; closing the scene crashes Slicer | lookup by display name |
| `CIP_LesionModel` | yes | "New nodule" and the default analysis fail | Annotations, removed NumPy and Python 2 names |
| `CIP_InteractiveLobeSegmentation` | yes | Points work; Apply needs a CIP command-line module; renames other modules' markups | missing build; global observers |
| `CIP_MIPViewer` | yes | Shows single slices in every mode | slab reconstruction API |
| `CIP_PointsLabelling` | yes, hidden | Saving fails | removed markups methods |
| `CIP_ParenchymaSubtypeTraining` | no | Placing and saving points fails | removed markups methods |
| `CIP_BodyComposition` | no | Panel cannot be built | legacy Editor |
| `CIP_ParenchymaSubtypeTrainingLabelling` | no | Panel cannot be built | legacy Editor |
| `CIP_TracheaStentPlanning`, `...Optimized` | no | Raise as soon as a volume is loaded | removed markups event; unreliable area calculation in the optimised version |
| `AirwayInspector` (C++) | yes, never reached | Compiles; crashes without a selected airway; scenes do not restore | null checks; unregistered node |
| `ParticlesDisplay` (C++) | yes, never reached | Compiles; cannot load; glyphs never drawn | dependency on a module of another extension; deprecated display pipeline |
| `RegionType` (C++) | yes, never reached | Compiles; wrong parent class in the type macro | copy and paste |
| `AirwayModule`, `Example`, `CIP_Blank`, `VolumeProbe`, `attic` | no | Do not compile or do not work | obsolete; removed |

## Technical debt

- Tests: every self test failed, was empty or depended on a server that no longer exists.
- The ruler modules were near copies of each other, and nodes were looked up by display name throughout.
- Errors were often swallowed, and saving reported success even when nothing was written.
- The CIP dependency followed a moving branch, so a package could change with no SlicerCIP commit.

## `project-week2026`

Two commits by axemasquelin on top of `develop`, adding three modules. None was enabled in the build. All were run on synthetic data in Slicer 5.12.4.

| Module | Assessment | Decision |
|---|---|---|
| `CIP_RibAnalysis` | Works end to end on synthetic ribs. Its CMake file would have stopped the whole extension from configuring. | Integrate, with fixes and tests |
| `CIP_LesionRads` | Mostly a copy of `CIP_LesionModel`'s feature code. The two install 12 files to the same paths, and the default analysis crashes. Its author marked it as needing full validation. | Defer the module; port its fixes to `CIP_LesionModel` |
| `CIP_Sybil` | Upstream Sybil requires Python below 3.11 and Slicer has 3.12. The attention overlay swaps left and right. It installs packages without asking. | Defer |

## Roadmap

| Priority | Work |
|---|---|
| 1. Blocks release | CMake failure; removed Slicer, NumPy and Qt APIs; C++ module loading |
| 2. Wrong attribution | Results saved for the wrong case, side, label or ruler set; stale results |
| 3. Integration | `CIP_RibAnalysis`; restoring `CIP_ParenchymaSubtypeTraining` and `CIP_BodyComposition` |
| 4. Reliability | Self tests with synthetic data; report storage outside the application; clear error messages |
| 5. Owner decisions | Formula and definition questions in [KnownIssues.md](KnownIssues.md) |

## How this was assessed

Each subsystem was reviewed by reading the code and running it in Slicer 5.12.4 with synthetic volumes; a second, independent pass tried to refute the serious findings. No patient images were used. The C++ modules were type-checked, not run, at this stage.
