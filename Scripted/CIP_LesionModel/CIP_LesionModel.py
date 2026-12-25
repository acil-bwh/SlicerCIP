import os, sys
import shutil
import sqlite3
import tempfile
import vtk, qt, ctk, slicer
from slicer.ScriptedLoadableModule import *
from slicer.util import VTKObservationMixin
import collections
import itertools
import numpy as np
import time
import SimpleITK as sitk
import logging
from collections import OrderedDict

from CIP.logic.SlicerUtil import SlicerUtil, CLINotAvailableError
from CIP.logic import Util, VolumeRulers
from CIP.logic import GeometryTopologyData, Point
from CIP.ui import CaseReportsWidget, MIPViewerWidget
from CIP.ui.CaseReportsWidget import CaseReportsStorageError

from FeatureWidgetHelperLib import FeatureExtractionLogic
import FeatureWidgetHelperLib
import FeatureExtractionLib

#############################
# CIP_LesionModel
#############################
class CIP_LesionModel(ScriptedLoadableModule):
    """Uses ScriptedLoadableModule base class, available at:
    https://github.com/Slicer/Slicer/blob/master/Base/Python/slicer/ScriptedLoadableModule.py
    """

    def __init__(self, parent):
        ScriptedLoadableModule.__init__(self, parent)
        self.parent.title = "Lung lesion analyzer"
        self.parent.categories = SlicerUtil.CIP_ModulesCategory
        self.parent.dependencies = [SlicerUtil.CIP_ModuleName]
        self.parent.contributors = ["Jorge Onieva (jonieva@bwh.harvard.edu)", "Applied Chest Imaging Laboratory",
                                    "Brigham and Women's Hospital"]
        self.parent.helpText = """This module allows to segment benign nodules and tumors in the lung.
            Besides, it analyzes a lot of different features inside the nodule and in its surroundings,
            in concentric spheres of different radius centered in the centroid of the nodule<br>
            A quick tutorial of the module can be found <a href='https://chestimagingplatform.org/files/chestimagingplatform/files/lung_lesion_analyzer.pdf'>here</a>"""
        self.parent.acknowledgementText = SlicerUtil.ACIL_AcknowledgementText


