# CIP_RibAnalysis — Rib Analysis

A [3D Slicer](https://www.slicer.org/) scripted module that measures the volume, mean HU, mass and
density of the ribs in a CT, from a segmentation that already has them.

## Requirements

A CT and a segmentation with the names that
[TotalSegmentator](https://github.com/wasserth/TotalSegmentator) gives to the ribs
(`rib_left_1..12`, `rib_right_1..12`). Names like "Left 1st rib" are also recognized. The name of
a segment has priority over its ID, so a wrong rib can be corrected by renaming the segment.

This module does not segment the ribs, and it does not run or install TotalSegmentator. The
TotalSegmentator extension of Slicer can create the segmentation. Nothing else is needed.

## Usage

1. Open the module **CIP Rib Analysis**, in the category **Chest Imaging Platform**.
2. Select the input **CT volume** and the **rib segmentation**.
3. Click **Analyze**.
4. Outputs:
   - A results table (see below). The CT and the segmentation that were used are displayed over it.
   - A 3D view with the true ribs (levels 2-7) in blue and the others in gray. They are in a new
     node, "*segmentation* - Rib regions"; the original segmentation is not modified. If its other
     structures cover the ribs, hide them in the Data module.
   - Bar charts with the mean density and the mean mass per rib of each region (true / false /
     floating).

## Results table

| Rows | Volume, mass, density and mean HU |
|---|---|
| Rib Level 1-12 | Mean of the left and right ribs. If only one was measured, "Values" says which one |
| True (levels 2-7), False (8-10) and Floating (11-12) Rib Region | Mean per rib. All the ribs have the same weight |
| ALL RIBS (total) | Total volume and mass, total mass / total volume, and mean HU of all the voxels. It includes the level 1 |

- **TS Label**: labels of the ribs in TotalSegmentator (left/right).
- **Values**: if the row is a mean, one side only, or a total.
- **Ribs**: ribs measured, of the ones that the row should have.

There are no rows for each individual rib.

## Notes

- Mass is calculated with a piecewise linear conversion from HU to density, the same one that CIP
  uses for the lung parenchyma, whose code attributes it to Schneider et al. The authors still have
  to confirm this source, and if the conversion is suitable for ribs. It is not calibrated for each
  scanner or protocol.
- Rib level 1 is excluded from the true rib region because of field of view inconsistencies in the
  segmentations.
- If a rib is partially out of the CT, only the part that is inside is measured, without a warning.

## Credits and license

Written by [axemasquelin](https://github.com/axemasquelin) for the Project Week 2026.

For research use only. See the [license](../../LICENSE) of SlicerCIP.
