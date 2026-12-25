# Changelog

## Unreleased: Slicer 5.12

The modules work with Slicer 5.12 again (Python 3.12, NumPy 2, VTK 9.6). They were tested with synthetic data; the complete extension has not been built yet. No formula or definition was changed. Some results were wrong and are now right; they are listed first.

### Check your earlier results

**You can recalculate these from what you saved**

| Module | What was wrong | Correct value |
|---|---|---|
| RV/LV Ratio | The ratio on screen was LV/RV, and the red alarm appeared in the opposite cases. Since the module was created. | `rvDiameterMm / lvDiameterMm`, or 1 / the ratio you wrote down. The saved diameters are right. |
| AV Ratio | `AVRationMeanMm` had the ratio of the current set in the rows of all the sets, and it was not updated, on screen or in the file, if a ruler was moved after it was placed. | `airwayMeanDiameterMm / vesselMeanDiameterMm`, rounded to 2 decimals. Reports printed by earlier versions have the same wrong ratio. |
| AV Ratio | A set without the airway or the vessel repeated the values of the previous set. | If a mean diameter is 0, discard the diameters, ratios and coordinates of that structure. |
| Body Composition | The "(non lean)" rows of structures painted in two or more slices: only two slices were used, with the shape of the first one. | Analyze the saved label map again. The other rows are right. |

**You have to measure or analyze again**

| Module | Who is affected |
|---|---|
| Parenchyma Analysis | Anyone who pressed **Apply** more than once with the same label map or with a filter: each run modified the data. Also anyone who saved the label map, or used it in another module, after one **Apply**: one coronal slice has wrong labels. Create the label map again. |
| Parenchyma Analysis | Anyone who used a filter when the module created the label map, even with one **Apply**: the CT was filtered although "Filter for Phenotype Analysis" was off, or filtered twice if it was on. The filter also replaced the CT, so other modules used in the same session measured the filtered values. |
| Parenchyma Analysis | Segmentations edited after the first **Apply** (the changes were ignored), and label maps of another scan with the same number of voxels (they were accepted). |
| Parenchyma Analysis | Histograms on screen after analyzing a second case in the same session: they could be those of the first one. |
| Parenchyma Analysis | The **Fast** lung label map in CTs with an odd number of rows or columns: it did not match the voxels of the CT. |
| Parenchyma Analysis | CTs not stored in the usual order (to the left, back and head), when the module created the label map: right and left, or upper and lower, were swapped. |
| Parenchyma Analysis | The picture of the PDF report could be from another slice, or from another volume with the same name. The numbers were right. |
| Parenchyma Analysis, Calcium Scoring, Body Composition | Anyone who selected another volume between the analysis and **Save** (or **Print**, in Parenchyma Analysis): results were saved with the name of the other case. |
| Calcium Scoring | Small regions of interest (the background could be listed as a lesion), several volumes in a session, changes of the volume, the region or the limits after the lesions were checked (the previous total could be saved), or clicks on the values of a lesion. |
| Lung lesion analyzer | GLRL texture features computed with NumPy 1.23 or later. They are not selected by default. |
| Lung lesion analyzer | Several nodules, edited label maps, volumes that are not axial, or sphere rows of a label map with several labels. |
| Lung lesion analyzer | Nodules segmented with the algorithm in a CT with a transform (Slicer adds one to CTs with variable slice spacing): another region was segmented and analyzed. |
| Lung lesion analyzer | The saved column `LesionType` was always "Unknown", and `Threshold` could be from another segmentation. |
| PAA Ratio, RV/LV Ratio, AV Ratio | Rulers placed with two or more CTs loaded: the image on screen could be of another CT, not the selected one. The saved data do not show it. |
| AV Ratio | Several CTs in a session: the rulers of the first could be used for the second. The saved coordinates show which were used. |
| Calibration | Two volumes with the same name (one could be overwritten with the other), or metal over 16 bits. If the segments were reordered or the marks exchanged, air and blood were swapped. |
| Interactive Lobe Segmentation | Several CTs in a session: the points and the lungs of one were used for the next. |
| Interactive Lobe Segmentation | A CT with a transform: the points were sent to the wrong position. |
| Parenchyma Subtype Training, Points Labelling | Cases whose names end in `_number` (`case_10` and `case_11` were saved in the same file, and `case_1_1` as `case`), and points placed after loading a file: they have the types of the last point of that file. |
| Parenchyma Subtype Training, Points Labelling | Scenes with volumes of the same name, or where one name is the beginning of another (their points were mixed), volumes renamed after placing points (not saved), and files with old codes that were loaded and saved again (points could be lost). |
| All the reports | Databases written by a version with other columns: values could be displayed and exported under the name of another measurement. The new version cannot detect rows that were already saved again in that way. |
| AirwayInspector | Rows of method 3 in CSV files (not valid), and airways created with the key `a` outside the axial view (created in another place). Also values read from the table after selecting another airway or method without analyzing it: they could belong to the previous one. |
| AirwayInspector | Phase congruency (method 2) with more than one airway: it was tuned with the last slice that was created. In a synthetic case the inner radius was 2.722 instead of 2.696. |
| AirwayInspector | Settings changed without analyzing again (**Compute Wall Automatically** off), and **Compute Wall For All Airways** with airways created with other settings: the results did not belong to the settings that were saved. |
| RegionType | Several label maps in a session: saving the output of one could replace the file of another. |
| RegionType | Edited output label maps: they were replaced with a copy of the input when the input or the output was selected in the panel. Check the saved files. |