#############################
# CIP_LesionModelWidget
#############################
class CIP_LesionModelWidget(ScriptedLoadableModuleWidget, VTKObservationMixin):
    """Uses ScriptedLoadableModuleWidget base class, available at:
    https://github.com/Slicer/Slicer/blob/master/Base/Python/slicer/ScriptedLoadableModule.py
    """

    def __init__(self, parent=None):
        """Widget constructor (existing module)"""
        ScriptedLoadableModuleWidget.__init__(self, parent)
        VTKObservationMixin.__init__(self)
        self.moduleName = "CIP_LesionModel"
        self.__initVars__()

    def __initVars__(self):
        self.logic = CIP_LesionModelLogic()
        self.__featureClasses__ = None
        self.__storedColumnNames__ = None
        self.__analyzedSpheres__ = set()
        self.__analysisCancelled__ = False
        self.seedCheckboxes = []        # List of tuples (checkbox, id of the control point)

        # Timer for dynamic zooming
        self.zoomToSeedTimer = qt.QTimer()
        self.zoomToSeedTimer.setInterval(100)
        self.zoomToSeedTimer.timeout.connect(self.zoomToSeed)


    @property
    def storedColumnNames(self):
        """ Column names that will be stored in the CaseReportsWidget
        @return:
        """
        if self.__storedColumnNames__ is None:
            self.__storedColumnNames__ = ["CaseId", "Date", "NoduleId", "SphereRadius", "Threshold", "LesionType", "Seeds_LPS", "Axis"]
            # Create a single features list with all the "child" features
            self.__storedColumnNames__.extend(itertools.chain.from_iterable(iter(self.featureClasses.values())))
        return self.__storedColumnNames__

    @property
    def featureClasses(self):
        """ Dictionary that contains all MainFeature-ChildFeatures values
        @return:
        """
        if self.__featureClasses__ is None:
            self.__featureClasses__ = collections.OrderedDict()
            self.__featureClasses__["First-Order Statistics"] = ["Voxel Count", "Gray Levels", "Energy", "Entropy",
                                                                 "Minimum Intensity", "Maximum Intensity",
                                                                 "Mean Intensity",
                                                                 "Median Intensity", "Range", "Mean Deviation",
                                                                 "Root Mean Square", "Standard Deviation",
                                                                 "Ventilation Heterogeneity",
                                                                 "Skewness", "Kurtosis", "Variance", "Uniformity"]
            self.__featureClasses__["Morphology and Shape"] = ["Volume mm^3", "Volume cc", "Surface Area mm^2",
                                                               "Surface:Volume Ratio", "Compactness 1", "Compactness 2",
                                                               "Maximum 3D Diameter", "Spherical Disproportion",
                                                               "Sphericity"]
            self.__featureClasses__["Texture: GLCM"] = ["Autocorrelation", "Cluster Prominence", "Cluster Shade",
                                                        "Cluster Tendency", "Contrast", "Correlation",
                                                        "Difference Entropy",
                                                        "Dissimilarity", "Energy (GLCM)", "Entropy(GLCM)",
                                                        "Homogeneity 1",
                                                        "Homogeneity 2", "IMC1", "IDMN", "IDN", "Inverse Variance",
                                                        "Maximum Probability", "Sum Average", "Sum Entropy",
                                                        "Sum Variance",
                                                        "Variance (GLCM)"]  # IMC2 missing
            self.__featureClasses__["Texture: GLRL"] = ["SRE", "LRE", "GLN", "RLN", "RP", "LGLRE", "HGLRE", "SRLGLE",
                                                        "SRHGLE", "LRLGLE", "LRHGLE"]
            self.__featureClasses__["Geometrical Measures"] = ["Extruded Surface Area", "Extruded Volume",
                                                               "Extruded Surface:Volume Ratio"]
            self.__featureClasses__["Renyi Dimensions"] = ["Box-Counting Dimension", "Information Dimension",
                                                           "Correlation Dimension"]

            self.__featureClasses__[
                "Parenchymal Volume"] = FeatureExtractionLib.ParenchymalVolume.getAllEmphysemaDescriptions()

        return self.__featureClasses__

    @property
    def __evaluateSegmentationModeOn__(self):
        """ True when the user is reviewing the results of a previous segmentation
        @return: boolean
        """
        return self.evaluateSegmentationCheckbox.isChecked()

    @property
    def __printTimeCost__(self):
        """ Save the time cost for the analysis operations
        @return: boolean
        """
        return self.saveTimeCostCheckbox.isChecked()

    @property
    def lesionType(self):
        """ Unknown, Nodule or Tumor. This information will be saved in the GeometryTopologyData that
        stores the position of the seeds
        @return: text of the type
        """
        return self.lesionTypeRadioButtonGroup.checkedButton().text

    def setup(self):
        """This is called one time when the module GUI is initialized
        """
        ScriptedLoadableModuleWidget.setup(self)
        # self.timer = qt.QTimer()
        # self.timer.timeout.connect(self.checkAndRefreshModels)
        self.lastRefreshValue = -5000  # Just a value out of range

        #######################
        # Case selector area
        self.caseSeletorCollapsibleButton = ctk.ctkCollapsibleButton()
        self.caseSeletorCollapsibleButton.text = "Case selector"
        self.layout.addWidget(self.caseSeletorCollapsibleButton)
        # Layout within the dummy collapsible button. See http://doc.qt.io/qt-4.8/layout.html for more info about layouts
        self.caseSelectorLayout = qt.QGridLayout(self.caseSeletorCollapsibleButton)

        row = 0
        # Main volume selector
        self.inputVolumeLabel = qt.QLabel("Input volume")
        self.inputVolumeLabel.setStyleSheet("margin-left:5px")
        self.caseSelectorLayout.addWidget(self.inputVolumeLabel, row, 0)

        self.inputVolumeSelector = slicer.qMRMLNodeComboBox()
        self.inputVolumeSelector.nodeTypes = ("vtkMRMLScalarVolumeNode", "")
        self.inputVolumeSelector.selectNodeUponCreation = True
        self.inputVolumeSelector.autoFillBackground = True
        self.inputVolumeSelector.addEnabled = False
        self.inputVolumeSelector.noneEnabled = True
        self.inputVolumeSelector.removeEnabled = False
        self.inputVolumeSelector.showHidden = False
        self.inputVolumeSelector.showChildNodeTypes = False
        self.inputVolumeSelector.setMRMLScene(slicer.mrmlScene)
        # self.inputVolumeSelector.sortFilterProxyModel().setFilterRegExp(self.logic.INPUTVOLUME_FILTER_REGEXPR)
        # self.volumeSelector.setStyleSheet("margin:0px 0 0px 0; padding:2px 0 2px 5px")
        self.caseSelectorLayout.addWidget(self.inputVolumeSelector, row, 1, 1, 3)

        # Load / save seeds button
        row += 1
        self.loadSeedsButton = qt.QPushButton()
        self.loadSeedsButton.text = "Load seeds from XML"
        self.loadSeedsButton.toolTip = "Load the current seeds and lesion type for batch analysis in a XML file"
        self.loadSeedsButton.setIcon(qt.QIcon("{0}/Load.png".format(SlicerUtil.CIP_ICON_DIR)))
        self.loadSeedsButton.setIconSize(qt.QSize(16, 16))
        # self.loadSeedsButton.setMaximumWidth(150)
        self.loadSeedsButton.setStyleSheet("margin: 10px 0 10px 5px; height: 30px")
        # self.loadSeedsButton.setVisible(False)
        self.caseSelectorLayout.addWidget(self.loadSeedsButton, row, 0)

        self.saveSeedsButton = qt.QPushButton()
        self.saveSeedsButton.text = "Save to XML"
        self.saveSeedsButton.toolTip = "Save the current seeds and lesion type for batch analysis in a XML file"
        self.saveSeedsButton.setIcon(qt.QIcon("{0}/Save.png".format(SlicerUtil.CIP_ICON_DIR)))
        self.saveSeedsButton.setIconSize(qt.QSize(16, 16))
        self.saveSeedsButton.setStyleSheet("margin: 10px 0; height: 30px")
        # self.saveSeedsButton.setMaximumWidth(150)
        self.caseSelectorLayout.addWidget(self.saveSeedsButton, row, 1)

        # MIP frame
        row += 1
        self.enhanceVisualizationCheckbox = qt.QCheckBox("Enhance visualization (MIP)")
        self.enhanceVisualizationCheckbox.setStyleSheet("margin: 10px 0 10px 8px; font-weight: bold;")
        self.caseSelectorLayout.addWidget(self.enhanceVisualizationCheckbox, row, 0, 1, 4)

        row += 1
        self.mipFrame = qt.QFrame()
        self.mipFrame.setFrameStyle(0x0002 | 0x0010)
        self.mipFrame.lineWidth = 2
        self.mipFrame.visible = False
        self.caseSelectorLayout.addWidget(self.mipFrame, row, 0, 1, 4)

        self.mipLayout = qt.QVBoxLayout(self.mipFrame)
        self.mipViewer = MIPViewerWidget(self.mipFrame, MIPViewerWidget.CONTEXT_VASCULATURE)
        self.mipViewer.setup()

        #######################
        # Nodule segmentation area
        self.noduleSegmentationCollapsibleButton = ctk.ctkCollapsibleButton()
        self.noduleSegmentationCollapsibleButton.text = "Nodule segmentation"
        self.layout.addWidget(self.noduleSegmentationCollapsibleButton)
        # Layout within the dummy collapsible button. See http://doc.qt.io/qt-4.8/layout.html for more info about layouts
        self.noduleSegmentationLayout = qt.QGridLayout(self.noduleSegmentationCollapsibleButton)
        row = 0
        self.noduleSegmentationLayout.addWidget(qt.QLabel("Select nodule: "), row, 0)

        self.nodulesComboBox = qt.QComboBox()
        self.noduleSegmentationLayout.addWidget(self.nodulesComboBox, row, 1)

        self.addNewNoduleButton = ctk.ctkPushButton()
        self.addNewNoduleButton.text = "New nodule"
        self.addNewNoduleButton.toolTip = "Add a new nodule"
        self.addNewNoduleButton.setIcon(SlicerUtil.getIcon("plus.png"))
        self.addNewNoduleButton.setIconSize(qt.QSize(16, 16))
        self.addNewNoduleButton.setStyleSheet("font-weight:bold; font-size:12px; color: white; background-color:#274EE2;")
        self.noduleSegmentationLayout.addWidget(self.addNewNoduleButton, row, 2)

        self.jumpToNoduleButton = ctk.ctkPushButton()
        self.jumpToNoduleButton.toolTip = "Jump to nodule slice"
        self.jumpToNoduleButton.setIcon(qt.QIcon(":/Icons/ViewFeaturesVisible.png"))
        self.jumpToNoduleButton.setIconSize(qt.QSize(20, 20))
        self.jumpToNoduleButton.setFixedSize(qt.QSize(32, 32))
        self.noduleSegmentationLayout.addWidget(self.jumpToNoduleButton, row, 3)

        # NODULE FRAME
        row += 1
        self.noduleFrame = qt.QFrame()
        self.noduleFrameLayout = qt.QGridLayout(self.noduleFrame)
        self.noduleSegmentationLayout.addWidget(self.noduleFrame, row, 0, 1, 4)

        # Type of nodule
        noduleRow = 0
        self.lesionTypeLabel = qt.QLabel("Lesion type:")
        self.lesionTypeLabel.setFixedWidth(100)
        self.lesionTypeLabel.setStyleSheet("margin:5px 0 0 5px")
        self.noduleFrameLayout.addWidget(self.lesionTypeLabel, noduleRow, 0)
        self.lesionTypeRadioButtonGroup = qt.QButtonGroup()
        button = qt.QRadioButton("Unknown")
        button.setChecked(True)
        button.setStyleSheet("margin: 10px 0")
        self.lesionTypeRadioButtonGroup.addButton(button, 0)
        self.noduleFrameLayout.addWidget(button, noduleRow, 1)
        button = qt.QRadioButton("Nodule")
        button.setStyleSheet("margin: 10px 0")
        self.lesionTypeRadioButtonGroup.addButton(button, 1)
        self.noduleFrameLayout.addWidget(button, noduleRow, 2)
        button = qt.QRadioButton("Tumor")
        button.setStyleSheet("margin: 10px 0")
        self.lesionTypeRadioButtonGroup.addButton(button, 2)
        self.noduleFrameLayout.addWidget(button, noduleRow, 3)

        # Add/Remove seeds buttons
        noduleRow += 1
        self.labelAddedSeeds = qt.QLabel("Seeds / Axis:")
        self.labelAddedSeeds.setFixedWidth(100)
        self.labelAddedSeeds.setStyleSheet("margin: 10px 0 0 5px")
        self.noduleFrameLayout.addWidget(self.labelAddedSeeds, noduleRow, 0)
        self.addSeedButton = ctk.ctkPushButton()
        # self.addSeedButton.text = "Add new seed"
        self.addSeedButton.objectName = "AddSeed"
        self.addSeedButton.toolTip = "Click in the button and add a new seed in the volume. " \
                                         "You can use MIP proyection by clicking in \"Enhance visualization\" checkbox"
        self.addSeedButton.setIcon(SlicerUtil.getIcon("WelcomeFiducialWithArrow-Original.png"))
        self.addSeedButton.setIconSize(qt.QSize(16, 16))
        # self.addSeedButton.setStyleSheet("margin: 10px")
        self.addSeedButton.checkable = True
        # self.addSeedButton.enabled = False
        # self.addSeedButton.setMinimumSize(qt.QSize(45, 30))
        self.addSeedButton.setFixedWidth(25)
        self.noduleFrameLayout.addWidget(self.addSeedButton, noduleRow, 1)
        # self.addSeedButton.connect('clicked(bool)', self.__onAddFiducialButtonClicked__)

        self.removeSeedsButton = ctk.ctkPushButton()
        # self.removeSeedsButton.text = "Remove seeds"
        self.removeSeedsButton.setIcon(qt.QIcon(":/Icons/SnapshotDelete.png"))
        self.removeSeedsButton.setIconSize(qt.QSize(16, 16))
        # self.removeSeedsButton.setStyleSheet("margin: 10px")
        self.removeSeedsButton.objectName = "RemoveSeed"
        self.removeSeedsButton.toolTip = "Remove the selected seed/s"
        self.removeSeedsButton.setFixedWidth(25)
        # self.removeSeedsButton.setIcon(SlicerUtil.getIcon("WelcomeFiducialWithArrow-Original.png"))
        # self.removeSeedsButton.setIconSize(qt.QSize(16, 16))
        # self.removeSeedsButton.checkable = True
        # self.removeSeedsButton.enabled = False
        # self.removeSeedsButton.setFixedSize(qt.QSize(115, 30))
        self.noduleFrameLayout.addWidget(self.removeSeedsButton, noduleRow, 2)

        # Show/Hide calipers
        self.showAxisButton = ctk.ctkPushButton()
        self.showAxisButton.checkable = True
        self.showAxisButton.setIcon(SlicerUtil.getIcon("rulers.png"))
        self.showAxisButton.setIconSize(qt.QSize(16, 16))
        self.showAxisButton.toolTip = "Set nodule axis manually"
        self.showAxisButton.setFixedWidth(25)
        self.noduleFrameLayout.addWidget(self.showAxisButton, noduleRow, 3)

        # Container for the fiducials
        noduleRow += 1
        self.seedsContainerFrame = qt.QFrame()
        self.seedsContainerFrame.setLayout(qt.QVBoxLayout())
        self.seedsContainerFrame.setFrameStyle(0x0032)
        self.seedsContainerFrame.setStyleSheet("margin: 5px 0 0 5px")
        self.noduleFrameLayout.addWidget(self.seedsContainerFrame, noduleRow, 0, 1, 4)
        #self.seedsRadioButtonGroup = qt.QButtonGroup()


        # Maximum radius / Solid checkbox
        noduleRow += 1
        self.labelMaxRad = qt.QLabel("Max. lesion radius (mm)")
        self.labelMaxRad.setStyleSheet("margin: 20px 0 0 5px")
        self.labelMaxRad.toolTip = "Maximum radius for the tumor. Recommended: 30 mm for humans and 3 mm for small animals"
        self.noduleFrameLayout.addWidget(self.labelMaxRad, noduleRow, 0)

        self.maximumRadiusSpinbox = qt.QSpinBox()
        self.maximumRadiusSpinbox.minimum = 0
        self.maximumRadiusSpinbox.setStyleSheet("margin-top: 15px")
        self.maximumRadiusSpinbox.setFixedWidth(50)
        self.maximumRadiusSpinbox.toolTip = "Maximum radius for the tumor. Recommended: 30 mm for humans and 3 mm for small animals"
        self.noduleFrameLayout.addWidget(self.maximumRadiusSpinbox, noduleRow, 1)

        self.solidLesionCb = qt.QCheckBox()
        self.solidLesionCb.setText("Part solid lesion")
        self.solidLesionCb.setChecked(False)
        self.solidLesionCb.setStyleSheet("margin-top: 15px")
        self.noduleFrameLayout.addWidget(self.solidLesionCb, noduleRow, 2)

        # Run segmentation button
        noduleRow += 1
        self.segmentButton = qt.QPushButton()
        self.segmentButton.text = "Segment nodule"
        self.segmentButton.toolTip = "Run the segmentation algorithm"
        # self.segmentButton.setIcon(qt.QIcon("{0}/Reload.png".format(SlicerUtil.CIP_ICON_DIR)))
        # self.segmentButton.setIconSize(qt.QSize(20, 20))
        self.segmentButton.setStyleSheet(
            "font-weight:bold; font-size:12px; color: white; background-color:#274EE2; margin-top:10px;")
        self.segmentButton.setFixedHeight(35)
        self.noduleFrameLayout.addWidget(self.segmentButton, noduleRow, 0)

        label = qt.QLabel("Nodule labelmap")
        label.setContentsMargins(30, 10, 20, 0)
        self.noduleFrameLayout.addWidget(label, noduleRow, 1)

        self.noduleLabelmapVolumeSelector = slicer.qMRMLNodeComboBox()
        self.noduleLabelmapVolumeSelector.setContentsMargins(0, 10, 0, 0)
        self.noduleLabelmapVolumeSelector.nodeTypes = ("vtkMRMLLabelMapVolumeNode", "")
        self.noduleLabelmapVolumeSelector.selectNodeUponCreation = False
        self.noduleLabelmapVolumeSelector.autoFillBackground = True
        self.noduleLabelmapVolumeSelector.addEnabled = False
        self.noduleLabelmapVolumeSelector.noneEnabled = True     # Otherwise, it would select any labelmap of the scene
        self.noduleLabelmapVolumeSelector.removeEnabled = False
        self.noduleLabelmapVolumeSelector.showHidden = False
        self.noduleLabelmapVolumeSelector.showChildNodeTypes = False
        self.noduleLabelmapVolumeSelector.setMRMLScene(slicer.mrmlScene)
        # self.inputVolumeSelector.sortFilterProxyModel().setFilterRegExp(self.logic.INPUTVOLUME_FILTER_REGEXPR)
        # self.volumeSelector.setStyleSheet("margin:0px 0 0px 0; padding:2px 0 2px 5px")
        self.noduleFrameLayout.addWidget(self.noduleLabelmapVolumeSelector, noduleRow, 2, 1, 2)


        noduleRow += 1
        self.removeNoduleButton = qt.QPushButton()
        self.removeNoduleButton.text = "Remove nodule"
        self.removeNoduleButton.toolTip = "Remove the active nodule"
        self.removeNoduleButton.setIcon(qt.QIcon("{0}/delete.png".format(SlicerUtil.CIP_ICON_DIR)))
        self.removeNoduleButton.setStyleSheet("margin-top:10px;")
        self.removeNoduleButton.setIconSize(qt.QSize(20, 20))
        self.removeNoduleButton.setMinimumSize(130, 40)
        self.noduleFrameLayout.addWidget(self.removeNoduleButton, noduleRow, 0)

        # CLI progress bar
        noduleRow += 1
        self.progressBar = slicer.qSlicerCLIProgressBar()
        self.progressBar.visible = False
        self.noduleFrameLayout.addWidget(self.progressBar, noduleRow, 0, 1, 3)

        # Threshold
        noduleRow += 1
        self.selectThresholdLabel = qt.QLabel("Select a threshold:")
        self.selectThresholdLabel.setStyleSheet("margin: 10px 0 0 5px")
        self.selectThresholdLabel.setToolTip("Move the slider for a fine tuning segmentation")
        self.noduleFrameLayout.addWidget(self.selectThresholdLabel, noduleRow, 0)
        self.distanceLevelSlider = qt.QSlider()
        self.distanceLevelSlider.orientation = 1  # Horizontal
        self.distanceLevelSlider.minimum = -50  # Ad-hoc value
        self.distanceLevelSlider.maximum = 50
        self.distanceLevelSlider.setStyleSheet("margin-top:10px;padding-top:20px")
        self.distanceLevelSlider.setToolTip("Move the slider for a fine tuning segmentation")
        self.noduleFrameLayout.addWidget(self.distanceLevelSlider, noduleRow, 1, 1, 3)

        #####
        ## RADIOMICS SECTION
        # used to map feature class to a list of auto-generated feature checkbox widgets
        self.featureWidgets = collections.OrderedDict()
        for key in list(self.featureClasses.keys()):
            self.featureWidgets[key] = list()

        self.radiomicsCollapsibleButton = ctk.ctkCollapsibleButton()
        self.radiomicsCollapsibleButton.text = "Radiomics"
        self.layout.addWidget(self.radiomicsCollapsibleButton)
        self.radiomicsLayout = qt.QFormLayout(self.radiomicsCollapsibleButton)

        self.noduleLabelmapLabel = qt.QLabel("Nodule labelmap")
        self.noduleLabelmapLabel.setStyleSheet("margin: 10px 0")
        # self.noduleLabelmapSelector = slicer.qMRMLNodeComboBox()
        # self.noduleLabelmapSelector.setStyleSheet("margin: 10px 0")
        # self.noduleLabelmapSelector.nodeTypes = ("vtkMRMLLabelMapVolumeNode", "")
        # self.noduleLabelmapSelector.selectNodeUponCreation = False
        # self.noduleLabelmapSelector.addEnabled = False
        # self.noduleLabelmapSelector.noneEnabled = True
        # self.noduleLabelmapSelector.removeEnabled = False
        # self.noduleLabelmapSelector.showHidden = False
        # self.noduleLabelmapSelector.showChildNodeTypes = False
        # self.noduleLabelmapSelector.setMRMLScene(slicer.mrmlScene)
        # self.noduleLabelmapSelector.toolTip = "Labelmap with the segmented nodule"
        # self.noduleLabelmapSelector.sortFilterProxyModel().setFilterRegExp(self.logic.LESION_LABELMAP_FILTER_REGEXPR)
        # self.radiomicsLayout.addRow(self.noduleLabelmapLabel, self.noduleLabelmapSelector)

        # auto-generate QTabWidget Tabs and QCheckBoxes (subclassed in FeatureWidgetHelperLib)
        self.tabsFeatureClasses = FeatureWidgetHelperLib.CheckableTabsWidget()
        self.radiomicsLayout.addRow(self.tabsFeatureClasses)

        # Labelmap selector (just for parenchymal volume analysis)
        self.parenchymaLabelmapSelector = slicer.qMRMLNodeComboBox()
        self.parenchymaLabelmapSelector.nodeTypes = ("vtkMRMLLabelMapVolumeNode", "")
        self.parenchymaLabelmapSelector.selectNodeUponCreation = False
        self.parenchymaLabelmapSelector.addEnabled = False
        self.parenchymaLabelmapSelector.noneEnabled = True
        self.parenchymaLabelmapSelector.removeEnabled = False
        self.parenchymaLabelmapSelector.showHidden = False
        self.parenchymaLabelmapSelector.showChildNodeTypes = False
        self.parenchymaLabelmapSelector.setMRMLScene(slicer.mrmlScene)
        self.parenchymaLabelmapSelector.toolTip = "Select a labelmap if you want to run Parenchymal Volume analysis"
        # self.mainAreaLayout.addRow("Select a labelmap", self.labelMapSelector)

        # Features
        gridWidth, gridHeight = 3, 9
        for featureClass in self.featureClasses:
            # by default, features from the following features classes are checked:
            if featureClass in ["First-Order Statistics", "Morphology and Shape"]:
                check = True
            else:
                check = False
            tabFeatureClass = qt.QWidget()
            tabFeatureClass.setLayout(qt.QGridLayout())
            if featureClass == "Parenchymal Volume":
                label = qt.QLabel("Select a labelmap")
                tabFeatureClass.layout().addWidget(label, 0, 0)
                tabFeatureClass.layout().addWidget(self.parenchymaLabelmapSelector, 0, 1, 1, 2)
                gridLayoutCoordinates = ((row, col) for col in range(gridWidth) for row in range(1, gridHeight + 1))
            else:
                gridLayoutCoordinates = ((row, col) for col in range(gridWidth) for row in range(gridHeight))
            for featureName in self.featureClasses[featureClass]:
                row, col = next(gridLayoutCoordinates, None)
                if featureName is None or row is None or col is None:
                    break
                featureCheckboxWidget = FeatureWidgetHelperLib.FeatureWidget()
                featureCheckboxWidget.Setup(featureName=featureName, checkStatus=check)

                tabFeatureClass.layout().addWidget(featureCheckboxWidget, row, col)
                self.featureWidgets[featureClass].append(featureCheckboxWidget)

            self.tabsFeatureClasses.addTab(tabFeatureClass, featureClass, self.featureWidgets[featureClass],
                                           checkStatus=check)

        self.tabsFeatureClasses.setCurrentIndex(0)

        # Convert the ordered dictionary to a flat list that contains all the features
        self.featureWidgetList = list(itertools.chain.from_iterable(list(self.featureWidgets.values())))
        self.featureMainCategoriesStringList = list(self.featureWidgets.keys())


        # Different radius selection
        self.structuresLabel = qt.QLabel("Structures to analyze:")
        self.structuresLabel.setStyleSheet("margin-top: 10px")
        self.radiomicsLayout.addRow(self.structuresLabel, None)


        self.spheresButtonGroup = qt.QButtonGroup()
        self.spheresButtonGroup.setExclusive(False)
        self.showSpheresButtonGroup = qt.QButtonGroup()

        fixedSizePolicy = qt.QSizePolicy()
        fixedSizePolicy.setHorizontalPolicy(0)

        # SPHERES
        self.sphereRadiusFrame = qt.QFrame()
        sp_id = 0
        self.sphereRadiusFrameLayout = qt.QGridLayout(self.sphereRadiusFrame)
        self.noduleCheckbox = qt.QCheckBox()
        self.noduleCheckbox.setText("Nodule")
        self.noduleCheckbox.setSizePolicy(fixedSizePolicy)
        self.noduleCheckbox.setChecked(True)
        self.spheresButtonGroup.addButton(self.noduleCheckbox, sp_id)
        self.sphereRadiusFrameLayout.addWidget(self.noduleCheckbox, 0, 0)
        showSphereRadioButton = qt.QRadioButton("(Show just nodule)")
        showSphereRadioButton.setChecked(True)
        self.sphereRadiusFrameLayout.addWidget(showSphereRadioButton, 0, 1)
        self.showSpheresButtonGroup.addButton(showSphereRadioButton, sp_id)

        # Go over all the possible radius
        r = 1
        for rad in itertools.chain.from_iterable(list(self.logic.__spheresDict__.values())):
            sp_id = int(rad*10)    # Multiply by 10 to avoid decimals
            sphereCheckBox = qt.QCheckBox()
            sphereCheckBox.setText("{0} mm radius".format(rad))
            sphereCheckBox.setSizePolicy(fixedSizePolicy)
            self.spheresButtonGroup.addButton(sphereCheckBox, sp_id)
            self.sphereRadiusFrameLayout.addWidget(sphereCheckBox, r, 0)
            showSphereRadioButton = qt.QRadioButton("Show")
            # showSphereCheckbox.setVisible(False)
            self.sphereRadiusFrameLayout.addWidget(showSphereRadioButton, r, 1)
            self.showSpheresButtonGroup.addButton(showSphereRadioButton, sp_id)
            r += 1

        self.otherRadiusCheckbox = qt.QCheckBox()
        sp_id = -2
        self.otherRadiusCheckbox.setText("Other (mm sphere radius)")
        self.otherRadiusCheckbox.setSizePolicy(fixedSizePolicy)
        self.spheresButtonGroup.addButton(self.otherRadiusCheckbox, sp_id)
        self.sphereRadiusFrameLayout.addWidget(self.otherRadiusCheckbox, r, 0)
        self.otherRadiusTextbox = qt.QLineEdit()
        self.otherRadiusTextbox.setMaximumWidth(50)
        self.sphereRadiusFrameLayout.addWidget(self.otherRadiusTextbox, r, 1)
        self.otherRadiusShowSphereRadioButton = qt.QRadioButton("Show")
        # showSphereCheckbox.setVisible(False)
        self.sphereRadiusFrameLayout.addWidget(self.otherRadiusShowSphereRadioButton, r, 2)
        self.showSpheresButtonGroup.addButton(self.otherRadiusShowSphereRadioButton, sp_id)

        self.radiomicsLayout.addWidget(self.sphereRadiusFrame)

        # Run Analysis
        self.runAnalysisButton = qt.QPushButton("Analyze!")
        self.runAnalysisButton.toolTip = "Run all the checked analysis"
        self.runAnalysisButton.setIcon(qt.QIcon("{0}/analyze.png".format(SlicerUtil.CIP_ICON_DIR)))
        self.runAnalysisButton.setIconSize(qt.QSize(24, 24))
        self.runAnalysisButton.setFixedWidth(150)
        self.runAnalysisButton.setStyleSheet("font-weight:bold; font-size:12px; color: white; background-color:#274EE2")

        self.analyzeAllNodulesCheckbox = qt.QCheckBox()
        self.analyzeAllNodulesCheckbox.text = "Analyze all nodules"
        self.analyzeAllNodulesCheckbox.setStyleSheet("margin:10px 0 0 8px; font-weight: bold")

        self.radiomicsLayout.addRow(self.runAnalysisButton, self.analyzeAllNodulesCheckbox)

        # Reports widget
        self.analysisResultsCollapsibleButton = ctk.ctkCollapsibleButton()
        self.analysisResultsCollapsibleButton.text = "Results of the analysis"
        self.layout.addWidget(self.analysisResultsCollapsibleButton)
        self.reportsLayout = qt.QHBoxLayout(self.analysisResultsCollapsibleButton)

        columns = CaseReportsWidget.getColumnKeysNormalizedDictionary(self.storedColumnNames)
        self.reportsWidget = CaseReportsWidget(self.moduleName, columns,
                                               parentWidget=self.analysisResultsCollapsibleButton)
        self.reportsWidget.setup()
        self.reportsWidget.showWarnigMessages(False)

        ######################
        # Case navigator widget
        if SlicerUtil.isSlicerACILLoaded():
            # Add a case list navigator
            caseNavigatorCollapsibleButton = ctk.ctkCollapsibleButton()
            caseNavigatorCollapsibleButton.text = "Case navigator (advanced)"
            self.layout.addWidget(caseNavigatorCollapsibleButton)
            # caseNavigatorAreaLayout = qt.QHBoxLayout(caseNavigatorCollapsibleButton)

            from ACIL.ui import CaseNavigatorWidget
            self.caseNavigatorWidget = CaseNavigatorWidget("CIP_LesionModel", caseNavigatorCollapsibleButton)
            self.caseNavigatorWidget.setup()
            # self.caseNavigatorWidget.addObservable(self.caseNavigatorWidget.EVENT_PRE_VOLUME_LOAD, self.__onPreVolumeLoad__)

        #######################
        # Advanced parameters area
        self.advancedParametersCollapsibleButton = ctk.ctkCollapsibleButton()
        self.advancedParametersCollapsibleButton.text = "Advanced parameters"
        self.advancedParametersCollapsibleButton.collapsed = True
        self.layout.addWidget(self.advancedParametersCollapsibleButton)
        # Layout within the dummy collapsible button. See http://doc.qt.io/qt-4.8/layout.html for more info about layouts
        self.advancedParametersLayout = qt.QFormLayout(self.advancedParametersCollapsibleButton)
        self.evaluateSegmentationCheckbox = qt.QCheckBox()
        self.evaluateSegmentationCheckbox.setText("Enable saving seeds mode for batch processing")
        self.advancedParametersLayout.addWidget(self.evaluateSegmentationCheckbox)
        self.saveTimeCostCheckbox = qt.QCheckBox()
        self.saveTimeCostCheckbox.setText("Save time cost of every operation")
        self.advancedParametersLayout.addWidget(self.saveTimeCostCheckbox)

        # Add vertical spacer
        self.layout.addStretch(1)

        ######################
        # Connections
        self.inputVolumeSelector.connect('currentNodeChanged(vtkMRMLNode*)', self.__onInputVolumeChanged__)
        self.addNewNoduleButton.connect('clicked(bool)', self.__onAddNoduleButtonClicked__)
        self.jumpToNoduleButton.connect('clicked(bool)', self.__onJumpToNoduleButtonClicked__)
        self.nodulesComboBox.connect("currentIndexChanged (int)", self.__onNodulesComboboxCurrentIndexChanged__)
        self.noduleLabelmapVolumeSelector.connect("currentNodeChanged (vtkMRMLNode*)", self.__onLabelmapVolumeSelectorCurrentIndexChanged__)
        self.enhanceVisualizationCheckbox.connect("stateChanged(int)", self.__onEnhanceVisualizationCheckChanged__)
        self.addSeedButton.connect('clicked()', self.__onAddSeedButtonClicked__)
        self.removeSeedsButton.connect('clicked()', self.__onRemoveSeedsButtonClicked__)
        self.showAxisButton.connect('clicked()', self.__onShowAxisButtonClicked__)
        self.segmentButton.connect('clicked()', self.__onSegmentButtonClicked__)
        self.distanceLevelSlider.connect('sliderReleased()', self.__onThresholdSegmentationChanged__)
        self.removeNoduleButton.connect('clicked()', self.__onRemoveNoduleButtonClicked__)
        self.lesionTypeRadioButtonGroup.connect("buttonClicked (QAbstractButton*)", self.__onLesionTypeChanged__)
        self.showSpheresButtonGroup.connect("idClicked(int)", self.__onShowSphereCheckboxClicked__)
        self.runAnalysisButton.connect('clicked()', self.__onRunAnalysisButtonClicked__)

        # self.reportsWidget.addObservable(self.reportsWidget.EVENT_SAVE_BUTTON_CLICKED, self.forceSaveReport)
        self.evaluateSegmentationCheckbox.connect("clicked()", self.refreshGUI)
        self.saveSeedsButton.connect("clicked()", self.saveCurrentSeedsToXML)
        self.loadSeedsButton.connect("clicked()", self.loadSeedsFromXML)
        self.saveTimeCostCheckbox.connect("stateChanged(int)", self.__onSaveTimeCostCheckboxClicked__)

        self.addObserver(slicer.mrmlScene, slicer.vtkMRMLScene.EndCloseEvent, self.__onSceneClosed__)

        self.refreshGUI()

    @property
    def currentVolume(self):
        """
        Current active volume node
        @return:
        """
        return self.inputVolumeSelector.currentNode()

    @property
    def currentNoduleIndex(self):
        """
        Current index of the selected nodule
        @return:
        """
        return self.nodulesComboBox.itemData(self.nodulesComboBox.currentIndex)


    def refreshGUI(self):
        """ Configure the GUI elements based on the current configuration
        """
        # Show fiducials panel just if there is a main volume loaded
        if self.currentVolume is None:
            self.noduleSegmentationCollapsibleButton.visible = self.radiomicsCollapsibleButton.visible = False
            self.__removeFiducialsFrames__()
        else:
            self.noduleSegmentationCollapsibleButton.visible = True

        self.noduleFrame.visible = self.currentNoduleIndex is not None

        # Level slider, Features Selection and radiomics section active after running the segmentation algorithm
        self.selectThresholdLabel.visible = self.distanceLevelSlider.visible = \
            self.currentVolume is not None and \
            self.logic.getThresholdLimits(self.currentVolume, self.currentNoduleIndex) is not None
        # The segmentation algorithm is an external program. Without it the user can select a labelmap for the nodule
        isAvailable = SlicerUtil.isCLIAvailable(self.logic.SEGMENTATION_CLI)
        self.segmentButton.enabled = isAvailable and not self.logic.isSegmentationRunning
        self.segmentButton.toolTip = "Run the segmentation algorithm" if isAvailable else \
            "The program {} is not available in this installation. Select a labelmap in \"Nodule labelmap\"".format(
                self.logic.SEGMENTATION_CLI)

        # Show only sphere buttons for this working mode
        for button in self.spheresButtonGroup.buttons():
            button.setVisible(False)
        for button in self.showSpheresButtonGroup.buttons():
            button.setVisible(False)
        # Show spheres buttons just visible for the analyzed spheres
        if self.currentVolume:
            for rad in self.logic.getPredefinedSpheresDict(self.currentVolume):
                self.spheresButtonGroup.button(rad*10).setVisible(True)
                if self.logic.getNthSphereLabelmapNode(self.currentVolume, self.currentNoduleIndex, rad):
                    self.showSpheresButtonGroup.button(rad*10).setVisible(True)

            # Always show the "other" buttons
            self.otherRadiusCheckbox.setVisible(True)
            self.otherRadiusShowSphereRadioButton.setVisible(True)

        # The results of the segmentation algorithm are not volumes that can be analyzed
        levelSets = self.logic.getAllAlgorithmSegmentationIDs()
        proxyModel = self.inputVolumeSelector.sortFilterProxyModel()
        if sorted(proxyModel.hiddenNodeIDs) != sorted(levelSets):
            proxyModel.hiddenNodeIDs = levelSets

        self.saveSeedsButton.visible = self.loadSeedsButton.visible = self.__evaluateSegmentationModeOn__
        self.reportsWidget.enableSaveButton(self.__evaluateSegmentationModeOn__)
        # Show the radiomics the moment there is a labelmap for any of the nodules
        self.radiomicsCollapsibleButton.visible = self.currentVolume is not None and \
            any(self.logic.getNthNoduleLabelmapNode(self.currentVolume, nodule) is not None
                for nodule in self.logic.getAllNoduleKeys(self.currentVolume))


    def addNewNodule(self):
        """
        Add a new nodule to the scene
        @return: index of the nodule
        """
        # Add the new hierarchy node to the scene
        hierNode = self.logic.addNewNodule(self.currentVolume)
        # Get the index of the added nodule node
        index = int(self.logic.shSceneNode.GetItemName(hierNode))
        # Add it to the combobox saving the index (we can't just use the combobox index because the user can clear elems)
        # Disable signals because we don't want the nodule to be active until we build all the required objects
        self.nodulesComboBox.blockSignals(True)
        self.nodulesComboBox.addItem("Nodule {}".format(index))
        self.nodulesComboBox.setItemData(self.nodulesComboBox.count - 1, index)
        self.nodulesComboBox.currentIndex = self.nodulesComboBox.count - 1

        # Enable signals again
        self.nodulesComboBox.blockSignals(False)
        # Activate nodule
        self.setActiveNodule(index)
        # Set the cursor in Crosshair+fiducials mode
        SlicerUtil.setCrosshairCursor(True)
        SlicerUtil.setFiducialsCursorMode(True)

        # Uncheck fiducials button
        self.showAxisButton.setChecked(False)

        return index

    def setActiveNodule(self, noduleIndex):
        """
        Set the specified nodule as active, setting the right Fiducials Node, Rulers Node, Model, etc.
        @param noduleIndex: nodule index (different from the combobox index!)
        @return:
        """
        # Hide first the seeds, axis and models of all the nodules
        self.logic.hideAllNodules()

        # Set active Fiducials node
        markupNode = self.logic.getNthFiducialsListNode(self.currentVolume, noduleIndex)
        if markupNode is None:
            # The user removed the seeds node from the scene
            markupNode = self.logic.createFiducialsListNode(self.currentVolume, noduleIndex)
        markupsLogic = slicer.modules.markups.logic()
        markupsLogic.SetActiveList(markupNode)
        # Show markups
        markupsLogic.SetAllControlPointsVisibility(markupNode, True)
        markupNode.SetDisplayVisibility(True)
        self.showAxisButton.setChecked(False)

        # Update the seeds checkboxes
        self.__observeSeeds__(markupNode)
        self.refreshSeeds()

        # Show Nodule Labelmap (if it exists)
        self._showCurrentLabelmap_()

        # Nodule Model (if it exists).
        model = self.logic.getNthNoduleModelNode(self.currentVolume, noduleIndex)
        if model:
            model.SetDisplayVisibility(True)

        self.__refreshSegmentationControls__()

        # Lesion type of this nodule
        lesionType = self.logic.getLesionType(self.currentVolume, noduleIndex)
        for button in self.lesionTypeRadioButtonGroup.buttons():
            button.setChecked(button.text == lesionType)

        # Jump to the central seed (if it exist)
        seeds = self.logic.getSeeds(markupNode)
        if len(seeds) > 0:
            SlicerUtil.jumpToSeed(seeds[0][1])

    def refreshSeeds(self):
        """ Show a checkbox for each one of the seeds of the current nodule
        """
        self.__removeFiducialsFrames__()
        fiducialsNode = self.logic.getNthFiducialsListNode(self.currentVolume, self.currentNoduleIndex)
        for i, (pointId, pos) in enumerate(self.logic.getSeeds(fiducialsNode)):
            seedCheckbox = qt.QCheckBox()
            seedCheckbox.text = "{:.3f}, {:.3f}, {:.3f}".format(pos[0], pos[1], pos[2])
            if i == 0:
                # First seed
                seedCheckbox.text += " (Center)"
                seedCheckbox.checked = False
                # Disable
                seedCheckbox.enabled = False
            self.seedsContainerFrame.layout().addWidget(seedCheckbox)
            self.seedCheckboxes.append((seedCheckbox, pointId))

    def showAxis(self, volume, noduleIndex, show):
        """
        Show/Hide the axis for the nodule. If the rulers have not been created, create default ones around the central seed
        with the maximum radius for this volume.
        @param volume:
        @param noduleIndex:
        @param show: show or hide the axis
        """
        axis = self.logic.getNthAxis(volume, noduleIndex)
        if len(axis) == 0 and show:
            # No axis created. Create them if seed exists and we should show them
            seeds = self.logic.getSeeds(self.logic.getNthFiducialsListNode(volume, noduleIndex))
            if len(seeds) == 0:
                slicer.util.warningDisplay("Please add at least one seed for the current nodule", windowTitle="Seed not found")
                self.showAxisButton.setChecked(False)
                return
            # Create rulers around the central seed with maximum radius
            axis = self.logic.createDefaultAxis(volume, noduleIndex, seeds[0][1], self.maximumRadiusSpinbox.value)

        # Show/Hide axis
        for node in axis:
            node.SetDisplayVisibility(show)

    def runNoduleSegmentation(self):
        """ Run the nodule segmentation through a CLI
        """
        maximumRadius = self.maximumRadiusSpinbox.value
        partsSolid = self.solidLesionCb.isChecked()
        if not self.__validateInputVolumeSelection__():
            return
        if self.logic.getNumberOfFiducials(self.currentVolume, self.currentNoduleIndex) == 0:
            slicer.util.warningDisplay("Please add at least one seed for the current nodule", windowTitle="Seed not found")
            return
        # The user could be placing another seed
        self.addSeedButton.setChecked(False)
        SlicerUtil.setFiducialsCursorMode(False)
        try:
            result = self.logic.callNoduleSegmentationCLI(self.inputVolumeSelector.currentNodeID, self.currentNoduleIndex,
                                                          maximumRadius, partsSolid,
                                                          self.__onCLISegmentationFinished__, self.__onCLISegmentationFailed__)
        except CLINotAvailableError as ex:
            slicer.util.errorDisplay(str(ex))
            return
        self.progressBar.setCommandLineModuleNode(result)
        self.progressBar.visible = True
        self.refreshGUI()
        SlicerUtil.setSetting(self.moduleName, "maximumRadius", maximumRadius)

    def getOtherRadius(self):
        """ Radius of the sphere introduced by the user
        @return: integer between 1 and the maximum radius, or None if the value is not valid
        """
        text = self.otherRadiusTextbox.text.strip()
        radius = int(text) if text.isdigit() else 0
        return radius if 1 <= radius <= self.logic.MAX_TUMOR_RADIUS else None

    def runAnalysis(self, volume, noduleIndex, showConfirmation=True):
        """ Compute all the features that are currently selected, for the nodule and/or for
        the surrounding spheres, and save them
        @return: True if the results were saved. False if there was nothing to analyze or the user cancelled the process
        """
        # build list of features and feature classes based on what is checked by the user
        self.selectedMainFeaturesKeys = set()
        self.selectedFeatureKeys = set()
        self.analysisResults = dict()
        self.analysisResultsTiming = dict()
        self.__analyzedSpheres__ = set()
        self.__analysisCancelled__ = False

        for featureClass in self.featureWidgets:
            for widget in self.featureWidgets[featureClass]:
                if widget.checked:
                    self.selectedMainFeaturesKeys.add(featureClass)
                    self.selectedFeatureKeys.add(str(widget.text))

        # Preconditions
        if volume is None:
            slicer.util.warningDisplay("Please select and segment an input volume", windowTitle="Select a volume")
            return False
        if self.logic.getNthNoduleLabelmapNode(volume, noduleIndex) is None:
            slicer.util.warningDisplay("The nodule {} does not have a labelmap. Please segment it, or select its labelmap in "
                                       "\"Nodule labelmap\"".format(noduleIndex), windowTitle="Nodule not segmented")
            return False
        if len(self.selectedFeatureKeys) == 0:
            slicer.util.warningDisplay("Please select at least one feature from the menu to calculate",
                                       windowTitle="Select a feature")
            return False
        if "Parenchymal Volume" in self.selectedMainFeaturesKeys:
            parenchymaLabelmap = self.parenchymaLabelmapSelector.currentNode()
            if parenchymaLabelmap is None:
                slicer.util.warningDisplay("Please select a segmented emphysema labelmap in the Parenchymal Volume tab",
                                           windowTitle="Select a labelmap")
                return False
            # KNOWN ISSUE (see Docs/KnownIssues.md): the values of the labelmap have to be the codes of the types. The labelmaps
            # with the CIP conventions store the region and the type (region + 256 * type), and none of the types would be found
            if parenchymaLabelmap.GetImageData() is not None and parenchymaLabelmap.GetImageData().GetScalarRange()[1] > 255:
                slicer.util.warningDisplay("The labelmap \"{}\" contains regions and types. This analysis needs a labelmap that "
                                           "contains only the types of emphysema".format(parenchymaLabelmap.GetName()),
                                           windowTitle="Invalid labelmap")
                return False

        # The arrays of the volume and the labelmaps are compared voxel by voxel
        labelmaps = [self.logic.getNthNoduleLabelmapNode(volume, noduleIndex)]
        if "Parenchymal Volume" in self.selectedMainFeaturesKeys:
            labelmaps.append(self.parenchymaLabelmapSelector.currentNode())
        for labelmap in labelmaps:
            if not self.logic.hasSameGeometry(volume, labelmap):
                slicer.util.warningDisplay("The labelmap \"{}\" and the volume \"{}\" have different dimensions, spacing, origin or "
                                           "orientation. Please resample the labelmap to the geometry of the volume".format(
                                               labelmap.GetName(), volume.GetName()), windowTitle="Invalid labelmap")
                return False
        if not np.any(slicer.util.arrayFromVolume(labelmaps[0])):
            slicer.util.warningDisplay("The labelmap \"{}\" of the nodule {} is empty".format(labelmaps[0].GetName(), noduleIndex),
                                       windowTitle="Invalid labelmap")
            return False
        if self.otherRadiusCheckbox.checked and self.getOtherRadius() is None:
            slicer.util.warningDisplay("The radius of the sphere must be an integer number between 1 and {0}".format(
                                       self.logic.MAX_TUMOR_RADIUS), windowTitle="Invalid value")
            return False

        # Radius of all the spheres that will be analyzed
        spheres = [r for r in self.logic.getPredefinedSpheresDict(volume) if self.spheresButtonGroup.button(int(r * 10)).isChecked()]
        if self.otherRadiusCheckbox.checked and self.getOtherRadius() not in spheres:
            spheres.append(self.getOtherRadius())
        if not self.noduleCheckbox.checked and len(spheres) == 0:
            slicer.util.warningDisplay("Please select at least one structure to analyze (the nodule or any of the spheres)",
                                       windowTitle="Select a structure")
            return False

        try:
            # Analysis for the volume and the nodule:
            keyName = "{}_{}".format(volume.GetName(), noduleIndex)
            start = time.time()
            if self.noduleCheckbox.checked:
                currentLabelmapArray = slicer.util.array(self.logic.getNthNoduleLabelmapNode(volume, noduleIndex).GetID())
                logic = FeatureExtractionLogic(volume, currentLabelmapArray,
                                               self.selectedMainFeaturesKeys.difference(["Parenchymal Volume"]),
                                               self.selectedFeatureKeys.difference(
                                                   self.featureClasses["Parenchymal Volume"]))

                print("******** Nodule analysis results...")
                t1 = start

                t2 = time.time()

                self.analysisResults[keyName] = collections.OrderedDict()
                self.analysisResultsTiming[keyName] = collections.OrderedDict()
                logic.run(self.analysisResults[keyName], self.logic.printTiming, self.analysisResultsTiming[keyName])

                # Print analysis results
                print((self.analysisResults[keyName]))

                if self.logic.printTiming:
                    print(("Elapsed time for the nodule analysis (TOTAL={0} seconds:".format(t2 - t1)))
                    print((self.analysisResultsTiming[keyName]))

            # If no sphere has been selected for the analysis it's not necessary to calculate the distance map
            if len(spheres) > 0:
                if "Parenchymal Volume" in self.selectedMainFeaturesKeys:
                    # If the parenchymal volume analysis is required, we need the numpy array represeting the whole
                    # emphysema segmentation labelmap
                    labelmapWholeVolumeArray = slicer.util.arrayFromVolume(self.parenchymaLabelmapSelector.currentNode())
                else:
                    labelmapWholeVolumeArray = None

                # print("DEBUG: analyzing spheres...")
                t1 = time.time()
                self.logic.getCurrentDistanceMap(volume, noduleIndex)
                if self.logic.printTiming:
                    print(("Time to get the current distance map: {0} seconds".format(time.time() - t1)))

                for r in spheres:
                    self.runAnalysisSphere(volume, noduleIndex, r, labelmapWholeVolumeArray)
                    self.__analyzedSpheres__.add((noduleIndex, r))

            t = time.time() - start
            if self.logic.printTiming:
                print(("********* TOTAL ANALYSIS TIME: {0} SECONDS".format(t)))

        except StopIteration:
            self.__analysisCancelled__ = True
        except Exception:
            # Do not lose the results of the structures that were already analyzed
            self.saveReport(volume, noduleIndex, showConfirmation=False)
            raise
        finally:
            # The spheres can be displayed
            self.refreshGUI()

        # Save the results in the report widget
        saved = self.saveReport(volume, noduleIndex, showConfirmation=False)
        if self.__analysisCancelled__:
            message = "The process has been cancelled by the user."
            if saved:
                message += " The features that had already been calculated were saved"
            slicer.util.warningDisplay(message, windowTitle="Process cancelled")
            return False
        if saved and showConfirmation:
            slicer.util.infoDisplay("Analysis finished. Total time: {0:.1f} seconds. "
                                    "Click the \"Open\" button to see the results".format(t), windowTitle="Process finished")
        return saved

    def runAnalysisSphere(self, volume, noduleIndex, radius, parenchymaWholeVolumeArray=None):
        """ Run the selected features for an sphere of radius r (excluding the nodule itself)
        @param radius:
        @param parenchymaWholeVolumeArray: parenchyma volume (only used in parenchyma analysis). Numpy array
        """
        keyName = "{0}_r{1}_{2}".format(volume.GetName(), radius, noduleIndex)
        t1 = time.time()
        labelmapArray = self.logic.getSphereLabelMapArray(volume, noduleIndex, radius)
        getSphereTime = time.time() - t1
        if self.logic.printTiming:
            print(("Time elapsed to get a sphere labelmap of radius {0}: {1} seconds".format(radius, getSphereTime)))
        slicer.app.processEvents()
        if labelmapArray.max() == 0:
            # Nothing to analyze
            results = {}
            for key in self.selectedFeatureKeys:
                results[key] = 0
            self.analysisResults[keyName] = results
            self.analysisResultsTiming[keyName] = collections.OrderedDict()
        else:
            logic = FeatureExtractionLogic(volume, labelmapArray, self.selectedMainFeaturesKeys,
                                           self.selectedFeatureKeys, "_r{}_{}".format(radius, noduleIndex), parenchymaWholeVolumeArray)
            t1 = time.time()
            self.analysisResults[keyName] = collections.OrderedDict()
            self.analysisResultsTiming[keyName] = collections.OrderedDict()
            logic.run(self.analysisResults[keyName], self.logic.printTiming, self.analysisResultsTiming[keyName])
            t2 = time.time()

            print(("********* Results for the sphere of radius {0}:".format(radius)))
            print((self.analysisResults[keyName]))
            if self.logic.printTiming:
                print(("*** Elapsed time for the sphere radius {0} analysis (TOTAL={1} seconds:".format(radius, t2 - t1)))
                print((self.analysisResultsTiming[keyName]))

    # def forceSaveReport(self):
    #     """ If basic report does not exist, it is created "on the fly"
    #     """
    #     keyName = self.inputVolumeSelector.currentNode().GetName()
    #     self.analysisResults = dict()
    #     self.analysisResults[keyName] = collections.OrderedDict()
    #     self.__saveBasicData__(keyName)
    #     self.saveReport(self.currentVolume, self.currentNoduleIndex)

    def saveReport(self, volume, noduleIndex, showConfirmation=True):
        """ Save the current values in the database of the module. All the structures are saved, or none of them
        @return: True if the values were saved
        """
        rows = self.__getSubReport__("{}_{}".format(volume.GetName(), noduleIndex), volume, noduleIndex)
        # Get all the spheres for this nodule
        for r in (s[1] for s in self.__analyzedSpheres__ if s[0]==noduleIndex):
            keyName = "{}_r{}_{}".format(volume.GetName(), r, noduleIndex)
            rows += self.__getSubReport__(keyName, volume, noduleIndex, r)
        if len(rows) == 0:
            return False
        try:
            self.reportsWidget.insertRows(rows)
        except CaseReportsStorageError as ex:
            slicer.util.errorDisplay("The results of the nodule {} could not be saved: {}".format(noduleIndex, ex))
            return False
        if showConfirmation:
            slicer.util.infoDisplay("The data were saved successfully", windowTitle="Data saved")
        return True

    def getSeedsFilePaths(self, volume):
        """ Files where the seeds of a volume can be stored
        @return: tuple with the current file, and the file used by the old versions (in the folder of the module)
        """
        fileName = volume.GetName() + "_seedEvaluation.xml"
        return os.path.join(SlicerUtil.getResultsDirectory(self.moduleName)[0], fileName), \
            os.path.join(SlicerUtil.getModuleFolder(self.moduleName), "Results", fileName)

    def saveCurrentSeedsToXML(self):
        """ Save the current selected seed to a GeometryTopologyData object that will be
        stored in the results directory of the module, with the suffix _seedEvaluation.xml
        @return: path of the file, or None if it could not be saved
        """
        if self.currentVolume is None:
            slicer.util.warningDisplay("Please select an input volume", windowTitle="Select a volume")
            return None
        filePath = self.getSeedsFilePaths(self.currentVolume)[0]
        geom = GeometryTopologyData()
        geom.coordinate_system = GeometryTopologyData.LPS

        # Spacing, Origin, Dimensions
        geom.spacing = self.currentVolume.GetSpacing()
        # KNOWN ISSUE (see Docs/KnownIssues.md): the origin is written in RAS, but the coordinate system of the file is LPS
        geom.origin = self.currentVolume.GetOrigin()
        geom.dimensions = self.currentVolume.GetImageData().GetDimensions()

        for nodule in self.logic.getAllNoduleKeys(self.currentVolume):
            fidNode = self.logic.getNthFiducialsListNode(self.currentVolume, nodule)
            for pointId, coords in self.logic.getSeeds(fidNode):
                coords = Util.ras_to_lps(coords)
                descr = "{}-{}".format(nodule, self.logic.getLesionType(self.currentVolume, nodule))
                geom.add_point(Point(0, 86, 0, coords, descr))

        try:
            os.makedirs(os.path.dirname(filePath), exist_ok=True)
            geom.to_xml_file(filePath)
        except OSError as ex:
            slicer.util.errorDisplay("The seeds could not be saved in {}: {}".format(filePath, ex))
            return None
        slicer.util.infoDisplay("The data were saved successfully in " + filePath, windowTitle="Data saved")
        return filePath

    def loadSeedsFromXML(self):
        """ Load all the seeds from a GeometryTopologyData object that is expected to be
        in the results directory of the module (or in the folder used by the old versions)
        """
        if self.currentVolume is None:
            slicer.util.warningDisplay("Please select an input volume", windowTitle="Select a volume")
            return

        paths = self.getSeedsFilePaths(self.currentVolume)
        filePath = next((path for path in paths if os.path.isfile(path)), None)
        if filePath is None:
            slicer.util.warningDisplay("There are not any seeds saved for this volume ({})".format(paths[0]),
                                       windowTitle="File not found")
            return
        geom = GeometryTopologyData.from_xml_file(filePath)
        noduleKeys = {}

        for point in geom.points:
            # Description: [nodule]-[type of lesion]
            noduleKey, separator, lesionType = point.description.partition("-")
            if noduleKey not in noduleKeys:
                # New nodule
                index = self.addNewNodule()
                noduleKeys[noduleKey] = index
                if lesionType in self.logic.LESION_TYPES:
                    self.logic.setLesionType(self.currentVolume, index, lesionType)
            else:
                index = noduleKeys[noduleKey]
            fidNode = self.logic.getNthFiducialsListNode(self.currentVolume, index)
            if geom.coordinate_system == geom.IJK:
                position = Util.ijk_to_ras(self.currentVolume, point.coordinate)
            elif geom.coordinate_system == geom.LPS:
                position = Util.lps_to_ras(point.coordinate)
            else:
                position = point.coordinate
            fidNode.AddControlPointWorld(vtk.vtkVector3d(*position))
        SlicerUtil.setCrosshairCursor(False)
        SlicerUtil.setFiducialsCursorMode(False)
        if self.currentNoduleIndex is not None:
            # Display the last nodule with its seeds and its type
            self.setActiveNodule(self.currentNoduleIndex)

    def zoomToSeed(self):
        """ Dynamic zoom to the center of the current view in all the 2D windows
        @return:
        """
        sliceNode = slicer.mrmlScene.GetNodeByID('vtkMRMLSliceNodeRed')
        fov = sliceNode.GetFieldOfView()
        if fov[0] > 45:
            sliceNode.SetFieldOfView(fov[0] * 0.90,
                                     fov[1] * 0.90, fov[2])
            sliceNode = slicer.mrmlScene.GetNodeByID('vtkMRMLSliceNodeYellow')
            sliceNode.SetFieldOfView(fov[0] * 0.90,
                                     fov[1] * 0.90, fov[2])
            sliceNode = slicer.mrmlScene.GetNodeByID('vtkMRMLSliceNodeGreen')
            sliceNode.SetFieldOfView(fov[0] * 0.90,
                                     fov[1] * 0.90, fov[2])
        else:
            self.zoomToSeedTimer.stop()


    def resetGUI(self):
        """ Reset the GUI
        """
        # Clean fiducials area
        self.__removeFiducialsFrames__()
        self.nodulesComboBox.clear()

        # Uncheck MIP
        self.enhanceVisualizationCheckbox.setChecked(False)

        # Uncheck checkable buttons
        self.addSeedButton.setChecked(False)
        self.showAxisButton.setChecked(False)

        # Free resources
        # del self.logic
        # # Recreate logic
        # self.logic = CIP_LesionModelLogic()
        # self.logic.printTiming = self.__printTimeCost__
        # self.__analyzedSpheres__.clear()

        self.refreshGUI()

    ############
    # Private methods
    ############
    def __refreshSegmentationControls__(self):
        """ Show the labelmap and the threshold of the current nodule in the controls. The nodule is not modified """
        self.noduleLabelmapVolumeSelector.blockSignals(True)
        self.noduleLabelmapVolumeSelector.setCurrentNode(
            self.logic.getNthNoduleLabelmapNode(self.currentVolume, self.currentNoduleIndex))
        self.noduleLabelmapVolumeSelector.blockSignals(False)
        limits = self.logic.getThresholdLimits(self.currentVolume, self.currentNoduleIndex)
        if limits is not None:
            threshold = self.logic.getThreshold(self.currentVolume, self.currentNoduleIndex)
            self.distanceLevelSlider.minimum, self.distanceLevelSlider.maximum = limits
            self.distanceLevelSlider.value = int(round((self.logic.defaultThreshold if threshold is None else threshold) * 100))
        self.refreshGUI()

    def _showCurrentLabelmap_(self):
        """ Display the right labelmap for the current background node if it exists"""
        # Set the current labelmap active
        selectionNode = slicer.app.applicationLogic().GetSelectionNode()
        selectionNode.SetReferenceActiveVolumeID(self.currentVolume.GetID())
        labelmap = self.logic.getNthNoduleLabelmapNode(self.currentVolume, self.currentNoduleIndex)
        selectionNode.SetReferenceActiveLabelVolumeID(labelmap.GetID() if labelmap is not None else "")
        slicer.app.applicationLogic().PropagateVolumeSelection(0)

    def __validateInputVolumeSelection__(self):
        """ Check there is a valid input and/or output volume selected. Otherwise show a warning message
        @return: True if the validations are passed or False otherwise
        """
        inputVolumeId = self.inputVolumeSelector.currentNodeID
        if inputVolumeId == '':
            slicer.util.warningDisplay("Please select an input volume")
            return False
        return True

    def __showSphere__(self, buttonId):
        SlicerUtil.displayForegroundVolume(None)
        if buttonId == 0:
            # Just nodule. No Spheres
            return

        if buttonId == -2:
            radius = self.getOtherRadius()
        elif buttonId % 10 == 0:
            # To adapt the button id to the name of the labelmap (radius of the sphere)
            radius = buttonId // 10
        else:
            # Decimal number
            radius = buttonId / 10.0

        lm = self.logic.getNthSphereLabelmapNode(self.currentVolume, self.currentNoduleIndex, radius)
        if lm is not None:
            SlicerUtil.displayForegroundVolume(lm.GetID(), 0.5)
        else:
            slicer.util.warningDisplay("This sphere has not been analyzed yet for the current nodule", windowTitle="Sphere not found")

    def __removeFiducialsFrames__(self):
        """ Remove all the possible fiducial frames that can remain obsolete (for example after closing a scene)
        """
        for checkbox, pointId in self.seedCheckboxes:
            self.seedsContainerFrame.layout().removeWidget(checkbox)
            checkbox.hide()
            checkbox.deleteLater()
        self.seedCheckboxes = []

    def __observeSeeds__(self, fiducialsNode):
        """ Follow the changes in the seeds of the active nodule
        """
        self.removeObservers(self.__onAddedSeed__)
        self.removeObservers(self.__onSeedsModified__)
        self.addObserver(fiducialsNode, slicer.vtkMRMLMarkupsNode.PointPositionDefinedEvent, self.__onAddedSeed__)
        for event in (slicer.vtkMRMLMarkupsNode.PointRemovedEvent, slicer.vtkMRMLMarkupsNode.PointEndInteractionEvent):
            self.addObserver(fiducialsNode, event, self.__onSeedsModified__)

    def __getSubReport__(self, keyName, volume, noduleIndex, sphereRadius=None):
        """ Get the rows for the Case Reports Widget for this case and a concrete radius
        @param keyName: CaseId[__rXX] where XX = sphere radius
        @param noduleIndex: nodule id
        @return: list of dictionaries. It is empty if this structure was not analyzed
        """
        rows = []
        if keyName in self.analysisResults and self.analysisResults[keyName] is not None \
                and len(self.analysisResults[keyName]) > 0:
            self.__saveBasicData__(keyName, volume, noduleIndex, sphereRadius=sphereRadius)
            rows.append(self.analysisResults[keyName])

            if self.logic.printTiming:
                # Save also timing report
                # self.analysisResultsTiming[keyName]["CaseId"] = keyName + "_timing"
                # self.analysisResultsTiming[keyName]["Date"] = date
                self.__saveBasicData__(keyName, volume, noduleIndex, isTiming=True, sphereRadius=sphereRadius)
                rows.append(self.analysisResultsTiming[keyName])
        return rows

    def __saveBasicData__(self, keyName, volume, noduleIndex, isTiming=False, sphereRadius=None):
        date = time.strftime("%Y/%m/%d %H:%M:%S")
        # noduleKeys = self.logic.getAllNoduleKeys(self.currentVolume)
        # for noduleIndex in noduleKeys:
        # Read seeds
        fidNode = self.logic.getNthFiducialsListNode(volume, noduleIndex)
        coordsList = [Util.ras_to_lps(coords) for pointId, coords in self.logic.getSeeds(fidNode)]
        if isTiming:
            d = self.analysisResultsTiming
            d[keyName]["CaseId"] = keyName + "_timing"
        else:
            d = self.analysisResults
            d[keyName]["CaseId"] = keyName

        d[keyName]["Date"] = date
        d[keyName]["NoduleId"] = noduleIndex
        d[keyName]["SphereRadius"] = sphereRadius
        # Empty if the labelmap was not created by the segmentation algorithm of this module
        labelmap = self.logic.getNthNoduleLabelmapNode(volume, noduleIndex)
        d[keyName]["Threshold"] = (labelmap.GetAttribute(self.logic.THRESHOLD_ATTRIBUTE) or "") if labelmap is not None else ""
        d[keyName]["LesionType"] = self.logic.getLesionType(volume, noduleIndex)
        d[keyName]["Seeds_LPS"] = coordsList.__str__()
        d[keyName]["Axis"] = self.logic.getAxisStringRepr(volume, noduleIndex)

    ############
    # Events
    ############
    def enter(self):
        """This is invoked every time that we select this module as the active module in Slicer (not only the first time)"""
        self.mipViewer.enter()
        self.refreshGUI()

    def __onInputVolumeChanged__(self, node):
        """ Input volume selector changed. Create a new fiducials node if it doesn't exist yet
        @param node: selected node
        """
        if node is None:
            # Do not display the nodules of the previous volume
            self.nodulesComboBox.blockSignals(True)
            self.nodulesComboBox.clear()
            self.nodulesComboBox.blockSignals(False)
            self.logic.hideAllNodules()
        else:
            # Get the associated hierarchy item associated to this volume.
            shNode = self.logic.shSceneNode
            subjectHierarchyItem = shNode.GetItemByDataNode(node)
            # It should always be present
            if not subjectHierarchyItem:
                raise EnvironmentError("SubjectHierarchyItem not found for node " + node.GetName())

            # Create the initial structure if it does not exist yet
            self.logic.getRootNodulesFolderSubjectHierarchyItem(node, createIfNotExist=True)

            # Load the nodules combobox (if any nodule present)
            nodules = self.logic.getAllNoduleKeys(self.currentVolume)
            self.nodulesComboBox.blockSignals(True)
            self.nodulesComboBox.clear()
            self.logic.hideAllNodules()
            self.__removeFiducialsFrames__()
            for i in range(len(nodules)):
                self.nodulesComboBox.addItem("Nodule {}".format(nodules[i]))
                self.nodulesComboBox.setItemData(i, nodules[i])
            self.nodulesComboBox.blockSignals(False)
            if len(nodules) > 0:
                self.setActiveNodule(self.nodulesComboBox.itemData(0))

            self.maximumRadiusSpinbox.value = self.logic.getMaxRadius(node)
            # Display this volume in all the windows
            SlicerUtil.setActiveVolumeIds(node.GetID())

        self.refreshGUI()

    def __onAddNoduleButtonClicked__(self):
        self.addNewNodule()

    def __onJumpToNoduleButtonClicked__(self):
        """
        Jump to the slice where the first seed of the current nodule is
        """
        if self.currentNoduleIndex:
            seeds = self.logic.getSeeds(self.logic.getNthFiducialsListNode(self.currentVolume, self.currentNoduleIndex))
            if len(seeds) > 0:
                SlicerUtil.jumpToSeed(seeds[0][1])
                self.zoomToSeedTimer.start()


    def __onNodulesComboboxCurrentIndexChanged__(self, index):
        self.__removeFiducialsFrames__()
        if index is not None and index >= 0:
            self.setActiveNodule(self.nodulesComboBox.itemData(index))

    def __onLabelmapVolumeSelectorCurrentIndexChanged__(self, node):
        if self.currentVolume is not None and self.currentNoduleIndex is not None:
            # The user has chosen the labelmap that will be analyzed for the current nodule (it can be None)
            self.logic.setNthNoduleLabelmapNode(self.currentVolume, self.currentNoduleIndex, node)
            # Make this labelmap the visible one
            SlicerUtil.setActiveVolumeIds(self.currentVolume.GetID(), node.GetID() if node is not None else None)
            self.refreshGUI()

    def __onEnhanceVisualizationCheckChanged__(self, state):
        active = self.enhanceVisualizationCheckbox.isChecked()
        self.mipFrame.visible = active
        self.mipViewer.activateEnhacedVisualization(active)
        if not active:
            # Reset layout. Force the cursor state because it changes to seeds mode for some unexplained reason!
            SlicerUtil.setFiducialsCursorMode(False)

    def __onAddSeedButtonClicked__(self):
        """ Click the add fiducial button so that we set the cursor in fiducial mode
        @param button:
        """
        # if not (self.__validateInputVolumeSelection__()):
        #     button.checked = False
        #     return
        # self.setAddSeedsMode(button.checked)
        if self.addSeedButton.checked:
            SlicerUtil.setFiducialsCursorMode(True, False)
        else:
            SlicerUtil.setFiducialsCursorMode(False)

    def __onAddedSeed__(self, fiducialsNode, event):
        """ The user has placed a seed (or it was added by the program)
        @param fiducialsNode: Current fiducials node
        @param event:
        """
        self.refreshSeeds()
        self.addSeedButton.setChecked(False)
        SlicerUtil.setFiducialsCursorMode(False)
        self.refreshGUI()
        if SlicerUtil.isOtherVolumeVisible(self.currentVolume.GetID()):
            slicer.util.warningDisplay("Please note that the input volume selected ({}) is different from the one "
            "that you are actually watching".format(self.currentVolume.GetName()))

    def __onSeedsModified__(self, fiducialsNode, event):
        """ Some of the seeds were moved or removed
        """
        self.refreshSeeds()

    def __onRemoveSeedsButtonClicked__(self):
        fiducialsNode = self.logic.getNthFiducialsListNode(self.currentVolume, self.currentNoduleIndex)
        # The list of checkboxes is created again every time that a seed is removed
        for pointId in [pointId for checkbox, pointId in self.seedCheckboxes if checkbox.checked]:
            fiducialsNode.RemoveNthControlPoint(fiducialsNode.GetNthControlPointIndexByID(pointId))

    def __onShowAxisButtonClicked__(self):
        """
        A Show calipers button was clicked. Get the object that provoked the event to find the corresponding nodes
        """
        self.showAxis(self.currentVolume, self.currentNoduleIndex, self.showAxisButton.isChecked())

    def __onSegmentButtonClicked__(self):
        self.runNoduleSegmentation()

    def __onLesionTypeChanged__(self, button):
        self.logic.setLesionType(self.currentVolume, self.currentNoduleIndex, button.text)

    def __onCLISegmentationFinished__(self, currentVolume, noduleIndex):
        """ Triggered when the CLI segmentation has finished the work.
        This is achieved because this is the function that we specify as a callback
        when calling the function "callCLI" in the logic class
        @param noduleIndex: index of the nodule that was segmented
        """
        self.progressBar.hide()
        self.logic.updateModels(currentVolume, noduleIndex, self.logic.getDefaultThreshold(currentVolume, noduleIndex))
        if currentVolume is not self.currentVolume or noduleIndex != self.currentNoduleIndex:
            # The user selected another nodule while the program was running
            self.refreshGUI()
            return

        self._showCurrentLabelmap_()
        model = self.logic.getNthNoduleModelNode(currentVolume, noduleIndex)
        model.SetDisplayVisibility(True)
        self.__refreshSegmentationControls__()

        # Center the volume in the first seed
        seeds = self.logic.getSeeds(self.logic.getNthFiducialsListNode(currentVolume, noduleIndex))
        if len(seeds) > 0:
            SlicerUtil.jumpToSeed(seeds[0][1])

        # Change the layout to a regular 3D view (without MIP)
        self.enhanceVisualizationCheckbox.setChecked(False)
        SlicerUtil.changeLayout(1)

        # TODO: Zoom to seed with the right zoom value
        #self.zoomToSeed()

        # Start the timer that will refresh all the visualization nodes
        # self.timer.start(500)

    def __onCLISegmentationFailed__(self, message):
        """ The CLI segmentation failed or it was cancelled by the user. The results of the nodule do not change
        @param message: description of the error, or None if it was cancelled
        """
        self.progressBar.hide()
        self.refreshGUI()
        if message is not None:
            slicer.util.errorDisplay("The segmentation of the nodule failed", detailedText=message)

    def __onThresholdSegmentationChanged__(self):
        """ The user has chosen another threshold with the slider """
        self.logic.updateModels(self.currentVolume, self.currentNoduleIndex,
                                float(self.distanceLevelSlider.value) / 100)
        self._showCurrentLabelmap_()
        self.__refreshSegmentationControls__()

        # Refresh visible windows
        SlicerUtil.refreshActiveWindows()

    def __onShowSphereCheckboxClicked__(self, buttonId):
        self.__showSphere__(buttonId)

    def __onSaveTimeCostCheckboxClicked__(self, checked):
        self.logic.printTiming = (checked == 2)

    def __onRunAnalysisButtonClicked__(self):
        if self.analyzeAllNodulesCheckbox.isChecked():
            if slicer.util.confirmYesNoDisplay("Are you sure you want to analyze ALL the available nodules?",
                                               windowTitle="Analyze all nodules"):
                volume = self.currentVolume
                nodules = [nodule for nodule in self.logic.getAllNoduleKeys(volume)
                           if self.logic.getNthNoduleLabelmapNode(volume, nodule) is not None]
                saved = []
                for nodule in nodules:
                    result = False
                    with slicer.util.tryWithErrorDisplay("The analysis of the nodule {} failed.".format(nodule)):
                        result = self.runAnalysis(volume, nodule, showConfirmation=False)
                    if result:
                        saved.append(nodule)
                    elif self.__analysisCancelled__:
                        break
                slicer.util.infoDisplay("{} of {} nodules were analyzed and saved. Click the \"Open\" button to see the "
                                        "results".format(len(saved), len(nodules)), windowTitle="Process finished")
        else:
            with slicer.util.tryWithErrorDisplay("The analysis of the nodule failed."):
                self.runAnalysis(self.currentVolume, self.currentNoduleIndex)

    def __onRemoveNoduleButtonClicked__(self):
        if slicer.util.confirmYesNoDisplay("Are you sure you want to clear this nodule?", windowTitle="Remove nodule?"):
            if self.logic.removeNthNodule(self.currentVolume, self.currentNoduleIndex):
                # Remove the item from the combobox
                self.nodulesComboBox.removeItem(self.nodulesComboBox.currentIndex)

    def __onSceneClosed__(self, arg1, arg2):
        self.logic.clear()
        self.progressBar.hide()
        self.resetGUI()

    def exit(self):
        """This is invoked every time that we switch to another module (not only when Slicer is closed)."""
        self.zoomToSeedTimer.stop()
        # The user could be placing a seed
        selectionNode = slicer.app.applicationLogic().GetSelectionNode()
        fiducialsNode = self.logic.getNthFiducialsListNode(self.currentVolume, self.currentNoduleIndex)
        if fiducialsNode is not None and selectionNode.GetActivePlaceNodeID() == fiducialsNode.GetID():
            SlicerUtil.setFiducialsCursorMode(False)
        self.addSeedButton.setChecked(False)
        self.mipViewer.exit()

    def cleanup(self):
        """This is invoked as a destructor of the GUI when the module is no longer going to be used"""
        self.zoomToSeedTimer.stop()
        self.removeObservers()
        for selector in (self.inputVolumeSelector, self.noduleLabelmapVolumeSelector, self.parenchymaLabelmapSelector):
            # They would still follow the changes in the scene until they are deleted
            selector.blockSignals(True)
            selector.setMRMLScene(None)
        self.logic.cleanup()
        self.mipViewer.cleanup()
        self.reportsWidget.cleanup()
        self.reportsWidget = None


