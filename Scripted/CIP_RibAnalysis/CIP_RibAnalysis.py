import os
import re
import logging
import numpy as np
import vtk
import slicer
from slicer.ScriptedLoadableModule import *
from slicer.util import VTKObservationMixin


# TotalSegmentator rib structures (original label indices 92-115). SlicerTotalSegmentator sets each
# segment's ID to these structure names, so ribs can be matched by ID/name directly.
RIB_STRUCTURE_NAMES = [f"rib_left_{i}" for i in range(1, 13)] + \
                      [f"rib_right_{i}" for i in range(1, 13)]

# Anatomical rib regions, by level.
# True ribs (1-7) attach directly to the sternum via their own costal cartilage.
# False ribs (8-10) attach indirectly, via the cartilage of the rib above.
# Floating ribs (11-12) have no anterior attachment at all.
# Note: level 1 was excluded from the "true" rib region due to inconsistencies in the segmentations due to FOV.
# Adjust RIB_REGIONS if you want level 1 included (and the levels of _showRibs3D).
RIB_REGIONS = [
    ("True Rib Region", range(2, 8)),     # levels 2-7
    ("False Rib Region", range(8, 11)),   # levels 8-10
    ("Floating Rib Region", range(11, 13)),  # levels 11-12
]


#
# CIP_RibAnalysis
#

class CIP_RibAnalysis(ScriptedLoadableModule):
    """Analyzes rib segmentations to extract volume, mass, and density metrics based on the equations of the CIP parenchyma analysis"""

    def __init__(self, parent):
        ScriptedLoadableModule.__init__(self, parent)
        self.parent.title = "CIP Rib Analysis"
        self.parent.categories = ["Chest Imaging Platform"]
        self.parent.dependencies = []
        self.parent.contributors = ["Applied Chest Imaging Laboratory"]
        self.parent.helpText = """
Analyzes rib segmentations from TotalSegmentator to extract metrics per rib level (mean of the left and right sides):
- Volume
- Mean HU
- Mass
- Density
- Mean per rib of the same metrics in the True/False/Floating rib regions, and total of all the ribs combined

Mass and density are estimated from the HU with the equation that CIP uses for the lung parenchyma. It has not been
validated for ribs in this module. For research use only.

WORKFLOW:
1. Load CT image and rib segmentation in Slicer. The segments must have the names of TotalSegmentator (rib_left_1 ...
rib_right_12). This module does not segment the ribs
2. Load this module
3. Select the CT volume and rib segmentation
4. Click "Analyze" to get metrics table
"""
        # The scenes that are saved after an analysis need the layout when they are loaded, also if the
        # module has not been opened
        slicer.app.connect("startupCompleted()", CIP_RibAnalysisLogic.registerRegionDensityLayout)


#
# CIP_RibAnalysisWidget
#