Every correction is a separate commit whose title starts with `BUG(results)`. Its message has the old and new behaviour, an example and the test.

```bash
git log --grep='BUG(results)'
```

### Changes in how you work

- **Calibration** creates a new volume, `<name>_calibrated`. **Select it** in the modules that you use afterwards. The original CT is no longer modified.
- **Filters** also create a new volume instead of modifying the CT.
- **Values that were not measured** are empty in the panel, the database and the CSV. They used to be 0.
- **Save** is disabled, or shows a warning and saves nothing, until there are results for the selected case. "Saved" is displayed only if they were.
- **Calcium Scoring, exported CSV:** the titles `Agatston Score` and `Mass Score` are now `Agatston Score (non-standard variant, research only)` and `Mass Score (mean HU x mm^3, not calibrated)`. Update the scripts that read them. The columns of the database have the same names.
- **Calcium Scoring, scenes:** the 3D models and the label map of the lesions are not saved with the scene. Press **Update** to create them again.
- **Calcium Scoring, transforms:** a CT with a non-linear transform has to be hardened first. The module says so.
- **Label maps edited in another module** are loaded again in Body Composition and in Parenchyma Subtype Training-Labelling, and the previous results are removed.
- **Rulers and points** are Slicer Markups. Those of old scenes are converted and linked to their volume. If several volumes have the same name, some cannot be linked.
- **Reports** are stored in your user folder, not in the Slicer application. See [Upgrading](README.md#upgrading-from-an-earlier-version).

### Added

- **CIP Rib Analysis**, by axemasquelin, from the Project Week 2026.
- Tests with synthetic data for every enabled module. Those of the scripted modules run in an installed Slicer; those of the C++ modules need a build.
- A Segment Editor inside Body Composition, Calibration and Parenchyma Subtype Training-Labelling.

### Restored

- Body Composition, Parenchyma Subtype Training, and Parenchyma Subtype Training-Labelling.

### Fixed

- The build: a second `find_package(Slicer)` stopped it on every platform.
- ParticlesDisplay, RegionType and AirwayInspector load and display their data. Airways are saved in the scene.
- The MIP viewer displays a projection of the slab, and restores your views when you leave it.
- Crashes when the scene is closed, a scene is added or a node is removed.
- Compatibility with Qt 6, by Andras Lasso ([pull request 46](https://github.com/acil-bwh/SlicerCIP/pull/46)).

### Changed for developers

- The Chest Imaging Platform is pinned to a commit.
- The CMake project is called `Chest_Imaging_Platform`, like the extension.
- `CIP_` is a module, with helpers for rulers, reports, label map editing and command-line programs.

### Removed

- Code that was not built or did not work: `AirwayModule`, `Example`, `CIP_Blank`, `VolumeProbe`, `Scripted/attic` (with WinSCP binaries of 2014) and unused widgets. All of it is in the history of the repository.

### Known limitations

- There has been no complete build of the extension yet. See [Validation](Docs/Validation.md).
- The two trachea stent planning modules are still disabled.
- Several measurements differ from the standard definition with the same name. See [Known issues](Docs/KnownIssues.md).
