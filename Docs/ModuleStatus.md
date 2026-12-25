# Status of each module

Checked in Slicer 5.12.4 on macOS, with synthetic data. [Validation.md](Validation.md) has the detail, and [Assessment.md](Assessment.md) the state before the migration.

- **Works:** the complete workflow was run, and the self test passes.
- **Works in part:** the same, but one function needs a program of the Chest Imaging Platform (CIP) that was replaced by a simulated one, or there is another limit.
- **Needs a build:** compiled and tested without the build system of the extension.

## Scripted modules

| Module | Status | What changed for 5.12 | What is pending |
|---|---|---|---|
| `CIP_` (library) | Works | Rulers with Markups, reports with SQLite, Segment Editor wrapper, slabs of the MIP viewer, filters that do not modify the CT | |
| `CIP_PAARatio` | Works | Markups rulers, linked to their volume | |
| `CIP_RVLVRatio` | Works | Same. The ratio is now RV/LV | |
| `CIP_AVRatio` | Works | Same. Each ruler set keeps its own values | Rows are repeated when a case is saved again |
| `CIP_ParenchymaAnalysis` | Works in part | CT selector, segmentations, orientation, repeated analysis | Automatic lung label map and NLM filter with the real CIP programs |
| `CIP_CalciumScoring` | Works | Markups region of interest, new panel code | Decision about the score |
| `CIP_Calibration` | Works | Segment Editor. It creates a new volume | |
| `CIP_LesionModel` | Works in part | Markups, NumPy 2, GLRL, one label map per nodule | Nodule segmentation with the real CIP program. Definitions of the features |
| `CIP_InteractiveLobeSegmentation` | Works in part | Points and lungs separate for each CT | Lobe segmentation with the real CIP program |
| `CIP_MIPViewer` | Works | Slab reconstruction of VTK 9. It restores the views | |
| `CIP_PointsLabelling` | Works | Markups | |
| `CIP_ParenchymaSubtypeTraining` | Works (restored) | Markups | |
| `CIP_ParenchymaSubtypeTrainingLabelling` | Works in part (restored) | Segment Editor instead of the old Editor | Only the Paint and Erase effects were tried |
| `CIP_BodyComposition` | Works (restored) | Segment Editor instead of the old Editor | Connection with the ACIL case navigator |
| `CIP_RibAnalysis` | Works in part (new) | Integrated from `project-week2026` with corrections | The authors have to confirm the density formula. It needs the segment names of TotalSegmentator |
| `CIP_TracheaStentPlanning` | Disabled | None | Recommended for retirement |
| `CIP_TracheaStentPlanningOptimized` | Disabled | None | Its areas are wrong. Port it only with a new calculation |

## C++ modules

| Module | Status | What changed for 5.12 |
|---|---|---|
| `AirwayInspector` | Needs a build | It does not crash without an airway, and airways are saved in the scene |
| `ParticlesDisplay` | Needs a build | It loads without the module of another extension, and draws the glyphs |
| `RegionType` | Needs a build | Correct parent class, one output for each label map |

AirwayInspector and RegionType still have faults that are not corrected. See [Known issues](KnownIssues.md#c-modules-faults-that-are-still-there).

## Programs of the Chest Imaging Platform

They are part of the package, but they were not built here. Without them, the modules say what is missing instead of failing.

| Program | Used by |
|---|---|
| `GeneratePartialLungLabelMap` | Automatic lung label map: Parenchyma Analysis, Interactive Lobe Segmentation |
| `GenerateNLMFilteredImage` | NLM filter |
| `GenerateLesionSegmentation` | Lung lesion analyzer |
| `SegmentLungLobes` | Interactive Lobe Segmentation |

## Removed

`AirwayModule`, `Example`, `CIP_Blank`, `VolumeProbe` and `Scripted/attic`. They were not built or did not work, and are still in the history of the repository.
