import os
import re
import tempfile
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

#
# CIP_RibAnalysisTest
#

class CIP_RibAnalysisTest(ScriptedLoadableModuleTest):
    """Tests with synthetic ribs. Each voxel is 0.5 x 0.8 x 2.5 = 1 mm3, so 0.001 cm3.

    Densities used in the tests (g/cm3), calculated by hand with the formulas of CIP_RibAnalysisLogic.mass:
        0 HU:    1.018
        200 HU:  1.017 + 0.592 * 0.2 = 1.1354
        1000 HU: 1.017 + 0.592 = 1.609
    """
    # Number of voxels of the left and right ribs
    VOXELS = {"left": 10, "right": 30}

    def __init__(self, *args, **kwargs):
        ScriptedLoadableModuleTest.__init__(self, *args, **kwargs)
        self.skipped = []

    def setUp(self):
        slicer.mrmlScene.Clear(0)
        self.logic = CIP_RibAnalysisLogic()

    def tearDown(self):
        self.logic.setAnnotation3D("")
        slicer.mrmlScene.Clear(0)

    # Helpers
    def _createCase(self, ribs, name="CT", otherSegments=()):
        """Create a CT and a segmentation
        :param ribs: dictionary (side, level) -> HU, with side "left" or "right"
        :param otherSegments: names of other segments
        :return: tuple (volume node, segmentation node)
        """
        shape = (30, 20, 60)
        voxels = np.full(shape, -800, np.int16)
        masks = {}
        for (side, level), hu in ribs.items():
            mask = np.zeros(shape, np.uint8)
            start = 5 if side == "left" else 25
            mask[2 * level, 10, start:start + self.VOXELS[side]] = 1
            voxels[mask > 0] = hu
            masks[f"rib_{side}_{level}"] = mask
        for i, segmentName in enumerate(otherSegments):
            mask = np.zeros(shape, np.uint8)
            mask[5:8, 2, 5 * i:5 * i + 4] = 1
            masks[segmentName] = mask
        # The usual orientation of the axial images (LPS)
        ijkToRAS = np.array([[-0.5, 0, 0, 12], [0, -0.8, 0, 34], [0, 0, 2.5, -56], [0, 0, 0, 1]])
        volume = slicer.util.addVolumeFromArray(voxels, ijkToRAS=ijkToRAS, name=name)
        segmentation = slicer.mrmlScene.AddNewNodeByClass("vtkMRMLSegmentationNode", f"{name} segmentation")
        segmentation.CreateDefaultDisplayNodes()
        segmentation.SetReferenceImageGeometryParameterFromVolumeNode(volume)
        for segmentName, mask in masks.items():
            segmentId = segmentation.GetSegmentation().AddEmptySegment(segmentName, segmentName)
            slicer.util.updateSegmentBinaryLabelmapFromArray(mask, segmentation, segmentId, volume)
        return volume, segmentation

    def _createAllRibs(self):
        """All the ribs have 200 HU in the left and 1000 HU in the right, but the levels 1 and 12, that have 0 HU"""
        return {(side, level): 0 if level in (1, 12) else hu
                for level in range(1, 13) for side, hu in (("left", 200), ("right", 1000))}

    def _analyze(self, volume, segmentation):
        table = slicer.mrmlScene.AddNewNodeByClass("vtkMRMLTableNode")
        self.logic.analyzeRibs(segmentation, volume, table)
        return table

    def _getRows(self, tableNode):
        """Return a dictionary: name of the row -> dictionary with the value of each column"""
        table = tableNode.GetTable()
        columns = [table.GetColumn(i) for i in range(table.GetNumberOfColumns())]
        rows = [{column.GetName(): column.GetValue(i) for column in columns} for i in range(table.GetNumberOfRows())]
        return {row["Rib"]: row for row in rows}

    def _checkRow(self, row, volume, mass, density, hu, values, count):
        self.assertAlmostEqual(row["Volume (cm³)"], volume, 6)
        self.assertAlmostEqual(row["Mass (g)"], mass, 6)
        self.assertAlmostEqual(row["Density (g/cm³)"], density, 5)
        self.assertAlmostEqual(row["Mean HU"], hu, 3)
        self.assertEqual(row["Values"], values)
        self.assertEqual(row["Ribs"], count)

    def _getChart(self, viewTag):
        """Return (title, {name of the series: values}) of the chart displayed in a plot view, or None"""
        chart = slicer.mrmlScene.GetSingletonNode(viewTag, "vtkMRMLPlotViewNode").GetPlotChartNode()
        if chart is None:
            return None
        series = {}
        for i in range(chart.GetNumberOfPlotSeriesNodes()):
            node = chart.GetNthPlotSeriesNode(i)
            column = node.GetTableNode().GetTable().GetColumnByName(node.GetYColumnName())
            series[node.GetName()] = [column.GetValue(j) for j in range(column.GetNumberOfTuples())]
        return chart.GetTitle(), series

    def _getAnnotation(self):
        return slicer.app.layoutManager().threeDWidget(0).threeDView().cornerAnnotation().GetText(2) or ""

    def _hasViews(self):
        if slicer.app.layoutManager() is None:
            reason = "charts, 3D view and panel (there is no main window)"
            if reason not in self.skipped:
                self.skipped.append(reason)
            return False
        return True

    # Tests
    def test_mass(self):
        """Mass of single voxels in all the intervals of the conversion from HU"""
        expected = {
            -1200: 0.00121,     # It is clipped to -1000
            -1000: 0.00121,
            -549: 0.465605,     # Middle point between (-1000, 0.00121) and (-98, 0.93)
            -98: 0.930486,      # 1.018 - 0.893 * 0.098
            0: 1.018,
            18: 1.034074,       # 1.018 + 0.893 * 0.018
            100: 1.1199,        # 1.003 + 1.169 * 0.1
            200: 1.1354,
            1000: 1.609
        }
        for hu, density in expected.items():
            # Voxel of 2 mm3 = 0.002 cm3
            self.assertAlmostEqual(self.logic.mass(np.array([hu], np.int16), 2.0), density * 0.002, 9, f"{hu} HU")
        total = self.logic.mass(np.array(list(expected), np.int16), 1000.0)
        self.assertAlmostEqual(total, sum(expected.values()), 6)

    def test_ribNames(self):
        expected = {
            "rib_left_1": ("L", 1), "rib_right_12": ("R", 12), "Left 1st rib": ("L", 1), "Right 2nd rib": ("R", 2),
            "LeftRib5": ("L", 5), "rib5_left": ("L", 5), "rib_left_2_copy": ("L", 2), "T10 left rib 3": ("L", 3),
            "Contribution left 5": None, "rib_left_13": None, "rib_left_120": None, "rib_left": None, "rib_3": None,
            "lung_upper_lobe_left": None, "vertebrae_T1": None, "": None
        }
        for name, rib in expected.items():
            self.assertEqual(self.logic._segmentToRib("Segment_1", name), rib, name)
            self.assertEqual(self.logic._segmentToRib(name, "Segment_1"), rib, name)
        # The name has priority, but only if it is a rib
        self.assertEqual(self.logic._segmentToRib("rib_left_3", "rib_left_4"), ("L", 4))
        self.assertEqual(self.logic._segmentToRib("rib_left_3", "Third rib"), ("L", 3))

    def test_valuesOfTheTable(self):
        volume, segmentation = self._createCase(self._createAllRibs(), otherSegments=["lung_left"])
        table = self._analyze(volume, segmentation)
        rows = self._getRows(table)
        self.assertEqual(list(rows), [f"Rib Level {i}" for i in range(1, 13)] + [
            "True Rib Region (avg)", "False Rib Region (avg)", "Floating Rib Region (avg)", "ALL RIBS (total)"])
        self.assertEqual(rows["Rib Level 4"]["TS Label"], "95/107")

        # Left: 10 voxels of 200 HU = 0.011354 g. Right: 30 voxels of 1000 HU = 0.04827 g
        level = (0.02, 0.029812, 1.3722, 600)
        self._checkRow(rows["Rib Level 1"], 0.02, 0.02036, 1.018, 0, "Mean of left and right", "2 of 2")
        self._checkRow(rows["Rib Level 4"], *level, "Mean of left and right", "2 of 2")
        self._checkRow(rows["True Rib Region (avg)"], *level, "Mean per rib", "12 of 12")
        self._checkRow(rows["False Rib Region (avg)"], *level, "Mean per rib", "6 of 6")
        # Mass: (0.011354 + 0.04827 + 0.01018 + 0.03054) / 4. Density: (1.1354 + 1.609 + 1.018 + 1.018) / 4
        self._checkRow(rows["Floating Rib Region (avg)"], 0.02, 0.025086, 1.1951, 300, "Mean per rib", "4 of 4")
        # Mass: 10 levels of 0.059624 and 2 of 0.04072. Density: 0.67768 / 0.48. HU: 10 * 32000 / 480
        self._checkRow(rows["ALL RIBS (total)"], 0.48, 0.67768, 1.4118333, 666.66667, "Total", "24 of 24")

        # The same results in a second run
        self.logic.analyzeRibs(segmentation, volume, table)
        self.assertEqual(self._getRows(table), rows)

    def test_missingSide(self):
        ribs = self._createAllRibs()
        del ribs[("left", 5)]
        del ribs[("right", 9)]
        volume, segmentation = self._createCase(ribs)
        table = slicer.mrmlScene.AddNewNodeByClass("vtkMRMLTableNode")
        metrics = self.logic.analyzeRibs(segmentation, volume, table)
        rows = self._getRows(table)
        self._checkRow(rows["Rib Level 5"], 0.03, 0.04827, 1.609, 1000, "Right only", "1 of 2")
        self._checkRow(rows["Rib Level 9"], 0.01, 0.011354, 1.1354, 200, "Left only", "1 of 2")
        self.assertEqual(rows["True Rib Region (avg)"]["Ribs"], "11 of 12")
        self.assertEqual(rows["ALL RIBS (total)"]["Ribs"], "22 of 24")
        self.assertEqual(self.logic.getSingleSideLevels(metrics), ["5 (right)", "9 (left)"])

    def test_renamedAndRepeatedRibs(self):
        # The numbering was corrected in the names. The IDs are still the old ones
        volume, segmentation = self._createCase({("left", 3): 200, ("left", 4): 1000},
                                                otherSegments=["Contribution left 3"])
        segments = segmentation.GetSegmentation()
        segments.GetSegment("rib_left_3").SetName("rib_left_4")
        segments.GetSegment("rib_left_4").SetName("rib_left_3")
        rows = self._getRows(self._analyze(volume, segmentation))
        self.assertAlmostEqual(rows["Rib Level 3"]["Mean HU"], 1000, 3)
        self.assertAlmostEqual(rows["Rib Level 4"]["Mean HU"], 200, 3)

        segments.GetSegment("rib_left_4").SetName("rib_left_4 copy")
        with self.assertRaisesRegex(ValueError, "both the left rib 4"):
            self._analyze(volume, segmentation)

    def test_segmentationIsNotModified(self):
        volume, segmentation = self._createCase(self._createAllRibs(), otherSegments=["lung_left"])
        display = segmentation.GetDisplayNode()
        display.SetSegmentVisibility3D("rib_left_4", False)
        display.SetVisibility3D(False)

        def getState():
            segments = segmentation.GetSegmentation()
            return [display.GetVisibility3D(), segments.ContainsRepresentation("Closed surface")] + [
                (i, segments.GetSegment(i).GetColor(), display.GetSegmentVisibility(i), display.GetSegmentVisibility3D(i),
                 tuple(display.GetSegmentOverrideColor(i)[j] for j in range(3))) for i in segments.GetSegmentIDs()]

        state = getState()
        table = self._analyze(volume, segmentation)
        self.assertEqual(getState(), state)

        # The ribs are displayed with another node, which is used again in the next analysis
        self.logic.analyzeRibs(segmentation, volume, table)
        nodes = [n for n in slicer.util.getNodesByClass("vtkMRMLSegmentationNode") if n is not segmentation]
        self.assertEqual(len(nodes), 1)
        ribs = nodes[0].GetSegmentation()
        self.assertEqual(ribs.GetNumberOfSegments(), 24)
        self.assertGreater(ribs.GetSegment("rib_left_4").GetRepresentation("Closed surface").GetNumberOfPoints(), 0)
        for actual, expected in ((ribs.GetSegment("rib_left_4").GetColor(), (0.2, 0.4, 0.85)),
                                 (ribs.GetSegment("rib_left_1").GetColor(), (0.7, 0.7, 0.7))):
            np.testing.assert_allclose(actual, expected, atol=1e-3)
        with self.assertRaisesRegex(ValueError, "original segmentation"):
            self.logic.analyzeRibs(nodes[0], volume, table)

    def test_staleResults(self):
        """The results of a case are not displayed with the next one"""
        if not self._hasViews():
            return
        self._analyze(*self._createCase(self._createAllRibs(), "First"))
        title, series = self._getChart("PlotView1")
        self.assertIn("First", title)
        np.testing.assert_allclose(series["Floating Rib Region"], [0, 0, 1.1951], atol=1e-5)
        self.assertIn("First", self._getAnnotation())
        self.assertIn("12 of 12 ribs: 1.3722 g/cm³", self._getAnnotation())

        # There are no regions in the second case
        table = self._analyze(*self._createCase({("left", 1): 200}, "Second"))
        self.assertIn("Second", table.GetAttribute(CIP_RibAnalysisLogic.SOURCE_ATTRIBUTE))
        self.assertIsNone(self._getChart("PlotView1"))
        self.assertIsNone(self._getChart("PlotView2"))
        self.assertEqual(self._getAnnotation(), "")

    def test_closeScene(self):
        if not self._hasViews():
            return
        self._analyze(*self._createCase(self._createAllRibs(), "First"))
        slicer.mrmlScene.Clear(0)
        # These tables get the IDs that the ones of the charts had
        for i in range(10):
            slicer.mrmlScene.AddNewNodeByClass("vtkMRMLTableNode", "Table of the user")
        self._analyze(*self._createCase(self._createAllRibs(), "Second"))
        for viewTag, title, values in (("PlotView1", "Mean Density of the Ribs - Second", (1.3722, 1.3722, 1.1951)),
                                       ("PlotView2", "Mean Mass per Rib - Second", (0.029812, 0.029812, 0.025086))):
            chart = self._getChart(viewTag)
            self.assertEqual(chart[0], title)
            self.assertEqual(list(chart[1]), [region for region, levels in RIB_REGIONS])
            for i, series in enumerate(chart[1].values()):
                np.testing.assert_allclose(series, [values[i] if j == i else 0 for j in range(3)], atol=1e-5)

    def test_wrongInputs(self):
        volume, segmentation = self._createCase({}, otherSegments=["lung_left"])
        with self.assertRaisesRegex(ValueError, "has no rib segments"):
            self._analyze(volume, segmentation)
        volume, segmentation = self._createCase({("left", 1): 200})
        volume.SetOrigin(5000, 0, 0)
        with self.assertRaisesRegex(ValueError, "outside"):
            self._analyze(volume, segmentation)

    def test_saveScene(self):
        """The results are the same after saving and loading the scene, and its nodes are used again"""
        table = self._analyze(*self._createCase(self._createAllRibs(), "Case A; 100%"))
        rows, source = self._getRows(table), table.GetAttribute(CIP_RibAnalysisLogic.SOURCE_ATTRIBUTE)
        table.SetName("Saved results")
        with tempfile.TemporaryDirectory() as directory:
            path = os.path.join(directory, "ribs.mrb")
            self.assertTrue(slicer.util.saveScene(path))
            slicer.mrmlScene.Clear(0)
            slicer.util.loadScene(path)
        table = slicer.util.getNode("Saved results")
        self.assertEqual(table.GetAttribute(CIP_RibAnalysisLogic.SOURCE_ATTRIBUTE), source)
        loadedRows = self._getRows(table)
        self.assertEqual(list(loadedRows), list(rows))
        for name, row in rows.items():
            self.assertEqual(list(loadedRows[name]), list(row))
            for column, value in row.items():
                if isinstance(value, float):
                    # The files have 6 digits
                    self.assertAlmostEqual(loadedRows[name][column] / (value or 1), 1 if value else 0, 4, f"{name}, {column}")
                else:
                    self.assertEqual(loadedRows[name][column], value)
        count = slicer.mrmlScene.GetNumberOfNodes()
        self.logic.analyzeRibs(slicer.util.getNode("Case A; 100% segmentation"), slicer.util.getNode("Case A; 100%"), table)
        self.assertEqual(slicer.mrmlScene.GetNumberOfNodes(), count)

    def test_panel(self):
        if not self._hasViews():
            return
        slicer.util.selectModule("CIP_RibAnalysis")
        widget = slicer.modules.cip_ribanalysis.widgetRepresentation().self()
        self.assertFalse(widget.ui.analyzeButton.enabled)
        self.assertIn("CT volume", widget.ui.analyzeButton.toolTip)

        volume, segmentation = self._createCase(self._createAllRibs())
        labelmap = slicer.modules.volumes.logic().CreateAndAddLabelVolume(volume, "labelmap")
        widget.ui.ctInputSelector.setCurrentNode(labelmap)
        self.assertIsNot(widget.ui.ctInputSelector.currentNode(), labelmap)
        widget.ui.ctInputSelector.setCurrentNode(volume)
        widget.ui.ribSegmentationSelector.setCurrentNode(segmentation)
        self.assertTrue(widget.ui.analyzeButton.enabled)
        widget.ui.analyzeButton.click()
        table = widget.ui.outputTableSelector.currentNode()
        self.assertAlmostEqual(self._getRows(table)["ALL RIBS (total)"]["Mass (g)"], 0.67768, 6)
        self.assertIs(widget.ui.resultsTableView.mrmlTableNode(), table)
        self.assertIn("CT segmentation", widget.ui.resultsSourceLabel.text)
        self.assertEqual(widget.ui.analyzeButton.text, "Analyze")

        # The text of the 3D view is only for this module
        self.assertIn("1.3722", self._getAnnotation())
        slicer.util.selectModule("Data")
        self.assertEqual(self._getAnnotation(), "")
        slicer.util.selectModule("CIP_RibAnalysis")
        self.assertIn("1.3722", self._getAnnotation())

        # An analysis that fails does not leave an empty table or change the previous one
        rows = self._getRows(table)
        tableCount = slicer.mrmlScene.GetNumberOfNodesByClass("vtkMRMLTableNode")
        noRibs = slicer.mrmlScene.AddNewNodeByClass("vtkMRMLSegmentationNode", "No ribs")
        widget.ui.ribSegmentationSelector.setCurrentNode(noRibs)
        widget.ui.outputTableSelector.setCurrentNode(None)
        self.assertIsNone(widget.ui.outputTableSelector.currentNode())
        self.assertEqual(widget.ui.resultsSourceLabel.text, "")
        widget.ui.analyzeButton.click()
        self.assertEqual(slicer.mrmlScene.GetNumberOfNodesByClass("vtkMRMLTableNode"), tableCount)
        self.assertEqual(self._getRows(table), rows)
        self.assertTrue(widget.ui.analyzeButton.enabled)

        slicer.mrmlScene.Clear(0)
        self.assertFalse(widget.ui.analyzeButton.enabled)
        self.assertEqual(self._getAnnotation(), "")
        self.assertIsNone(widget.ui.resultsTableView.mrmlTableNode())
