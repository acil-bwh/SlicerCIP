# Known issues and scientific decisions pending

The Slicer 5.12 migration did not change any formula, definition, threshold or estimator. Where the code computes something other than its name or its documentation suggests, the behaviour was kept, the line was marked `KNOWN ISSUE` in the source, and the question is listed here for the scientific owners of the extension.

Changing any of these alters reported numbers, so each one needs its own commit, a changelog entry, and a comparison on reference cases.

## Decide first

These affect the meaning of a number that users are likely to publish.

| # | Module | What it does now | Effect | Decision needed |
|---|---|---|---|---|
| 1 | AirwayInspector | Lengths are measured in voxels, and the table labels them mm. | With 0.7 mm voxels, a tube with a radius of 2.1 mm in plane was reported as 4.3 to 4.4 when it was oblique. Areas are off by the square. | Convert to mm? Every value changes unless voxels are 1 mm. |
| 2 | CIP_CalciumScoring | The "Agatston" score is not the standard one (see below). | The same 6 mm cube of 250 HU scores 144, 288 or 576 with slices of 3, 1.5 or 0.75 mm. | Add the standard score as a new column, and keep or remove this variant? |
| 3 | CIP_CalciumScoring | The mass score is mean HU × volume, without the calibration factor. | It is not in mg. | Calibrate it, or rename it? |
| 4 | CIP_LesionModel | GLCM matrices are not normalised; entropy and uniformity use counts, not probabilities. | Most texture features depend on the size of the lesion. | Adopt the standard (IBSI) definitions? |
| 5 | CIP_RibAnalysis | HU are converted to density with a formula that the CIP code attributes to Schneider et al. | Its source, and whether it suits ribs, are not confirmed. | The authors have to confirm the citation and its validity. |

## Calcium scoring

- **Density weight:** each 3D lesion has one weight, from its maximum over all slices. The standard weights each axial slice by its own maximum. A lesion with 150 HU in one slice and 450 HU in the next scores 32 here and 20 with weights per slice.
- **Slice thickness:** areas are added over all slices without the usual thickness / 3 mm correction.
- **Minimum size:** 1 mm³ of volume, not 1 mm² of area in a slice.
- **Upper limits:** by default, voxels over 1000 HU are ignored and regions over 500 mm³ are not listed. The panel says how many regions were left out.
- **Threshold under 130 HU:** the weight of the lesions with a maximum of 129 HU or less is 2, not 0 or 1.

The panel, its help and the titles of the report say that the score is a non-standard, research-only variant.

## Lesion features (CIP_LesionModel)

| Feature | What it does now |
|---|---|
| First-order entropy and uniformity | Use the number of voxels per gray level instead of the probability. Entropy also lacks the negative sign. |
| GLCM | Matrices hold counts. The correlation uses the mean and deviation of the matrix values. |
| GLRL | Run lengths can come from another run when there is background in the line; equal runs in a line count once; lines with one voxel are ignored. |
| Renyi dimensions | The correlation dimension squares the values again at each scale. The information dimension can be NaN with positive and negative HU. |
| Spherical disproportion | The cube root is applied only to π. |
| Compactness 1 | The exponent is 2/3; the usual definition has 3/2. |
| Surface area | Voxels of 0 HU count as background. The areas of the x and y faces are swapped, which matters only if the x and y spacing differ. |
| Extruded measures | Same swap, and they use the absolute HU, so −900 and 900 HU are equivalent. They need more than 1 GB of memory for a sphere of 25 mm. |
| Sphere distances | Fast marching overestimates the distance, so the spheres are 12% to 19% smaller than the nominal ones. |
| Sphere radii | They depend on the field of view. Under 100 mm (for example, a cropped human CT) the radii for small animals are used, without warning. |
| Parenchymal volume | Code 5 is called "Emphysema", but in the CIP conventions it is ground glass; emphysema is 4. |
| Parenchymal volume, label map | It must contain only the types. CIP label maps with region and type (region + 256 × type) are rejected with a message. |
| Column `Axis` | The brackets of the saved text are not balanced. Programs that read it have to allow for this. |
| Segmentation threshold | The default is 0; the documentation of the algorithm says −0.5. Which one is right was not verified. |
| Empty regions | Every feature is reported as 0, which looks like a real value. |
| Several labels in a label map | All the voxels that are not zero are one nodule. |

## Parenchyma, filters and calibration

- **Kurtosis and skewness** in CIP_ParenchymaAnalysis use other estimators than the CIP command-line programs.
- **Labels with a type** (region + 256 × type) are not counted in any region; CIP counts them.
- **Right lung labelled in several ways** (label 2, lobes, thirds): only the last group is used for the right lung. The left lung merges its lobes and thirds.
- **Report picture:** the trachea and other regions under −950 HU are also painted as emphysema. The statistics are not affected.
- **Lung splitter:** it does not remove small isolated components.
- **"2D" filters:** the NLM and median filters use a radius of 1 slice in z, so they also use the neighbouring slices. The Gaussian filter is always 3D.
- **Calibration:** values are truncated towards zero, not rounded.

