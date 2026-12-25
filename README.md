# SlicerCIP: Chest Imaging Platform for 3D Slicer

![Chest Imaging Platform](Resources/Screenshot1.png)

SlicerCIP is a [3D Slicer](https://www.slicer.org) extension with quantitative imaging biomarkers for chest CT: emphysema and other parenchymal phenotypes, airway and vessel measurements, lung nodules, body composition and more. It is the graphical front end of the [Chest Imaging Platform](https://chestimagingplatform.org).

**For research use only.** It is not a medical device and must not be used for clinical decisions. Some measurements differ from the standard definition with the same name: read [Known issues](Docs/KnownIssues.md) before you publish results.

## Install

For **Slicer 5.12**. The complete extension has not been built or published for this version yet; see [Validation](Docs/Validation.md) for what was tested.

Once it is published:

1. Open Slicer, then **View → Extensions Manager** (**Slicer → Extensions Manager** on some versions).
2. Search for `Chest_Imaging_Platform` and select **Install**.
3. Restart Slicer. The modules are in the category **Chest Imaging Platform**, except Particles Display and Region Type Display, which are in **Converters**.

It does not need any other extension or Python package.

## Modules

| Module | Purpose |
|---|---|
| Parenchyma Analysis | Densitometry (LAA%, HAA%, percentiles, mass, volume) and histograms by lung, lobe or third |
| Interactive Lobe Segmentation | Lobes from points placed on the fissures |
| Lung lesion analyzer | Nodule segmentation and features of the nodule and its surroundings |
| Calcium Scoring | Coronary calcium in a region of interest. A non-standard variant of the Agatston score |
| PAA Ratio | Pulmonary artery to aorta diameter ratio |
| RV/LV Ratio | Right to left ventricle diameter ratio |
| AV Ratio | Airway to vessel diameter ratio |
| Body Composition | Area and density of muscle and fat |
| CIP Rib Analysis | Volume, density and mass by rib level, from a segmentation with the names of TotalSegmentator |
| Calibration | Linear calibration of a CT with air and blood references |
| MIP viewer | Maximum, minimum and mean intensity slabs |
| Parenchyma Subtype Training | Points labelled with a parenchymal subtype, to train classifiers |
| Parenchyma Subtype Training-Labelling | The same labels painted as regions |
| AirwayInspector | Airway wall measurements in reformatted slices |
| Particles Display | Display of airway, vessel and fissure particles |
| Region Type Display | Display of label maps with chest regions and types |

Tutorials: [Parenchyma Analysis](https://chestimagingplatform.org/files/chestimagingplatform/files/parenchymaanalysis_tutorial.pdf), [Lung lesion analyzer](https://chestimagingplatform.org/files/chestimagingplatform/files/lung_lesion_analyzer.pdf), [Interactive Lobe Segmentation](https://chestimagingplatform.org/files/chestimagingplatform/files/interactivelobesegmentation_tutorial_pn.pdf), [PAA Ratio](https://chestimagingplatform.org/files/chestimagingplatform/files/paa_ratio.pdf), [Body Composition](https://chestimagingplatform.org/files/chestimagingplatform/files/body_composition.pdf), [MIP viewer](https://chestimagingplatform.org/files/chestimagingplatform/files/mip_viewer.pdf), [Parenchyma Subtype Training](https://chestimagingplatform.org/files/chestimagingplatform/files/parenchymasubtypetraining_tutorial.pdf). They were written for earlier versions, so some panels look different.

## Upgrading from an earlier version

**Check your earlier results.** This version corrects several values, such as the RV/LV ratio, which was displayed as LV/RV. [The changelog](CHANGELOG.md) says who is affected and how to recalculate.

**Copy your files before you remove the old Slicer.** Saved reports are now in your user folder. Up to Slicer 5.6 they could be inside the Slicer application, and they are lost if you delete it. The new version only copies report databases from the old user folders, not from another Slicer application. Copy:

- **Reports:** `CIP.db` and `CIP_AVRatio.db` from the folder `slicer.org/CIP` (or `NA-MIC/CIP`) of the old application to the folder `CIP` next to your Slicer settings file. **Edit → Application Settings** shows where that file is.
- **Points and label maps** saved in the default folders: `CIP/<module>/results`, in the same place as the reports.
- **Nodule seeds** (`*_seedEvaluation.xml`): the folder `Results` next to `CIP_LesionModel.py`, inside the old extension.

## Documentation

- [Changelog](CHANGELOG.md)
- [Known issues and pending scientific decisions](Docs/KnownIssues.md)
- [Status of each module](Docs/ModuleStatus.md)
- [Validation: what was tested and what was not](Docs/Validation.md)
- [Developer guide: build, test, contribute](Docs/DeveloperGuide.md)
- [Branches and releases](Docs/ReleaseProcess.md)
- [Technical assessment before the migration](Docs/Assessment.md)
- [Recommendations](Docs/Recommendations.md)

## Citation

San José Estépar R, Ross JC, Harmouche R, Onieva J, Diaz AA, Washko GR. Chest Imaging Platform: An Open-Source Library and Workstation for Quantitative Chest Imaging. *American Thoracic Society International Conference Abstracts*, 2015, A4975. [doi:10.1164/ajrccm-conference.2015.191.1_MeetingAbstracts.A4975](https://doi.org/10.1164/ajrccm-conference.2015.191.1_MeetingAbstracts.A4975)

## Licence and funding

BSD 3-Clause; see [LICENSE](LICENSE). Developed by the Applied Chest Imaging Laboratory, Brigham and Women's Hospital. This work is funded by the National Heart, Lung, and Blood Institute of the National Institutes of Health under Award Number R01HL116931. The content is solely the responsibility of the authors and does not necessarily represent the official views of the National Institutes of Health.