#############################
# CIP_LesionModelLogic
#############################
class CIP_LesionModelLogic(ScriptedLoadableModuleLogic):
    MAX_TUMOR_RADIUS = 30
    SEGMENTATION_CLI = "GenerateLesionSegmentation"
    WORKING_MODE_HUMAN = 0
    WORKING_MODE_SMALL_ANIMAL = 1

    # The nodes of a nodule are references of its fiducials node with the role CIP.LesionModel.[type of node]
    REFERENCE_PREFIX = "CIP.LesionModel."
    FIDUCIALS = "Fiducials"
    NODULE_LABELMAP = "noduleLabelmap"      # Labelmap that is analyzed. It can be any labelmap of the scene
    SEGMENTATION_LABELMAP = "segmentationLabelmap"      # Labelmap created by the segmentation algorithm
    ALGORITHM_SEGMENTATION = "NoduleAlgorithmSegmentation"
    NODULE_MODEL = "NoduleModel"
    # Attribute of the fiducials node. In the scenes saved with old versions the nodes were identified by their names
    REFERENCES_ATTRIBUTE = "CIP.LesionModel.References"
    # Attribute of the folder that contains all the nodules of a volume
    NODULES_FOLDER_ATTRIBUTE = "CIP.LesionModel.NodulesFolder"
    # Attribute of the labelmap created by the segmentation algorithm
    THRESHOLD_ATTRIBUTE = "CIP.LesionModel.Threshold"
    # Attribute of the fiducials node
    LESION_TYPE_ATTRIBUTE = "CIP.LesionModel.LesionType"
    LESION_TYPES = ("Unknown", "Nodule", "Tumor")

    def __init__(self):
        """
        Constructor
        """
        ScriptedLoadableModuleLogic.__init__(self)
        # self.currentVolume = None # Current active volume.
        # self.__currentVolumeArray__ = None  # Numpy array that represents the current volume
        # self.currentLabelmap = None  # Current label map that contains the nodule segmentation for the current threshold (same size as the volume)
        # self.__currentLabelmapArray__ = None  # Numpy array that represents the current label map
        # self.cliOutputScalarNode = None  # Scalar volume that the CLI returns. This will be a cropped volume

        #self.currentModelNodeId = None  # 3D model volume id
        # KNOWN ISSUE (see Docs/KnownIssues.md): the threshold documented for the segmentation algorithm is -0.5. It was not verified which
        # one is right, because the program was not available
        self.defaultThreshold = 0  # Default threshold for the map distance used in the nodule segmentation
        # self.onCLISegmentationFinishedCallback = None
        self.__cliNode__ = None     # Segmentation that is running
        self.__cliObserver__ = None

        # self.origin = None                  # Current origin (centroid of the nodule)
        self.currentDistanceMaps = {}   # Dictionary of distance maps from the specified origin for each nodule in a particular volume
        self.currentCentroids = {}      # Centroid, dimensions and spacing used to calculate each one of the distance maps

        # Different sphere sizes depending on the case
        self.__spheresDict__ = dict()
        self.__spheresDict__[self.WORKING_MODE_HUMAN] = (15, 20, 25)  # Humans
        self.__spheresDict__[self.WORKING_MODE_SMALL_ANIMAL] = (1.5, 2, 2.5)  # Mouse

        self.thresholdFilters = {}    # Dictionary of thresholds for each nodule in a particular volume
        self.marchingCubesFilters = {}     # Dictionary of thresholds for each nodule in a particular volume
        self.modelTransformFilters = {}     # Dictionary of IJK to RAS transformations of the models

        self.printTiming = SlicerUtil.IsDevelopment

        # Axis of the nodules. The roles are W_n, H_n and D_n, where n is the index of the nodule
        self.rulers = VolumeRulers("CIP_LesionModel", "Nodules axis")

    def cleanup(self):
        """ This should be called when the logic is not going to be used any more """
        self.rulers.removeObservers()
        self.stopSegmentation()

    @property
    def isSegmentationRunning(self):
        return self.__cliNode__ is not None

    @property
    def __PREFIX_INPUTVOLUME__(self):
        """ Prefix that will be used to name the "ghost" volumes that shouldn't be displayed
        in the input volume selector
        """
        return "__segmentResults__"

    @property
    def INPUTVOLUME_FILTER_REGEXPR(self):
        """ Regular expresion that will be used to filter the nodes that shouldn't show up in the
        input volume selector
        """
        return "^(?!{0})(.)+$".format(self.__PREFIX_INPUTVOLUME__)


    @property
    def __SUFFIX__SEGMENTED_LABELMAP(self):
        """ Suffix that will be used to rename the nodule segmented labelmaps that will show up in
        the nodule labelmap volume selector
        """
        return "_lesion"

    @property
    def LESION_LABELMAP_FILTER_REGEXPR(self):
        """ Regular expresion that will be used to filter the lesion labelmap nodes that should
        show up in the labelmap volume selector
        """
        return "^(.)+{0}$".format(self.__SUFFIX__SEGMENTED_LABELMAP)

    @property
    def shSceneNode(self):
        """
        Get the root SubjectHierarchy node associated to the main mrmlscene
        @return:
        """
        return slicer.vtkMRMLSubjectHierarchyNode.GetSubjectHierarchyNode(slicer.mrmlScene)
    # @property
    # def currentModelNode(self):
    #     if self.currentModelNodeId is None:
    #         return None
    #     return SlicerUtil.getNode(self.currentModelNodeId)

    # @property
    # def currentVolumeArray(self):
    #     if self.__currentVolumeArray__ is None and self.currentVolume is not None:
    #         self.__currentVolumeArray__ = slicer.util.array(self.currentVolume.GetName())
    #     return self.__currentVolumeArray__

    # @currentVolumeArray.setter
    # def currentVolumeArray(self, value):
    #     self.__currentVolumeArray__ = value

    # @property
    # def currentLabelmapArray(self):
    #     if self.__currentLabelmapArray__ is None and self.currentLabelmap is not None:
    #         self.__currentLabelmapArray__ = slicer.util.array(self.currentLabelmap.GetName())
    #     return self.__currentLabelmapArray__
    #
    # @currentLabelmapArray.setter
    # def currentLabelmapArray(self, value):
    #     self.__currentLabelmapArray__ = value

    ##############################
    # General volume / fiducials methods
    ##############################
    # def setActiveVolume(self, volumeID):
    #     """ Set the current volume as active
    #     @param volumeID:
    #     @return:
    #     """
    #     self.currentVolume = SlicerUtil.getNode(volumeID)

        # Switch the fiducials node
        # fiducialsNode = self.getNthCurrentFiducialsListNode(volumeID)
        # markupsLogic = slicer.modules.markups.logic()
        # markupsLogic.SetActiveListID(fiducialsNode)
        #
        # # Search for preexisting labelmap
        # #labelmapName = self.currentVolume.GetName() + '_nodulelm'
        # labelmapName = self.currentVolume.GetName() + self.__SUFFIX__SEGMENTED_LABELMAP
        # self.currentLabelmap = SlicerUtil.getNode(labelmapName)
        # #segmentedNodeName = self.currentVolume.GetID() + '_segmentedlm'
        # segmentedNodeName = self.__PREFIX_INPUTVOLUME__ + self.currentVolume.GetID()
        # self.cliOutputScalarNode = SlicerUtil.getNode(segmentedNodeName)

    def getWorkingMode(self, vtkMRMLScalarVolumeNode):
        """
        Get the right working mode for this volume based on the size
        @param vtkMRMLScalarVolumeNode:
        @return: self.WORKING_MODE_HUMAN or self.WORKING_MODE_SMALL_ANIMAL
        """
        # KNOWN ISSUE (see Docs/KnownIssues.md): the volumes with a field of view under 100 mm (ex: a crop of a human CT) use the radius
        # of the small animals, without any warning
        size = vtkMRMLScalarVolumeNode.GetSpacing()[0] * vtkMRMLScalarVolumeNode.GetImageData().GetDimensions()[0]
        return self.WORKING_MODE_HUMAN if size >= 100 else self.WORKING_MODE_SMALL_ANIMAL

    def getPredefinedSpheresDict(self, vtkMRMLScalarVolumeNode):
        """Get predefined spheres """
        return self.__spheresDict__[self.getWorkingMode(vtkMRMLScalarVolumeNode)]

    def getMaxRadius(self, vtkMRMLScalarVolumeNode):
        """
        Get the max radius for a nodule based on the current working mode for this volume
        @param vtkMRMLScalarVolumeNode:
        @return:
        """
        return 30.0 if self.getWorkingMode(vtkMRMLScalarVolumeNode) == self.WORKING_MODE_HUMAN else 2.0


    def createRootNodulesHierarchy(self, vtkMRMLScalarVolumeNode):
        """
        Create a "Nodules" subject hierarchy folder
        @param vtkMRMLScalarVolumeNode:
        @return: int id with the folder node identifier
        """
        shNode = self.shSceneNode
        root = shNode.GetItemByDataNode(vtkMRMLScalarVolumeNode)
        folder = shNode.CreateFolderItem(root, "{}_Nodules".format(vtkMRMLScalarVolumeNode.GetName()))
        shNode.SetItemAttribute(folder, self.NODULES_FOLDER_ATTRIBUTE, "1")
        return folder

    def getLastNoduleIndex(self, vtkMRMLScalarVolumeNode):
        """
        Get the biggest nodule index currently present for this volume
        @return: Max index or 0 if there are no nodules
        """
        # nodulesFolder = self.getRootNodulesFolderSubjectHierarchyItem(vtkMRMLScalarVolumeNode, createIfNotExist=False)
        # if nodulesFolder is None:
        #     return 0
        # index = 0
        # for i in range(nodulesFolder.GetNumberOfChildrenNodes()):
        #     node = nodulesFolder.GetNthChildNode(i)
        #     if node.GetLevel() == "Folder":     # In theory all the children should be folders
        #         # The name of the node is the index
        #         nodeIndex = int(node.GetName())
        #         index = max(index, nodeIndex)
        # return index
        keys = self.getAllNoduleKeys(vtkMRMLScalarVolumeNode)

        return 0 if len(keys) == 0 else max(keys)

    def addNewNodule(self, vtkMRMLScalarVolumeNode):
        """
        Create all the hierarchy nodes needed to store the information for a new nodule (markups, etc)
        @param vtkMRMLScalarVolumeNode: vtkMRMLScalarVolumeNode
        @return: SubjectHierarchyItem folder id associated to the node, once that all the subhierarchy has been created
        """
        if vtkMRMLScalarVolumeNode is None:
            return slicer.vtkMRMLSubjectHierarchyNode.GetInvalidItemID()
        # Get the root folder for the current volume
        shNode = self.shSceneNode
        # volumeRootFolder = shNode.GetItemByDataNode(vtkMRMLScalarVolumeNode)
        # Get subject hierarchy node
        # If there is not Nodules root folder yet, create it
        nodulesFolder = self.getRootNodulesFolderSubjectHierarchyItem(vtkMRMLScalarVolumeNode)
        # if nodulesFolder == slicer.vtkMRMLSubjectHierarchyNode.GetInvalidItemID():
        #     # Create the folder for the different nodules
        #     nodeName =  "{}_Nodules".format(vtkMRMLScalarVolumeNode.GetName())
        #     nodulesFolder = shNode.CreateItem(volumeRootFolder, nodeName)
        if nodulesFolder == slicer.vtkMRMLSubjectHierarchyNode.GetInvalidItemID():
            raise Exception("Parent nodules folder could not be created")
        # Add a new Nodule folder with the corresponding index number (starting at 1!, more intuitive for the user)
        noduleIndex = self.getLastNoduleIndex(vtkMRMLScalarVolumeNode) + 1
        hierNoduleFolder = shNode.CreateFolderItem(nodulesFolder, str(noduleIndex))

        # Create the fiducials node
        self.createFiducialsListNode(vtkMRMLScalarVolumeNode, noduleIndex)

        # Return the root nodule node
        return hierNoduleFolder

    def getRootNodulesFolderSubjectHierarchyItem(self, vtkMRMLScalarVolumeNode, createIfNotExist=True):
        """
        Get the current SubjectHierarchyItem that corresponds to the root folder for a given volume ('Nodules' folder)
        @param vtkMRMLScalarVolumeNode: volume node
        @param createIfNotExist: create the node if it doesn't exist yet
        @return: "Nodules" vtkMRMLSubjectHierarchyItem id
        """
        if vtkMRMLScalarVolumeNode is None:
            return slicer.vtkMRMLSubjectHierarchyNode.GetInvalidItemID()
        shNode = self.shSceneNode
        root = shNode.GetItemByDataNode(vtkMRMLScalarVolumeNode)
        children = vtk.vtkIdList()
        shNode.GetItemChildren(root, children)
        folders = [children.GetId(i) for i in range(children.GetNumberOfIds())
                   if shNode.GetItemLevel(children.GetId(i)) == "Folder"]
        for folder in folders:
            if shNode.GetItemAttribute(folder, self.NODULES_FOLDER_ATTRIBUTE):
                return folder
        for folder in folders:
            # Scene saved with an old version
            if shNode.GetItemName(folder).endswith("_Nodules"):
                shNode.SetItemAttribute(folder, self.NODULES_FOLDER_ATTRIBUTE, "1")
                return folder
        if createIfNotExist:
            # Create the node because it wasn't found
            return self.createRootNodulesHierarchy(vtkMRMLScalarVolumeNode)
        return slicer.vtkMRMLSubjectHierarchyNode.GetInvalidItemID()


    def _getNoduleFolders_(self, vtkMRMLScalarVolumeNode):
        """
        Get the folders of all the nodules of a volume
        @return: dictionary noduleIndex-SubjectHierarchyItem. The index is the name of the folder, and not its position
        """
        shNode = self.shSceneNode
        folders = OrderedDict()
        root = self.getRootNodulesFolderSubjectHierarchyItem(vtkMRMLScalarVolumeNode, createIfNotExist=False)
        if root:
            children = vtk.vtkIdList()
            shNode.GetItemChildren(root, children)
            for i in range(children.GetNumberOfIds()):
                name = shNode.GetItemName(children.GetId(i))
                if name.isdigit() and shNode.GetItemLevel(children.GetId(i)) == "Folder":
                    folders[int(name)] = children.GetId(i)
        return folders

    def getAllNoduleKeys(self, vtkMRMLScalarVolumeNode):
        """ Get a list with the indexes of all the nodules of a volume """
        return list(self._getNoduleFolders_(vtkMRMLScalarVolumeNode).keys())

    def getNthNoduleFolder(self, vtkMRMLScalarVolumeNode, noduleIndex):
        """
        Get the SubjectHierarchyItem "Nodule" folder of a nodule
        @param vtkMRMLScalarVolumeNode: volume node
        @param noduleIndex: number of nodule
        @return: "Nodule" subject hierarchy item ID, or the invalid item ID if the nodule does not exist
        """
        return self._getNoduleFolders_(vtkMRMLScalarVolumeNode).get(
            noduleIndex, slicer.vtkMRMLSubjectHierarchyNode.GetInvalidItemID())

    def _getNoduleFolderNodes_(self, vtkMRMLScalarVolumeNode, noduleIndex):
        """
        Get all the nodes that are in the folder of a nodule
        """
        folder = self.getNthNoduleFolder(vtkMRMLScalarVolumeNode, noduleIndex)
        if not folder:
            return []
        shNode = self.shSceneNode
        children = vtk.vtkIdList()
        shNode.GetItemChildren(folder, children)
        nodes = [shNode.GetItemDataNode(children.GetId(i)) for i in range(children.GetNumberOfIds())]
        return [node for node in nodes if node is not None]

    def _moveToNoduleFolder_(self, vtkMRMLScalarVolumeNode, noduleIndex, node):
        """
        Move a node to the folder of a nodule. The nodes of the folder are removed with the nodule
        """
        shNode = self.shSceneNode
        shNode.SetItemParent(shNode.GetItemByDataNode(node), self.getNthNoduleFolder(vtkMRMLScalarVolumeNode, noduleIndex))

    def _getNthNode_(self, vtkMRMLScalarVolumeNode, noduleIndex, nodeType):
        """
        Get one of the nodes of a nodule
        @param vtkMRMLScalarVolumeNode: volume node
        @param noduleIndex: number of nodule
        @param nodeType: NODULE_LABELMAP, NODULE_MODEL...
        @return: node, or None if it does not exist
        """
        fiducialsNode = self.getNthFiducialsListNode(vtkMRMLScalarVolumeNode, noduleIndex)
        if fiducialsNode is None:
            return None
        if not fiducialsNode.GetAttribute(self.REFERENCES_ATTRIBUTE):
            # Scene saved with an old version. The names of the nodes are [volume]_[type]_[index]
            fiducialsNode.SetAttribute(self.REFERENCES_ATTRIBUTE, "1")
            nodes = self._getNoduleFolderNodes_(vtkMRMLScalarVolumeNode, noduleIndex)
            for t in (self.NODULE_LABELMAP, self.ALGORITHM_SEGMENTATION, self.NODULE_MODEL):
                for node in nodes:
                    if node.GetName().endswith("_{}_{}".format(t, noduleIndex)):
                        fiducialsNode.SetNodeReferenceID(self.REFERENCE_PREFIX + t, node.GetID())
                        if t == self.NODULE_LABELMAP:
                            fiducialsNode.SetNodeReferenceID(self.REFERENCE_PREFIX + self.SEGMENTATION_LABELMAP, node.GetID())
        return fiducialsNode.GetNodeReference(self.REFERENCE_PREFIX + nodeType)

    def _setNthNode_(self, vtkMRMLScalarVolumeNode, noduleIndex, nodeType, node, moveToFolder=True):
        """
        Set one of the nodes of a nodule
        @param nodeType: NODULE_LABELMAP, NODULE_MODEL...
        @param node: node, or None to remove the relation with the nodule
        @param moveToFolder: False for the nodes that were not created by this module
        @return: True (everything ok) or False if the nodule does not exist
        """
        self._getNthNode_(vtkMRMLScalarVolumeNode, noduleIndex, nodeType)      # Import the nodes of the old versions if necessary
        fiducialsNode = self.getNthFiducialsListNode(vtkMRMLScalarVolumeNode, noduleIndex)
        if fiducialsNode is None:
            return False
        fiducialsNode.SetNodeReferenceID(self.REFERENCE_PREFIX + nodeType, node.GetID() if node is not None else None)
        if node is not None and moveToFolder:
            self._moveToNoduleFolder_(vtkMRMLScalarVolumeNode, noduleIndex, node)
        return True

    def getNthFiducialsListNode(self, vtkMRMLScalarVolumeNode, noduleIndex):
        """
        Get the current fiducialsListNode for the specified volume and index of nodule
        @param vtkMRMLScalarVolumeNode: volume node
        @param noduleIndex: int number of nodule (starting at 1)
        @return: vtkMRMLMarkupsFiducialNode (or None if not found)
        """
        nodes = [node for node in self._getNoduleFolderNodes_(vtkMRMLScalarVolumeNode, noduleIndex)
                 if node.IsA("vtkMRMLMarkupsFiducialNode")]
        # The user could have moved other nodes to this folder
        for node in nodes:
            if node.GetAttribute(self.REFERENCES_ATTRIBUTE) \
                    or node.GetName().endswith("_{}_{}".format(self.FIDUCIALS, noduleIndex)):
                return node
        return None

    def getSeeds(self, fiducialsNode):
        """
        Get the seeds of a nodule. The point that the user is placing in this moment is not included
        @param fiducialsNode: node with the seeds, or None
        @return: list of tuples (id of the control point, [RAS coordinates])
        """
        seeds = []
        if fiducialsNode is not None:
            for i in range(fiducialsNode.GetNumberOfControlPoints()):
                if fiducialsNode.GetNthControlPointPositionStatus(i) == slicer.vtkMRMLMarkupsNode.PositionDefined:
                    coords = [0.0, 0.0, 0.0]
                    fiducialsNode.GetNthControlPointPositionWorld(i, coords)
                    seeds.append((fiducialsNode.GetNthControlPointID(i), coords))
        return seeds

    def getLesionType(self, vtkMRMLScalarVolumeNode, noduleIndex):
        """ Type of lesion that the user selected for a nodule
        @return: one of LESION_TYPES
        """
        fiducialsNode = self.getNthFiducialsListNode(vtkMRMLScalarVolumeNode, noduleIndex)
        lesionType = fiducialsNode.GetAttribute(self.LESION_TYPE_ATTRIBUTE) if fiducialsNode is not None else None
        return lesionType or self.LESION_TYPES[0]

    def setLesionType(self, vtkMRMLScalarVolumeNode, noduleIndex, lesionType):
        """ Set the type of lesion of a nodule. It is saved with the scene
        @param lesionType: one of LESION_TYPES
        """
        if lesionType not in self.LESION_TYPES:
            raise ValueError("Unknown type of lesion: {}".format(lesionType))
        self.getNthFiducialsListNode(vtkMRMLScalarVolumeNode, noduleIndex).SetAttribute(self.LESION_TYPE_ATTRIBUTE, lesionType)

    def getNthAxis(self, vtkMRMLScalarVolumeNode, noduleIndex):
        """
        Get the rulers with the axis of a nodule (width, height and depth)
        @param vtkMRMLScalarVolumeNode: volume node
        @param noduleIndex:  number of nodule (starting at 1)
        @return: list of vtkMRMLMarkupsLineNode. It is empty if the axis have not been created
        """
        nodes = [self.rulers.find(vtkMRMLScalarVolumeNode, "{}_{}".format(axis, noduleIndex)) for axis in ("W", "H", "D")]
        return [node for node in nodes if node is not None]

    def hideAllNodules(self):
        """ Hide the seeds, the axis and the model of all the nodules of all the volumes, also the ones of the volumes that were
        removed from the scene
        """
        self.rulers.hideAll()
        for volume in SlicerUtil.getNodesByClass("vtkMRMLScalarVolumeNode"):
            for noduleIndex in self.getAllNoduleKeys(volume):
                # Import the nodes of the old versions if necessary
                self.getNthNoduleModelNode(volume, noduleIndex)
        for fiducialsNode in SlicerUtil.getNodesByClass("vtkMRMLMarkupsFiducialNode"):
            if fiducialsNode.GetAttribute(self.REFERENCES_ATTRIBUTE):
                fiducialsNode.SetDisplayVisibility(False)
                model = fiducialsNode.GetNodeReference(self.REFERENCE_PREFIX + self.NODULE_MODEL)
                if model is not None:
                    model.SetDisplayVisibility(False)

    def getNthNoduleLabelmapNode(self, vtkMRMLScalarVolumeNode, noduleIndex):
        """
        Get the labelmap that will be analyzed for the specified volume and index of nodule
        @param vtkMRMLScalarVolumeNode: volume node
        @param noduleIndex:  number of nodule (starting at 1)
        @return: labelmap node or None
        """
        return self._getNthNode_(vtkMRMLScalarVolumeNode, noduleIndex, self.NODULE_LABELMAP)

    def setNthNoduleLabelmapNode(self, vtkMRMLScalarVolumeNode, noduleIndex, labelmapNode):
        """
        Set the labelmap that will be analyzed for the specified volume and index of nodule. It is not moved in the scene
        @param vtkMRMLScalarVolumeNode: volume node
        @param noduleIndex: int number of nodule (starting at 1)
        @param labelmapNode: labelmap node or None
        @return: True if everything went fine
        """
        return self._setNthNode_(vtkMRMLScalarVolumeNode, noduleIndex, self.NODULE_LABELMAP, labelmapNode, moveToFolder=False)

    def getNthAlgorithmSegmentationNode(self, vtkMRMLScalarVolumeNode, noduleIndex):
        """
        Get the scalar node output from the CLI
        @param vtkMRMLScalarVolumeNode: volume node
        @param noduleIndex:  number of nodule (starting at 1)
        @return: scalar node or None
        """
        return self._getNthNode_(vtkMRMLScalarVolumeNode, noduleIndex, self.ALGORITHM_SEGMENTATION)

    def getAllAlgorithmSegmentationIDs(self):
        """ Get the ids of the results of the segmentation algorithm for the nodules of all the volumes
        @return: list of node ids
        """
        role = self.REFERENCE_PREFIX + self.ALGORITHM_SEGMENTATION
        nodes = [node.GetNodeReference(role) for node in SlicerUtil.getNodesByClass("vtkMRMLMarkupsFiducialNode")]
        return [node.GetID() for node in nodes if node is not None]

    def setNthAlgorithmSegmentationNode(self, vtkMRMLScalarVolumeNode, noduleIndex, node):
        """
        @param vtkMRMLScalarVolumeNode: volume node
        @param noduleIndex: int number of nodule (starting at 1)
        @param node: labelmap node to set
        @return: True if everything went fine
        """
        return self._setNthNode_(vtkMRMLScalarVolumeNode, noduleIndex, self.ALGORITHM_SEGMENTATION, node)

    def getNthNoduleModelNode(self, vtkMRMLScalarVolumeNode, noduleIndex):
        """
        Get the 3D model for the nodule
        @param vtkMRMLScalarVolumeNode: volume node
        @param noduleIndex:  number of nodule (starting at 1)
        @return: model node or None
        """
        return self._getNthNode_(vtkMRMLScalarVolumeNode, noduleIndex, self.NODULE_MODEL)

    def setNthNoduleModelNode(self, vtkMRMLScalarVolumeNode, noduleIndex, modelNode):
        """
        @param vtkMRMLScalarVolumeNode: volume node
        @param noduleIndex: int number of nodule (starting at 1)
        @param modelNode: model node to set
        @return: True if everything went fine
        """
        return self._setNthNode_(vtkMRMLScalarVolumeNode, noduleIndex, self.NODULE_MODEL, modelNode)

    def getAllSphereLabelmapNodes(self, vtkMRMLScalarVolumeNode, noduleIndex):
        """
        Get all the sphere labelmaps for this nodule
        @param vtkMRMLScalarVolumeNode: volume node
        @param noduleIndex:  number of nodule (starting at 1)
        @return: list of labelmap nodes
        """
        return [node for node in self._getNoduleFolderNodes_(vtkMRMLScalarVolumeNode, noduleIndex)
                if "SphereLabelmap" in node.GetName()]

    def getNthSphereLabelmapNode(self, vtkMRMLScalarVolumeNode, noduleIndex, sphereRadius):
        """
        Get the sphere labelmap of radius "sphereRadius" for this nodule
        @param vtkMRMLScalarVolumeNode: volume node
        @param noduleIndex:  number of nodule (starting at 1)
        @param sphereRadius: radius of the sphere
        @return: labelmap node or None
        """
        return self._getNthNode_(vtkMRMLScalarVolumeNode, noduleIndex, "SphereLabelmap_r{}".format(sphereRadius))

    def setNthSphereLabelmapNode(self, vtkMRMLScalarVolumeNode, noduleIndex, modelNode, sphereRadius):
        """
        @param vtkMRMLScalarVolumeNode: volume node
        @param noduleIndex: int number of nodule (starting at 1)
        @param modelNode: model node to set
        @param sphereRadius: radius of the sphere
        @return: True if everything went fine
        """
        return self._setNthNode_(vtkMRMLScalarVolumeNode, noduleIndex, "SphereLabelmap_r{}".format(sphereRadius), modelNode)


    def getAllFiducialNodes(self, vtkMRMLScalarVolumeNode):
        """
        Get a list of Markup nodes for all the current nodules
        @return: list of markup nodes
        """
        fidNodes = [self.getNthFiducialsListNode(vtkMRMLScalarVolumeNode, noduleIndex)
                    for noduleIndex in self.getAllNoduleKeys(vtkMRMLScalarVolumeNode)]
        return [node for node in fidNodes if node is not None]

    def getNumberOfFiducials(self, volumeId, noduleIndex):
        """ Get the number of fiducials currently set for this volume
        @param volumeId:
        @return:
        """
        fid = self.getNthFiducialsListNode(volumeId, noduleIndex)
        if fid:
            return len(self.getSeeds(fid))
        return 0  # Error

    ##############################
    # CLI Nodule segmentation
    ##############################
    def callNoduleSegmentationCLI(self, inputVolumeID, noduleIndex, maximumRadius, partSolid, onCLISegmentationFinishedCallback=None,
                                  onCLISegmentationFailedCallback=None):
        """ Invoke the Lesion Segmentation CLI for the specified volume and fiducials.
        Note: the fiducials will be retrieved directly from the scene
        @param inputVolumeID: input scalar node id
        @param noduleIndex: index of the nodule to segment from the ones available in the scene
        @param maximumRadius: maximum lesion radius in mm (CLI parameter)
        @param partSolid: boolean. CLI flag for solid lesions
        @param onCLISegmentationFinishedCallback: function that will be invoked when the CLI finishes
        @param onCLISegmentationFailedCallback: function that will be invoked with a message if there is an error, or with None if
            the user cancelled the process
        @return: CLI node. If the program is not installed, a CLINotAvailableError is raised
        """
        module = SlicerUtil.getCLIModule(self.SEGMENTATION_CLI)
        self.stopSegmentation()
        # Try to load preexisting structures
        # self.setActiveVolume(inputVolumeID)
        inputVolume = SlicerUtil.getNode(inputVolumeID)
        cliOutputScalarNode = self.getNthAlgorithmSegmentationNode(inputVolume, noduleIndex)

        if cliOutputScalarNode is None:
            # Create the scalar node that will work as the CLI output
            cliOutputScalarNode = slicer.mrmlScene.CreateNodeByClass("vtkMRMLScalarVolumeNode")
            slicer.mrmlScene.AddNode(cliOutputScalarNode)

            cliOutputScalarNode.SetName("{}_NoduleAlgorithmSegmentation_{}".format(inputVolume.GetName(), noduleIndex))
            # Place it correctly in the hierarchy
            self.setNthAlgorithmSegmentationNode(inputVolume, noduleIndex, cliOutputScalarNode)

        fiducialsNode = self.getNthFiducialsListNode(inputVolume, noduleIndex)
        seedsNode = self.__createCLISeedsNode__(inputVolume, fiducialsNode)

        parameters = {}
        parameters["inputImage"] = inputVolumeID
        parameters["outputLevelSet"] = cliOutputScalarNode
        parameters["seedsFiducials"] = seedsNode
        parameters["maximumRadius"] = maximumRadius
        parameters["fullSizeOutput"] = True
        parameters["partSolid"] = partSolid

        result = slicer.cli.run(module, None, parameters)
        self.__cliNode__ = result
        # The program can read the seeds until it finishes, even if it was cancelled
        result.AddObserver("ModifiedEvent", lambda caller, event: self.__removeCLISeedsNode__(caller, seedsNode))
        # Observe the state of the process
        self.__cliObserver__ = result.AddObserver("ModifiedEvent",
                                                  lambda caller, event: self.__onNoduleSegmentationCLIStateUpdated__(
                                                      caller, inputVolume, noduleIndex, fiducialsNode,
                                                      onCLISegmentationFinishedCallback, onCLISegmentationFailedCallback))
        return result

    def __createCLISeedsNode__(self, vtkMRMLScalarVolumeNode, fiducialsNode):
        """ Create a temporary list with the seeds of a nodule in the coordinate system of the volume, because the program does not
        know the transform of the volume. The point that the user is placing is not included
        @param fiducialsNode: seeds of the nodule
        @return: vtkMRMLMarkupsFiducialNode
        """
        seedsNode = slicer.mrmlScene.CreateNodeByClass("vtkMRMLMarkupsFiducialNode")
        seedsNode.UnRegister(None)
        seedsNode.SetName(fiducialsNode.GetName())
        seedsNode.SetHideFromEditors(True)
        seedsNode.SetSaveWithScene(False)
        # Slicer activates the lists that are added to the scene, but the next seed has to be placed in the list of the user
        selectionNode = slicer.app.applicationLogic().GetSelectionNode()
        activeID, activeClassName = selectionNode.GetActivePlaceNodeID(), selectionNode.GetActivePlaceNodeClassName()
        slicer.mrmlScene.AddNode(seedsNode)
        selectionNode.SetReferenceActivePlaceNodeClassName(activeClassName)
        selectionNode.SetReferenceActivePlaceNodeID(activeID)
        for pointId, coords in self.getSeeds(fiducialsNode):
            position = [0.0, 0.0, 0.0]
            vtkMRMLScalarVolumeNode.TransformPointFromWorld(coords, position)
            seedsNode.AddControlPoint(position)
        return seedsNode

    def __removeCLISeedsNode__(self, cliNode, seedsNode):
        """ Remove the temporary list of seeds when the program has finished """
        if cliNode.GetStatus() in (cliNode.Completed, cliNode.CompletedWithErrors, cliNode.Cancelled) \
                and seedsNode.GetScene() is not None:
            seedsNode.GetScene().RemoveNode(seedsNode)

    def stopSegmentation(self):
        """ Cancel the segmentation that is running, if any. Its result will be ignored """
        cliNode = self.__releaseCLINode__()
        if cliNode is not None and cliNode.IsBusy():
            cliNode.Cancel()

    def __releaseCLINode__(self):
        """ Do not follow any more the segmentation that was running
        @return: CLI node, or None if there was not any segmentation
        """
        cliNode = self.__cliNode__
        if cliNode is not None:
            cliNode.RemoveObserver(self.__cliObserver__)
        self.__cliNode__ = self.__cliObserver__ = None
        return cliNode

    @staticmethod
    def hasSameGeometry(volumeNode1, volumeNode2):
        """ Check if all the voxels of two volumes are in the same position (with a tolerance of 1% of a voxel)
        """
        if volumeNode1.GetImageData() is None or volumeNode2.GetImageData() is None:
            return False
        dims = volumeNode1.GetImageData().GetDimensions()
        if dims != volumeNode2.GetImageData().GetDimensions():
            return False
        matrices = []
        for node in (volumeNode1, volumeNode2):
            matrix = vtk.vtkMatrix4x4()
            node.GetIJKToRASMatrix(matrix)
            matrices.append(slicer.util.arrayFromVTKMatrix(matrix))
        # The biggest difference is always in one of the corners of the volume
        corners = np.array([[i, j, k, 1] for i in (0, dims[0] - 1) for j in (0, dims[1] - 1) for k in (0, dims[2] - 1)]).T
        difference = np.abs(np.dot(matrices[0] - matrices[1], corners)).max()
        return bool(difference <= 0.01 * min(volumeNode1.GetSpacing()))

    def __matchVolumeGeometry__(self, vtkMRMLScalarVolumeNode, levelSetNode):
        """ The segmentation algorithm returns the axes of the volume in LPS order. Put the voxels in the same position than in the
        volume when the original orientation is different. The values are not interpolated
        """
        if self.hasSameGeometry(vtkMRMLScalarVolumeNode, levelSetNode):
            return
        volumeIJKToRAS = vtk.vtkMatrix4x4()
        vtkMRMLScalarVolumeNode.GetIJKToRASMatrix(volumeIJKToRAS)
        rasToLevelSetIJK = vtk.vtkMatrix4x4()
        levelSetNode.GetRASToIJKMatrix(rasToLevelSetIJK)
        transform = vtk.vtkTransform()
        transform.SetMatrix(rasToLevelSetIJK)
        transform.Concatenate(volumeIJKToRAS)

        dims = vtkMRMLScalarVolumeNode.GetImageData().GetDimensions()
        reslice = vtk.vtkImageReslice()
        reslice.SetInputData(levelSetNode.GetImageData())
        reslice.SetResliceTransform(transform)
        reslice.SetInterpolationModeToNearestNeighbor()
        reslice.SetBackgroundLevel(levelSetNode.GetImageData().GetScalarRange()[0])     # Out of the nodule
        reslice.SetOutputSpacing(1, 1, 1)
        reslice.SetOutputOrigin(0, 0, 0)
        reslice.SetOutputExtent(0, dims[0] - 1, 0, dims[1] - 1, 0, dims[2] - 1)
        reslice.Update()
        levelSetNode.SetAndObserveImageData(reslice.GetOutput())
        levelSetNode.SetIJKToRASMatrix(volumeIJKToRAS)

    def getThresholdLimits(self, vtkMRMLScalarVolumeNode, noduleIndex):
        """ Limits of the threshold for the result of the segmentation algorithm
        @return: tuple (minimum, maximum), multiplied by 100, or None if the nodule was not segmented with the algorithm
        """
        levelSet = self.getNthAlgorithmSegmentationNode(vtkMRMLScalarVolumeNode, noduleIndex)
        if levelSet is None or levelSet.GetImageData() is None:
            return None
        minimum, maximum = levelSet.GetImageData().GetScalarRange()
        return int(np.floor(minimum * 100)), int(np.floor(maximum * 100))

    def getDefaultThreshold(self, vtkMRMLScalarVolumeNode, noduleIndex):
        """ Default threshold for a nodule, that must be inside of the limits """
        minimum, maximum = self.getThresholdLimits(vtkMRMLScalarVolumeNode, noduleIndex)
        return min(max(self.defaultThreshold * 100, minimum), maximum) / 100.0

    def getThreshold(self, vtkMRMLScalarVolumeNode, noduleIndex):
        """ Threshold that was used to create the labelmap of the segmentation algorithm
        @return: float, or None if it is not known (scenes saved with old versions)
        """
        labelmap = self._getNthNode_(vtkMRMLScalarVolumeNode, noduleIndex, self.SEGMENTATION_LABELMAP)
        value = labelmap.GetAttribute(self.THRESHOLD_ATTRIBUTE) if labelmap is not None else None
        return float(value) if value else None

    def updateModels(self, vtkMRMLScalarVolumeNode, noduleIndex, newThreshold):
        """ Create the labelmap and the model of a nodule from the result of the segmentation algorithm and a threshold.
        That labelmap will be the one that is analyzed
        @param newThreshold: new threshold (all the voxels above this threshold will be considered nodule)
        """
        labelmap, model = self.__connectFilters__(vtkMRMLScalarVolumeNode, noduleIndex)
        key = (vtkMRMLScalarVolumeNode.GetID(), noduleIndex)
        self.thresholdFilters[key].ThresholdByUpper(newThreshold)
        self.thresholdFilters[key].Update()
        self.marchingCubesFilters[key].SetValue(0, newThreshold)
        self.modelTransformFilters[key].Update()
        labelmap.SetAttribute(self.THRESHOLD_ATTRIBUTE, str(float(newThreshold)))
        self.setNthNoduleLabelmapNode(vtkMRMLScalarVolumeNode, noduleIndex, labelmap)
        # Invalidate distances (the nodule is going to change)
        self.__invalidateDistances__(vtkMRMLScalarVolumeNode, noduleIndex)
        # Refresh 3D view
        for viewNode in SlicerUtil.getNodesByClass("vtkMRMLViewNode"):
            viewNode.Modified()

    def getCurrentDistanceMap(self, vtkMRMLScalarVolumeNode, noduleIndex):
        """ Calculate the distance map to the centroid for the current labelmap volume.
        To that end, we have to calculate first the centroid.
        Please note the results could be cached while the centroid is the same
        @return:
        """
        key = (vtkMRMLScalarVolumeNode.GetID(), noduleIndex)
        labelmapArray = slicer.util.array(self.getNthNoduleLabelmapNode(vtkMRMLScalarVolumeNode, noduleIndex).GetID())
        # All the labels belong to the nodule, like in FeatureExtractionLogic
        centroid = Util.centroid(labelmapArray != 0, True)
        # Get the dimensions of the volume in ZYX coords
        dims = Util.vtk_numpy_coordinate(vtkMRMLScalarVolumeNode.GetImageData().GetDimensions())
        # The labelmap could have been edited or replaced since the last time
        origin = (tuple(centroid), tuple(dims), vtkMRMLScalarVolumeNode.GetSpacing())
        if key not in self.currentDistanceMaps or self.currentCentroids.get(key) != origin:
            # Calculate the distance map for the specified origin
            # Speed map (all ones because the growth will be constant).
            # The dimensions are reversed because we want the format in ZYX coordinates
            input = np.ones(dims, np.int32)
            sitkImage = sitk.GetImageFromArray(input)
            sitkImage.SetSpacing(vtkMRMLScalarVolumeNode.GetSpacing())
            # KNOWN ISSUE (see Docs/KnownIssues.md): the fast marching method overestimates the distances, so the spheres have between a 12% and
            # a 19% less volume than the theoretical ones
            fastMarchingFilter = sitk.FastMarchingImageFilter()
            fastMarchingFilter.SetStoppingValue(self.MAX_TUMOR_RADIUS)
            # Reverse the coordinate of the centroid
            seeds = [Util.numpy_itk_coordinate(centroid)]
            fastMarchingFilter.SetTrialPoints(seeds)
            output = fastMarchingFilter.Execute(sitkImage)
            self.currentDistanceMaps[key] = sitk.GetArrayFromImage(output)
            self.currentCentroids[key] = origin

        return self.currentDistanceMaps[key]

    def getSphereLabelMapArray(self, vtkMRMLScalarVolumeNode, noduleIndex, radius):
        """ Get a labelmap numpy array that contains a sphere centered in the nodule centroid, with radius "radius" and that
        EXCLUDES the nodule itself.
        The sphere is always calculated for the current labelmap of the nodule, and saved in a labelmap node to display it
        @param radius: radius of the sphere
        @return: labelmap array for a sphere of this radius
        """
        labelmapNodule = self.getNthNoduleLabelmapNode(vtkMRMLScalarVolumeNode, noduleIndex)
        labelmapArray = slicer.util.array(labelmapNodule.GetID())
        sphereLabelmap = self.getNthSphereLabelmapNode(vtkMRMLScalarVolumeNode, noduleIndex, radius)
        if sphereLabelmap is not None:
            # It could belong to another labelmap of the nodule
            slicer.mrmlScene.RemoveNode(sphereLabelmap)
        # Create and save the labelmap in the Subject hierarchy
        newSphereLabelmap = SlicerUtil.cloneVolume(labelmapNodule,
                        "{}_SphereLabelmap_r{}_{}".format(vtkMRMLScalarVolumeNode.GetName(), radius, noduleIndex))
        newSphereLabelmap.RemoveAttribute(self.THRESHOLD_ATTRIBUTE)
        array = slicer.util.array(newSphereLabelmap.GetID())
        # Mask with the voxels that are inside the radius of the sphere
        dm = self.getCurrentDistanceMap(vtkMRMLScalarVolumeNode, noduleIndex)
        array[:] = 0
        array[dm <= radius] = 1
        # Exclude the nodule
        array[labelmapArray != 0] = 0
        slicer.util.arrayFromVolumeModified(newSphereLabelmap)
        # The labelmap selected by the user could not have the transform of the volume
        newSphereLabelmap.SetAndObserveTransformNodeID(vtkMRMLScalarVolumeNode.GetTransformNodeID())
        # Save the result
        self.setNthSphereLabelmapNode(vtkMRMLScalarVolumeNode, noduleIndex, newSphereLabelmap, radius)
        return array

    def removeNthNodule(self, vtkMRMLScalarVolumeNode, noduleIndex):
        """
        Remove the Nth nodule and all the associated nodes
        @param vtkMRMLScalarVolumeNode:
        @param noduleIndex:
        @return: True if the node was removed or False otherwise
        """
        if vtkMRMLScalarVolumeNode is None:
            return False
        node = self.getNthNoduleFolder(vtkMRMLScalarVolumeNode, noduleIndex)
        if not node:
            return False

        for ruler in self.getNthAxis(vtkMRMLScalarVolumeNode, noduleIndex):
            self.rulers.remove(ruler)
        self.__invalidateDistances__(vtkMRMLScalarVolumeNode, noduleIndex)
        # The index can be used again for a new nodule
        key = (vtkMRMLScalarVolumeNode.GetID(), noduleIndex)
        for d in (self.thresholdFilters, self.marchingCubesFilters, self.modelTransformFilters):
            d.pop(key, None)
        self.shSceneNode.RemoveItem(node)
        return True

    def clear(self):
        """ Forget the data of all the nodules. The ids of the volumes can be used again after closing a scene """
        self.stopSegmentation()
        for d in (self.currentDistanceMaps, self.currentCentroids, self.thresholdFilters,
                  self.marchingCubesFilters, self.modelTransformFilters):
            d.clear()

    def createDefaultAxis(self, vtkMRMLScalarVolumeNode, noduleIndex, seedPosition, maxRadius=None):
        """
        Create three rulers around a seed. The rulers will be children of this nodule ruler node
        @param vtkMRMLScalarVolumeNode: volume
        @param noduleIndex: nodule index
        @param seedPosition: 3 coordinates list
        @param maxRadius: optional length of the axis
        @return: list with the three rulers
        """
        if not vtkMRMLScalarVolumeNode:
            return []

        if maxRadius is None:
            maxRadius = self.getMaxRadius(vtkMRMLScalarVolumeNode)

        folder = self.getNthNoduleFolder(vtkMRMLScalarVolumeNode, noduleIndex)
        nodes = []
        # Axis 1 (width), axis 2 (height) and axis 3 (depth)
        for i, axis in enumerate(("W", "H", "D")):
            position1, position2 = list(seedPosition), list(seedPosition)
            position1[i] -= maxRadius
            position2[i] += maxRadius
            node, isNew = self.rulers.getOrCreate(vtkMRMLScalarVolumeNode, "{}_{}".format(axis, noduleIndex), axis,
                                                  parentItemID=folder)
            self.rulers.setEndpoints(node, position1, position2)
            nodes.append(node)
        return nodes

    def getAxisStringRepr(self, vtkMRMLScalarVolumeNode, noduleIndex):
        """
        Get a string representation of the 3 axis.
        If there are no axis or the three axis have exactly the same dimensions, we will
        assume that no axis were used.
        The string will have the shape:
        [[W11:x,y,z],[W12:x,y,x],[W21:x,y,z],[W22:x,y,x],[W31:x,y,z],[W32:x,y,x]]
        @param vtkMRMLScalarVolumeNode:
        @param noduleIndex:
        @return: string
        """
        endpoints = [self.rulers.getEndpoints(node) for node in self.getNthAxis(vtkMRMLScalarVolumeNode, noduleIndex)]
        if len(endpoints) < 3 or None in endpoints:
            # There are no axis, or the user removed some of the points
            return ""
        # KNOWN ISSUE (see Docs/KnownIssues.md): the brackets of the result are not balanced. The format is kept because it is stored in the reports
        s = "["
        for i, (pos1, pos2) in enumerate(endpoints):
            s += "[W{}1:{},{},{}],".format(i, pos1[0], pos1[1], pos1[2])
            s += "[W{}2:{},{},{}]]".format(i, pos2[0], pos2[1], pos2[2])
        return s

    ################
    # PROTECTED/PRIVATE METHODS
    ################
    def createFiducialsListNode(self, vtkMRMLScalarVolumeNode, noduleIndex):
        """ Create the node with the seeds of a nodule. This node has also the references to the rest of the nodes of the nodule
        @return: Fiducials node
        """
        fiducialsNodeName="{}_Fiducials_{}".format(vtkMRMLScalarVolumeNode.GetName(), noduleIndex)
        fiducialsNode = slicer.mrmlScene.AddNewNodeByClass("vtkMRMLMarkupsFiducialNode", fiducialsNodeName)
        # Make sure that the node name is correct, because the scene adds a suffix if the name is already in use
        fiducialsNode.SetName(fiducialsNodeName)
        fiducialsNode.CreateDefaultDisplayNodes()
        # Hide any text from all the fiducials
        fiducialsNode.SetControlPointLabelFormat('')
        displayNode = fiducialsNode.GetDisplayNode()
        displayNode.SetSelectedColor(1, 0, 0)
        displayNode.SetGlyphScale(2)
        displayNode.SetGlyphType(slicer.vtkMRMLMarkupsDisplayNode.Diamond2D)
        self._moveToNoduleFolder_(vtkMRMLScalarVolumeNode, noduleIndex, fiducialsNode)
        # The nodes that may be in the folder are found by their names if the seeds node was removed by the user
        self._getNthNode_(vtkMRMLScalarVolumeNode, noduleIndex, self.NODULE_LABELMAP)
        return fiducialsNode

    def __onNoduleSegmentationCLIStateUpdated__(self, caller, vtkMRMLScalarVolumeNode, noduleIndex, fiducialsNode,
                                                callbackFunctionWhenFinished=None, callbackFunctionWhenFailed=None):
        """ Event triggered when the CLI status changes
        @param caller: CommandLineModule
        @param noduleIndex: index of the nodule that was segmented
        @param fiducialsNode: seeds of the nodule that was segmented
        """
        if caller is not self.__cliNode__ or \
                caller.GetStatus() not in (caller.Completed, caller.CompletedWithErrors, caller.Cancelled):
            return
        self.__releaseCLINode__()       # The event can be invoked several times
        if caller.GetStatus() == caller.Completed:
            # The user could have removed the nodule, and its index could have been used for another one
            isSameNodule = self.getNthFiducialsListNode(vtkMRMLScalarVolumeNode, noduleIndex) is fiducialsNode
            if isSameNodule and self.getThresholdLimits(vtkMRMLScalarVolumeNode, noduleIndex) is not None:
                self.__processNoduleSegmentationCLIResults__(vtkMRMLScalarVolumeNode, noduleIndex,
                                                             callbackFunction=callbackFunctionWhenFinished)
            elif callbackFunctionWhenFailed is not None:
                callbackFunctionWhenFailed("The program did not return any result" if isSameNodule else None)
        elif callbackFunctionWhenFailed is not None:
            cancelled = caller.GetStatus() == caller.Cancelled
            callbackFunctionWhenFailed(None if cancelled else "{}\n{}".format(caller.GetStatusString(), caller.GetErrorText()))

    def __processNoduleSegmentationCLIResults__(self, vtkMRMLScalarVolumeNode, noduleIndex, callbackFunction=None):
        """ Method called once that the CLI has finished the process.
        Create the labelmap and the model node with the result of the process
        @param noduleIndex: index of the nodule that is being processed
        """
        self.__matchVolumeGeometry__(vtkMRMLScalarVolumeNode,
                                     self.getNthAlgorithmSegmentationNode(vtkMRMLScalarVolumeNode, noduleIndex))
        isNew = self.getNthNoduleModelNode(vtkMRMLScalarVolumeNode, noduleIndex) is None
        if callbackFunction is not None:
            # Delegate the responsibility of updating the models with a chosen threshold (regular case)
            callbackFunction(vtkMRMLScalarVolumeNode, noduleIndex)
        else:
            self.updateModels(vtkMRMLScalarVolumeNode, noduleIndex,
                              self.getDefaultThreshold(vtkMRMLScalarVolumeNode, noduleIndex))  # Use default threshold value

        if isNew:
            # Center the 3D view in the seed/s
            layoutManager = slicer.app.layoutManager()
            if layoutManager is not None and layoutManager.threeDViewCount > 0:
                layoutManager.threeDWidget(0).threeDView().resetFocalPoint()

    def __connectFilters__(self, vtkMRMLScalarVolumeNode, noduleIndex):
        """ Connect the result of the segmentation algorithm with the labelmap and the model of the nodule, that are created if
        necessary. The filters are created again after loading a scene.
        @return: tuple with the labelmap and the model
        """
        key = (vtkMRMLScalarVolumeNode.GetID(), noduleIndex)
        cliOutputScalarNode = self.getNthAlgorithmSegmentationNode(vtkMRMLScalarVolumeNode, noduleIndex)
        if key not in self.thresholdFilters:
            self.thresholdFilters[key] = vtk.vtkImageThreshold()
            self.marchingCubesFilters[key] = vtk.vtkMarchingCubes()
            self.modelTransformFilters[key] = vtk.vtkTransformPolyDataFilter()

        # Set all the values again, because the result of the algorithm could be new
        thresholdFilter = self.thresholdFilters[key]
        thresholdFilter.SetInputData(cliOutputScalarNode.GetImageData())
        thresholdFilter.SetReplaceOut(True)
        thresholdFilter.SetOutValue(0)  # Value of the background
        thresholdFilter.SetInValue(1)  # Value of the segmented nodule
        thresholdFilter.SetOutputScalarTypeToUnsignedShort()    # Follow CIP labelmap convention
        marchingCubesFilter = self.marchingCubesFilters[key]
        marchingCubesFilter.SetInputData(cliOutputScalarNode.GetImageData())
        # Align the model with the segmented labelmap applying a transformation
        ijkToRAS = vtk.vtkMatrix4x4()
        cliOutputScalarNode.GetIJKToRASMatrix(ijkToRAS)
        transform = vtk.vtkTransform()
        transform.SetMatrix(ijkToRAS)
        self.modelTransformFilters[key].SetTransform(transform)
        self.modelTransformFilters[key].SetInputConnection(marchingCubesFilter.GetOutputPort())

        labelmap = self._getNthNode_(vtkMRMLScalarVolumeNode, noduleIndex, self.SEGMENTATION_LABELMAP)
        if labelmap is None:
            # Create a labelmap with the same dimensions that the ct volume
            labelmap = SlicerUtil.getLabelmapFromScalar(cliOutputScalarNode,
                                            "{}_noduleLabelmap_{}".format(vtkMRMLScalarVolumeNode.GetName(), noduleIndex))
            self._setNthNode_(vtkMRMLScalarVolumeNode, noduleIndex, self.SEGMENTATION_LABELMAP, labelmap)
        labelmap.SetImageDataConnection(thresholdFilter.GetOutputPort())

        model = self.getNthNoduleModelNode(vtkMRMLScalarVolumeNode, noduleIndex)
        if model is None:
            # Create the result model node. It is displayed when the nodule is active
            model = slicer.modules.models.logic().AddModel(self.modelTransformFilters[key].GetOutputPort())
            model.SetName("{}_NoduleModel_{}".format(vtkMRMLScalarVolumeNode.GetName(), noduleIndex))
            model.GetDisplayNode().SetColor(0.255, 0.737, 0.851)
            model.SetDisplayVisibility(False)
            self.setNthNoduleModelNode(vtkMRMLScalarVolumeNode, noduleIndex, model)
        else:
            model.SetPolyDataConnection(self.modelTransformFilters[key].GetOutputPort())
        # The voxels are the ones of the volume, so they are also moved by its transform
        for node in (cliOutputScalarNode, labelmap, model):
            node.SetAndObserveTransformNodeID(vtkMRMLScalarVolumeNode.GetTransformNodeID())
        return labelmap, model

    def __invalidateDistances__(self, vtkMRMLScalarVolumeNode, noduleIndex):
        """ Invalidate the current nodule centroid, distance maps, etc.
        """
        if (vtkMRMLScalarVolumeNode.GetID(), noduleIndex) in self.currentDistanceMaps:
            # Extract item
            self.currentDistanceMaps.pop((vtkMRMLScalarVolumeNode.GetID(), noduleIndex))
        if (vtkMRMLScalarVolumeNode.GetID(), noduleIndex) in self.currentCentroids:
            # Extract item
            self.currentCentroids.pop((vtkMRMLScalarVolumeNode.GetID(), noduleIndex))
        for node in self.getAllSphereLabelmapNodes(vtkMRMLScalarVolumeNode, noduleIndex):
            slicer.mrmlScene.RemoveNode(node)