## Body composition

- Only the left subcutaneous fat has a "(non lean)" row; the right one does not. Decide which is intended.

## Airways (AirwayInspector)

- The centring step adds a displacement in pixels of 0.25 mm to a voxel index.
- The decimals of the threshold are dropped.
- "PC - Multiple Kernels" cannot work from the panel. It now reports the failure instead of storing the values of another method. Decide whether to remove it.

## C++ modules: faults that are still there

These are errors, not decisions. A correction with a test was prepared for each one, but it is not in the repository yet.

| Module | What happens | What to do until then |
|---|---|---|
| AirwayInspector | Phase congruency (method 2) is tuned with the last slice that was created, not with the one of the airway. In a synthetic case the inner radius was 2.722 instead of 2.696. | With this method, analyze each airway just after its slice is created. Do not use "Compute Wall For All Airways". |
| AirwayInspector | If a setting is changed without analyzing again ("Compute Wall Automatically" is off), the table and the CSV keep the results of the previous settings. | Press **Compute Wall For Selected Airway** after every change. |
| AirwayInspector | "Compute Wall For All Airways" saves the settings of the panel in every airway, but measures slices that were created with other settings. | Use the same settings for all the airways from the start. |
| RegionType | If an output label map was edited, selecting its input again, or opening the panel after loading the scene, replaces it with a copy of the input. **The edits are lost.** | Save the edited label map with another name. |
| RegionType | All the regions and types are visible again after selecting another output or loading a scene. | Select them again. |

## Rulers (PAA, RV/LV and AV ratios)

- The suggested positions of the PAA and RV/LV rulers are voxel indices for 512 × 512 images. They can fall outside smaller ones.
- In CIP_AVRatio, saving again stores all the ruler sets again, so rows are repeated in the database and the report.
- Cases are identified by the name of the volume only. Two CTs with the same name are mixed in the database and the report.
- "Move up" can move down if the first slice of the volume is the superior one (from reading the code, not tested).

## Transforms

Slicer adds a non-linear transform to CTs with variable slice spacing, so this can happen without the user knowing.

- **Lung lesion analyzer:** the voxels are right, but volumes, shapes and radii in mm use the nominal spacing of the CT, not the real one of each slice. There is no warning.
- **Calcium scoring:** it does not accept these CTs until the transform is hardened, and says so.
- **Points:** see the next section.
- **Segment editor:** if a non-linear transform is hardened first in the segmentation and then in the CT, the borders can change by one voxel. Harden the CT only, or first.

## Points and files

- **Privacy:** the geometry XML contains the names of the user and the computer. Consider this before sharing the files.
- **Origin:** it is written in RAS, although the file says that its coordinate system is LPS.
- **Precision:** coordinates are written with 6 significant digits.
- **Transforms:** in CIP_PointsLabelling and CIP_ParenchymaSubtypeTraining, the transform of a volume is not applied to the saved points. Slicer adds one to CTs with variable slice spacing.
- **Code 86** is both the main type "Nodule" and the ILD subtype "Nodule". It is read back as the main type.
- **World to voxel conversion** (`Util.ras_to_ijk`) truncates instead of rounding.
- `Point.get_hash` ignores the description, so two points that differ only in it are considered equal.
- **Old report databases:** earlier versions wrote values by column position. If the columns had changed between versions, old rows can have values in the wrong column. This cannot be detected automatically.

## Chest Imaging Platform (command-line programs)

The version built with this extension (`Slicer/ChestImagingPlatform`, `a28e8102`) and the original repository (`acil-bwh/ChestImagingPlatform`) differ by a factor of √2 in the stencil radius of `GenerateStenciledLabelMapFromParticles`. Decide which one is right before the pinned version is moved.

## Modules not included

| Module | Reason |
|---|---|
| CIP_TracheaStentPlanningOptimized | Its area function returned between 0% and 73% of the right area on a cylinder, so it reports wrong radii. Port it only together with a new area calculation. |
| CIP_TracheaStentPlanning | An earlier version of the same tool. Recommended for retirement. |
| CIP_LesionRads (`project-week2026`) | Mostly a copy of the features of CIP_LesionModel, installed to the same paths. Its fixes were ported to CIP_LesionModel. |
| CIP_Sybil (`project-week2026`) | The upstream package needs Python below 3.11 and Slicer has 3.12. Its overlay swaps left and right, and it installs packages without asking. |