class CIP_RibAnalysisWidget(ScriptedLoadableModuleWidget, VTKObservationMixin):
    """Widget for rib analysis"""

    def __init__(self, parent=None):
        ScriptedLoadableModuleWidget.__init__(self, parent)
        VTKObservationMixin.__init__(self)
        self.logic = None

    def setup(self):
        ScriptedLoadableModuleWidget.setup(self)
        
        # Load UI
        uiWidget = slicer.util.loadUI(self.resourcePath("UI/CIP_RibAnalysis.ui"))
        self.layout.addWidget(uiWidget)
        self.ui = slicer.util.childWidgetVariables(uiWidget)
        
        # Set MRML scene on all widgets
        uiWidget.setMRMLScene(slicer.mrmlScene)
        self.ui.ctInputSelector.setMRMLScene(slicer.mrmlScene)
        self.ui.ribSegmentationSelector.setMRMLScene(slicer.mrmlScene)
        self.ui.outputTableSelector.setMRMLScene(slicer.mrmlScene)
        self.ui.resultsTableView.setMRMLScene(slicer.mrmlScene)
        
        # Create logic
        self.logic = CIP_RibAnalysisLogic()
        
        # Connect buttons
        self.ui.analyzeButton.clicked.connect(self.onAnalyzeButton)
        
        # Connect selectors for button state updates
        self.ui.ctInputSelector.currentNodeChanged.connect(self.updateButtonStates)
        self.ui.ribSegmentationSelector.currentNodeChanged.connect(self.updateButtonStates)
        
        self.ui.outputTableSelector.currentNodeChanged.connect(self.updateResults)

        self.addObserver(slicer.mrmlScene, slicer.mrmlScene.EndCloseEvent, self.onSceneClosed)

        # Initial button state
        self.updateButtonStates()
        self.updateResults()

    def enter(self):
        if self.logic is not None:
            self.logic.showAnnotation3D(True)

    def exit(self):
        if self.logic is not None:
            self.logic.showAnnotation3D(False)

    def cleanup(self):
        self.removeObservers()
        if self.logic is not None:
            self.logic.setAnnotation3D("")

    def onSceneClosed(self, caller=None, event=None):
        """The text of the 3D view is not a node, so it is not removed with the scene"""
        self.logic.setAnnotation3D("")
        self.updateResults()

    def updateResults(self, node=None):
        """Display the selected table, and the images that were used to calculate it"""
        table = self.ui.outputTableSelector.currentNode()
        self.ui.resultsTableView.setMRMLTableNode(table)
        source = table.GetAttribute(CIP_RibAnalysisLogic.SOURCE_ATTRIBUTE) if table is not None else None
        self.ui.resultsSourceLabel.setText(source or "")

    def updateButtonStates(self):
        """Enable/disable buttons based on selections"""
        # Analysis needs both the CT image (for HU-based density) and the rib segmentation.
        missing = []
        if self.ui.ctInputSelector.currentNode() is None:
            missing.append("a CT volume")
        if self.ui.ribSegmentationSelector.currentNode() is None:
            missing.append("a rib segmentation")
        self.ui.analyzeButton.enabled = not missing
        self.ui.analyzeButton.toolTip = f"Select {' and '.join(missing)} first" if missing else \
            "Measure the ribs and write the results in the output table"

    def onAnalyzeButton(self):
        """Analyze rib segmentation"""
        newTable = None
        try:
            ribSegmentation = self.ui.ribSegmentationSelector.currentNode()
            ctVolume = self.ui.ctInputSelector.currentNode()

            if not ribSegmentation:
                slicer.util.errorDisplay("Please select a rib segmentation")
                return

            if not ctVolume:
                slicer.util.errorDisplay("Please select a CT volume (required for HU-based density)")
                return
            
            # Create output table if needed
            outputTable = self.ui.outputTableSelector.currentNode()
            if not outputTable:
                newTable = slicer.mrmlScene.AddNewNodeByClass("vtkMRMLTableNode", "RibAnalysis_Results")
                outputTable = newTable
            
            # Run analysis
            self.ui.analyzeButton.enabled = False
            self.ui.analyzeButton.setText("Analyzing...")
            slicer.app.processEvents()
            
            ribMetrics = self.logic.analyzeRibs(ribSegmentation, ctVolume, outputTable)
            
            self.ui.outputTableSelector.setCurrentNode(outputTable)
            self.updateResults()

            message = f"Analysis complete! {len(ribMetrics)} of {len(RIB_STRUCTURE_NAMES)} ribs were measured."
            singleLevels = self.logic.getSingleSideLevels(ribMetrics)
            if singleLevels:
                slicer.util.warningDisplay(
                    f"{message}\n\nThese levels have only one side, so their values are not the mean of left and "
                    f"right: {', '.join(singleLevels)}"
                )
            else:
                slicer.util.infoDisplay(message)
            
        except Exception as e:
            if newTable is not None and newTable.GetNumberOfRows() == 0:
                slicer.mrmlScene.RemoveNode(newTable)
            slicer.util.errorDisplay(f"Analysis failed: {str(e)}")
            logging.error(f"Analysis error: {e}", exc_info=True)
        finally:
            self.ui.analyzeButton.setText("Analyze")
            self.updateButtonStates()


#
# CIP_RibAnalysisLogic
#