#############################
# CIP_LesionModel
class CIP_LesionModelTest(ScriptedLoadableModuleTest):
    """ Tests with synthetic nodules. The expected values were calculated by hand from the definition of each feature.
    The segmentation program is simulated: its execution is not tested here """
    # Center of the nodule, that is a sphere of 8 mm, and size of the volume (128 x 128 x 120 mm)
    CENTER = (5.0, -3.0, 10.0)
    SETTINGS = ("SaveResultsDirectory", "maximumRadius")

    def setUp(self):
        """ Do whatever is needed to reset the state - typically a scene clear will be enough.
        """
        slicer.mrmlScene.Clear(0)
        self.skipped = []
        self.widget = None
        self.panel = None
        # Do not write in the database nor in the settings of the user
        self.dataFolder = tempfile.mkdtemp()
        SlicerUtil.setSettingsDataFolderOverride(self.dataFolder)
        self.settings = {}
        for name in self.SETTINGS:
            key = "CIP_LesionModel/" + name
            self.settings[key] = slicer.app.settings().value(key)
            slicer.app.settings().remove(key)
        # Save the messages for the user instead of displaying them
        self.messages = []
        self.replaced = []
        for name in ("infoDisplay", "warningDisplay", "errorDisplay"):
            self._replace(slicer.util, name, lambda text, *args, kind=name, **kwargs: self.messages.append((kind, text)))
        self._replace(slicer.util, "confirmYesNoDisplay", lambda *args, **kwargs: True)

    def tearDown(self):
        if self.widget is not None:
            self.widget.cleanup()
            self.panel.deleteLater()
            self.widget = None
        for owner, name, value in reversed(self.replaced):
            setattr(owner, name, value)
        for key, value in self.settings.items():
            slicer.app.settings().remove(key)
            if value is not None:
                slicer.app.settings().setValue(key, value)
        SlicerUtil.setSettingsDataFolderOverride(None)
        shutil.rmtree(self.dataFolder, ignore_errors=True)
        SlicerUtil.setFiducialsCursorMode(False)
        slicer.mrmlScene.Clear(0)

    def runTest(self):
        """Run as few or as many tests as needed here.
        """
        for name in sorted(name for name in dir(self) if name.startswith("test_")):
            self.delayDisplay("Starting {}".format(name), 50)
            self.setUp()
            try:
                getattr(self, name)()
            finally:
                self.tearDown()
        self.delayDisplay("All the tests of CIP_LesionModel passed", 50)

    ########## Utils
    def _replace(self, owner, name, value):
        """ Replace a function until the end of the test """
        self.replaced.append((owner, name, owner.__dict__[name]))
        setattr(owner, name, value)

    def _createWidget(self):
        """ Panel for the test. The one of the user is not modified """
        self.panel = slicer.qMRMLWidget()
        self.panel.setLayout(qt.QVBoxLayout())
        self.panel.setMRMLScene(slicer.mrmlScene)
        self.widget = CIP_LesionModelWidget(self.panel)
        self.widget.setup()
        return self.widget

    def _createNode(self, className, name, array, matrix):
        node = slicer.mrmlScene.AddNewNodeByClass(className, name)
        slicer.util.updateVolumeFromArray(node, array)
        node.SetIJKToRASMatrix(slicer.util.vtkMatrixFromArray(np.array(matrix, float)))
        node.CreateDefaultDisplayNodes()
        return node

    def _getMatrix(self):
        """ Axial volume in LPS order, with a spacing of 2 mm in S """
        return [[-1, 0, 0, 64], [0, -1, 0, 64], [0, 0, 2, -60], [0, 0, 0, 1]]

    def _getDistances(self, center=None, matrix=None, shape=(60, 128, 128)):
        """ Distance (mm) from each voxel to a RAS position """
        matrix = np.array(self._getMatrix() if matrix is None else matrix, float)
        k, j, i = np.indices(shape)
        ras = np.tensordot(matrix[:3, :3], np.stack([i, j, k]), 1) + matrix[:3, 3].reshape(3, 1, 1, 1)
        center = np.array(self.CENTER if center is None else center, float).reshape(3, 1, 1, 1)
        return np.sqrt(((ras - center) ** 2).sum(0))

    def _createVolume(self, name="ct"):
        """ Noise around -850 HU, with a nodule of 8 mm """
        distances = self._getDistances()
        array = np.random.default_rng(0).normal(-850, 30, distances.shape)
        array[distances <= 8] = 30
        return self._createNode("vtkMRMLScalarVolumeNode", name, np.round(array).astype(np.int16), self._getMatrix())

    def _createLabelmap(self, mask, name="labelmap", label=1):
        return self._createNode("vtkMRMLLabelMapVolumeNode", name, (mask * label).astype(np.uint16), self._getMatrix())

    def _createWidgetWithNodule(self):
        """ Widget with a volume, one nodule and one seed
        @return: tuple with the widget and the volume
        """
        volume = self._createVolume()
        widget = self._createWidget()
        widget.inputVolumeSelector.setCurrentNode(volume)
        widget.addNewNoduleButton.click()
        self._addSeed(volume, 1, self.CENTER)
        return widget, volume

    def _addSeed(self, volume, noduleIndex, position):
        node = self.widget.logic.getNthFiducialsListNode(volume, noduleIndex)
        node.AddControlPointWorld(vtk.vtkVector3d(*position))

    def _simulateSegmentation(self):
        """ Replace the segmentation program. The test has to call _finishSegmentation """
        self._replace(SlicerUtil, "isCLIAvailable", staticmethod(lambda name: True))
        self._replace(SlicerUtil, "getCLIModule", staticmethod(lambda name: name))
        self.cliCalls = []

        def run(module, node, parameters):
            cliNode = slicer.mrmlScene.AddNewNodeByClass("vtkMRMLCommandLineModuleNode")
            self.cliCalls.append((module, parameters, cliNode))
            return cliNode
        self._replace(slicer.cli, "run", run)
        self.widget.refreshGUI()

    def _getCLISeeds(self, parameters):
        """ Coordinates that the program receives. They are the ones of the node, without its transform """
        node = parameters["seedsFiducials"]
        return [tuple(round(x, 3) for x in node.GetNthControlPointPosition(i)) for i in range(node.GetNumberOfControlPoints())]

    def _finishSegmentation(self, levelSet, matrix=None, status=slicer.vtkMRMLCommandLineModuleNode.Completed):
        """ Finish the last execution of the program
        @param levelSet: array with the result, or None
        """
        module, parameters, cliNode = self.cliCalls[-1]
        if levelSet is not None:
            node = parameters["outputLevelSet"]
            slicer.util.updateVolumeFromArray(node, np.maximum(-4, levelSet).astype(np.float32))
            node.SetIJKToRASMatrix(slicer.util.vtkMatrixFromArray(np.array(self._getMatrix() if matrix is None else matrix, float)))
        cliNode.SetStatus(status)
        cliNode.Modified()      # The end of the process can be notified several times

    def _count(self, node):
        return None if node is None else int(np.count_nonzero(slicer.util.arrayFromVolume(node)))

    def _selectFeatures(self, *names):
        for checkbox in self.widget.featureWidgetList:
            checkbox.checked = str(checkbox.text) in names

    def _selectStructures(self, nodule=True, spheres=(), other=None):
        self.widget.noduleCheckbox.checked = nodule
        for radius in (15, 20, 25):
            self.widget.spheresButtonGroup.button(radius * 10).checked = radius in spheres
        self.widget.otherRadiusCheckbox.checked = other is not None
        self.widget.otherRadiusTextbox.text = "" if other is None else other

    def _readReports(self):
        """ Read the rows that are really saved in the database
        @return: list of dictionaries
        """
        if not os.path.isfile(SlicerUtil.modulesDbPath()):
            return []
        connection = sqlite3.connect(SlicerUtil.modulesDbPath())
        try:
            connection.row_factory = sqlite3.Row
            return [dict(row) for row in connection.execute("SELECT * FROM CIP_LesionModel")]
        finally:
            connection.close()

    def _runFeatures(self, array, mask, category, features, spacing=(1, 1, 1), wholeLabelmap=None):
        """ Compute some features of a region """
        volume = slicer.mrmlScene.AddNewNodeByClass("vtkMRMLScalarVolumeNode", "features")
        slicer.util.updateVolumeFromArray(volume, np.asarray(array, np.int16))
        volume.SetSpacing(spacing)
        results = {}
        FeatureExtractionLogic(volume, np.asarray(mask, np.uint8), {category}, set(features), "", wholeLabelmap).run(results)
        slicer.mrmlScene.RemoveNode(volume)
        return results

    ########## Features
    def test_features(self):
        """ Box of 8 x 6 x 6 mm. Half of the voxels are 10 and the other half 30 """
        array, mask = np.full((6, 7, 8), -700), np.zeros((6, 7, 8))
        mask[2:4, 2:5, 2:6] = 1
        array[2, 2:5, 2:6] = 10
        array[3, 2:5, 2:6] = 30
        spacing = (2, 2, 3)
        category = "First-Order Statistics"
        expected = {"Voxel Count": 24, "Gray Levels": 2, "Energy": 12000, "Minimum Intensity": 10, "Maximum Intensity": 30,
                    "Mean Intensity": 20, "Median Intensity": 20, "Range": 20, "Mean Deviation": 10,
                    "Root Mean Square": 500 ** 0.5, "Standard Deviation": 10, "Variance": 100, "Skewness": 0, "Kurtosis": -2}
        results = self._runFeatures(array, mask, category, expected, spacing)
        for key, value in expected.items():
            self.assertAlmostEqual(float(results[key]), value, 9, key)

        volume, surface = 288.0, 2 * (8 * 6 + 8 * 6 + 6 * 6)
        expected = {"Volume mm^3": volume, "Volume cc": volume / 1000, "Surface Area mm^2": surface,
                    "Surface:Volume Ratio": surface / volume, "Compactness 2": 36 * np.pi * volume ** 2 / surface ** 3,
                    "Sphericity": np.pi ** (1 / 3.0) * (6 * volume) ** (2 / 3.0) / surface,
                    "Maximum 3D Diameter": (8 ** 2 + 6 ** 2 + 6 ** 2) ** 0.5}
        results = self._runFeatures(array, mask, "Morphology and Shape", expected, spacing)
        for key, value in expected.items():
            self.assertAlmostEqual(float(results[key]), value, 9, key)

        # Every category can be calculated
        featureClasses = self._createWidget().featureClasses
        for category, keys in featureClasses.items():
            if category != "Parenchymal Volume":
                results = self._runFeatures(array, mask, category, keys, spacing)
                self.assertEqual(sorted(key for key in keys if results[key] is None or np.size(results[key]) != 1), [])

    def test_textureGLRL(self):
        """ One line of voxels with three runs: 2 voxels of 10 HU, 3 of 20 and 1 of 10. There are no lines in the other 12 directions,
        and the features are the mean of the 13 directions """
        array, mask = np.zeros((3, 3, 8)), np.zeros((3, 3, 8))
        array[1, 1, 1:7] = [10, 10, 20, 20, 20, 10]
        mask[1, 1, 1:7] = 1
        # Runs (gray level, length): (1, 2), (2, 3), (1, 1)
        expected = {"SRE": (1 / 4.0 + 1 / 9.0 + 1) / 3, "LRE": (4 + 9 + 1) / 3.0, "GLN": (2 ** 2 + 1) / 3.0, "RLN": 3 / 3.0,
                    "RP": 3 / 6.0, "LGLRE": (1 + 1 / 4.0 + 1) / 3, "HGLRE": (1 + 4 + 1) / 3.0,
                    "SRLGLE": (1 / 4.0 + 1 / 36.0 + 1) / 3, "SRHGLE": (1 / 4.0 + 4 / 9.0 + 1) / 3,
                    "LRLGLE": (4 + 9 / 4.0 + 1) / 3, "LRHGLE": (4 + 36 + 1) / 3.0}
        results = self._runFeatures(array, mask, "Texture: GLRL", expected)
        for key, value in expected.items():
            self.assertAlmostEqual(float(results[key]), value / 13, 9, key)

    def test_parenchymalVolume(self):
        """ Ratio of the voxels of each type that are inside of the region """
        array, mask, types = np.full((4, 5, 6), -900), np.zeros((4, 5, 6)), np.zeros((4, 5, 6), np.uint16)
        mask[1, :, :3] = 1
        types[1, 0, :4] = 10        # 3 of 4 voxels are in the region
        types[2, 0, :] = 16         # Out of the region
        results = self._runFeatures(array, mask, "Parenchymal Volume",
                                    ("Mild paraseptal emphysema", "Mild centrilobular emphysema", "Severe panlobular emphysema"),
                                    wholeLabelmap=types)
        self.assertEqual({key: float(value) for key, value in results.items() if value is not None},
                         {"Mild paraseptal emphysema": 0.75, "Mild centrilobular emphysema": 0, "Severe panlobular emphysema": 0})

    def test_emptyRegion(self):
        """ All the features are 0 when there are no voxels """
        for category, keys in self._createWidget().featureClasses.items():
            results = self._runFeatures(np.full((4, 5, 6), -900), np.zeros((4, 5, 6)), category, keys,
                                        wholeLabelmap=np.zeros((4, 5, 6)))
            self.assertEqual(results, dict((key, 0) for key in keys))

    ########## Nodules
    def test_nodules(self):
        """ Create, select and remove nodules. The index of a nodule does not depend on its position """
        widget, volume = self._createWidgetWithNodule()
        logic = widget.logic
        self._addSeed(volume, 1, (6, -3, 10))
        self.assertEqual([checkbox.text for checkbox, pointId in widget.seedCheckboxes],
                         ["5.000, -3.000, 10.000 (Center)", "6.000, -3.000, 10.000"])
        widget.seedCheckboxes[1][0].checked = True
        widget.removeSeedsButton.click()
        self.assertEqual([coords for pointId, coords in logic.getSeeds(logic.getNthFiducialsListNode(volume, 1))],
                         [list(self.CENTER)])
        self.assertEqual(len(widget.seedCheckboxes), 1)

        widget.addNewNoduleButton.click()
        self.assertEqual((logic.getAllNoduleKeys(volume), widget.currentNoduleIndex, len(widget.seedCheckboxes)), ([1, 2], 2, 0))
        nodes = [logic.getNthFiducialsListNode(volume, i) for i in (1, 2)]
        self.assertEqual([node.GetDisplayVisibility() for node in nodes], [0, 1])
        labelmap = self._createLabelmap(self._getDistances() <= 4)
        widget.noduleLabelmapVolumeSelector.setCurrentNode(labelmap)

        # Remove the first one
        widget.nodulesComboBox.currentIndex = 0
        self.assertEqual([node.GetDisplayVisibility() for node in nodes], [1, 0])
        widget.removeNoduleButton.click()
        self.assertEqual((logic.getAllNoduleKeys(volume), widget.currentNoduleIndex), ([2], 2))
        self.assertIsNone(nodes[0].GetScene())
        self.assertIs(logic.getNthFiducialsListNode(volume, 2), nodes[1])
        self.assertIs(logic.getNthNoduleLabelmapNode(volume, 2), labelmap)

        # The labelmap of the user is not removed with the nodule
        widget.removeNoduleButton.click()
        self.assertEqual((logic.getAllNoduleKeys(volume), widget.nodulesComboBox.count), ([], 0))
        self.assertIsNotNone(labelmap.GetScene())

    def test_removedVolume(self):
        """ The nodules of a volume that is removed from the scene are not displayed over another volume """
        widget, volume = self._createWidgetWithNodule()
        self._simulateSegmentation()
        widget.segmentButton.click()
        self._finishSegmentation((8 - self._getDistances()) / 4)
        widget.showAxisButton.click()
        nodes = [widget.logic.getNthFiducialsListNode(volume, 1), widget.logic.getNthNoduleModelNode(volume, 1)] \
            + widget.logic.getNthAxis(volume, 1)
        self.assertEqual([node.GetDisplayVisibility() for node in nodes], [1] * 5)
        other = self._createVolume("other")
        slicer.mrmlScene.RemoveNode(volume)
        slicer.app.processEvents()
        self.assertIs(widget.currentVolume, other)
        self.assertEqual([node.GetName() for node in nodes if node.GetScene() is not None and node.GetDisplayVisibility()], [])

    def test_axis(self):
        """ Default axis around the first seed. They are saved in the report and removed with the nodule """
        widget, volume = self._createWidgetWithNodule()
        self.assertEqual(widget.logic.getAxisStringRepr(volume, 1), "")
        widget.maximumRadiusSpinbox.value = 10
        widget.showAxisButton.click()
        axis = widget.logic.getNthAxis(volume, 1)
        self.assertEqual([round(widget.logic.rulers.getLength(node), 6) for node in axis], [20, 20, 20])
        self.assertEqual([node.GetDisplayVisibility() for node in axis], [1, 1, 1])
        self.assertEqual(widget.logic.getAxisStringRepr(volume, 1),
                         "[[W01:-5.0,-3.0,10.0],[W02:15.0,-3.0,10.0]][W11:5.0,-13.0,10.0],[W12:5.0,7.0,10.0]]"
                         "[W21:5.0,-3.0,0.0],[W22:5.0,-3.0,20.0]]")
        widget.showAxisButton.click()
        self.assertEqual([node.GetDisplayVisibility() for node in axis], [0, 0, 0])
        widget.removeNoduleButton.click()
        self.assertEqual([node.GetScene() for node in axis], [None, None, None])

    def test_labelmapOfEachNodule(self):
        """ Each nodule is analyzed with its own labelmap, that can be any labelmap of the scene """
        distances = self._getDistances()
        volume = self._createVolume()
        other = self._createLabelmap(distances <= 20, "other")
        widget = self._createWidget()
        widget.inputVolumeSelector.setCurrentNode(volume)
        widget.addNewNoduleButton.click()
        # A labelmap is not selected without asking the user
        self.assertIsNone(widget.noduleLabelmapVolumeSelector.currentNode())
        self.assertIsNone(widget.logic.getNthNoduleLabelmapNode(volume, 1))
        labelmaps = [self._createLabelmap(distances <= radius, "mine") for radius in (8, 4)]
        widget.noduleLabelmapVolumeSelector.setCurrentNode(labelmaps[0])
        widget.addNewNoduleButton.click()
        self.assertIsNone(widget.noduleLabelmapVolumeSelector.currentNode())
        widget.noduleLabelmapVolumeSelector.setCurrentNode(labelmaps[1])
        volume.SetName("renamed")
        self._selectFeatures("Voxel Count")
        self._selectStructures()
        for index in (1, 2):
            widget.nodulesComboBox.currentIndex = index - 1
            self.assertIs(widget.noduleLabelmapVolumeSelector.currentNode(), labelmaps[index - 1])
            widget.runAnalysisButton.click()
        rows = self._readReports()
        self.assertEqual([(row["CaseId"], int(row["VoxelCount"])) for row in rows],
                         [("renamed_1", np.sum(distances <= 8)), ("renamed_2", np.sum(distances <= 4))])
        self.assertIsNotNone(other.GetScene())

    ########## Segmentation
    def test_segmentation(self):
        """ Parameters, result, threshold and errors of the segmentation program, that is simulated """
        widget, volume = self._createWidgetWithNodule()
        logic = widget.logic
        if not SlicerUtil.isCLIAvailable(logic.SEGMENTATION_CLI):
            self.assertFalse(widget.segmentButton.enabled)
            self.assertIn(logic.SEGMENTATION_CLI, widget.segmentButton.toolTip)
        self._simulateSegmentation()
        self.assertTrue(widget.segmentButton.enabled)
        distances = self._getDistances()
        widget.maximumRadiusSpinbox.value = 25
        widget.solidLesionCb.setChecked(True)

        # Errors
        for status, messages in ((slicer.vtkMRMLCommandLineModuleNode.CompletedWithErrors, 1),
                                 (slicer.vtkMRMLCommandLineModuleNode.Cancelled, 0),
                                 (slicer.vtkMRMLCommandLineModuleNode.Completed, 1)):       # Without any result
            widget.segmentButton.click()
            self.assertFalse(widget.segmentButton.enabled)
            self._finishSegmentation(None, status=status)
            self.assertTrue(widget.segmentButton.enabled)
            self.assertEqual([kind for kind, text in self.messages], ["errorDisplay"] * messages)
            self.assertIsNone(logic.getNthNoduleLabelmapNode(volume, 1))
            self.messages = []

        widget.segmentButton.click()
        module, parameters, cliNode = self.cliCalls[-1]
        self.assertEqual((module, parameters["inputImage"], parameters["maximumRadius"], parameters["partSolid"],
                          parameters["fullSizeOutput"]), (logic.SEGMENTATION_CLI, volume.GetID(), 25, True, True))
        self.assertEqual(self._getCLISeeds(parameters), [self.CENTER])
        self._finishSegmentation((8 - distances) / 4)
        self.assertIsNone(parameters["seedsFiducials"].GetScene())
        labelmap = logic.getNthNoduleLabelmapNode(volume, 1)
        np.testing.assert_array_equal(slicer.util.arrayFromVolume(labelmap), distances <= 8)
        self.assertIs(widget.noduleLabelmapVolumeSelector.currentNode(), labelmap)
        bounds = [0.0] * 6
        logic.getNthNoduleModelNode(volume, 1).GetRASBounds(bounds)
        np.testing.assert_allclose(bounds, [-3, 13, -11, 5, 2, 18], atol=0.01)
        # The result of the program is not offered as a volume
        self.assertEqual(widget.inputVolumeSelector.nodeCount(), 1)

        # Threshold 1: distance <= 4 mm
        widget.distanceLevelSlider.value = 100
        widget.distanceLevelSlider.sliderReleased()
        np.testing.assert_array_equal(slicer.util.arrayFromVolume(labelmap), distances <= 4)
        logic.getNthNoduleModelNode(volume, 1).GetRASBounds(bounds)
        np.testing.assert_allclose(bounds, [1, 9, -7, 1, 6, 14], atol=0.01)

        # Another labelmap is analyzed until the threshold is modified
        other = self._createLabelmap(distances <= 2)
        widget.noduleLabelmapVolumeSelector.setCurrentNode(other)
        self.assertIs(logic.getNthNoduleLabelmapNode(volume, 1), other)
        widget.distanceLevelSlider.sliderReleased()
        self.assertIs(logic.getNthNoduleLabelmapNode(volume, 1), labelmap)
        self.assertEqual(self._count(other), np.sum(distances <= 2))

    def test_segmentationOfAnotherNodule(self):
        """ The result belongs to the segmented nodule, although the user has selected or removed other nodules in the meantime """
        widget, volume = self._createWidgetWithNodule()
        logic = widget.logic
        self._simulateSegmentation()
        distances = self._getDistances()
        widget.segmentButton.click()
        widget.addNewNoduleButton.click()
        self._finishSegmentation((8 - distances) / 4)
        self.assertEqual(self._count(logic.getNthNoduleLabelmapNode(volume, 1)), np.sum(distances <= 8))
        self.assertIsNone(logic.getNthNoduleLabelmapNode(volume, 2))
        self.assertIsNone(widget.noduleLabelmapVolumeSelector.currentNode())

        # The nodule 2 is removed, and there is a new nodule 2
        self._addSeed(volume, 2, self.CENTER)
        widget.segmentButton.click()
        widget.removeNoduleButton.click()
        widget.addNewNoduleButton.click()
        self._finishSegmentation(None)
        self.assertEqual(logic.getAllNoduleKeys(volume), [1, 2])
        self.assertIsNone(logic.getNthNoduleLabelmapNode(volume, 2))
        self.assertTrue(widget.segmentButton.enabled)

        # Each nodule has its threshold
        self._addSeed(volume, 2, self.CENTER)
        widget.segmentButton.click()
        self._finishSegmentation((6 - distances) / 4)
        widget.distanceLevelSlider.value = 50
        widget.distanceLevelSlider.sliderReleased()
        widget.nodulesComboBox.currentIndex = 0
        self.assertEqual(widget.distanceLevelSlider.value, 0)
        widget.nodulesComboBox.currentIndex = 1
        self.assertEqual(widget.distanceLevelSlider.value, 50)
        self.assertEqual([self._count(logic.getNthNoduleLabelmapNode(volume, i)) for i in (1, 2)],
                         [np.sum(distances <= 8), np.sum(distances <= 4)])

        # Close the scene while the program is running
        widget.segmentButton.click()
        cliNode = self.cliCalls[-1][2]
        slicer.mrmlScene.Clear(0)
        self.assertFalse(logic.isSegmentationRunning)
        cliNode.SetStatus(cliNode.Completed)
        self.assertEqual(widget.nodulesComboBox.count, 0)

    def test_orientation(self):
        """ The program returns the axes in LPS order. The volume is sagittal: (i, j, k) = (A, S, R) """
        matrix = np.array([[0, 0, 3, -60], [1, 0, 0, -40], [0, 1.5, 0, -50], [0, 0, 0, 1]], float)
        distances = self._getDistances(matrix=matrix, shape=(40, 70, 80))
        volume = self._createNode("vtkMRMLScalarVolumeNode", "sagittal", np.where(distances <= 12, 30, -850).astype(np.int16), matrix)
        widget = self._createWidget()
        widget.inputVolumeSelector.setCurrentNode(volume)
        widget.addNewNoduleButton.click()
        self._addSeed(volume, 1, self.CENTER)
        self._simulateSegmentation()
        widget.segmentButton.click()
        # Same positions in LPS order
        levelSet = (12 - distances).transpose(1, 2, 0)[:, ::-1, ::-1]
        self._finishSegmentation(levelSet.copy(), [[-3, 0, 0, 57], [0, -1, 0, 39], [0, 0, 1.5, -50], [0, 0, 0, 1]])
        labelmap = widget.logic.getNthNoduleLabelmapNode(volume, 1)
        np.testing.assert_array_equal(slicer.util.arrayFromVolume(labelmap), distances <= 12)
        self._selectFeatures("Minimum Intensity", "Maximum Intensity")
        self._selectStructures()
        widget.runAnalysisButton.click()
        row = self._readReports()[0]
        self.assertEqual((row["MinimumIntensity"], row["MaximumIntensity"]), ("30", "30"))

        # A labelmap with the same dimensions and another position is not valid
        wrong = self._createNode("vtkMRMLLabelMapVolumeNode", "wrong", (distances <= 12).astype(np.uint16),
                                 matrix + [[0, 0, 0, 5], [0] * 4, [0] * 4, [0] * 4])
        widget.noduleLabelmapVolumeSelector.setCurrentNode(wrong)
        self.messages = []
        widget.runAnalysisButton.click()
        self.assertEqual([kind for kind, text in self.messages], ["warningDisplay"])
        self.assertEqual(len(self._readReports()), 1)

    def test_transformedVolume(self):
        """ The program reads the volume without its transform (Slicer adds one to the CTs with variable slice spacing), so it needs the
        seeds in the same coordinates. The results are displayed over the volume """
        widget, volume = self._createWidgetWithNodule()
        logic = widget.logic
        distances = self._getDistances()
        self._simulateSegmentation()
        self._selectFeatures("Voxel Count", "Mean Intensity")
        self._selectStructures(spheres=(15,))
        linear = slicer.mrmlScene.AddNewNodeByClass("vtkMRMLLinearTransformNode")
        matrix = vtk.vtkMatrix4x4()
        for i, value in enumerate((25, -10, 15)):
            matrix.SetElement(i, 3, value)
        linear.SetMatrixTransformToParent(matrix)
        # Displacement of 25 mm in S for the whole volume
        image = vtk.vtkImageData()
        image.SetDimensions(5, 5, 5)
        image.SetSpacing(100, 100, 100)
        image.SetOrigin(-200, -200, -200)
        image.AllocateScalars(vtk.VTK_DOUBLE, 3)
        for component, value in enumerate((0, 0, 25)):
            image.GetPointData().GetScalars().FillComponent(component, value)
        displacement = slicer.vtkOrientedGridTransform()
        displacement.SetDisplacementGridData(image)
        grid = slicer.mrmlScene.AddNewNodeByClass("vtkMRMLGridTransformNode")
        grid.SetAndObserveTransformToParent(displacement)

        numberOfLists = len(slicer.util.getNodesByClass("vtkMRMLMarkupsFiducialNode"))
        fiducialsNode = logic.getNthFiducialsListNode(volume, 1)
        for transform, center in ((linear, (30, -13, 25)), (grid, (5, -3, 35)), (None, self.CENTER)):
            volume.SetAndObserveTransformNodeID(transform.GetID() if transform is not None else None)
            fiducialsNode.SetNthControlPointPositionWorld(0, vtk.vtkVector3d(*center))
            widget.segmentButton.click()
            np.testing.assert_allclose(self._getCLISeeds(self.cliCalls[-1][1]), [self.CENTER], atol=0.01)
            self._finishSegmentation((8 - distances) / 4)
            # The list of the user is the only one that remains, and it was not modified
            self.assertEqual(len(slicer.util.getNodesByClass("vtkMRMLMarkupsFiducialNode")), numberOfLists)
            np.testing.assert_allclose(logic.getSeeds(fiducialsNode)[0][1], center, atol=0.01)
            # The next seed will be placed in that list
            self.assertEqual(slicer.app.applicationLogic().GetSelectionNode().GetActivePlaceNodeID(), fiducialsNode.GetID())
            bounds = [0.0] * 6
            logic.getNthNoduleModelNode(volume, 1).GetRASBounds(bounds)
            np.testing.assert_allclose(bounds, [x + d for x in center for d in (-8, 8)], atol=0.05)
            widget.runAnalysisButton.click()
            row = self._readReports()[-2]
            self.assertEqual((int(row["VoxelCount"]), float(row["MeanIntensity"])), (np.sum(distances <= 8), 30))
            for node in (logic.getNthAlgorithmSegmentationNode(volume, 1), logic.getNthNoduleLabelmapNode(volume, 1),
                         logic.getNthSphereLabelmapNode(volume, 1, 15)):
                self.assertIs(node.GetParentTransformNode(), transform)

        # The sphere of a labelmap that does not have the transform
        volume.SetAndObserveTransformNodeID(linear.GetID())
        widget.noduleLabelmapVolumeSelector.setCurrentNode(self._createLabelmap(distances <= 8))
        widget.runAnalysisButton.click()
        self.assertIs(logic.getNthSphereLabelmapNode(volume, 1, 15).GetParentTransformNode(), linear)

        # The temporary seeds are also removed when the process is cancelled
        widget.segmentButton.click()
        cliNode = self.cliCalls[-1][2]
        logic.stopSegmentation()
        cliNode.SetStatus(cliNode.Cancelled)
        self.assertEqual(len(slicer.util.getNodesByClass("vtkMRMLMarkupsFiducialNode")), numberOfLists)

    ########## Analysis
    def test_spheres(self):
        """ Spheres around the centroid of the nodule, without the nodule """
        widget, volume = self._createWidgetWithNodule()
        logic = widget.logic
        distances = self._getDistances()
        labelmap = self._createLabelmap(distances <= 8)
        widget.noduleLabelmapVolumeSelector.setCurrentNode(labelmap)
        self._selectFeatures("Voxel Count")
        self._selectStructures(spheres=(15, 20), other="12")
        widget.runAnalysisButton.click()
        first = {}
        for radius in (12, 15, 20):
            sphere = slicer.util.arrayFromVolume(logic.getNthSphereLabelmapNode(volume, 1, radius)) != 0
            self.assertFalse(np.any(sphere & (distances <= 8)))
            # KNOWN ISSUE (see Docs/KnownIssues.md): the distances are overestimated, so the spheres are smaller
            self.assertFalse(np.any(sphere & (distances > radius)))
            theoretical = np.sum(distances <= radius)
            self.assertGreater(sphere.sum() + np.sum(distances <= 8), 0.75 * theoretical)
            first[radius] = sphere.sum()
        rows = self._readReports()
        self.assertEqual({row["SphereRadius"]: int(row["VoxelCount"]) for row in rows},
                         {"": np.sum(distances <= 8), "12": first[12], "15": first[15], "20": first[20]})

        # Display the spheres
        if slicer.app.layoutManager() is not None:
            composite = slicer.app.layoutManager().sliceWidget("Red").sliceLogic().GetSliceCompositeNode()
            for button, radius in ((150, 15), (200, 20), (-2, 12)):
                widget.showSpheresButtonGroup.button(button).click()
                self.assertEqual(composite.GetForegroundVolumeID(), logic.getNthSphereLabelmapNode(volume, 1, radius).GetID())
            widget.showSpheresButtonGroup.button(0).click()
            self.assertFalse(composite.GetForegroundVolumeID())

        # The labelmap is edited: there is a smaller nodule in another position
        center = (15, -3, 20)
        edited = self._getDistances(center) <= 3
        slicer.util.updateVolumeFromArray(labelmap, edited.astype(np.uint16))
        self._selectStructures(spheres=(15,))
        widget.runAnalysisButton.click()
        nodes = logic.getAllSphereLabelmapNodes(volume, 1)
        self.assertEqual(len(nodes), 3)
        sphere = slicer.util.arrayFromVolume(logic.getNthSphereLabelmapNode(volume, 1, 15)) != 0
        self.assertFalse(np.any(sphere & (self._getDistances(center) > 15)))
        self.assertFalse(np.any(sphere & edited))
        self.assertGreater(sphere.sum(), 0.75 * np.sum(distances <= 15))
        self.assertEqual([int(row["VoxelCount"]) for row in self._readReports()[-2:]], [edited.sum(), sphere.sum()])

        # Sphere inside of the nodule
        slicer.util.updateVolumeFromArray(labelmap, (distances <= 8).astype(np.uint16))
        self._selectStructures(nodule=False, other="4")
        logic.printTiming = True
        widget.runAnalysisButton.click()
        rows = self._readReports()[-2:]
        self.assertEqual([(row["CaseId"], row["VoxelCount"]) for row in rows], [("ct_r4_1", "0"), ("ct_r4_1_timing", "")])

    def test_labelValues(self):
        """ The result does not depend on the value of the label """
        widget, volume = self._createWidgetWithNodule()
        distances = self._getDistances()
        self._selectFeatures("Voxel Count", "Energy", "Mean Intensity")
        self._selectStructures(spheres=(15,))
        labels = np.where(self._getDistances((5, -3, 0)) <= 10, 2, 7) * (distances <= 8)
        for labelmap in (self._createLabelmap(distances <= 8), self._createLabelmap(distances <= 8, label=3),
                         self._createLabelmap(labels)):
            widget.noduleLabelmapVolumeSelector.setCurrentNode(labelmap)
            widget.runAnalysisButton.click()
        self.assertEqual({kind for kind, text in self.messages}, {"infoDisplay"})
        rows = [(row["VoxelCount"], row["Energy"], row["MeanIntensity"]) for row in self._readReports()]
        self.assertEqual(len(rows), 6)
        self.assertEqual(rows[:2], rows[2:4])
        self.assertEqual(rows[:2], rows[4:])
        self.assertEqual(rows[0], (str(np.sum(distances <= 8)), str(np.sum(distances <= 8) * 900), "30.0"))

    def test_reports(self):
        """ The rows describe the analyzed nodule, and the message is displayed only if they were saved """
        widget, volume = self._createWidgetWithNodule()
        self._simulateSegmentation()
        distances = self._getDistances()
        self._selectFeatures("Voxel Count")
        self._selectStructures(spheres=(15,))
        widget.lesionTypeRadioButtonGroup.button(2).click()
        widget.segmentButton.click()
        self._finishSegmentation((8 - distances) / 4)
        widget.distanceLevelSlider.value = 50
        widget.distanceLevelSlider.sliderReleased()

        widget.addNewNoduleButton.click()
        self.assertEqual(widget.lesionType, "Unknown")
        widget.lesionTypeRadioButtonGroup.button(1).click()
        widget.noduleLabelmapVolumeSelector.setCurrentNode(self._createLabelmap(distances <= 8))
        widget.nodulesComboBox.currentIndex = 0
        self.assertEqual(widget.lesionType, "Tumor")

        widget.analyzeAllNodulesCheckbox.setChecked(True)
        widget.runAnalysisButton.click()
        self.assertEqual([kind for kind, text in self.messages], ["infoDisplay"])
        self.assertIn("2 of 2", self.messages[0][1])
        self.assertEqual([(row["CaseId"], row["NoduleId"], row["SphereRadius"], row["Threshold"], row["LesionType"], row["SeedsLPS"])
                          for row in self._readReports()],
                         [("ct_1", "1", "", "0.5", "Tumor", "[[-5.0, 3.0, 10.0]]"),
                          ("ct_r15_1", "1", "15", "0.5", "Tumor", "[[-5.0, 3.0, 10.0]]"),
                          ("ct_2", "2", "", "", "Nodule", "[]"), ("ct_r15_2", "2", "15", "", "Nodule", "[]")])

        # The rows can not be saved
        widget.analyzeAllNodulesCheckbox.setChecked(False)
        self.messages = []

        def insertRows(rows):
            raise CaseReportsStorageError("Disk full")
        widget.reportsWidget.insertRows = insertRows
        widget.runAnalysisButton.click()
        del widget.reportsWidget.insertRows
        self.assertEqual([kind for kind, text in self.messages], ["errorDisplay"])
        self.assertIn("Disk full", self.messages[0][1])
        self.assertEqual(len(self._readReports()), 4)

        # The user cancels the process while the sphere is being analyzed. The nodule is saved
        self.messages = []
        runAnalysisSphere = widget.runAnalysisSphere

        def cancel(*args):
            raise StopIteration("Progress cancelled!!!")
        widget.runAnalysisSphere = cancel
        widget.runAnalysisButton.click()
        widget.runAnalysisSphere = runAnalysisSphere
        self.assertEqual([kind for kind, text in self.messages], ["warningDisplay"])
        self.assertEqual([row["CaseId"] for row in self._readReports()[4:]], ["ct_1"])

    def test_analysisValidation(self):
        """ There is a message, and nothing is saved, if something is missing """
        widget, volume = self._createWidgetWithNodule()
        distances = self._getDistances()
        self._selectFeatures("Voxel Count")
        self._selectStructures()

        def check(text):
            self.messages = []
            widget.runAnalysis(widget.currentVolume, widget.currentNoduleIndex)
            self.assertEqual([kind for kind, message in self.messages], ["warningDisplay"], text)
            self.assertIn(text, self.messages[0][1])
            self.assertEqual(self._readReports(), [])
        check("does not have a labelmap")
        widget.noduleLabelmapVolumeSelector.setCurrentNode(self._createLabelmap(distances < 0, "empty"))
        check("empty")
        widget.noduleLabelmapVolumeSelector.setCurrentNode(self._createLabelmap(distances <= 8))
        for radius in ("", "abc", "0", "-5", "12.5", "31"):
            self._selectStructures(other=radius)
            check("radius")
        self._selectStructures(nodule=False)
        check("structure")
        self._selectStructures(spheres=(15,))
        self._selectFeatures()
        check("feature")
        self._selectFeatures("Mild paraseptal emphysema")
        check("emphysema labelmap")
        widget.parenchymaLabelmapSelector.setCurrentNode(self._createLabelmap(distances >= 0, label=2 + 256 * 10))
        check("regions and types")

        # Valid labelmap for the parenchyma. There is another one with the same name
        self._createLabelmap(distances >= 0, "parenchyma")
        parenchyma = self._createLabelmap(distances >= 0, "parenchyma", label=10)
        parenchyma.SetName("parenchyma")
        widget.parenchymaLabelmapSelector.setCurrentNode(parenchyma)
        self.assertTrue(widget.runAnalysis(volume, 1))
        sphere = self._count(widget.logic.getNthSphereLabelmapNode(volume, 1, 15))
        self.assertAlmostEqual(float(self._readReports()[-1]["Mildparaseptalemphysema"]), sphere / float(distances.size), 12)

    ########## Storage
    def test_seedsXML(self):
        """ Save the seeds and the types of the lesions, and load them again """
        widget, volume = self._createWidgetWithNodule()
        logic = widget.logic
        widget.loadSeedsFromXML()
        self.assertEqual([kind for kind, text in self.messages], ["warningDisplay"])
        self._addSeed(volume, 1, (1, 2, 3))
        logic.setLesionType(volume, 1, "Tumor")
        widget.addNewNoduleButton.click()
        self._addSeed(volume, 2, (-4, 5, 6))
        path = widget.saveCurrentSeedsToXML()
        self.assertTrue(os.path.realpath(path).startswith(os.path.realpath(self.dataFolder)))
        geometry = GeometryTopologyData.from_xml_file(path)
        self.assertEqual([(point.description, [float(c) for c in point.coordinate]) for point in geometry.points],
                         [("1-Tumor", [-5, 3, 10]), ("1-Tumor", [-1, -2, 3]), ("2-Unknown", [4, -5, 6])])
        while widget.nodulesComboBox.count > 0:
            widget.removeNoduleButton.click()
        widget.loadSeedsFromXML()
        self.assertEqual([(index, logic.getLesionType(volume, index), [coords for pointId, coords in
                                                                       logic.getSeeds(logic.getNthFiducialsListNode(volume, index))])
                          for index in logic.getAllNoduleKeys(volume)],
                         [(1, "Tumor", [list(self.CENTER), [1, 2, 3]]), (2, "Unknown", [[-4, 5, 6]])])

    def test_savedScene(self):
        """ The nodules are restored with a scene, also if the nodes only have the names of the old versions """
        widget, volume = self._createWidgetWithNodule()
        self._simulateSegmentation()
        distances = self._getDistances()
        widget.segmentButton.click()
        self._finishSegmentation((8 - distances) / 4)
        widget.lesionTypeRadioButtonGroup.button(1).click()
        widget.addNewNoduleButton.click()
        widget.noduleLabelmapVolumeSelector.setCurrentNode(self._createLabelmap(distances <= 6, "mine"))
        path = os.path.join(self.dataFolder, "scene.mrb")

        for isOldScene in (False, True):
            if isOldScene:
                # Remove everything that the old versions did not save
                node = widget.logic.getNthFiducialsListNode(volume, 1)
                node.RemoveAttribute(widget.logic.REFERENCES_ATTRIBUTE)
                node.RemoveNodeReferenceIDs(widget.logic.REFERENCE_PREFIX + widget.logic.ALGORITHM_SEGMENTATION)
                node.RemoveNodeReferenceIDs(widget.logic.REFERENCE_PREFIX + widget.logic.NODULE_LABELMAP)
                node.RemoveNodeReferenceIDs(widget.logic.REFERENCE_PREFIX + widget.logic.SEGMENTATION_LABELMAP)
                node.RemoveNodeReferenceIDs(widget.logic.REFERENCE_PREFIX + widget.logic.NODULE_MODEL)
                shNode = slicer.mrmlScene.GetSubjectHierarchyNode()
                shNode.RemoveItemAttribute(widget.logic.getRootNodulesFolderSubjectHierarchyItem(volume),
                                           widget.logic.NODULES_FOLDER_ATTRIBUTE)
            self.assertTrue(slicer.util.saveScene(path))
            slicer.mrmlScene.Clear(0)
            self.assertEqual((widget.nodulesComboBox.count, widget.logic.thresholdFilters), (0, {}))
            slicer.util.loadScene(path)
            volume = slicer.util.getNode("ct")
            widget.inputVolumeSelector.setCurrentNode(volume)
            logic = widget.logic
            self.assertEqual(logic.getAllNoduleKeys(volume), [1, 2])
            self.assertEqual(widget.lesionType, "Nodule")
            self.assertEqual([self._count(logic.getNthNoduleLabelmapNode(volume, i)) for i in (1, 2)],
                             [np.sum(distances <= 8), np.sum(distances <= 6)])
            # The threshold can still be modified
            widget.distanceLevelSlider.value = 100
            widget.distanceLevelSlider.sliderReleased()
            self.assertEqual(self._count(logic.getNthNoduleLabelmapNode(volume, 1)), np.sum(distances <= 4))
            widget.distanceLevelSlider.value = 0
            widget.distanceLevelSlider.sliderReleased()

    ########## User interface
    def test_widget(self):
        """ Enter, exit, scene close and volumes """
        widget, volume = self._createWidgetWithNodule()
        interactionNode = slicer.app.applicationLogic().GetInteractionNode()
        widget.enter()
        self.assertTrue(widget.noduleSegmentationCollapsibleButton.isVisibleTo(self.panel))
        self.assertFalse(widget.radiomicsCollapsibleButton.isVisibleTo(self.panel))
        widget.noduleLabelmapVolumeSelector.setCurrentNode(self._createLabelmap(self._getDistances() <= 8))
        self.assertTrue(widget.radiomicsCollapsibleButton.isVisibleTo(self.panel))
        self.assertEqual(widget.mipFrame.styleSheet, "")

        # The placement of seeds and the MIP finish when the user goes to another module
        slicer.modules.markups.logic().SetActiveList(widget.logic.getNthFiducialsListNode(volume, 1))
        widget.addSeedButton.click()
        self.assertEqual(interactionNode.GetCurrentInteractionMode(), interactionNode.Place)
        if slicer.app.layoutManager() is not None:
            widget.enhanceVisualizationCheckbox.setChecked(True)
            self.assertTrue(widget.mipViewer.isActive)
        widget.exit()
        self.assertNotEqual(interactionNode.GetCurrentInteractionMode(), interactionNode.Place)
        self.assertFalse(widget.mipViewer.isActive)
        widget.enter()

        # The nodules belong to a volume
        volume2 = self._createVolume("ct2")
        widget.inputVolumeSelector.setCurrentNode(volume2)
        self.assertEqual((widget.nodulesComboBox.count, len(widget.seedCheckboxes)), (0, 0))
        widget.inputVolumeSelector.setCurrentNode(volume)
        self.assertEqual((widget.nodulesComboBox.count, len(widget.seedCheckboxes)), (1, 1))
        widget.inputVolumeSelector.setCurrentNode(None)
        self.assertEqual((widget.nodulesComboBox.count, len(widget.seedCheckboxes)), (0, 0))
        self.assertFalse(widget.noduleSegmentationCollapsibleButton.isVisibleTo(self.panel))

        widget.inputVolumeSelector.setCurrentNode(volume)
        slicer.mrmlScene.Clear(0)
        self.assertEqual((widget.nodulesComboBox.count, len(widget.seedCheckboxes), widget.currentVolume), (0, 0, None))
        volume = self._createVolume()
        widget.inputVolumeSelector.setCurrentNode(volume)
        widget.addNewNoduleButton.click()
        self._addSeed(volume, 1, self.CENTER)
        self.assertEqual((widget.logic.getAllNoduleKeys(volume), len(widget.seedCheckboxes)), ([1], 1))

        # After the cleanup the widget does not follow the scene
        node = widget.logic.getNthFiducialsListNode(volume, 1)
        widget.cleanup()
        self.assertEqual(len(widget.Observations) if hasattr(widget, "Observations") else 0, 0)
        node.AddControlPointWorld(vtk.vtkVector3d(1, 2, 3))
        self.assertEqual(len(widget.seedCheckboxes), 1)
        self.panel.deleteLater()
        self.widget = None
