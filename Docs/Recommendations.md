# Recommendations

In order of priority. The scientific questions are in [KnownIssues.md](KnownIssues.md), and the release steps in [ReleaseProcess.md](ReleaseProcess.md).

## 1. Before the release

1. **Build and test the complete extension.** It is the largest gap: the CIP programs have not been run with this version. Either a local build of Slicer 5.12, or the first Preview package after the stable branch is protected.
2. **Try real CTs**, at least one of each: thin slices, variable slice spacing, contrast, and an acquisition that is not axial. Compare with values that you trust.
3. **Protect the users of the stable version** with the `5.12` branch, before `develop` is updated.
4. **Tell the users** about the values that have to be checked, first RV/LV and AV ratio, GLRL features, and "(non lean)" rows. The [changelog](../CHANGELOG.md) can be used as the text.
5. **Confirm the formula of `CIP_RibAnalysis`** with its authors, or disable the module in this release.

## 2. Scientific decisions

In this order, because of their effect on published numbers:

1. Millimetres or voxels in AirwayInspector.
2. A standard Agatston score next to the current variant, and a name for the mass score.
3. Definitions of the features of CIP_LesionModel. The practical option is to add the standard set (IBSI) with new names, and to keep the current one for studies in progress.
4. Case identity. Results are stored with the name of the volume only. Adding the DICOM patient and study identifiers would avoid mixing cases, but it also stores personal data.
5. Names of the user and the computer in the geometry XML.

## 3. Next version

| Work | Benefit |
|---|---|
| Automatic tests in GitHub: run `Testing/run_tests.py` with a Slicer package in each pull request | Faults are found before a change is merged |
| A set of anonymized reference CTs with accepted values, outside of the repository | Changes of the results can be detected on real data |
| Replace the lung label map of CIP with a current segmentation (for example, the one of another extension) as an option | Less dependence on programs that are difficult to build |
| Use the DICOM database and Subject Hierarchy to choose and name the cases | Fewer mistakes between cases |
| Read lung masks with the names of TotalSegmentator in Parenchyma Analysis | Lobes without placing points |
| Move the repeated code of Body Composition and Labelling for external edits to `LabelmapSegmentEditor` | Less code to maintain |
| Decide the future of `CIP_LesionRads` and `CIP_Sybil` | `project-week2026` can be closed |

## 4. Interface

**Required for 5.12 and done:** panels of the removed Editor and annotations, selectors that did not list the CTs, buttons disabled when they cannot work, and messages instead of Python errors.

**Recommended and done:** colours that can be read in the dark theme, the name of the case over the results, tools that are switched off when the user leaves the module, and one ruler set visible at a time.

**Optional, not done:**

| Module | Suggestion |
|---|---|
| All | Restore the layout of the user when leaving the module |
| Ratios | Wider buttons (some texts are cut), number of the current AV set, rounded values |
| Parenchyma Analysis | Save whether a filter was used. Do not require the segment "other" |
| Calibration | Ask before losing the marks when another volume is selected |
| Calcium Scoring | Save the thresholds and the region with the score. Warn before saving 0 when no lesion is checked |
| Lung lesion analyzer | Warn when the radii for small animals are used, and before long calculations |
| Interactive Lobe Segmentation | Rename "Fissures Volume" to "Lobes" |
| Parenchyma Subtype Training | Number of points of each type |
| Body Composition | Colours of the segments in the table. Show the results without scrolling |
| Rib Analysis | Names of the regions in the charts. Warn when a rib touches the border of the CT |