class CIP_RibAnalysisLogic(ScriptedLoadableModuleLogic):
    """Logic for rib analysis"""

    # Attribute of the results table with the names of the CT and the segmentation
    SOURCE_ATTRIBUTE = "CIP_RibAnalysis.Source"

    def __init__(self):
        ScriptedLoadableModuleLogic.__init__(self)
        self.annotationText = ""

    def analyzeRibs(self, ribSegmentationNode, ctVolumeNode, outputTableNode):
        """Compute per-rib volume, density and mass from a TotalSegmentator rib segmentation.

        Each rib segment is identified by its segment ID/name (rib_left_1 ... rib_right_12).
        From each segment, volume, mass, and density (mass/volume) are extracted, and then aggregated via the
        unweighted mean for the levels.
        Finally, aggregate metrics for the True/False/Floating rib regions and all ribs combined are computed and added to the results table.

        :return: dictionary (side, level) -> dictionary with the metrics of the rib
        """
        logging.info("Starting rib analysis...")

        if ctVolumeNode is None:
            raise ValueError("A CT volume is required for HU-based density.")
        if ribSegmentationNode.GetAttribute("CIP_RibAnalysis.Role"):
            raise ValueError(f"'{ribSegmentationNode.GetName()}' was created by this module to display the ribs. "
                             "Select the original segmentation.")

        ct_array = slicer.util.arrayFromVolume(ctVolumeNode)  # (k, j, i)
        spacing = ctVolumeNode.GetSpacing()
        cubicMMPerVoxel = spacing[0] * spacing[1] * spacing[2]
        voxelVolCm3 = cubicMMPerVoxel / 1000.0
        logging.info(f"Spacing: {spacing}, voxel volume: {voxelVolCm3} cm^3")

        # Identify and measure each rib segment.
        segmentation = ribSegmentationNode.GetSegmentation()
        ribMetrics = {}  # keyed by (side, level)
        ribSegmentIds = self._getRibSegmentIds(segmentation)
        if not ribSegmentIds:
            message = (f"'{ribSegmentationNode.GetName()}' has no rib segments. Expected segments named "
                       "rib_left_1 ... rib_right_12, as the ones that TotalSegmentator creates.")
            if not hasattr(slicer.modules, "totalsegmentator"):
                message += (" This module does not segment the ribs. You can do it with the TotalSegmentator "
                            "extension, which is not installed (see the Extensions Manager), or load a "
                            "segmentation created with TotalSegmentator.")
            raise ValueError(message)

        for (side, level), segId in ribSegmentIds.items():
            mask = slicer.util.arrayFromSegmentBinaryLabelmap(
                ribSegmentationNode, segId, ctVolumeNode
            )
            hu = ct_array[mask > 0]
            voxelCount = int(hu.size)
            if voxelCount == 0:
                continue

            volumeCm3 = voxelCount * voxelVolCm3
            massG = self.mass(hu, cubicMMPerVoxel)  # piecewise HU -> mass (g)
            meanDensity = massG / volumeCm3 if volumeCm3 > 0 else 0.0

            ribMetrics[(side, level)] = {
                'side': side,
                'level': level,
                'ts_label': self._ribLabelValue(side, level),
                'volume_cm3': volumeCm3,
                'mean_hu': float(hu.mean()),
                'sum_hu': float(hu.sum()),
                'voxel_count': voxelCount,
                'density': meanDensity,
                'mass_grams': massG,
            }

        if not ribMetrics:
            raise ValueError(
                f"The {len(ribSegmentIds)} rib segments of '{ribSegmentationNode.GetName()}' are empty or outside "
                f"of the CT '{ctVolumeNode.GetName()}'. Check that both are from the same scan."
            )

        logging.info(f"Measured {len(ribMetrics)} rib segments")
        self._populateResultsTable(outputTableNode, ribMetrics)
        outputTableNode.SetAttribute(
            self.SOURCE_ATTRIBUTE, f"CT: {ctVolumeNode.GetName()}, segmentation: {ribSegmentationNode.GetName()}")
        # Do not leave the density of a previous analysis if there are no true ribs in this one
        self.setAnnotation3D("")
        self._showRibs3D(ribSegmentationNode, ribMetrics, ctVolumeNode.GetName())
        self._showRegionDensityChart(ribMetrics, ctVolumeNode.GetName())
        logging.info("Rib analysis complete")
        return ribMetrics

    def _getRibSegmentIds(self, segmentation):
        """Return a dictionary (side, level) -> segment ID with the ribs of the segmentation.

        :raises ValueError: if two segments are the same rib
        """
        segmentIds = {}
        for segId in segmentation.GetSegmentIDs():
            segName = segmentation.GetSegment(segId).GetName()
            rib = self._segmentToRib(segId, segName)
            if rib is None:
                continue
            if rib in segmentIds:
                otherName = segmentation.GetSegment(segmentIds[rib]).GetName()
                raise ValueError(
                    f"The segments '{otherName}' and '{segName}' are both the {'left' if rib[0] == 'L' else 'right'} "
                    f"rib {rib[1]}. Rename or remove one of them."
                )
            segmentIds[rib] = segId
        return segmentIds

    def _segmentToRib(self, segmentId, segmentName):
        """Return (side, level) for a rib segment, or None if it isn't a rib.

        Works for raw TotalSegmentator IDs (rib_left_1) and terminology display names
        (e.g. "Left 1st rib") that the standard-names option may apply.
        The name has priority, because it is what the user sees and can correct. The ID is used
        when the name does not tell the rib.
        """
        for text in (segmentName, segmentId):
            if not text:
                continue
            # Separate also names like LeftRib1
            t = re.sub(r"(?<=[a-z])(?=[A-Z])", "_", text).lower()
            # Whole words only ("Contribution left 5" is not a rib). The number can follow "rib" directly,
            # but not other letters ("T10 left rib 3" is the rib 3)
            if not re.search(r"(?<![a-z])ribs?(?![a-z])", t):
                continue
            sideMatch = re.search(r"(?<![a-z])(left|right)(?![a-z])", t)
            levelMatch = re.search(r"(?:(?<![a-z0-9])|(?<=rib))(\d{1,2})(?:st|nd|rd|th)?(?![a-z0-9])", t)
            if sideMatch and levelMatch:
                level = int(levelMatch.group(1))
                if 1 <= level <= 12:
                    return ("L" if sideMatch.group(1) == "left" else "R", level)
        return None

    def getSingleSideLevels(self, ribMetrics):
        """Return texts with the levels where only one of the sides was measured (ex: ["5 (right)"])"""
        return [f"{level} ({'left' if side == 'L' else 'right'})" for side, level in sorted(ribMetrics, key=lambda k: k[1])
                if (('R' if side == 'L' else 'L'), level) not in ribMetrics]

    def _ribLabelValue(self, side, level):
        # TotalSegmentator label values: rib left 1..12 -> 92..103, rib right 1..12 -> 104..115.
        return (91 if side == 'L' else 103) + level

    def mass(self, data, cubicMMPerVoxel):
        # KNOWN ISSUE (see Docs/KnownIssues.md): the source of this HU to density conversion, and if it is suitable
        # for ribs, have to be confirmed by the authors. It is the one of the "Mass" phenotype of the CIP
        # parenchyma analysis (cip_python/phenotypes/parenchyma_phenotypes.py), whose code attributes it to
        # Schneider et al.
        # This quantity is computed in a piecewise linear form.
        # Mass is computed in grams. First compute the
        # contribution in HU interval from -98 and below.
        pheno_val = 0.0
        HU_tmp = data[data < -98].clip(-1000)
        if HU_tmp.shape[0] > 0:
            m = (1.21e-3 - 0.93) / (-1000 + 98)
            b = 1.21e-3 + 1000 * m
            pheno_val += np.sum((m * HU_tmp + b) * cubicMMPerVoxel * 0.001)

        # Now compute the mass contribution in the interval
        # [-98, 18] HU. Note that the original
        # interval is defined from -98HU to 14HU, but we
        # extend it slightly here so there are no gaps in
        # coverage. The values we report in the interval
        # [14, 23] should be viewed as approximate.
        HU_tmp = data[np.logical_and(data >= -98, data <= 18)]
        if HU_tmp.shape[0] > 0:
            pheno_val += \
                np.sum((1.018 + 0.893 * HU_tmp / 1000.0) * cubicMMPerVoxel * 0.001)

        # Compute the mass contribution in the interval
        # (18, 100]
        HU_tmp = data[np.logical_and(data > 18, data <= 100)]
        if HU_tmp.shape[0] > 0:
            pheno_val += np.sum((1.003 + 1.169 * HU_tmp / 1000.0) * cubicMMPerVoxel * 0.001)

        # Compute the mass contribution in the interval > 100
        HU_tmp = data[data > 100]
        if HU_tmp.shape[0] > 0:
            pheno_val += np.sum((1.017 + 0.592 * HU_tmp / 1000.0) * cubicMMPerVoxel * 0.001)

        return pheno_val

    def _showRibs3D(self, ribSegmentationNode, ribMetrics, caseName):
        """Show all the measured ribs in the 3D view. Highlight the ribs used for the main metrics.
        True Rib levels (2-7) are colored a single flat blue color; all other rib levels (1, and 8-12)
        are colored a flat neutral gray. Both groups are visible together.

        The ribs are displayed with a segmentation node of this module, which has only their surfaces. The
        segmentation of the user (colors, visibility and representations) is not modified.

        Also shows a 3D corner annotation with the True Rib Region average density.
        """
        TRUE_RIB_COLOR = (0.2, 0.4, 0.85)    # flat blue for all True ribs
        GRAY = (0.7, 0.7, 0.7)              # flat gray for every other rib level

        trueLevels = set(range(2, 8))
        trueRibs = {key: m for key, m in ribMetrics.items() if key[1] in trueLevels}

        ribsNode = self._getOwnNode("vtkMRMLSegmentationNode", "ribs3D")
        ribsNode.SetName(f"{ribSegmentationNode.GetName()} - Rib regions")
        ribsNode.GetSegmentation().RemoveAllSegments()
        ribsNode.SetSourceRepresentationToClosedSurface()
        ribsNode.CreateDefaultDisplayNodes()
        # Same position as the original, also if its transform is modified later
        ribsNode.SetAndObserveTransformNodeID(ribSegmentationNode.GetTransformNodeID())

        segmentIds = self._getRibSegmentIds(ribSegmentationNode.GetSegmentation())
        logic = slicer.modules.segmentations.logic()
        for key in sorted(ribMetrics):
            surface = vtk.vtkPolyData()
            if not logic.GetSegmentClosedSurfaceRepresentation(ribSegmentationNode, segmentIds[key], surface, False):
                raise RuntimeError(f"The surface of the segment {segmentIds[key]} could not be created")
            name = ribSegmentationNode.GetSegmentation().GetSegment(segmentIds[key]).GetName()
            color = TRUE_RIB_COLOR if key in trueRibs else GRAY
            ribsNode.AddSegmentFromClosedSurfaceRepresentation(surface, name, color, segmentIds[key])

        # The slice views already have the segmentation of the user
        ribsNode.GetDisplayNode().SetVisibility2D(False)
        ribsNode.GetDisplayNode().SetVisibility3D(True)
        if slicer.app.layoutManager() is not None:
            slicer.util.resetThreeDViews()

        if not trueRibs:
            logging.warning("No True Rib segments (levels 2-7) found; their density is not displayed.")
            return

        # Show the True Rib Region average density as a 3D corner annotation.
        trueDensities = [m['density'] for m in trueRibs.values()]
        avgDensity = sum(trueDensities) / len(trueDensities)
        expectedCount = 2 * len(trueLevels)
        self.setAnnotation3D(
            f"{caseName}\nTrue Rib Region, mean density of {len(trueDensities)} of {expectedCount} ribs: "
            f"{avgDensity:.4f} g/cm³ (shown in blue)"
        )

    def setAnnotation3D(self, text):
        """Set the text of the 3D view's corner. Empty to remove it."""
        previousText = self.annotationText
        self.annotationText = text
        if text or previousText:
            self.showAnnotation3D(True)

    def showAnnotation3D(self, show):
        """Display (or hide) the text annotation in the 3D view's corner.

        Uses the 3D view's CornerAnnotation actor directly via the view's renderer,
        so no extra MRML nodes are needed.
        """
        layoutManager = slicer.app.layoutManager()
        if layoutManager is None or layoutManager.threeDViewCount == 0:
            return
        threeDWidget = layoutManager.threeDWidget(0)
        threeDView = threeDWidget.threeDView()
        threeDView.cornerAnnotation().SetText(2, self.annotationText if show else "")  # upper-right corner
        threeDView.cornerAnnotation().GetTextProperty().SetColor(1, 1, 1)
        threeDView.forceRender()

    def _aggregate(self, ribMetricsSubset):
        """Combine a list of per-rib metric dicts into one row with the totals. The density is total mass / total
        volume, and the mean HU is the one of all the voxels.
        """
        totalVolume = sum(m['volume_cm3'] for m in ribMetricsSubset)
        totalMass = sum(m['mass_grams'] for m in ribMetricsSubset)
        totalVoxels = sum(m['voxel_count'] for m in ribMetricsSubset)
        totalSumHu = sum(m['sum_hu'] for m in ribMetricsSubset)

        return {
            'volume_cm3': totalVolume,
            'mass_grams': totalMass,
            'density': (totalMass / totalVolume) if totalVolume > 0 else 0.0,
            'mean_hu': (totalSumHu / totalVoxels) if totalVoxels > 0 else 0.0,
        }

    def _aggregateSimpleAverage(self, ribMetricsSubset):
        """Combine a list of per-rib metric dicts into one row with their means. All the ribs have the same weight,
        so the density is not the mean mass / the mean volume.
        """
        ribCount = len(ribMetricsSubset)
        if ribCount == 0:
            return {'volume_cm3': 0.0, 'mass_grams': 0.0, 'density': 0.0, 'mean_hu': 0.0}

        avgVolume = sum(m['volume_cm3'] for m in ribMetricsSubset) / ribCount
        avgMass = sum(m['mass_grams'] for m in ribMetricsSubset) / ribCount
        avgDensity = sum(m['density'] for m in ribMetricsSubset) / ribCount
        avgMeanHu = sum(m['mean_hu'] for m in ribMetricsSubset) / ribCount

        return {
            'volume_cm3': avgVolume,
            'mass_grams': avgMass,
            'density': avgDensity,
            'mean_hu': avgMeanHu,
        }

    # Custom layout ID for "2 stacked Plot views (replacing axial) + Coronal + Sagittal + 3D".
    REGION_DENSITY_LAYOUT_ID = 50601

    @staticmethod
    def registerRegionDensityLayout():
        """Register (once) a custom four-up layout where the axial (Red) slice
        slot is replaced by TWO stacked Plot views (density on top, mass below),
        keeping Coronal (Green), Sagittal (Yellow), and the 3D view as in the
        standard four-up layout. Does not alter or remove any other existing layouts.
        """
        layoutManager = slicer.app.layoutManager()
        if layoutManager is None:
            return None
        layoutLogic = layoutManager.layoutLogic()
        layoutNode = layoutLogic.GetLayoutNode()

        # If this custom layout description was already registered (e.g. a previous
        # analysis run in this session), don't re-register it.
        layoutId = CIP_RibAnalysisLogic.REGION_DENSITY_LAYOUT_ID
        if layoutNode.IsLayoutDescription(layoutId):
            return layoutId

        customLayout = (
            "<layout type=\"vertical\" split=\"true\">"
            " <item><layout type=\"horizontal\">"
            "  <item><layout type=\"vertical\">"
            "   <item><view class=\"vtkMRMLPlotViewNode\" singletontag=\"PlotView1\">"
            "    <property name=\"viewlabel\" action=\"default\">P1</property>"
            "   </view></item>"
            "   <item><view class=\"vtkMRMLPlotViewNode\" singletontag=\"PlotView2\">"
            "    <property name=\"viewlabel\" action=\"default\">P2</property>"
            "   </view></item>"
            "  </layout></item>"
            "  <item><view class=\"vtkMRMLViewNode\" singletontag=\"1\">"
            "   <property name=\"viewlabel\" action=\"default\">1</property>"
            "  </view></item>"
            " </layout></item>"
            " <item><layout type=\"horizontal\">"
            "  <item><view class=\"vtkMRMLSliceNode\" singletontag=\"Green\">"
            "   <property name=\"orientation\" action=\"default\">Coronal</property>"
            "   <property name=\"viewlabel\" action=\"default\">G</property>"
            "   <property name=\"viewcolor\" action=\"default\">#6EB04B</property>"
            "  </view></item>"
            "  <item><view class=\"vtkMRMLSliceNode\" singletontag=\"Yellow\">"
            "   <property name=\"orientation\" action=\"default\">Sagittal</property>"
            "   <property name=\"viewlabel\" action=\"default\">Y</property>"
            "   <property name=\"viewcolor\" action=\"default\">#EDD54C</property>"
            "  </view></item>"
            " </layout></item>"
            "</layout>"
        )
        layoutNode.AddLayoutDescription(layoutId, customLayout)
        return layoutId

    def _getOwnNode(self, className, role):
        """Get the node that this module uses for something (ex: the table of a chart), or create it.

        The node is identified by an attribute that is saved in the scene. The ID cannot be used to know if a
        node is still valid: after the scene is closed, the new nodes get the IDs of the old ones.
        """
        for node in slicer.util.getNodesByClass(className):
            if node.GetAttribute("CIP_RibAnalysis.Role") == role:
                return node
        node = slicer.mrmlScene.AddNewNodeByClass(className, f"RibAnalysis_{role}")
        node.SetAttribute("CIP_RibAnalysis.Role", role)
        return node

    def _buildRegionBarChart(self, regionNames, regionValues, valueColumnName,
                              chartTitle, role):
        """Shared helper to build/update a (vertical) bar chart for the 3 rib
        regions, identifying each region via the LEGEND rather than axis tick text.

        :param role: text that identifies the nodes of this chart
        Returns the vtkMRMLPlotChartNode that was built/updated.
        """
        REGION_COLORS = {
            "True Rib Region": (0.2, 0.4, 0.85),     # blue, matches 3D True rib color
            "False Rib Region": (0.6, 0.6, 0.6),
            "Floating Rib Region": (0.3, 0.3, 0.3),
        }
        DEFAULT_COLOR = (0.5, 0.5, 0.5)
        numRegions = len(regionNames)

        # One table + one series PER region, so each series's Name shows up as its
        # own legend entry. Each table has a row for EVERY region's X position
        # (0..numRegions-1), with only this region's own row holding the real
        # value -- the rest are 0 -- so every series shares the same X spacing and
        # therefore the same computed bar width.
        seriesNodes = []
        for i, (name, value) in enumerate(zip(regionNames, regionValues)):
            chartTableNode = self._getOwnNode("vtkMRMLTableNode", f"{role}ChartTable_{i}")
            # It is only the source of the chart. Do not offer it as an output table
            chartTableNode.SetHideFromEditors(True)
            table = chartTableNode.GetTable()
            table.RemoveAllColumns()
            table.RemoveAllRows()

            indexCol = vtk.vtkFloatArray()
            indexCol.SetName("Region Index")
            valueCol = vtk.vtkFloatArray()
            valueCol.SetName(valueColumnName)
            for j in range(numRegions):
                indexCol.InsertNextValue(float(j))
                valueCol.InsertNextValue(value if j == i else 0.0)
            table.AddColumn(indexCol)
            table.AddColumn(valueCol)
            chartTableNode.Modified()

            plotSeriesNode = self._getOwnNode("vtkMRMLPlotSeriesNode", f"{role}PlotSeries_{i}")
            plotSeriesNode.SetName(name)  # this populates the legend entry
            plotSeriesNode.SetAndObserveTableNodeID(chartTableNode.GetID())
            plotSeriesNode.SetXColumnName("Region Index")
            plotSeriesNode.SetYColumnName(valueColumnName)
            plotSeriesNode.SetPlotType(slicer.vtkMRMLPlotSeriesNode.PlotTypeBar)
            color = REGION_COLORS.get(name, DEFAULT_COLOR)
            plotSeriesNode.SetColor(*color)

            seriesNodes.append(plotSeriesNode)

        plotChartNode = self._getOwnNode("vtkMRMLPlotChartNode", f"{role}PlotChart")
        plotChartNode.RemoveAllPlotSeriesNodeIDs()
        for seriesNode in seriesNodes:
            plotChartNode.AddAndObservePlotSeriesNodeID(seriesNode.GetID())
        plotChartNode.SetTitle(chartTitle)
        plotChartNode.SetXAxisTitle("Region")
        plotChartNode.SetYAxisTitle(valueColumnName)
        plotChartNode.SetLegendVisibility(True)   # region names identified here

        return plotChartNode

    def _showRegionDensityChart(self, ribMetrics, caseName):
        """Show two stacked bar charts for the True/False/Floating rib regions:
        Density (g/cm^3) on top, Mass (g) below. Both use the exact same per-region
        average computed for the results table (_aggregateSimpleAverage), so the
        charts always match it exactly. Replaces the axial (Red) slice view in the
        four-up layout; Coronal, Sagittal, and 3D are unchanged.
        """
        regionNames = []
        regionDensities = []
        regionMasses = []
        for regionName, levelRange in RIB_REGIONS:
            levels = set(levelRange)
            subset = [m for (side, level), m in ribMetrics.items() if level in levels]
            if not subset:
                continue
            aggregated = self._aggregateSimpleAverage(subset)
            regionNames.append(regionName)
            regionDensities.append(aggregated['density'])
            regionMasses.append(aggregated['mass_grams'])

        if not regionDensities:
            logging.warning("No rib region data available; skipping region charts.")
            # Do not leave the charts of a previous analysis
            self._showCharts(None, None)
            return

        densityChartNode = self._buildRegionBarChart(
            regionNames, regionDensities,
            valueColumnName="Density (g/cm³)",
            chartTitle=f"Mean Density of the Ribs - {caseName}",
            role="regionDensity",
        )
        massChartNode = self._buildRegionBarChart(
            regionNames, regionMasses,
            valueColumnName="Mass (g)",
            chartTitle=f"Mean Mass per Rib - {caseName}",
            role="regionMass",
        )

        # Switch the axial (Red) slot in the four-up layout to two stacked Plot
        # views and show density (top) / mass (bottom) there. Coronal/Sagittal/3D
        # are unchanged.
        layoutManager = slicer.app.layoutManager()
        if layoutManager is None:
            return
        layoutId = self.registerRegionDensityLayout()
        if layoutId is None:
            return
        layoutManager.setLayout(layoutId)

        self._showCharts(densityChartNode, massChartNode)

    def _showCharts(self, densityChartNode, massChartNode):
        """Display the charts in the plot views of the layout. None for an empty view."""
        for viewTag, chartNode in (("PlotView1", densityChartNode), ("PlotView2", massChartNode)):
            plotViewNode = slicer.mrmlScene.GetSingletonNode(viewTag, "vtkMRMLPlotViewNode")
            if plotViewNode is not None:
                plotViewNode.SetPlotChartNodeID(chartNode.GetID() if chartNode is not None else None)

    def _populateResultsTable(self, tableNode, ribMetrics):
        """Populate the output table with one row per rib LEVEL (1-12), averaging
        Left and Right together, plus aggregate rows for the True/False/Floating
        rib regions and an ALL RIBS totals row.
        The column "Values" tells if the volume and the mass of the row are the average of its ribs or their
        total, and "Ribs" how many ribs were measured, of the ones that the row should have.
        """
        table = tableNode.GetTable()
        table.RemoveAllColumns()
        table.RemoveAllRows()

        labelCol = vtk.vtkStringArray()  # string because the aggregate rows do not have a label
        labelCol.SetName("TS Label")
        ribCol = vtk.vtkStringArray()
        ribCol.SetName("Rib")
        valuesCol = vtk.vtkStringArray()
        valuesCol.SetName("Values")
        countCol = vtk.vtkStringArray()
        countCol.SetName("Ribs")
        volCol = vtk.vtkFloatArray()
        volCol.SetName("Volume (cm³)")
        huCol = vtk.vtkFloatArray()
        huCol.SetName("Mean HU")
        densCol = vtk.vtkFloatArray()
        densCol.SetName("Density (g/cm³)")
        massCol = vtk.vtkFloatArray()
        massCol.SetName("Mass (g)")

        # Not an empty text: when Slicer loads a table, it skips the first cell of a row if it is empty, and the
        # other values of the row are moved to the previous column
        noLabel = "-"

        def addRow(label, rib, values, count, expectedCount, metrics):
            labelCol.InsertNextValue(label)
            ribCol.InsertNextValue(rib)
            valuesCol.InsertNextValue(values)
            countCol.InsertNextValue(f"{count} of {expectedCount}")
            volCol.InsertNextValue(metrics['volume_cm3'])
            huCol.InsertNextValue(metrics['mean_hu'])
            densCol.InsertNextValue(metrics['density'])
            massCol.InsertNextValue(metrics['mass_grams'])

        # Per-level rows: levels 1..12, averaging Left and Right together (simple,
        # unweighted mean of the two sides -- same approach as _aggregateSimpleAverage).
        # If only one side is present for a level, that side's value is used as-is
        # (an "average" of one value is just that value), and the row says which side it is.
        for level in range(1, 13):
            sidesPresent = [
                ribMetrics[key] for key in (('L', level), ('R', level)) if key in ribMetrics
            ]
            if not sidesPresent:
                continue
            levelMetrics = self._aggregateSimpleAverage(sidesPresent)

            # TS Label has no single value once both sides are merged; show both,
            # e.g. "95 / 107", so the row is still traceable to the TotalSegmentator IDs.
            tsLabels = "/".join(str(m['ts_label']) for m in sidesPresent)
            if len(sidesPresent) == 2:
                values = "Mean of left and right"
            else:
                values = "Left only" if sidesPresent[0]['side'] == 'L' else "Right only"
            addRow(tsLabels, f"Rib Level {level}", values, len(sidesPresent), 2, levelMetrics)

        # Regional aggregate rows (True/False/Floating). Each row averages across
        # every rib in that region -- all levels in the range, both left and right
        # pooled together -- for Volume, Mass, Density, and Mean HU alike (simple,
        # unweighted mean; see _aggregateSimpleAverage). These are per-rib averages,
        # not regional totals.
        for regionName, levelRange in RIB_REGIONS:
            levels = set(levelRange)
            subset = [m for (side, level), m in ribMetrics.items() if level in levels]
            if not subset:
                continue
            addRow(noLabel, f"{regionName} (avg)", "Mean per rib", len(subset), 2 * len(levels),
                   self._aggregateSimpleAverage(subset))

        # Grand totals row across all ribs, including the level 1, which is not in any region.
        addRow(noLabel, "ALL RIBS (total)", "Total", len(ribMetrics), len(RIB_STRUCTURE_NAMES),
               self._aggregate(list(ribMetrics.values())))

        table.AddColumn(labelCol)
        table.AddColumn(ribCol)
        table.AddColumn(valuesCol)
        table.AddColumn(countCol)
        table.AddColumn(huCol)
        table.AddColumn(massCol)
        table.AddColumn(volCol)
        table.AddColumn(densCol)

        tableNode.Modified()
        logging.info("Results table populated")
