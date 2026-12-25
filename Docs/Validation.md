# Validation

What was tested for the Slicer 5.12 migration, and what was not. December 2026, Slicer 5.12.4 (revision 34645), macOS 15.7 on an Apple silicon computer, with the Intel package of Slicer.

**All the data was synthetic.** No CT of a patient was used, and the complete extension has not been built. This is enough to say that the modules work and that their numbers did not change by accident. It is not a clinical or a scientific validation.

## Summary

| Area | State |
|---|---|
| Scripted modules in Slicer 5.12.4 | Tested: 15 enabled modules, no failures |
| Same numbers as before the migration | Tested with synthetic data, where the old code could run |
| C++ modules | Compiled and tested without the build system of the extension |
| Build, package and installation of the extension | **Pending** |
| CIP programs (lungs, NLM filter, lobes, nodules) | **Pending**: simulated in the tests |
| Real CTs and DICOM | **Pending** |
| Scenes and databases of users | Tested only with simulated ones |
| Windows, Linux, Slicer for Apple silicon, Qt 6 | **Pending** |

## Self tests

Every enabled scripted module has a self test, and all of them run in the same Slicer:

| Run | Passed | Failed | Not run |
|---|---|---|---|
| With the main window | 15 | 0 | 2: the disabled trachea modules |
| Without the main window | 14 | 0 | 3: the same and `CIP_MIPViewer` |

Without the main window, the tests of panels, mouse and views are not run either, and the output says which ones. Repeat it with `Testing/run_tests.sh`.

The tests were also checked: known faults were put back in the code of each module, and most of them made a test fail. New tests were added for the ones that were not detected.

In addition:

- Each of the 14 modules with a panel was opened in its own Slicer. Three scenes were added while it was open, its CTs were removed, the scene was closed, another one was added, and the module was reloaded. There were no crashes or Python errors.
- The modules were run from a folder with only the files that would be installed. No file is missing.

## Numbers compared with the previous version

The old code was repaired only as much as needed to run in Slicer 5.12, and both versions analyzed the same synthetic volumes.

| Module | Comparison | Result |
|---|---|---|
| PAA and RV/LV ratio | Diameters and ratios | Equal within 0.00001 mm. RV/LV is inverted on purpose |
| AV ratio | 20 ruler sets | Displayed values identical. In 21 saved rows, only `AVRationMeanMm` changes, in 19 |
| Parenchyma Analysis | 12 combinations, first analysis | Identical |
| Lung splitter | 160 random label maps, and 48 orientations | Identical in the usual orientation. The others are now right |
| Calibration | 24 combinations | Identical |
| Calcium Scoring | Score of each lesion | Identical |
| Lung lesion analyzer | 438 features, and 16 spheres | Identical, except the corrected GLRL features |
| Body Composition | 8 cases | Identical, except "(non lean)" rows. These match an independent calculation with SciPy |
| Rib Analysis | 16 rows, with the original code of its author | Identical |
| Parenchyma Subtype Training | Geometry XML | Identical, except the date |
| AirwayInspector | 96 result sets, methods 0 to 2 | Identical |

The deliberate changes are in the [changelog](../CHANGELOG.md).

## C++ modules

They were compiled with the headers of VTK 9.6.2 and ITK 5.4, linked with the libraries of the installed Slicer, and loaded in it.

| Module | Tests passed |
|---|---|
| AirwayInspector | 10 of 10 |
| RegionType | 6 of 6 |
| ParticlesDisplay | 5 of 5 |

Five faults that were found later are not corrected in these versions. They are in [Known issues](KnownIssues.md#c-modules-faults-that-are-still-there).

The CMake files of the extension were configured only with simulated dependencies.

## Saved data

| Data | Tested |
|---|---|
| Scenes with the old annotation rulers | Yes, simulated: the rulers are converted and linked to the right volume, also with repeated names and identifiers |
| Report databases of previous versions | Yes, written with the old class and with other columns |
| Geometry XML without identifiers, in other encodings or with unknown codes | Yes, simulated |
| Files saved by users | No |

If two volumes of an old scene have the same name, some nodule rulers cannot be linked. The module says so.

## Pending

Do these before the first release. Steps 1 to 4 need the complete build.

1. Build, `ctest`, package and installation on Linux, macOS and Windows.
2. Automatic lung label map, NLM filter, lobe segmentation and nodule segmentation with the CIP programs. Check the orientation of the nodule label map in a CT that is not axial.
3. AirwayInspector, ParticlesDisplay and RegionType from the installed package, with real particles and label maps.
4. Slicer Preview with Qt 6.
5. CTs loaded from DICOM: thin slices, variable slice spacing, with contrast, and not axial. Compare with accepted values.
6. Scenes, XML files and databases of real studies. Work with copies.
7. Rib Analysis with real segmentations of TotalSegmentator.
8. The reports of the ACIL case navigator.
9. Memory and time with several complete CTs in one session. Only the label map of Body Composition was measured: about 0.5 s with 512 × 512 × 400 voxels.
10. The dark theme, by eye.
