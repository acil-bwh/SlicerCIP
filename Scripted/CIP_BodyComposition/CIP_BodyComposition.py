'''Body Composition is a Slicer module that allows to segment different parts of the lungs in a manual or semi-automatic basis
with the help of the Slicer Segment Editor.
It also performs a set of operations to analyze the different structures of
the volume based on its label map, like Area, Mean, Std.Dev., etc.
First version: Jorge Onieva (ACIL, jonieva@bwh.harvard.edu). 11/2014'''

import csv
import os
import shutil
import tempfile
import time
import unittest.mock
import numpy as np
import logging

import qt, vtk, ctk, slicer
from slicer.ScriptedLoadableModule import *
from slicer.util import VTKObservationMixin

from CIP.logic.SlicerUtil import SlicerUtil
from CIP.logic import Util
from CIP_BodyComposition_logic import BodyCompositionParameters
from CIP.ui import CaseReportsWidget, LabelmapSegmentEditor

class CIP_BodyComposition(ScriptedLoadableModule):
    """Module that allows to segment different parts of the lungs in a manual or semi-automatic basis"""

    def __init__(self, parent):
        ScriptedLoadableModule.__init__(self, parent)
        """Constructor for main class"""
        self.parent = parent
        self.parent.title = "Body Composition"
        self.parent.categories = SlicerUtil.CIP_ModulesCategory
        self.parent.dependencies = [SlicerUtil.CIP_ModuleName]
        self.parent.contributors = ["Jorge Onieva (jonieva@bwh.harvard.edu)", "Applied Chest Imaging Laboratory",
                                    "Brigham and Women's Hospital"]
        self.parent.helpText = """Segment different parts of the lungs in a manual or semi-automatic basis, using for it an embedded Slicer editor<br>
         A quick tutorial of the module can be found <a href='https://chestimagingplatform.org/files/chestimagingplatform/files/body_composition.pdf'>here</a>"""
        self.parent.acknowledgementText = SlicerUtil.ACIL_AcknowledgementText


######################################
# CIP_BodyCompositionWidget
#######################################
class CIP_BodyCompositionWidget(ScriptedLoadableModuleWidget, VTKObservationMixin):
    """GUI object.
    The structures are painted in a segmentation (one segment for each structure), which is copied to a labelmap where the value of
    each voxel is the CIP code of the structure. The analysis is done with the labelmap"""

    # The segmentations of this module have this attribute, and a reference to their labelmap
    SEGMENTATION_ATTRIBUTE = "CIP_BodyComposition"
    LABELMAP_REFERENCE_ROLE = "CIP_BodyComposition.Labelmap"

    # Tools of the Segment Editor
    EDITOR_EFFECTS = ["Paint", "Draw", "Erase", "Threshold", "Grow from seeds", "Scissors"]

    def __init__(self, parent):
        """Widget constructor (existing module)"""
        ScriptedLoadableModuleWidget.__init__(self, parent)
        VTKObservationMixin.__init__(self)

        # Fields that are saved in the Reports Widget
        self.storedColumnNames = ["date", "caseId", "regionType", "label", "count", "area",
                                  "min", "max", "mean", "std", "median", "numSlices"]

    def setup(self):
        """Init the widget """
        ScriptedLoadableModuleWidget.setup(self)
        self.logic = CIP_BodyCompositionLogic()
        self.lastAnalysisResults = None

        self.colorTableNode = None
        self.isActive = False           # The user is in the module
        self.updatingGUI = False        # The controls are being modified by the program
        self.isLabelmapOutdated = False # The segmentation was modified after the last time that it was copied to the labelmap
        self.savedDisplays = {}         # Contrast that the volumes had before the module modified it
        self.closedStates = {}          # State of the segmentations that are not being edited, to know if they are modified in another module
        self.labelmapStates = {}        # Labelmap of each segmentation and its modification time when both had the same contents
        self.isExporting = False        # The labelmap is being modified by this module
        self.isSceneBeingAdded = False  # A scene is being added to the current one
        self.segmentationBeforeImport = None    # Segmentation that was being edited when the scene started to be added
        self.labelMapSlices = {}  # Dict. with the slices that contain data for each label in a label map volume

        # Create the appropiate color maps for each type of segmentation
        self.__loadColormapNode__()

        self.iconsPath = SlicerUtil.CIP_ICON_DIR  # Imported from CIP library

        self.labelmapNodeNameExtension = Util.get_cip_extension("interactiveBodyCompositionLabelMap", include_file_extension=False)

        ####################
        # Volumes selection
        self.volumesCollapsibleButton = ctk.ctkCollapsibleButton()
        self.volumesCollapsibleButton.text = "Volumes"
        self.layout.addWidget(self.volumesCollapsibleButton)
        self.volumesLayout = qt.QFormLayout(self.volumesCollapsibleButton)

        self.volumeSelector = self.__createVolumeSelector__("vtkMRMLScalarVolumeNode", "volumeSelector")
        self.volumeSelector.setToolTip("Volume to analyze")
        self.volumesLayout.addRow("CT volume:", self.volumeSelector)

        self.labelmapSelector = self.__createVolumeSelector__("vtkMRMLLabelMapVolumeNode", "labelmapSelector")
        self.labelmapSelector.noneDisplay = "New labelmap"
        self.labelmapSelector.setToolTip("Labelmap where the structures are stored. Select an existing one to continue editing it")
        self.volumesLayout.addRow("Labelmap:", self.labelmapSelector)

        ####################
        # Place the main paramteres (region and type selection)
        self.structuresCollapsibleButton = ctk.ctkCollapsibleButton()
        self.structuresCollapsibleButton.text = "Select the structure"
        self.layout.addWidget(self.structuresCollapsibleButton)
        self.structuresLayout = qt.QGridLayout(self.structuresCollapsibleButton)

        # Chest regions combo box
        self.regionComboBox = qt.QComboBox(self.structuresCollapsibleButton)
        self.regionComboBox.objectName = "regionComboBox"
        index = 0
        for key, item in self.logic.getRegionTypes().items():
            self.regionComboBox.addItem(item[1])  # Add label description
            self.regionComboBox.setItemData(index, key)  # Add string code
            index += 1
        self.labelRegion = qt.QLabel("Select the region type")
        self.structuresLayout.addWidget(self.labelRegion, 0, 0)
        self.structuresLayout.addWidget(self.regionComboBox, 0, 1)

        # Chest type combo box
        self.typeComboBox = qt.QComboBox(self.structuresCollapsibleButton)
        self.typeComboBox.objectName = "typeComboBox"
        self.labelType = qt.QLabel("Select the tissue type")
        self.structuresLayout.addWidget(self.labelType, 1, 0)
        self.structuresLayout.addWidget(self.typeComboBox, 1, 1)
        self.structuresLayout.setColumnMinimumWidth(2, 250)
        # Keep track of the previously selected type (for right-left changes)
        self.previouslySelectedTypeIndex = 0


        # Sync labelmaps button
        self.btnRefresh2 = ctk.ctkPushButton()
        self.btnRefresh2.text = "  Sync labelmap info"
        self.btnRefresh2.toolTip = "Copy the structures that have been painted to the labelmap. It is also done shortly after each change"
        self.btnRefresh2.setIcon(qt.QIcon("{0}/Reload.png".format(self.iconsPath)))
        self.btnRefresh2.setIconSize(qt.QSize(20, 20))
        self.btnRefresh2.setStyleSheet("font-weight:bold; font-size:12px")
        # self.btnRefresh2.setFixedWidth(200)
        self.structuresLayout.addWidget(self.btnRefresh2, 0, 2)

        # Buttons for slice navigation and image analysis
        self.btnGoToPreviousStructure = ctk.ctkPushButton()
        self.btnGoToPreviousStructure.text = " Previous slice"
        self.btnGoToPreviousStructure.toolTip = "Go to the previous slice that contains the selected label"
        self.btnGoToPreviousStructure.setIcon(qt.QIcon(os.path.join(SlicerUtil.CIP_ICON_DIR, "previous.png")))
        self.btnGoToPreviousStructure.setIconSize(qt.QSize(24, 24))
        # self.goToPreviousStructureButton.setFixedWidth(150)
        self.btnGoToPreviousStructure.iconAlignment = 0x0001  # Align the icon to the right. See http://qt-project.org/doc/qt-4.8/qt.html#AlignmentFlag-enum for a complete list
        self.btnGoToPreviousStructure.buttonTextAlignment = (0x0081)  # Aling the text to the left and vertical center
        self.btnGoToPreviousStructure.enabled = False
        self.structuresLayout.addWidget(self.btnGoToPreviousStructure, 3, 0)

        self.btnGoToNextStructure = ctk.ctkPushButton()
        self.btnGoToNextStructure.text = "  Next slice"  # Hack: padding is not working for the text!
        self.btnGoToNextStructure.toolTip = "Go to the next slice that contains the selected label"
        self.btnGoToNextStructure.setIcon(qt.QIcon("{0}/next.png".format(self.iconsPath)))
        self.btnGoToNextStructure.setIconSize(qt.QSize(24, 24))
        # self.goToNextStructureButton.setFixedWidth(150)
        self.btnGoToNextStructure.iconAlignment = 0x0002  # Align the icon to the right. See http://qt-project.org/doc/qt-4.8/qt.html#AlignmentFlag-enum for a complete list
        self.btnGoToNextStructure.buttonTextAlignment = (0x0081)  # Aling the text to the left and vertical center
        self.btnGoToNextStructure.enabled = False
        self.structuresLayout.addWidget(self.btnGoToNextStructure, 3, 1)

        # Save labelmap button
        self.saveLabelmapButton = ctk.ctkPushButton()
        self.saveLabelmapButton.text = "Save labelmap in server"
        self.saveLabelmapButton.toolTip = "Save the body composition labelmap in MAD (or any other remote server)"
        self.saveLabelmapButton.setIcon(qt.QIcon("{0}/upload.png".format(self.iconsPath)))
        self.saveLabelmapButton.setIconSize(qt.QSize(20, 20))
        self.saveLabelmapButton.setStyleSheet("font-weight:bold; font-size:12px")
        # self.saveLabelmapButton.setFixedWidth(200)
        if SlicerUtil.isSlicerACILLoaded():
            # Show the button just if the navigator is active
            self.structuresLayout.addWidget(self.saveLabelmapButton, 1, 2)

        # Analysis button
        self.analysisButton = ctk.ctkPushButton()
        self.analysisButton.text = "Start analysis"
        self.analysisButton.objectName = "analysisButton"
        self.analysisButton.toolTip = "Calculate the main statistics for each structure in the volume"
        self.analysisButton.setStyleSheet("font-weight:bold; font-size:14px")
        self.analysisButton.setIcon(qt.QIcon("{0}/search.png".format(self.iconsPath)))
        self.analysisButton.setIconSize(qt.QSize(24, 24))
        self.structuresLayout.addWidget(self.analysisButton, 3, 2)

        # Create and embed the Segment Editor
        self.editorCollapsibleButton = ctk.ctkCollapsibleButton()
        self.editorCollapsibleButton.text = "Edit the structures"
        self.layout.addWidget(self.editorCollapsibleButton)
        self.__createSegmentEditorWidget__()

        # Statistics table
        self.statisticsCollapsibleButton = ctk.ctkCollapsibleButton()
        self.statisticsCollapsibleButton.text = "Body Composition analysis"
        self.layout.addWidget(self.statisticsCollapsibleButton)
        self.statisticsLayout = qt.QVBoxLayout(self.statisticsCollapsibleButton)
        self.statisticsLayout.setContentsMargins(qt.QMargins(0, 0, 0, 0));
        self.statisticsCollapsibleButton.collapsed = False

        # Statistics buttons frame
        self.statsButtonsFrame = qt.QFrame(self.statisticsCollapsibleButton)
        self.statsButtonsFrame.setLayout(qt.QVBoxLayout())
        self.statisticsLayout.addWidget(self.statsButtonsFrame)


        # Start analysis button (duplicated)
        self.btnAnalysis2 = ctk.ctkPushButton()
        self.btnAnalysis2.text = "Start analysis"
        self.btnAnalysis2.toolTip = "Calculate the main statistics for each structure in the volume"
        self.btnAnalysis2.setStyleSheet("font-weight:bold; font-size:14px")
        self.btnAnalysis2.setIcon(qt.QIcon("{0}/search.png".format(self.iconsPath)))
        self.btnAnalysis2.setIconSize(qt.QSize(24, 24))
        self.btnAnalysis2.setFixedWidth(250)
        self.statsButtonsFrame.layout().addWidget(self.btnAnalysis2)

        # Reports widget
        columns = CaseReportsWidget.getColumnKeysNormalizedDictionary(self.storedColumnNames)
        self.reportsWidget = CaseReportsWidget(self.moduleName, columns, parentWidget=self.statsButtonsFrame)
        self.reportsWidget.setup()

        # Statistics table
        self.statsTableFrame = qt.QFrame(self.statisticsCollapsibleButton)
        self.statsTableFrame.setLayout(qt.QVBoxLayout())
        self.statisticsLayout.addWidget(self.statsTableFrame)

        self.tableView = qt.QTableView()
        self.tableView.sortingEnabled = True
        self.tableView.minimumHeight = 550
        # Unsuccessful attempts to autoscale the table
        self.tableView.maximumHeight = 800
        policy = self.tableView.sizePolicy
        policy.setVerticalPolicy(qt.QSizePolicy.Expanding)
        policy.setHorizontalPolicy(qt.QSizePolicy.Expanding)
        policy.setVerticalStretch(0)
        self.tableView.setSizePolicy(policy)
        # Hide the table until we have some volume loaded
        self.tableView.visible = False
        self.statsTableFrame.layout().addWidget(self.tableView)

        #####
        # Case navigator
        if SlicerUtil.isSlicerACILLoaded():
            caseNavigatorAreaCollapsibleButton = ctk.ctkCollapsibleButton()
            caseNavigatorAreaCollapsibleButton.text = "Case navigator"
            # caseNavigatorAreaCollapsibleButton.setLayout(qt.QVBoxLayout())
            self.layout.addWidget(caseNavigatorAreaCollapsibleButton, 0x0020)
            # Add a case list navigator
            from ACIL.ui import CaseNavigatorWidget
            self.caseNavigatorWidget = CaseNavigatorWidget(self.moduleName, caseNavigatorAreaCollapsibleButton)
            self.caseNavigatorWidget.addObservable(self.caseNavigatorWidget.EVENT_LABELMAP_LOADED,
                                                   self.onNavigatorLabelmapLoaded)
            self.caseNavigatorWidget.setup()

        # Add vertical spacer
        self.layout.addStretch(1)

        SlicerUtil.changeLayoutToAxial()

        # Load the correct values for the types combo box
        self.__loadTypesComboBox__(self.logic.getRegionStringCodeItem(self.logic.getAllowedCombinations()[0]))

        # Buttons that need a volume, and what they do
        self.volumeButtonsToolTips = dict((button, button.toolTip) for button in (
            self.btnRefresh2, self.saveLabelmapButton, self.analysisButton, self.btnAnalysis2, self.btnGoToNextStructure,
            self.btnGoToPreviousStructure))

        # Timers to handle all the changes that are done together only once
        self.checkTimer = self.__createTimer__(0, self.__onCheckTimer__)
        self.labelmapTimer = self.__createTimer__(1000, self.updateLabelmap)
        self.importTimer = self.__createTimer__(0, self.__onSceneAdded__)
        self.selectionLostTimer = self.__createTimer__(0, self.__onSelectionLost__)

        # Connections
        # Recall: we are not connecting here typeComboBox because its items will be loaded dynamically in "__loadTypesComboBox__" method
        self.volumeSelector.connect("currentNodeChanged(vtkMRMLNode*)", self.onVolumeSelected)
        self.labelmapSelector.connect("currentNodeChanged(vtkMRMLNode*)", self.onLabelmapSelected)
        self.regionComboBox.connect("currentIndexChanged (int)", self.onCbRegionCurrentIndexChanged)
        self.btnRefresh2.connect("clicked()", self.onBtnSyncLabelmapClicked)
        self.saveLabelmapButton.connect("clicked()", self.onSaveLabelmapClicked)
        self.analysisButton.connect("clicked()", self.onBtnAnalysisClicked)
        self.btnAnalysis2.connect("clicked()", self.onBtnAnalysisClicked)
        self.btnGoToNextStructure.connect("clicked()", self.onBtnNextClicked)
        self.btnGoToPreviousStructure.connect("clicked()", self.onBtnPrevClicked)
        self.reportsWidget.addObservable(self.reportsWidget.EVENT_SAVE_BUTTON_CLICKED, self.onSaveReport)

        self.addObserver(slicer.mrmlScene, slicer.vtkMRMLScene.EndCloseEvent, self.__onSceneClosed__)
        self.addObserver(slicer.mrmlScene, slicer.vtkMRMLScene.StartImportEvent, self.__onStartImport__)
        self.addObserver(slicer.mrmlScene, slicer.vtkMRMLScene.EndImportEvent, self.__onEndImport__)

        self.__linkViews__()
        self.refreshGUI()

    def __createVolumeSelector__(self, nodeType, objectName):
        """Create a combobox to select a volume"""
        selector = slicer.qMRMLNodeComboBox()
        selector.objectName = objectName
        selector.nodeTypes = [nodeType]
        selector.showChildNodeTypes = False
        selector.selectNodeUponCreation = False
        selector.noneEnabled = True
        selector.addEnabled = False
        selector.removeEnabled = False
        selector.renameEnabled = False
        selector.setMRMLScene(slicer.mrmlScene)
        return selector

    def __createTimer__(self, milliseconds, callback):
        """Create a timer that is launched once, "milliseconds" after the last call to start()"""
        timer = qt.QTimer()
        timer.setSingleShot(True)
        timer.setInterval(milliseconds)
        timer.connect("timeout()", callback)
        return timer

    def enter(self):
        """Method that is invoked when we switch to the module in slicer user interface"""
        if self.isActive:
            return
        if self.importTimer.isActive():
            self.__onSceneAdded__()
        self.isActive = True
        self.editor.enter()
        # Listen for new volumes and for changes in the volume that the user is watching
        self.addObserver(slicer.mrmlScene, slicer.vtkMRMLScene.NodeAddedEvent, self.__onNodeAdded__)
        self.addObserver(slicer.mrmlScene, slicer.vtkMRMLScene.EndImportEvent, self.__onViewsModified__)
        for node in slicer.util.getNodesByClass("vtkMRMLSliceCompositeNode"):
            self.addObserver(node, vtk.vtkCommand.ModifiedEvent, self.__onViewsModified__)
        if self.getCurrentSegmentationNode() is not None:
            self.__observeSegmentation__()
            if self.__wasModifiedOutside__():
                self.__onSegmentationModified__(None, None)
            self.__onLabelmapModified__(None, None)
        self.checkVolumes()
        self.__setStructureProperties__()

    def exit(self):
        """Method that is invoked when the user leaves the module"""
        if not self.isActive:
            return
        if self.importTimer.isActive():
            self.__onSceneAdded__()
        self.isActive = False
        self.checkTimer.stop()
        self.removeObserver(slicer.mrmlScene, slicer.vtkMRMLScene.NodeAddedEvent, self.__onNodeAdded__)
        self.removeObserver(slicer.mrmlScene, slicer.vtkMRMLScene.EndImportEvent, self.__onViewsModified__)
        self.removeObservers(self.__onViewsModified__)
        self.editor.exit()
        self.__closeSegmentation__()
        self.__restoreDisplays__()

    def cleanup(self):
        """The module will not be used any more"""
        self.exit()
        for timer in (self.checkTimer, self.labelmapTimer, self.importTimer, self.selectionLostTimer):
            timer.stop()
        self.volumeSelector.disconnect("currentNodeChanged(vtkMRMLNode*)", self.onVolumeSelected)
        self.labelmapSelector.disconnect("currentNodeChanged(vtkMRMLNode*)", self.onLabelmapSelected)
        self.removeObservers()
        self.editor.cleanup()
        self.reportsWidget.cleanup()
        self.reportsWidget = None

    def __restoreDisplays__(self):
        """Restore the contrast that the volumes had before the module modified it"""
        for displayNode, (isAuto, window, level) in self.savedDisplays.items():
            if displayNode.GetScene() is not None:
                displayNode.SetAutoWindowLevel(False)
                displayNode.SetWindowLevel(window, level)
                displayNode.SetAutoWindowLevel(isAuto)
        self.savedDisplays = {}

    def __linkViews__(self):
        """Link all the 2D views by default"""
        for node in slicer.util.getNodesByClass("vtkMRMLSliceCompositeNode"):
            node.SetLinkedControl(True)

    def __createSegmentEditorWidget__(self):
        """Create the Segment Editor with just the tools that we need for the segmentation"""
        self.editor = LabelmapSegmentEditor(self.editorCollapsibleButton, "CIP_BodyComposition", self.EDITOR_EFFECTS)
        # The segments are created when the structure is selected in the comboboxes
        self.editor.widget.setAddRemoveSegmentButtonsVisible(False)
        self.editor.widget.setSwitchToSegmentationsButtonVisible(False)
        self.editor.widget.setSpecifyGeometryButtonVisible(False)
        # The user can paint each structure just in the voxels that have the right intensity
        for item in self.logic.getAllowedCombinations():
            self.editor.setIntensityRange(self.logic.getIntCodeItem(item), self.logic.getEditableRange(item))
        self.editor.addObservable(self.editor.EVENT_LABEL_SELECTED, self.onLabelSelected)

    def __loadColormapNode__(self):
        """ Load the colormap node for the bodycomposition structures and set the value to the self.colorTableNode property
        """
        if self.colorTableNode is not None and self.colorTableNode.GetScene() is not None:
            return
        colorTableNodes = slicer.util.getNodes("CIP_BodyComposition_ColorMap*")

        if len(colorTableNodes) == 0:
            # Load the node from disk
            p = os.path.join(os.path.dirname(os.path.realpath(__file__)), "Resources/CIP_BodyComposition_ColorMap.ctbl")
            self.colorTableNode = slicer.modules.colors.logic().LoadColorFile(p)
        else:
            self.colorTableNode = list(colorTableNodes.values())[0]

    #############################################
    # Volumes
    #############################################
    def getCurrentGrayscaleNode(self):
        """Get the grayscale node that is currently active in the widget"""
        return self.editor.sourceVolume

    def getCurrentSegmentationNode(self):
        """Get the segmentation that is being edited, or None"""
        return self.editor.segmentationNode if self.editor.sourceVolume is not None else None

    def getCurrentLabelMapNode(self):
        """Get the labelmap node that is currently active in the widget. None if nothing has been painted yet in a new labelmap"""
        segmentationNode = self.getCurrentSegmentationNode()
        return segmentationNode.GetNodeReference(self.LABELMAP_REFERENCE_ROLE) if segmentationNode is not None else None

    def checkVolumes(self):
        """Work with the volume that the user is watching. If it does not have a labelmap yet, look for it in the scene"""
        volumeNode = self.__getDisplayedVolume__()
        currentNode = self.getCurrentGrayscaleNode()
        if volumeNode is not None and volumeNode != currentNode:
            self.setCurrentGrayscaleNode(volumeNode)
        elif currentNode is not None and self.getCurrentSegmentationNode() is None:
            # The segmentation was removed when the user left the module, or in another module
            self.setCurrentGrayscaleNode(currentNode)
        elif currentNode is not None and self.getCurrentLabelMapNode() is None and not self.isLabelmapOutdated:
            labelmapNode = self.__findLabelmap__(currentNode)
            if labelmapNode is not None:
                self.setCurrentLabelMapNode(labelmapNode)
        self.refreshGUI()

    def __getDisplayedVolume__(self):
        """Get the volume that the user is watching right now, or None"""
        volumeID = SlicerUtil.getFirstActiveVolumeId()
        node = slicer.mrmlScene.GetNodeByID(volumeID) if volumeID else None
        if node is None or node.GetClassName() != "vtkMRMLScalarVolumeNode" or node.GetImageData() is None:
            return None
        return node

    def __findSegmentation__(self, volumeNode):
        """Get the segmentation of a volume that was created by this module, or None"""
        for node in slicer.util.getNodesByClass("vtkMRMLSegmentationNode"):
            if node.GetAttribute(self.SEGMENTATION_ATTRIBUTE) \
                    and node.GetNodeReference(node.GetReferenceImageGeometryReferenceRole()) == volumeNode:
                return node
        return None

    def __findLabelmap__(self, volumeNode):
        """Get the labelmap of a volume that was loaded from disk, or None. The only link between them is the name of the file, so
        the labelmap is not used if there is any doubt. In that case, the user has to select it"""
        if sum(node.GetName() == volumeNode.GetName() for node in slicer.util.getNodesByClass("vtkMRMLScalarVolumeNode")) > 1:
            return None
        name = volumeNode.GetName() + self.labelmapNodeNameExtension
        nodes = [node for node in slicer.util.getNodesByClass("vtkMRMLLabelMapVolumeNode") if node.GetName() == name]
        if len(nodes) != 1 or LabelmapSegmentEditor.checkLabelmapGeometry(volumeNode, nodes[0]) \
                or self.logic.checkLabelmapValues(nodes[0]):
            return None
        return nodes[0]

    def setCurrentGrayscaleNode(self, node):
        """Work with a volume, using its labelmap if there is any. The current labelmap is updated before.
        :param node: vtkMRMLScalarVolumeNode or None"""
        self.__closeSegmentation__()
        self.__loadColormapNode__()  # Recreate color map node when necessary (for example if the user closed the scene)
        self.editor.setColorNode(self.colorTableNode)
        self.editor.setSourceVolume(node)
        if node is None:
            self.editor.widget.setSegmentationNode(None)
            self.__clearResults__()
        else:
            segmentationNode = self.__findSegmentation__(node)
            if segmentationNode is None:
                self.setCurrentLabelMapNode(self.__findLabelmap__(node))
            else:
                self.editor.editSegmentation(segmentationNode)
                wasModified = self.__wasModifiedOutside__()
                self.__initSegmentation__()
                if wasModified:
                    self.__onSegmentationModified__(None, None)
                self.__onLabelmapModified__(None, None)
            self.editor.segmentationNode.GetDisplayNode().SetVisibility(True)
            if self.__getDisplayedVolume__() != node:
                SlicerUtil.displayBackgroundVolume(node.GetID())
            slicer.app.applicationLogic().FitSliceToAll()
        self.refreshGUI()

    def setCurrentLabelMapNode(self, node):
        """Edit the structures of a labelmap in the current volume. The current labelmap is updated before.
        :param node: vtkMRMLLabelMapVolumeNode, or None to start a new one
        :return: False if the labelmap is not valid or does not have the same geometry as the volume. Then nothing is modified"""
        self.updateLabelmap()
        try:
            self.__loadLabelmap__(node)
        except ValueError as ex:
            slicer.util.errorDisplay(str(ex), windowTitle="Labelmap not valid")
            self.refreshGUI()
            return False
        if node is not None:
            # The segmentation is displayed instead of the labelmap
            for compositeNode in slicer.util.getNodesByClass("vtkMRMLSliceCompositeNode"):
                if compositeNode.GetLabelVolumeID() == node.GetID():
                    compositeNode.SetLabelVolumeID(None)
        self.refreshGUI()
        return True

    def __loadLabelmap__(self, node):
        """Replace the structures in the editor with the ones of a labelmap. If it is not valid, a ValueError is raised and nothing is
        modified
        :param node: vtkMRMLLabelMapVolumeNode or None"""
        # Check it before the editor removes the current structures
        message = self.logic.checkLabelmapValues(node) if node is not None else ""
        if message:
            raise ValueError(message)
        self.editor.loadLabelmap(node, self.getCurrentSegmentationNode())
        self.editor.segmentationNode.SetNodeReferenceID(self.LABELMAP_REFERENCE_ROLE, node.GetID() if node is not None else None)
        self.__saveLabelmapState__()
        self.__initSegmentation__()

    def __initSegmentation__(self):
        """There is a new segmentation in the editor"""
        self.__clearResults__()
        segmentationNode = self.editor.segmentationNode
        segmentationNode.SetAttribute(self.SEGMENTATION_ATTRIBUTE, "1")
        self.isLabelmapOutdated = False
        self.labelMapSlices = {}
        self.__observeSegmentation__()
        self.__setStructureProperties__()

    def __observeSegmentation__(self):
        """Detect the changes in the current segmentation and its labelmap"""
        self.removeObservers(self.__onSegmentationModified__)
        for event in (slicer.vtkSegmentation.SourceRepresentationModified, slicer.vtkSegmentation.SegmentRemoved):
            self.addObserver(self.editor.segmentationNode.GetSegmentation(), event, self.__onSegmentationModified__)
        self.__observeLabelmap__()

    def __observeLabelmap__(self):
        """Detect the changes that are made in the labelmap out of this panel (a script, another module...)"""
        self.removeObservers(self.__onLabelmapModified__)
        labelmapNode = self.getCurrentLabelMapNode()
        if labelmapNode is not None:
            # slicer.util.arrayFromVolumeModified only invokes ModifiedEvent
            for event in (slicer.vtkMRMLVolumeNode.ImageDataModifiedEvent, vtk.vtkCommand.ModifiedEvent):
                self.addObserver(labelmapNode, event, self.__onLabelmapModified__)

    @staticmethod
    def __getSegmentationState__(segmentationNode):
        """Value that is different when the segments are modified, added or removed"""
        segmentation = segmentationNode.GetSegmentation()
        images = [(segmentID, segmentation.GetSegment(segmentID).GetRepresentation(
            slicer.vtkSegmentationConverter.GetSegmentationBinaryLabelmapRepresentationName())) for segmentID in segmentation.GetSegmentIDs()]
        return [(segmentID, image.GetMTime() if image is not None else None) for segmentID, image in images]

    @staticmethod
    def __getLabelmapState__(labelmapNode):
        """Value that is different when the voxels of the labelmap are modified"""
        image = labelmapNode.GetImageData()
        return labelmapNode.GetID(), image.GetMTime() if image is not None else None

    def __saveLabelmapState__(self):
        """The labelmap and the segmentation have the same contents now"""
        segmentationID, labelmapNode = self.editor.segmentationNode.GetID(), self.getCurrentLabelMapNode()
        if labelmapNode is None:
            self.labelmapStates.pop(segmentationID, None)
        else:
            self.labelmapStates[segmentationID] = self.__getLabelmapState__(labelmapNode)

    def __checkLabelmapModifiedOutside__(self):
        """If the labelmap was modified out of this panel, continue with its new contents. It is never overwritten if that is not possible,
        or if there are also changes in the panel. In that case the structures of the panel will be saved in another labelmap"""
        segmentationNode, labelmapNode = self.getCurrentSegmentationNode(), self.getCurrentLabelMapNode()
        state = self.labelmapStates.get(segmentationNode.GetID())
        if state is None or (labelmapNode is not None and state == self.__getLabelmapState__(labelmapNode)):
            return
        self.__clearResults__()
        if labelmapNode is None:
            # The labelmap was removed from the scene
            del self.labelmapStates[segmentationNode.GetID()]
            self.isLabelmapOutdated = True
            return
        reason = "There are also changes in the panel."
        if not self.isLabelmapOutdated:
            try:
                self.__loadLabelmap__(labelmapNode)
                slicer.util.showStatusMessage("The labelmap {} was modified, and it was loaded again".format(labelmapNode.GetName()), 5000)
                return
            except ValueError as ex:
                reason = str(ex)
        segmentationNode.SetNodeReferenceID(self.LABELMAP_REFERENCE_ROLE, None)
        del self.labelmapStates[segmentationNode.GetID()]
        self.isLabelmapOutdated = True
        self.refreshGUI()
        slicer.util.warningDisplay(
            "The labelmap {0} was modified out of this panel. {1}\nThe labelmap {0} will be kept as it is, and the structures of the panel "
            "will be stored in another labelmap".format(labelmapNode.GetName(), reason), windowTitle="Labelmap modified")

    def __wasModifiedOutside__(self):
        """True if the current segmentation could have been modified in another module since it was closed"""
        segmentationNode = self.editor.segmentationNode
        return self.closedStates.get(segmentationNode.GetID()) != self.__getSegmentationState__(segmentationNode)

    def __closeSegmentation__(self):
        """Finish the edition of the current segmentation"""
        self.updateLabelmap()
        self.labelmapTimer.stop()
        self.removeObservers(self.__onSegmentationModified__)
        self.removeObservers(self.__onLabelmapModified__)
        segmentationNode = self.getCurrentSegmentationNode()
        if segmentationNode is not None:
            if self.getCurrentLabelMapNode() is None and not self.isLabelmapOutdated:
                # Nothing was painted
                self.editor.widget.setSegmentationNode(None)
                slicer.mrmlScene.RemoveNode(segmentationNode)
                return
            if self.isActive:
                # The user is going to work with another volume
                segmentationNode.GetDisplayNode().SetVisibility(False)
            if not self.isLabelmapOutdated:
                self.closedStates[segmentationNode.GetID()] = self.__getSegmentationState__(segmentationNode)
            else:
                self.closedStates.pop(segmentationNode.GetID(), None)

    def updateLabelmap(self):
        """Copy the segmentation to the labelmap if it was modified, or if the volume was moved. If the labelmap was modified out of
        this panel, it is loaded in the editor before
        :return: labelmap node (None if nothing has been painted, or if it could not be updated. In that case the user has already
        been informed, and isLabelmapOutdated is True)"""
        self.labelmapTimer.stop()
        segmentationNode = self.getCurrentSegmentationNode()
        if segmentationNode is None:
            return None
        self.__checkLabelmapModifiedOutside__()
        labelmapNode = self.getCurrentLabelMapNode()
        if self.isLabelmapOutdated or (labelmapNode is not None and not self.editor.hasVolumeGeometry(labelmapNode)):
            self.isExporting = True
            try:
                exportedNode = self.editor.exportLabelmap(labelmapNode)
            except ValueError as ex:
                # Segments that were added in another module, or a volume that was modified. The previous labelmap must not be used
                self.isLabelmapOutdated = True
                self.__clearResults__()
                slicer.util.errorDisplay("The labelmap was not updated. {}".format(ex), windowTitle="Labelmap not updated")
                return None
            finally:
                self.isExporting = False
            self.isLabelmapOutdated = False
            self.labelMapSlices = {}
            if labelmapNode is None:
                labelmapNode = exportedNode
                labelmapNode.SetName(slicer.mrmlScene.GenerateUniqueName(
                    self.getCurrentGrayscaleNode().GetName() + self.labelmapNodeNameExtension))
                segmentationNode.SetNodeReferenceID(self.LABELMAP_REFERENCE_ROLE, labelmapNode.GetID())
                self.__observeLabelmap__()
                self.refreshGUI()
            self.__saveLabelmapState__()
        return labelmapNode

    #############################################
    # Structures
    #############################################

    def __loadTypesComboBox__(self, regionCode):
        """Load the combobox with allowed types for a selected region"""
        self.typeComboBox.disconnect("currentIndexChanged (int)", self.onCbTypeCurrentIndexChanged)
        self.typeComboBox.clear()
        index = 0
        combinations = [combination for combination in self.logic.getAllowedCombinations() if self.logic.getRegionStringCodeItem(combination) == regionCode]
        # Sort elements by name
        combinations = sorted(combinations, key=lambda c:c[2])
        # print "Commbinations for code {}:".format(regionCode)
        # print combinations
        for ctype in combinations:
            self.typeComboBox.addItem(self.logic.getTypeStringDescriptionItem(ctype))  # Add label description
            self.typeComboBox.setItemData(index, self.logic.getTypeStringCodeItem(ctype))  # Add string code
            index += 1

        # Set the same position that we had previously (right-left regions case very common)
        if self.previouslySelectedTypeIndex >= len(combinations):
            self.typeComboBox.currentIndex = 0
            self.previouslySelectedTypeIndex = 0
        else:
            self.typeComboBox.currentIndex = self.previouslySelectedTypeIndex

        self.typeComboBox.connect("currentIndexChanged (int)", self.onCbTypeCurrentIndexChanged)

    def getCurrentStructure(self):
        """Region and type that are selected in the comboboxes"""
        return self.regionComboBox.itemData(self.regionComboBox.currentIndex), self.typeComboBox.itemData(self.typeComboBox.currentIndex)

    def __setStructureProperties__(self):
        """Select the segment, the tool and the contrast window for the selected combination Region-Type"""
        volumeNode = self.getCurrentGrayscaleNode()
        if not self.isActive or self.updatingGUI or volumeNode is None or self.getCurrentSegmentationNode() is None:
            return
        region, ctype = self.getCurrentStructure()
        label = self.logic.getIntCodeItem(self.logic.getItem(region, ctype))

        self.updatingGUI = True
        try:
            if label == 0:
                # Undefined structure. There is nothing to paint
                self.editor.setActiveEffect(None)
                self.editor.widget.setCurrentSegmentID("")
            else:
                # The range of intensities that can be painted is set by the editor
                self.editor.selectLabel(label)
                self.__selectDefaultTool__(region, ctype)
        finally:
            self.updatingGUI = False

        # Set the window level
        crange = self.logic.getWindowRange(region, ctype)
        displayNode = volumeNode.GetDisplayNode()
        if displayNode is not None:
            if displayNode not in self.savedDisplays:
                self.savedDisplays[displayNode] = (displayNode.GetAutoWindowLevel(), displayNode.GetWindow(), displayNode.GetLevel())
            if not crange:
                # Invalid value. Set auto levels
                displayNode.AutoWindowLevelOn()
            else:
                # Set window
                displayNode.AutoWindowLevelOff()
                displayNode.SetWindowLevel(crange[0], crange[1])

    def __selectDefaultTool__(self, region, ctype):
        """Select the right effect/radius in the editor"""
        # Radius of the brush in mm
        effect = self.editor.widget.effectByName("Paint")
        effect.setCommonParameter("BrushDiameterIsRelative", 0)
        effect.setCommonParameter("BrushAbsoluteDiameter", 2 * self.logic.getDefaultRadius(region, ctype))
        if self.logic.getDefaultTool(region, ctype) == "RectangleEffect":
            # Fill a rectangle in the current slice (by default, the scissors erase a free form in all the slices)
            effect = self.editor.widget.effectByName("Scissors")
            effect.setParameter("Operation", "FillInside")
            effect.setParameter("Shape", "Rectangle")
            effect.setParameter("SliceCutMode", "Symmetric")
            effect.setParameter("SliceCutDepthMm", 0)
            self.editor.setActiveEffect("Scissors")
        else:
            self.editor.setActiveEffect("Paint")

    def refreshGUI(self):
        """Enable/disable or show/hide GUI components depending on the state of the module"""
        volumeNode = self.getCurrentGrayscaleNode()
        self.updatingGUI = True
        try:
            self.volumeSelector.setCurrentNode(volumeNode)
            self.labelmapSelector.setCurrentNode(self.getCurrentLabelMapNode())
        finally:
            self.updatingGUI = False
        hasVolume = volumeNode is not None
        self.labelmapSelector.enabled = self.regionComboBox.enabled = self.typeComboBox.enabled = self.editorCollapsibleButton.enabled = hasVolume
        for button, toolTip in self.volumeButtonsToolTips.items():
            button.enabled = hasVolume
            button.toolTip = toolTip if hasVolume else "Select a CT volume first"
        self.__refreshResults__()

    def __refreshResults__(self):
        """Display the results if there are any"""
        hasResults = self.lastAnalysisResults is not None
        self.tableView.visible = hasResults
        self.reportsWidget.enableSaveButton(hasResults)
        self.reportsWidget.saveButton.toolTip = "Save the current table" if hasResults else "There are no results. Start the analysis first"

    def __clearResults__(self):
        """Forget the results. They do not belong to the current volume, or the structures were modified after the analysis"""
        if self.lastAnalysisResults is not None:
            self.lastAnalysisResults = None
            self.__refreshResults__()

    def __sliceChecking__(self, labelMapNode):
        """Get the slices that contain each label in a labelmap, as a dictionary of [labelCode:array of slices]"""
        volumeID = labelMapNode.GetID()
        if volumeID not in self.labelMapSlices:
            self.labelMapSlices[volumeID] = self.logic.getLabelmapSlices(labelMapNode)
        return self.labelMapSlices[volumeID]

    def populateStatisticsTable(self):
        volumeNode = self.getCurrentGrayscaleNode()
        if self.getCurrentSegmentationNode() is None:
            slicer.util.warningDisplay("Please select a CT volume first", windowTitle="No volume")
            return
        labelmapNode = self.updateLabelmap()
        if labelmapNode is None:
            if not self.isLabelmapOutdated:
                slicer.util.warningDisplay("There are not any structures painted in the volume", windowTitle="No structures")
            return

        # initialize Bar
        self.progressBar = qt.QProgressDialog(slicer.util.mainWindow())
        self.progressBar.minimumDuration = 0
        self.progressBar.setValue(0)
        self.progressBar.setMaximum(len(self.logic.getAllowedCombinations()) - 1)
        self.progressBar.labelText = "Starting analysis of BodyComposition structures."
        self.progressBar.show()

        self.lastAnalysisResults = None
        self.statisticsTableModel = qt.QStandardItemModel()
        self.tableView.setModel(self.statisticsTableModel)
        self.tableView.verticalHeader().visible = False
        # IMPORTANT: We need this list because otherwise the items seem to be removed from memory!
        self.items = []

        try:
            # Perform the analysis (the result will be a list of StatsWrapper objects
            self.lastAnalysisResults = self.logic.calculateStatistics(volumeNode, labelmapNode,
                                                                      labelmapSlices=self.logic.getLabelmapSlices(labelmapNode),
                                                                      callbackStepFunction=self.updateProgressBar)

            # Load rows
            row = 0
            for labelStat in self.lastAnalysisResults:
                descr = labelStat.LabelDescription
                if labelStat.AdditionalDescription:
                    descr = "{0}. {1}".format(descr, labelStat.AdditionalDescription)
                tooltip = "{0}: {1}".format(labelStat.LabelCode, descr)

                # Label Color
                col = 0

                color = qt.QColor()
                color.setRgb(labelStat.LabelRGBColor[0], labelStat.LabelRGBColor[1], labelStat.LabelRGBColor[2])
                item = qt.QStandardItem()
                item.setData(color, qt.Qt.DecorationRole)
                item.setEditable(False)
                item.setToolTip(tooltip)
                self.statisticsTableModel.setItem(row, col, item)
                self.items.append(item)

                # Label name
                col = 1
                item = qt.QStandardItem()
                item.setData(str(labelStat.LabelDescription), qt.Qt.DisplayRole)
                item.setEditable(False)
                item.setToolTip(tooltip)
                self.statisticsTableModel.setItem(row, col, item)
                self.items.append(item)

                # Count
                col = 2
                item = qt.QStandardItem()
                item.setData(float(labelStat.Count), qt.Qt.DisplayRole)
                item.setEditable(False)
                self.statisticsTableModel.setItem(row, col, item)
                self.items.append(item)

                # Area
                col = 3
                item = qt.QStandardItem()
                item.setData(float(labelStat.AreaMm2), qt.Qt.DisplayRole)
                item.setEditable(False)
                self.statisticsTableModel.setItem(row, col, item)
                self.items.append(item)

                # Min
                col = 4
                item = qt.QStandardItem()
                item.setData(float(labelStat.Min), qt.Qt.DisplayRole)
                item.setEditable(False)
                self.statisticsTableModel.setItem(row, col, item)
                self.items.append(item)

                # Max
                col = 5
                item = qt.QStandardItem()
                item.setData(float(labelStat.Max), qt.Qt.DisplayRole)
                item.setEditable(False)
                self.statisticsTableModel.setItem(row, col, item)
                self.items.append(item)

                # Mean
                col = 6
                item = qt.QStandardItem()
                item.setData(float(labelStat.Mean), qt.Qt.DisplayRole)
                item.setEditable(False)
                self.statisticsTableModel.setItem(row, col, item)
                self.items.append(item)

                # Standar Deviation
                col = 7
                item = qt.QStandardItem()
                item.setData(float(labelStat.StdDev), qt.Qt.DisplayRole)
                item.setEditable(False)
                self.statisticsTableModel.setItem(row, col, item)
                self.items.append(item)

                # Median
                col = 8
                item = qt.QStandardItem()
                item.setData(float(labelStat.Median), qt.Qt.DisplayRole)
                item.setEditable(False)
                self.statisticsTableModel.setItem(row, col, item)
                self.items.append(item)

                # Num.Slices
                col = 9
                item = qt.QStandardItem()
                item.setData(float(labelStat.NumSlices), qt.Qt.DisplayRole)
                item.setEditable(False)
                self.statisticsTableModel.setItem(row, col, item)
                self.items.append(item)

                row += 1

            # Set headers and colums data
            # IMPORTANT: for some reason, this does not work if we do it before adding the items
            col = 0
            self.statisticsTableModel.setHeaderData(col, 1, " ")
            self.tableView.setColumnWidth(col, 30)

            col = 1
            self.statisticsTableModel.setHeaderData(col, 1, "Label")
            self.tableView.setColumnWidth(col, 125)

            col = 2
            self.statisticsTableModel.setHeaderData(col, 1, "Count")
            self.tableView.setColumnWidth(col, 50)

            col = 3
            self.statisticsTableModel.setHeaderData(col, 1, "Area (mm2)")
            self.tableView.setColumnWidth(col, 75)

            col = 4
            self.statisticsTableModel.setHeaderData(col, 1, "Min")
            self.tableView.setColumnWidth(col, 45)

            col = 5
            self.statisticsTableModel.setHeaderData(col, 1, "Max")
            self.tableView.setColumnWidth(col, 45)

            col = 6
            self.statisticsTableModel.setHeaderData(col, 1, "Mean")
            self.tableView.setColumnWidth(col, 65)

            col = 7
            self.statisticsTableModel.setHeaderData(col, 1, "Std.Dev.")
            self.tableView.setColumnWidth(col, 65)

            col = 8
            self.statisticsTableModel.setHeaderData(col, 1, "Median")
            self.tableView.setColumnWidth(col, 60)

            col = 9
            self.statisticsTableModel.setHeaderData(col, 1, "# Slices")
            self.tableView.setColumnWidth(col, 50)

            # Expand the panel and collapse the rest of the widget ones
            self.statisticsCollapsibleButton.collapsed = False
            self.structuresCollapsibleButton.collapsed = True
        except StopIteration:
            logging.info("The analysis was interrupted by the user")
        finally:
            self.progressBar.close()
            self.progressBar.deleteLater()
            self.progressBar = None
            self.__refreshResults__()

    def updateProgressBar(self, text):
        if self.progressBar.wasCanceled:
            raise StopIteration("Progress cancelled")

        v = self.progressBar.value
        if (v < self.progressBar.maximum):
            v += 1
            self.progressBar.setValue(v)
            self.progressBar.labelText = text
            slicer.app.processEvents()


    def getCurrentSlicesForCurrentLabel(self, labelmapNode):
        """Get an array with the list of slices where the current label is present in the labelmap.
        If the label is not present (or there is none selected), get the slices with any label (None if the labelmap is empty)"""
        slices = self.__sliceChecking__(labelmapNode)
        if len(slices) == 0:
            return None
        labelCode = self.logic.getIntCodeItem(self.logic.getItem(*self.getCurrentStructure()))
        if labelCode in slices:
            return slices[labelCode]
        return np.unique(np.concatenate(list(slices.values())))

    def jumpSlice(self, backwards=False):
        """Jump to the next slice for the selected label, being the origin the current visible slice in Red node.
        If backwards==True, we will go to the previous slice.
        The navigation is continuous, so if we get to the beginning/end, we we will start in the other side"""
        labelmapNode = self.updateLabelmap()
        if self.isLabelmapOutdated:
            return
        slices = self.getCurrentSlicesForCurrentLabel(labelmapNode) if labelmapNode is not None else None
        if slices is None:
            slicer.util.warningDisplay("There are not any structures painted in the volume", windowTitle="No structures")
            return

        # Get the current slice number (we will assume we are in Red Node)
        sliceNode = slicer.app.layoutManager().sliceWidget('Red').mrmlSliceNode()
        # Position of the center of each slice in the views. The image can be tilted or have a transform
        ijkToRAS = vtk.vtkMatrix4x4()
        labelmapNode.GetIJKToRASMatrix(ijkToRAS)
        transform = vtk.vtkGeneralTransform()
        slicer.vtkMRMLTransformNode.GetTransformBetweenNodes(labelmapNode.GetParentTransformNode(), None, transform)
        dimensions = labelmapNode.GetImageData().GetDimensions()

        def getPosition(k):
            point = ijkToRAS.MultiplyPoint([(dimensions[0] - 1) / 2.0, (dimensions[1] - 1) / 2.0, float(k), 1])
            return np.array(transform.TransformPoint(point[:3]))

        # Distance between slices
        lastSlice = max(dimensions[2] - 1, 1)
        direction = (getPosition(lastSlice) - getPosition(0)) / lastSlice
        if np.argmax(np.abs(direction)) != 2:
            slicer.util.warningDisplay("The navigation is only possible when the slices of the CT are axial",
                                       windowTitle="The slices are not axial")
            return
        distance = direction[2]
        # Position of each slice relative to the current one, in slices
        offset = sliceNode.GetSliceOffset()
        relativePositions = dict((k, (getPosition(k)[2] - offset) / distance) for k in slices)

        # Tolerance (in slices) for the numeric errors in the position
        tolerance = 0.1
        if backwards:
            # Get the previous slice, or the last one (continuous navigation)
            candidates = [k for k in slices if relativePositions[k] < -tolerance]
            nextSlice = max(candidates if candidates else slices)
        else:
            # Get the next slice, or the first one (continuous navigation)
            candidates = [k for k in slices if relativePositions[k] > tolerance]
            nextSlice = min(candidates if candidates else slices)
        sliceNode.SetSliceOffset(getPosition(nextSlice)[2])

    #############################################
    # SIGNALS
    #############################################
    @vtk.calldata_type(vtk.VTK_OBJECT)
    def __onNodeAdded__(self, caller, event, callData):
        """Node added to the Slicer scene"""
        if isinstance(callData, slicer.vtkMRMLScalarVolumeNode):
            # The volume may not be complete yet
            self.checkTimer.start()

    def __onViewsModified__(self, caller, event):
        """The user could be watching another volume"""
        if not self.updatingGUI:
            self.checkTimer.start()

    def __onCheckTimer__(self):
        # When a scene is being added, it will be called again at the end
        if self.isActive and not slicer.mrmlScene.IsBatchProcessing() and not self.isSceneBeingAdded:
            self.checkVolumes()

    def __onStartImport__(self, caller, event):
        """A scene is going to be added to the current one"""
        self.isSceneBeingAdded = True
        self.segmentationBeforeImport = self.getCurrentSegmentationNode()

    def __onEndImport__(self, caller, event):
        """The scene was added, but the selectors and the editor may be updating their lists of nodes. Continue when they finish"""
        self.importTimer.start()

    def __onSceneAdded__(self):
        """A scene was added to the current one. The selectors and the editor lose their nodes, so continue with the same ones"""
        if slicer.mrmlScene.IsImporting():
            # It will be called again
            return
        self.importTimer.stop()
        self.isSceneBeingAdded = False
        segmentationNode, self.segmentationBeforeImport = self.segmentationBeforeImport, None
        volumeNode = self.getCurrentGrayscaleNode()
        if volumeNode is not None:
            if segmentationNode is not None and segmentationNode.GetScene() is not None and self.editor.segmentationNode != segmentationNode:
                self.editor.editSegmentation(segmentationNode)
                self.__setStructureProperties__()
            if self.isActive and SlicerUtil.getFirstActiveVolumeId() is None:
                # The views lose the volume too
                SlicerUtil.displayBackgroundVolume(volumeNode.GetID())
        if self.isActive:
            self.checkVolumes()
        else:
            self.refreshGUI()

    def __onSegmentationModified__(self, caller, event):
        """The user painted something. The labelmap will be updated when there are no more changes during a while"""
        self.__clearResults__()
        self.isLabelmapOutdated = True
        self.labelmapTimer.start()

    def __onLabelmapModified__(self, caller, event):
        """The labelmap could have been modified out of this panel. The results are not valid, and the labelmap will be loaded again when
        there are no more changes during a while"""
        labelmapNode = self.getCurrentLabelMapNode()
        if self.isExporting or labelmapNode is None or slicer.mrmlScene.IsClosing():
            return
        if self.labelmapStates.get(self.editor.segmentationNode.GetID()) not in (None, self.__getLabelmapState__(labelmapNode)):
            self.__clearResults__()
            self.labelmapTimer.start()

    def onVolumeSelected(self, node):
        """Event when a CT volume is selected"""
        if self.updatingGUI or self.isSceneBeingAdded or slicer.mrmlScene.IsClosing():
            return
        if node is None:
            # The selector may be updating its list of nodes. Slicer crashes if a node is removed before it finishes, so do it later
            self.selectionLostTimer.start()
        else:
            self.setCurrentGrayscaleNode(node)

    def __onSelectionLost__(self):
        """There was not any CT volume selected"""
        if self.volumeSelector.currentNode() is None and not self.isSceneBeingAdded:
            self.setCurrentGrayscaleNode(None)

    def onLabelmapSelected(self, node):
        """Event when a labelmap is selected"""
        if not self.updatingGUI and not self.isSceneBeingAdded and not slicer.mrmlScene.IsClosing() \
                and self.getCurrentSegmentationNode() is not None \
                and node != self.getCurrentLabelMapNode():
            self.setCurrentLabelMapNode(node)

    def onLabelSelected(self, label):
        """Event when a segment is selected in the editor. Select the same structure in the comboboxes"""
        if self.updatingGUI or label is None:
            return
        for item in self.logic.getAllowedCombinations():
            if self.logic.getIntCodeItem(item) == label:
                region = self.logic.getRegionStringCodeItem(item)
                self.updatingGUI = True
                try:
                    self.regionComboBox.currentIndex = self.regionComboBox.findData(region)
                    self.typeComboBox.currentIndex = self.typeComboBox.findData(self.logic.getTypeStringCodeItem(item))
                finally:
                    self.updatingGUI = False
                self.__setStructureProperties__()
                return

    def onCbRegionCurrentIndexChanged(self, index):
        """Event when Region combobox is changed"""
        # Load just the allowed types
        self.__loadTypesComboBox__(self.regionComboBox.itemData(index))
        self.__setStructureProperties__()

    def onCbTypeCurrentIndexChanged(self, index):
        """Event when Type combobox is changed"""
        self.previouslySelectedTypeIndex = index
        self.__setStructureProperties__()

    def onBtnPrevClicked(self):
        self.jumpSlice(backwards=True)

    def onBtnNextClicked(self):
        self.jumpSlice(backwards=False)

    def onBtnSyncLabelmapClicked(self):
        if self.updateLabelmap() is None and not self.isLabelmapOutdated:
            slicer.util.warningDisplay("There are not any structures painted in the volume", windowTitle="No structures")

    def onSaveLabelmapClicked(self):
        labelmapNode = self.updateLabelmap()
        if labelmapNode is not None \
            and qt.QMessageBox.question(slicer.util.mainWindow(), "Upload volume?",
                    "Are you sure you want to save the changes for the volume '{0}'?".format(labelmapNode.GetName()),
                    qt.QMessageBox.Yes|qt.QMessageBox.No) == qt.QMessageBox.Yes:
            try:
                lmPath = os.path.join(self.caseNavigatorWidget.localStoragePath, labelmapNode.GetName() + ".nrrd")
                self.caseNavigatorWidget.uploadVolume(labelmapNode, callbackFunction=self.__uploadLabelmapCallback__,
                                    waitForCompletion=True, localPath=lmPath)
            except:
                Util.print_last_exception()
                self.__uploadLabelmapCallback__(Util.ERROR)

    def __uploadLabelmapCallback__(self, result):
        if result == Util.OK:
            SlicerUtil.logDevelop("Upload labemap callback: {0}".format(result), includePythonConsole=False)
            qt.QMessageBox.information(slicer.util.mainWindow(), "Labelmap saved", "Labelmap saved succesfully")
        else:
            qt.QMessageBox.warning(slicer.util.mainWindow(), "Labelmap NOT saved",
                                       "There was an error while saving the labelmap in the remote server")

    def onBtnAnalysisClicked(self):
        self.populateStatisticsTable()
    def onNavigatorLabelmapLoaded(self, labelmapNode, split1, slit2):
        """ Event triggered when a new labelmap is loaded in the navigator
        :param labelmapNode:
        :param split1:
        :param slit2:
        :return:
        """
        self.checkVolumes()
        if labelmapNode is not None and self.getCurrentSegmentationNode() is not None:
            self.setCurrentLabelMapNode(labelmapNode)

    def onSaveReport(self):
        """ Save the current values in a persistent csv file
        :return:
        """
        volumeNode = self.getCurrentGrayscaleNode()
        if self.lastAnalysisResults is None or volumeNode is None:
            slicer.util.warningDisplay("No statistics calculated", windowTitle="Data not existing")
            return

        caseName = volumeNode.GetName()
        date = time.strftime("%Y/%m/%d %H:%M:%S")
        # If there is an error, the widget displays it and nothing is saved
        self.reportsWidget.insertRows([dict(
            date=date,
            caseId=caseName,
            regionType=stat.LabelCode,
            label=stat.LabelDescription,
            count=stat.Count,
            area=stat.AreaMm2,
            min=stat.Min,
            max=stat.Max,
            mean=stat.Mean,
            std=stat.StdDev,
            median=stat.Median,
            numSlices=stat.NumSlices
        ) for stat in self.lastAnalysisResults])
        slicer.util.infoDisplay("The data were saved successfully", windowTitle="Data saved")

    def __onSceneClosed__(self, caller, event):
        """ Scene closed. Reset currently loaded volumes """
        self.labelmapTimer.stop()
        self.removeObservers(self.__onSegmentationModified__)
        self.removeObservers(self.__onLabelmapModified__)
        self.editor.setSourceVolume(None)
        self.isLabelmapOutdated = False
        self.labelMapSlices = {}
        self.lastAnalysisResults = None
        self.savedDisplays = {}
        self.closedStates = {}
        self.labelmapStates = {}
        # Reset the region/type comboboxes to be adjusted properly with the next volume
        self.regionComboBox.currentIndex = 0
        self.refreshGUI()


#
# CIP_BodyCompositionLogic
# This class makes all the operations not related with the user interface (download and handle volumes, etc.)
#
class CIP_BodyCompositionLogic(ScriptedLoadableModuleLogic):
    def __init__(self):
        """Constructor. """
        ScriptedLoadableModuleLogic.__init__(self)
        self.params = BodyCompositionParameters()

    def settingGetOrSetDefault(self, settingName, settingDefaultValue):
        """Try to find the value of a setting and, if it does not exist, set ot to the defaultValue"""
        setting = slicer.app.settings().value(settingName)
        if setting != None:
            return setting  # The setting was already initialized

        slicer.app.settings().setValue(settingName, settingDefaultValue)
        return settingDefaultValue

    def checkLabelmapValues(self, labelmapNode):
        """Check if a labelmap contains labels (ex: it is not a CT that was loaded as a labelmap)
        :return: text with the error (empty if the labelmap is valid)"""
        if labelmapNode.GetImageData() is None:
            return ""
        array = slicer.util.arrayFromVolume(labelmapNode)
        if array.min() < 0 or (np.issubdtype(array.dtype, np.floating) and np.any(array != np.floor(array))):
            return "The volume {} is not a labelmap, because it has values that are negative or not integer".format(labelmapNode.GetName())
        return ""

    def getLabelmapSlices(self, labelmapNode):
        """For each label map, get the slices where it appears. Store the result in labelmapSlices object
        (it will be used later for statistics)"""
        numpyArray = slicer.util.array(labelmapNode.GetID())
        self.labelmapSlices = Util.get_labelmap_slices(numpyArray)
        return self.labelmapSlices

    def calculateStatistics(self, grayscaleNode, labelNode, labelmapSlices=None, callbackStepFunction=None):
        # Get the numpy arrays of both nodes. We do not use Slicer function beacuse we will need the imageData node to apply preprocessing vtk filters
        intensityImageData = grayscaleNode.GetImageData()
        shape = list(intensityImageData.GetDimensions())
        shape.reverse()
        intensityScalars = intensityImageData.GetPointData().GetScalars()
        intensityArray = vtk.util.numpy_support.vtk_to_numpy(intensityScalars).reshape(shape)

        self.labelmapImageData = labelNode.GetImageData()
        labelMapArray = vtk.util.numpy_support.vtk_to_numpy(self.labelmapImageData.GetPointData().GetScalars()).reshape(
            shape)

        if labelmapSlices:
            self.labelmapSlices = labelmapSlices
        else:
            self.getLabelmapSlices(labelNode)

        # List where we will store all the "StatsWrapper" result objects
        self.stats = []

        # Get the spacial resolution to calculate areas
        spacing = grayscaleNode.GetSpacing()

        for item in (x for x in self.params.allowedCombinationsParameters if self.getIntCodeItem(x) != 0):
            # Description of the label
            labelCode = self.getIntCodeItem(item)
            label = self.getFullStringDescriptionItem(item)

            if callbackStepFunction:
                callbackStepFunction("Calculating {0}...".format(label))

                # Use just the slices that contain data
            if labelCode in self.labelmapSlices:
                trimmedIntensityArray = intensityArray[self.labelmapSlices[labelCode], :, :]
                trimmedLabelmapArray = labelMapArray[self.labelmapSlices[labelCode], :, :]
                stat = self.performAnalysisForItem(labelCode, trimmedIntensityArray, trimmedLabelmapArray, spacing[0],
                                                   spacing[1])
                stat.NumSlices = len(self.labelmapSlices[labelCode])
            else:
                # The label is not present in the label map. Return empty stats object
                stat = StatsWrapper()

            stat.LabelCode = labelCode

            stat.LabelDescription = label
            labelColor = (self.getRedItem(item) * 255, self.getGreenItem(item) * 255, self.getBlueItem(item) * 255)
            stat.LabelRGBColor = labelColor

            self.stats.append(stat)

            preprocessingCode = self.params.getPreprocessingType(item)
            if preprocessingCode != 0:
                # Tissues that must also be preprocessed before performing the analysis (1 = morphology close operation)
                if stat.Count == 0:
                    # No need to perform any analysis if the label does not exist in the labelmap
                    stat = StatsWrapper()
                else:
                    stat = self.performAnalysisWithPreprocessing(preprocessingCode, labelCode, intensityArray,
                                                                 self.labelmapImageData, spacing[0], spacing[1])
                    stat.NumSlices = len(self.labelmapSlices[labelCode])

                # Same label but adding "(not lean)" to the region-Type
                stat.LabelCode = labelCode
                stat.LabelRGBColor = labelColor
                stat.LabelDescription = label + " (non lean)"
                stat.AdditionalDescription = "Morphologic closing applied before the analysis"
                # ExtraCode = label+(Operation*maximum) to avoid conflicts (for future use)
                stat.ExtraCode = labelCode + (preprocessingCode * self.params.MAX_REGION_TYPE_CODE)

                self.stats.append(stat)
        return self.stats

    def performAnalysisForItem(self, labelCode, intensityArray, labelMapArray, spacingX, spacingY):
        """Perform the numeric operations for this label.
            Parameters:
            - intensityArray: numpy array with gray levels image
            - labelMapArray: numpy array with the whole label map
            - spacingX,spacingY: spacial resolution
            It returns a StatsWrapper object with the numerical data"""

        stats = StatsWrapper()

        # Get all pixels with this label
        t = (labelMapArray == labelCode)
        count = t.sum()
        stats.Count = count

        if count == 0:
            # All the values are 0. Not neccesary to calculate anything else (just return an empty object)
            return stats
        else:
            # Perform the calulations. No need to make any projection because we already have filtered the slices with data
            # Filter the pixels that have this label in the grayscale node
            f = intensityArray[t]
            stats.AreaMm2 = stats.Count * spacingX * spacingY  # In case that horizontal and vertical are differents

            stats.Min = f.min()
            stats.Max = f.max()
            stats.Mean = f.mean()
            stats.StdDev = f.std()
            stats.Median = np.median(f)

            return stats

    def performAnalysisWithPreprocessing(self, preprocessingCode, labelCode, grayScaleArray, labelmapImageData,
                                         spacingX, spacingY):
        """Preprocess a label map image and calculates a new intensity image.
        The kind of preprocessing depends on preprocessingCode (see BodyCompositionParameters).
        It assumes that "labelmapSlices" has been already calculated (see 'calculateStatistics' function)"""

        if preprocessingCode == 1:
            if labelCode in self.labelmapSlices:
                # Get the slices for this labelCode
                slices = self.labelmapSlices[labelCode]

                # Slicing filter. We will use this filter to extract just the slices with data in a vtk format
                resliceFilter = vtk.vtkImageReslice()
                resliceFilter.SetInputData(labelmapImageData)
                resliceFilter.SetOutputDimensionality(2)
                resliceFilter.SetInterpolationModeToNearestNeighbor()
                mm = vtk.vtkMatrix4x4()
                width = labelmapImageData.GetDimensions()[0]
                height = labelmapImageData.GetDimensions()[1]
                centerX = width / 2
                centerY = height / 2
                center = [centerX, centerY, 0]
                mm.DeepCopy(((1, 0, 0, center[0], 0, 1, 0, center[1], 0, 0, 1, center[2], 0, 0, 0, 1)))
                resliceFilter.SetResliceAxes(mm)

                # Closing vtkFilter (general)
                closeFilter = vtk.vtkImageOpenClose3D()
                closeFilter.SetKernelSize(3, 3, 1)
                # filter.ReleaseDataFlagOff()
                closeFilter.SetOpenValue(0)
                closeFilter.SetCloseValue(labelCode)
                # The input for this filter will be updated dynamically with the output from the slicing filter
                closeFilter.SetInputConnection(resliceFilter.GetOutputPort())

                # Init a numpy array where we will store an array per slice
                label_compound = np.zeros([len(slices), height, width])
                i = 0
                for slice in slices:
                    # Configure the slicing values
                    mm.SetElement(2, 3, slice)
                    # Update the closing filter for this slice. It will execute the close just in this slice
                    # The filter does not detect that its input has changed, and it would return the first slice again
                    closeFilter.Modified()
                    closeFilter.Update()
                    # Get the labelmapImageData object for this slice
                    imData = closeFilter.GetOutput()

                    # Convert imData in a numpy array
                    shape = list(imData.GetDimensions())
                    shape.reverse()
                    lArray = vtk.util.numpy_support.vtk_to_numpy(imData.GetPointData().GetScalars()).reshape(shape)

                    # Add to the matrix of numpy arrays
                    label_compound[i, :, :] = lArray[0, :, :]
                    i += 1

                # Extract the corresponding slices from the grayscale image
                slicedGrayscaleArray = grayScaleArray[slices, :, :]

                # Perform the stats just for this array
                return self.performAnalysisForItem(labelCode, slicedGrayscaleArray, label_compound, spacingX, spacingY)
            else:
                # The label is not present in the labelmap. Return an empty object
                return StatsWrapper()


                #         ##### Previous code before reducing the active slices
                #         if preprocessingCode == 1:
                #             filter=slicer.vtkImageConnectivity()
                #             filter.SetFunctionToRemoveIslands()
                #             filter.SliceBySliceOn()
                #             filter.SetMaxForeground(labelCode)
                #             filter.SetMinForeground(labelCode)
                #             if vtk.VTK_MAJOR_VERSION <= 5:
                #                 filter.SetInput(labelmapImageData)
                #             else:
                #                 filter.SetInputData(labelmapImageData)
                #             filter.Update()
                #             output = filter.GetOutput()

                #     Code from existing modules if we want to work with volumes instead of surface
                #     def calculateStatisticsVolume(self, grayscaleNode, labelNode, callbackStepFunction = None):
                #         print("Starting CalculateStats")
                #         self.labelStats = {}
                #         self.labelStats['Labels'] = []
                #         self.keys = ("Label", "Count", "Min", "Max", "Mean", "Std. Dev", "Vol.mm3", "Vol.cc")
                #
                #         cubicMMPerVoxel = reduce(lambda x,y: x*y, labelNode.GetSpacing())
                #         ccPerCubicMM = 0.001
                #
                #         # this->InvokeEvent(vtkLabelStatisticsLogic::StartLabelStats, (void*)"start label stats")
                #
                #
                #         stataccum = vtk.vtkImageAccumulate()
                #         if vtk.VTK_MAJOR_VERSION <= 5:
                #             stataccum.SetInput(labelNode.GetImageData())
                #         else:
                #             stataccum.SetInputConnection(labelNode.GetImageDataConnection())
                #
                #         stataccum.Update()
                # #         lo = int(stataccum.GetMin()[0])
                # #         hi = int(stataccum.GetMax()[0])
                #
                #         for item in (x for x in self.params.allowedCombinationsParameters if self.getIntCodeItem(x)!= 0):
                #             thresholder = vtk.vtkImageThreshold()
                #             if vtk.VTK_MAJOR_VERSION <= 5:
                #                 thresholder.SetInput(labelNode.GetImageData())
                #             else:
                #                 thresholder.SetInputConnection(labelNode.GetImageDataConnection())
                #             thresholder.SetInValue(1)
                #             thresholder.SetOutValue(0)
                #             thresholder.ReplaceOutOn()
                #             labelCode = self.getIntCodeItem(item)
                #             thresholder.ThresholdBetween(labelCode,labelCode)
                #             thresholder.SetOutputScalarType(grayscaleNode.GetImageData().GetScalarType())
                #             thresholder.Update()
                #
                #
                #             self.labelStats["Labels"].append(labelCode)
                #
                #             label = self.getFullStringDescriptionItem(item)
                #
                #                #    use vtk's statistics class with the binary labelmap as a stencil
                #             stencil = vtk.vtkImageToImageStencil()
                #             if vtk.VTK_MAJOR_VERSION <= 5:
                #                 stencil.SetInput(thresholder.GetOutput())
                #             else:
                #                 stencil.SetInputConnection(thresholder.GetOutputPort())
                #             stencil.ThresholdBetween(1, 1)
                #
                #             # this.InvokeEvent(vtkLabelStatisticsLogic::LabelStatsInnerLoop, (void*)"0.5")
                #
                #             stat1 = vtk.vtkImageAccumulate()
                #             if vtk.VTK_MAJOR_VERSION <= 5:
                #                 stat1.SetInput(grayscaleNode.GetImageData())
                #                 stat1.SetStencil(stencil.GetOutput())
                #             else:
                #                 stat1.SetInputConnection(grayscaleNode.GetImageDataConnection())
                #                 stencil.Update()
                #                 stat1.SetStencilData(stencil.GetOutput())
                #
                #             stat1.Update()
                #
                #
                #             self.labelStats[labelCode,"Label"] =    label
                #             count = stat1.GetVoxelCount()
                #             self.labelStats[labelCode,"Count"] = count
                #             if count == 0:
                #                 # Rest of the values are 0. Not neccesary to calculate anything
                #                 self.labelStats[labelCode,"Vol.mm3"] = \
                #                 self.labelStats[labelCode,"Vol.cc"] = \
                #                 self.labelStats[labelCode,"Min"] = \
                #                 self.labelStats[labelCode,"Max"] = \
                #                 self.labelStats[labelCode,"Mean"] = \
                #                 self.labelStats[labelCode,"Std. Dev"] = \
                #                 0
                #
                #
                #             else:
                #                 self.labelStats[labelCode,"Vol.mm3"] = count * cubicMMPerVoxel
                #                 self.labelStats[labelCode,"Vol.cc"] = self.labelStats[labelCode,"Vol.mm3"] * ccPerCubicMM
                #                 self.labelStats[labelCode,"Min"] = stat1.GetMin()[0]
                #                 self.labelStats[labelCode,"Max"] = stat1.GetMax()[0]
                #                 self.labelStats[labelCode,"Mean"] = stat1.GetMean()[0]
                #                 self.labelStats[labelCode,"Std. Dev"] = stat1.GetStandardDeviation()[0]
                #
                #             if callbackStepFunction:
                #                 callbackStepFunction()
                #

    #########################
    # All these methods at the moment will reuse a structure that may be shared in other ACIL modules
    #########################

    def getItem(self, region, _type):
        """Return the allowed combination parameters (or Nothing if the combination is not valid)"""
        return self.params.getItem(region, _type)

    def getIntCodeItem(self, item):
        """Get the integer code for this combination in an item from the mainParameters structure"""
        return self.params.getIntCodeItem(item)

    def getRegionStringCodeItem(self, item):
        """Get the region string code in an item from the mainParameters structure"""
        return self.params.getRegionStringCodeItem(item)

    def getTypeStringCodeItem(self, item):
        """Get the type label code in an item from the mainParameters structure"""
        return self.params.getTypeStringCodeItem(item)

    def getRedItem(self, item):
        """Get the Red value in an item from the mainParameters structure"""
        return self.params.getRedItem(item)

    def getGreenItem(self, item):
        """Get the Red value in an item from the mainParameters structure"""
        return self.params.getGreenItem(item)

    def getBlueItem(self, item):
        """Get the Red value in an item from the mainParameters structure"""
        return self.params.getBlueItem(item)

    def getTypeStringDescriptionItem(self, item):
        """Return the label description for a type in an allowed combination"""
        return self.params.getTypeStringDescriptionItem(item)

    def getRegionStringDescriptionItem(self, item):
        """Return the label description for a region in an allowed combination"""
        return self.params.getRegionStringDescriptionItem(item)

    def getFullStringDescriptionItem(self, item):
        """Return the label region-type in an allowed combination or just region if type is undefined"""
        return self.params.getFullStringDescriptionItem(item)

    def getValueFromChestRegionAndTypeLabels(self, region, _type):
        """Get the value for the label map for the current chest region and type"""
        return self.params.getValueFromChestRegionAndTypeLabels(region, _type)

    def getThresholdRange(self, region, _type):
        """Returns a tuple (MIN, MAX) with the threshold range for the selected combination"""
        item = self.params.getItem(region, _type)
        return self.params.getThresholdRange(item)

    def getEditableRange(self, item):
        """Returns a tuple (MIN, MAX) with the intensities that can be painted for an allowed combination, or None if there are no limits"""
        crange = self.params.getThresholdRange(item)
        return None if crange == (-self.params.INF, self.params.INF) else crange

    def getWindowRange(self, region, _type):
        """Returns a tuple (Window_size, Window_center_level) with the window range for the selected combination"""
        item = self.params.getItem(region, _type)
        return self.params.getWindowRange(item)

    def getAllowedCombinations(self):
        """Get all the allowed Regiomn-Type combinations"""
        return self.params.allowedCombinationsParameters

    def getRegionTypes(self):
        """Get all the allowed region types"""
        return self.params.regionTypes

    def getIntCodeItemFromStat(self, stat):
        """Get the "Region-Type int code from a stat dictionary with the structure built in 'calculateStatistics'"""
        labelCode = stat[0]  # Key
        return labelCode % self.params.MAX_REGION_TYPE_CODE

    def getDefaultTool(self, region, _type):
        item = self.params.getItem(region, _type)
        return self.params.getDefaultTool(item)

    def getDefaultRadius(self, region, _type):
        item = self.params.getItem(region, _type)
        return self.params.getDefaultRadius(item)


class StatsWrapper(object):
    """Class that contains the results of a statistic analysis for a label.
    Just for organized storage purpose"""
    LabelCode = 0
    LabelDescription = ""
    AdditionalDescription = ""
    LabelRGBColor = (0, 0, 0)  # RGB tuple

    Count = \
        AreaMm2 = \
        NumSlices = \
        Min = \
        Max = \
        Mean = \
        StdDev = \
        Median = \
        0

    ExtraCode = None

    def __init__(self, LabelCode=None, LabelDescription=None, AdditionalDescription=None, LabelRGBColor=(0, 0, 0),
                 Count=0, AreaMm2=0, NumSlices=0, Min=0, Max=0, Mean=0, StdDev=0, ExtraCode=None):
        self.LabelCode = LabelCode
        self.LabelDescription = LabelDescription
        self.AdditionalDescription = AdditionalDescription
        self.Count = Count
        self.AreaMm2 = AreaMm2
        self.NumSlices = NumSlices
        self.Min = Min
        self.Max = Max
        self.Mean = Mean
        self.StdDev = StdDev
        self.ExtraCode = ExtraCode


class CIP_BodyCompositionTest(ScriptedLoadableModuleTest):
    """Self test of the module. It uses synthetic data only"""

    # Codes of the structures (region + 256 * type)
    LEFT_PECTORALIS_MAJOR = 23 + 256 * 53
    LEFT_FAT = 23 + 256 * 70
    PARAVERTEBRAL_MUSCLE = 28 + 256 * 80
    LIVER = 25

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.skipped = []   # Tests that could not be run, and the reason. It is displayed by Testing/run_tests_in_slicer.py

    def setUp(self):
        """ Run before every test """
        slicer.mrmlScene.Clear(0)
        self.folder = tempfile.mkdtemp(prefix="CIP_BodyCompositionTest")
        self.widget = None

    def tearDown(self):
        if self.widget is not None:
            slicer.mrmlScene.Clear(0)
            self.widget.reportsWidget.cleanup()
            self.widget.reportsWidget = self.reportsWidget
            self.widget = None
        shutil.rmtree(self.folder, ignore_errors=True)

    def _openModule(self):
        """ Open the module, saving the results in a temporary database
        :return: False if it is not possible because there is not a main window """
        if slicer.util.mainWindow() is None or slicer.app.layoutManager() is None:
            reason = "The panel needs the main window"
            if reason not in self.skipped:
                self.skipped.append(reason)
            return False
        slicer.util.selectModule("CIP_BodyComposition")
        self.widget = slicer.modules.cip_bodycomposition.widgetRepresentation().self()
        # Never use the results of the user
        self.reportsWidget = self.widget.reportsWidget
        self.reportsFrame = qt.QFrame()
        self.reportsFrame.setLayout(qt.QVBoxLayout())
        self.widget.reportsWidget = CaseReportsWidget(
            "CIP_BodyComposition", CaseReportsWidget.getColumnKeysNormalizedDictionary(self.widget.storedColumnNames),
            parentWidget=self.reportsFrame, dbFilePath=os.path.join(self.folder, "test.db"))
        self.widget.reportsWidget.setup()
        self.widget.reportsWidget.addObservable(CaseReportsWidget.EVENT_SAVE_BUTTON_CLICKED, self.widget.onSaveReport)
        self.widget.refreshGUI()
        return True

    def _createVolume(self, array, name, className="vtkMRMLScalarVolumeNode", spacing=(0.5, 0.6, 2.0)):
        node = slicer.mrmlScene.AddNewNodeByClass(className, name)
        slicer.util.updateVolumeFromArray(node, array)
        node.SetSpacing(spacing)
        node.CreateDefaultDisplayNodes()
        return node

    def _createCT(self, name="ct"):
        """ 5 slices of 40 x 40 pixels: muscle (40 HU) in the left half of the image and fat (-100 HU) in the right half """
        array = np.full((5, 40, 40), 40, np.int16)
        array[:, :, 20:] = -100
        return self._createVolume(array, name)

    def _showVolume(self, node):
        """ Display a volume as Slicer does when the user loads it """
        slicer.util.setSliceViewerLayers(background=node)
        slicer.app.processEvents()

    def _selectStructure(self, region, ctype):
        self.widget.regionComboBox.currentIndex = self.widget.regionComboBox.findData(region)
        self.widget.typeComboBox.currentIndex = self.widget.typeComboBox.findData(ctype)

    def _addToSegment(self, mask):
        """ Paint in the current structure, as any tool of the editor does (inside of the range of intensities) """
        editor = self.widget.editor
        ct = editor.sourceVolume
        effect = editor.widget.activeEffect()
        image = slicer.vtkOrientedImageData()
        image.SetDimensions(ct.GetImageData().GetDimensions())
        ijkToRAS = vtk.vtkMatrix4x4()
        ct.GetIJKToRASMatrix(ijkToRAS)
        image.SetImageToWorldMatrix(ijkToRAS)
        image.AllocateScalars(vtk.VTK_UNSIGNED_CHAR, 1)
        image.GetPointData().SetScalars(vtk.util.numpy_support.numpy_to_vtk(mask.astype(np.uint8).ravel(), deep=True))
        effect.modifySelectedSegmentByLabelmap(image, effect.ModificationModeAdd)

    def _getStats(self, stats, label):
        """ Results of a structure: the original one and "(non lean)" (it does not exist in all the structures) """
        return [stat for stat in stats if stat.LabelCode == label]

    def _checkStat(self, stat, count, area, minimum, maximum, mean, std, median, numSlices):
        values = (stat.Count, stat.AreaMm2, stat.Min, stat.Max, stat.Mean, stat.StdDev, stat.Median, stat.NumSlices)
        for name, value, expected in zip(("count", "area", "min", "max", "mean", "std", "median", "numSlices"), values,
                                         (count, area, minimum, maximum, mean, std, median, numSlices)):
            self.assertAlmostEqual(float(value), expected, 6, "{} of {}".format(name, stat.LabelDescription))

    ########## Logic
    def test_structures(self):
        """ The code of each structure is the one in the color table, and it has a tool and a range of intensities """
        logic = CIP_BodyCompositionLogic()
        path = os.path.join(os.path.dirname(os.path.realpath(__file__)), "Resources", "CIP_BodyComposition_ColorMap.ctbl")
        colorNode = slicer.modules.colors.logic().LoadColorFile(path)
        items = logic.getAllowedCombinations()
        self.assertEqual(len(items), 13)
        for item in items:
            name = "{}-{}".format(logic.getRegionStringCodeItem(item), logic.getTypeStringCodeItem(item))
            self.assertEqual(colorNode.GetColorName(logic.getIntCodeItem(item)), name)
        self.assertEqual(logic.getValueFromChestRegionAndTypeLabels("LEFT", "PECTORALISMAJOR"), self.LEFT_PECTORALIS_MAJOR)
        self.assertEqual(logic.getEditableRange(logic.getItem("LEFT", "PECTORALISMAJOR")), (-50, 90))
        self.assertIsNone(logic.getEditableRange(logic.getItem("LIVER", "UNDEFINEDTYPE")))

    def test_statistics(self):
        """ Statistics of several structures in one and two slices """
        intensities = np.full((4, 20, 20), 40, np.int16)
        labels = np.zeros((4, 20, 20), np.int16)
        # Square of 5 x 5 pixels with a hole of 1 pixel in one slice
        labels[1, 5:10, 5:10] = self.LEFT_PECTORALIS_MAJOR
        labels[1, 7, 7] = 0
        intensities[1, 7, 7] = -100
        # The same in two slices. The intensity is 40 in the first one and 60 in the second one
        labels[1:3, 5:10, 12:17] = self.PARAVERTEBRAL_MUSCLE
        labels[1:3, 7, 14] = 0
        intensities[2, 5:10, 12:17] = 60
        intensities[1:3, 7, 14] = -100
        # 4 pixels in two slices
        labels[0, 0, 0:2] = labels[3, 0, 0:2] = self.LIVER
        intensities[0, 0, 0:2] = (10, 20)
        intensities[3, 0, 0:2] = (30, 100)
        stats = CIP_BodyCompositionLogic().calculateStatistics(
            self._createVolume(intensities, "ct"), self._createVolume(labels, "lm", "vtkMRMLLabelMapVolumeNode"))
        # 12 structures, and 6 of them have "(non lean)"
        self.assertEqual(len(stats), 18)

        # The area of a pixel is 0.5 x 0.6 = 0.3 mm2
        lean, closed = self._getStats(stats, self.LEFT_PECTORALIS_MAJOR)
        self._checkStat(lean, 24, 7.2, 40, 40, 40, 0, 40, 1)
        # The hole is filled. Mean = (24 * 40 - 100) / 25 = 34.4; variance = (24 * 5.6^2 + 134.4^2) / 25 = 752.64
        self.assertEqual(closed.LabelDescription, "Left-Pectoralis Major (non lean)")
        self._checkStat(closed, 25, 7.5, -100, 40, 34.4, np.sqrt(752.64), 40, 1)

        lean, closed = self._getStats(stats, self.PARAVERTEBRAL_MUSCLE)
        self._checkStat(lean, 48, 14.4, 40, 60, 50, 10, 50, 2)
        # Mean = (24 * 40 + 24 * 60 - 200) / 50 = 44; mean of the squares = (24 * 1600 + 24 * 3600 + 2 * 10000) / 50 = 2896
        self._checkStat(closed, 50, 15, -100, 60, 44, np.sqrt(2896 - 44 ** 2), 40, 2)

        liver, = self._getStats(stats, self.LIVER)
        # Mean of the squares = (100 + 400 + 900 + 10000) / 4 = 2850
        self._checkStat(liver, 4, 1.2, 10, 100, 40, np.sqrt(2850 - 1600), 25, 2)

        # The rest of the structures are empty
        self.assertEqual(sum(stat.Count > 0 for stat in stats), 5)

    def test_closingOfSeveralSlices(self):
        """ All the slices are included, and each one is measured with its own intensities """
        intensities = np.zeros((6, 20, 20), np.int16)
        labels = np.zeros((6, 20, 20), np.int16)
        # The same square of 5 x 5 pixels in 5 slices, with a hole of 1 pixel. The intensity is 10, 20, 30, 40, 50 (0 in the holes)
        labels[1:, 5:10, 5:10] = self.LEFT_PECTORALIS_MAJOR
        labels[1:, 7, 7] = 0
        for k in range(1, 6):
            intensities[k] = (labels[k] > 0) * 10 * k
        stats = CIP_BodyCompositionLogic().calculateStatistics(
            self._createVolume(intensities, "ct"), self._createVolume(labels, "lm", "vtkMRMLLabelMapVolumeNode"))
        lean, closed = self._getStats(stats, self.LEFT_PECTORALIS_MAJOR)
        # Sum = 24 * (10 + 20 + 30 + 40 + 50) = 3600. Sum of the squares = 24 * (100 + 400 + 900 + 1600 + 2500) = 132000
        self._checkStat(lean, 120, 36, 10, 50, 30, np.sqrt(132000 / 120.0 - 30 ** 2), 30, 5)
        self._checkStat(closed, 125, 37.5, 0, 50, 28.8, np.sqrt(132000 / 125.0 - 28.8 ** 2), 30, 5)

    def test_closingOfDifferentSlices(self):
        """ The closing is applied to the structure of each slice """
        intensities = np.full((8, 20, 20), 1000, np.int16)
        labels = np.zeros((8, 20, 20), np.int16)
        # In the slice k, a square of k x k pixels (from 3 to 7) with a hole of 1 pixel. The intensity is 10k, and 0 in the hole
        for k in range(3, 8):
            labels[k, 5:5 + k, 5:5 + k] = self.LEFT_PECTORALIS_MAJOR
            intensities[k, 5:5 + k, 5:5 + k] = 10 * k
            labels[k, 6, 6] = intensities[k, 6, 6] = 0
        stats = CIP_BodyCompositionLogic().calculateStatistics(
            self._createVolume(intensities, "ct"), self._createVolume(labels, "lm", "vtkMRMLLabelMapVolumeNode"))
        lean, closed = self._getStats(stats, self.LEFT_PECTORALIS_MAJOR)
        # Pixels = 9 + 16 + 25 + 36 + 49 = 135, and 5 of them are holes
        # Sum = 8 * 30 + 15 * 40 + 24 * 50 + 35 * 60 + 48 * 70 = 7500
        # Sum of the squares = 8 * 900 + 15 * 1600 + 24 * 2500 + 35 * 3600 + 48 * 4900 = 452400
        self._checkStat(lean, 130, 39, 30, 70, 7500 / 130.0, np.sqrt(452400 / 130.0 - (7500 / 130.0) ** 2), 60, 5)
        self._checkStat(closed, 135, 40.5, 0, 70, 7500 / 135.0, np.sqrt(452400 / 135.0 - (7500 / 135.0) ** 2), 60, 5)

    ########## Panel
    def test_editStructures(self):
        """ Select the structures, paint them with the mouse, and check the labelmap """
        if not self._openModule():
            return
        self.assertFalse(self.widget.analysisButton.enabled)
        ct = self._createCT()
        self._showVolume(ct)
        self.assertEqual(self.widget.volumeSelector.currentNode(), ct)
        self.assertTrue(self.widget.analysisButton.enabled)
        self.assertIsNone(self.widget.updateLabelmap())

        self._selectStructure("LEFT", "PECTORALISMAJOR")
        editor = self.widget.editor
        self.assertEqual(editor.currentLabel, self.LEFT_PECTORALIS_MAJOR)
        self.assertEqual(editor.segmentEditorNode.GetSourceVolumeIntensityMaskRange(), (-50, 90))
        self.assertEqual(editor.widget.activeEffect().name, "Paint")
        self.assertEqual(float(editor.widget.activeEffect().parameter("BrushAbsoluteDiameter")), 16)
        self.assertEqual((ct.GetDisplayNode().GetWindow(), ct.GetDisplayNode().GetLevel()), (140, 20))

        # Go through the center of the image, where there are both muscle and fat. Only the muscle of one slice is painted
        view = slicer.app.layoutManager().sliceWidget("Red")
        center = [size // 2 for size in view.mrmlSliceNode().GetDimensions()[:2]]
        slicer.util.clickAndDrag(view, start=(center[0] - 60, center[1]), end=(center[0] + 60, center[1]), steps=10)
        labelmap = self.widget.updateLabelmap()
        self.assertEqual(labelmap.GetName(), "ct_interactiveBodyComposition")
        self.assertEqual(self.widget.labelmapSelector.currentNode(), labelmap)
        array = slicer.util.arrayFromVolume(labelmap)
        self.assertEqual(list(np.unique(array)), [0, self.LEFT_PECTORALIS_MAJOR])
        self.assertEqual(len(np.unique(np.where(array)[0])), 1)
        self.assertEqual(slicer.util.arrayFromVolume(ct)[array > 0].min(), 40)
        # The diameter of the brush is 16 mm
        self.assertAlmostEqual(0.6 * np.count_nonzero(array.any(axis=(0, 2))), 16, delta=1.2)

        # Rectangle for the fat, only in the current slice
        self._selectStructure("RIGHT", "SUBCUTANEOUSFAT")
        effect = editor.widget.activeEffect()
        self.assertEqual((effect.name, effect.parameter("Operation"), effect.parameter("Shape")), ("Scissors", "FillInside", "Rectangle"))
        slicer.util.clickAndDrag(view, start=(center[0] - 60, center[1] - 60), end=(center[0] + 60, center[1] + 60), steps=5)
        fat = slicer.util.arrayFromVolume(self.widget.updateLabelmap()) == 24 + 256 * 70
        self.assertGreater(np.count_nonzero(fat), 0)
        self.assertEqual(len(np.unique(np.where(fat)[0])), 1)
        self.assertEqual(slicer.util.arrayFromVolume(ct)[fat].max(), -100)

        # Selecting a segment in the editor selects the structure
        editor.selectLabel(self.LEFT_PECTORALIS_MAJOR)
        self.assertEqual(self.widget.getCurrentStructure(), ("LEFT", "PECTORALISMAJOR"))
        self._selectStructure("UNDEFINED", "UNDEFINEDTYPE")
        self.assertIsNone(editor.widget.activeEffect())
        self.assertIsNone(editor.currentLabel)

    def _createTransform(self):
        """ Transform that moves the CT completely out of its original position """
        node = slicer.mrmlScene.AddNewNodeByClass("vtkMRMLLinearTransformNode")
        node.SetMatrixTransformToParent(slicer.util.vtkMatrixFromArray(
            np.array([[0, -1, 0, 500], [1, 0, 0, 20], [0, 0, 1, 7], [0, 0, 0, 1]], float)))
        return node

    def test_transformedVolume(self):
        """ The structures and the results are the same when the CT has a transform, or when it is added after painting """
        if not self._openModule():
            return
        mask = np.zeros((5, 40, 40), bool)
        mask[1:3, 10:15, 10:15] = True
        for isTransformedBefore in (False, True):
            slicer.mrmlScene.Clear(0)
            slicer.app.processEvents()
            ct, transform = self._createCT(), self._createTransform()
            if isTransformedBefore:
                ct.SetAndObserveTransformNodeID(transform.GetID())
            self._showVolume(ct)
            self._selectStructure("LEFT", "PECTORALISMAJOR")
            self._addToSegment(mask)
            labelmap = self.widget.updateLabelmap()
            ct.SetAndObserveTransformNodeID(transform.GetID())
            for transformID in (transform.GetID(), None):
                self.widget.analysisButton.click()
                self.assertEqual(self.widget.getCurrentLabelMapNode(), labelmap)
                self.assertEqual(labelmap.GetTransformNodeID(), transformID)
                np.testing.assert_array_equal(slicer.util.arrayFromVolume(labelmap), mask * self.LEFT_PECTORALIS_MAJOR)
                self._checkStat(self._getStats(self.widget.lastAnalysisResults, self.LEFT_PECTORALIS_MAJOR)[0],
                                50, 15, 40, 40, 40, 0, 40, 2)
                ct.HardenTransform()

        # The labelmap of the CT is found although the CT has a transform, because the files do not have it
        path = os.path.join(self.folder, "ct_interactiveBodyComposition.nrrd")
        labelmap = self._createVolume((mask * self.LIVER).astype(np.int16), "saved", "vtkMRMLLabelMapVolumeNode")
        slicer.util.saveNode(labelmap, path)
        slicer.mrmlScene.Clear(0)
        ct = self._createCT()
        ct.SetAndObserveTransformNodeID(self._createTransform().GetID())
        self._showVolume(ct)
        labelmap = slicer.util.loadLabelVolume(path)
        slicer.app.processEvents()
        self.assertEqual(self.widget.getCurrentLabelMapNode(), labelmap)
        self.assertEqual(self.widget.updateLabelmap().GetTransformNodeID(), ct.GetTransformNodeID())
        np.testing.assert_array_equal(slicer.util.arrayFromVolume(labelmap), mask * self.LIVER)

    def test_labelmapNotUpdated(self):
        """ There are no results when the labelmap cannot be updated, and what was painted is not lost """
        if not self._openModule():
            return
        ct = self._createCT()
        self._showVolume(ct)
        self._selectStructure("LEFT", "PECTORALISMAJOR")
        mask = np.zeros((5, 40, 40), bool)
        mask[1, 10:15, 10:15] = True
        self._addToSegment(mask)
        self.widget.analysisButton.click()
        self.assertIsNotNone(self.widget.lastAnalysisResults)
        # Segment that is added in another module
        segmentation = self.widget.editor.segmentationNode.GetSegmentation()
        segmentID = segmentation.AddEmptySegment("other")
        self._addToSegment(np.roll(mask, 1, axis=0))
        for i in range(2):
            with unittest.mock.patch("slicer.util.errorDisplay") as errorDisplay:
                self.widget.analysisButton.click()
                self.assertEqual(errorDisplay.call_count, 1)
            self.assertIsNone(self.widget.lastAnalysisResults)
        segmentation.RemoveSegment(segmentID)
        self.widget.analysisButton.click()
        self.assertEqual(self._getStats(self.widget.lastAnalysisResults, self.LEFT_PECTORALIS_MAJOR)[0].Count, 50)

    def test_updateLabelmapAfterPainting(self):
        """ The labelmap is updated without pressing any button, so it can be saved at any moment """
        if not self._openModule():
            return
        self._showVolume(self._createCT())
        self._selectStructure("PARAVERTEBRAL", "MUSCLE")
        mask = np.zeros((5, 40, 40), bool)
        mask[2, 3:5, 6:9] = True
        self._addToSegment(mask)
        self.assertTrue(self.widget.isLabelmapOutdated)
        self.assertTrue(self.widget.labelmapTimer.isActive())
        end = time.time() + 10
        while self.widget.isLabelmapOutdated and time.time() < end:
            slicer.app.processEvents()
        np.testing.assert_array_equal(slicer.util.arrayFromVolume(self.widget.getCurrentLabelMapNode()), mask * self.PARAVERTEBRAL_MUSCLE)

    def test_oldLabelmap(self):
        """ Continue with a labelmap that was saved by an old version of the module """
        if not self._openModule():
            return
        labels = np.zeros((5, 40, 40), np.uint16)
        labels[1:4, 5:10, 5:10] = self.LEFT_PECTORALIS_MAJOR
        labels[2, 20:22, 30:35] = self.LEFT_FAT
        labels[4, 0, 0] = 7     # It does not belong to the module
        path = os.path.join(self.folder, "ct_interactiveBodyComposition.nrrd")
        slicer.util.saveNode(self._createVolume(labels, "saved", "vtkMRMLLabelMapVolumeNode"), path)
        slicer.mrmlScene.Clear(0)

        ct = self._createCT()
        self._showVolume(ct)
        labelmap = slicer.util.loadLabelVolume(path)
        slicer.app.processEvents()
        self.assertEqual(self.widget.getCurrentLabelMapNode(), labelmap)
        self.assertEqual(self.widget.editor.getLabels(), [7, self.LEFT_PECTORALIS_MAJOR, self.LEFT_FAT])
        # It is not modified until something is painted
        self.assertFalse(self.widget.isLabelmapOutdated)
        self._selectStructure("LEFT", "PECTORALISMAJOR")
        mask = np.zeros(labels.shape, bool)
        mask[0, 0, 0:30] = True
        self._addToSegment(mask)
        labels[0, 0, 0:20] = self.LEFT_PECTORALIS_MAJOR     # The rest is fat
        self.assertEqual(self.widget.updateLabelmap(), labelmap)
        np.testing.assert_array_equal(slicer.util.arrayFromVolume(labelmap), labels)

        # Labelmap of another volume
        other = self._createVolume(labels[:3], "other", "vtkMRMLLabelMapVolumeNode")
        self.widget.labelmapSelector.setCurrentNode(other)
        self.assertEqual(self.widget.getCurrentLabelMapNode(), labelmap)
        self.assertEqual(self.widget.labelmapSelector.currentNode(), labelmap)
        # Start again
        self.widget.labelmapSelector.setCurrentNode(None)
        self.assertIsNone(self.widget.getCurrentLabelMapNode())
        np.testing.assert_array_equal(slicer.util.arrayFromVolume(labelmap), labels)

    def test_labelmapNotValid(self):
        """ The structures are kept when the user selects a volume that is not a labelmap (ex: a CT loaded as a labelmap) """
        if not self._openModule():
            return
        ct = self._createCT()
        self._showVolume(ct)
        self._selectStructure("LEFT", "PECTORALISMAJOR")
        mask = np.zeros((5, 40, 40), bool)
        mask[1:3, 10:15, 10:15] = True
        self._addToSegment(mask)
        labelmap = self.widget.updateLabelmap()
        self.widget.analysisButton.click()
        hu = slicer.util.arrayFromVolume(ct)
        for i, array in enumerate((hu, np.where(mask, 0.5, 0).astype(np.float32))):
            other = self._createVolume(array, "other{}".format(i), "vtkMRMLLabelMapVolumeNode")
            with unittest.mock.patch("slicer.util.errorDisplay") as errorDisplay:
                self.widget.labelmapSelector.setCurrentNode(other)
                self.assertEqual(errorDisplay.call_count, 1)
            self.assertEqual(self.widget.labelmapSelector.currentNode(), labelmap)
            self.assertIn(self.LEFT_PECTORALIS_MAJOR, self.widget.editor.getLabels())
            self.assertIsNotNone(self.widget.lastAnalysisResults)
            self.assertFalse(self.widget.labelmapTimer.isActive())
            self.widget.isLabelmapOutdated = True
            self.assertEqual(self.widget.updateLabelmap(), labelmap)
            np.testing.assert_array_equal(slicer.util.arrayFromVolume(labelmap), mask * self.LEFT_PECTORALIS_MAJOR)

        # It is not used either because of its name
        self._createVolume(hu, "ct2_interactiveBodyComposition", "vtkMRMLLabelMapVolumeNode")
        ct2 = self._createCT("ct2")
        self._showVolume(ct2)
        self.assertEqual(self.widget.getCurrentGrayscaleNode(), ct2)
        self.assertIsNone(self.widget.getCurrentLabelMapNode())
        self._addToSegment(mask)
        np.testing.assert_array_equal(slicer.util.arrayFromVolume(self.widget.updateLabelmap()), mask * self.LEFT_PECTORALIS_MAJOR)

    def test_repeatedNames(self):
        """ The labelmap is not selected by its name if it could belong to another volume """
        if not self._openModule():
            return
        labels = np.zeros((5, 40, 40), np.int16)
        labels[1, 5:10, 5:10] = self.LIVER
        self._createCT("ct")
        labelmap = self._createVolume(labels, "ct_interactiveBodyComposition", "vtkMRMLLabelMapVolumeNode")
        self._showVolume(self._createCT("ct"))
        self.assertIsNone(self.widget.getCurrentLabelMapNode())
        self.widget.labelmapSelector.setCurrentNode(labelmap)
        self.assertEqual(self.widget.editor.getLabels(), [self.LIVER])

    def test_navigation(self):
        """ Go through all the slices that contain the structure """
        if not self._openModule():
            return
        # Slices of 5 mm, and the first one is the highest one
        labels = np.zeros((8, 40, 40), np.int16)
        for k in (1, 2, 5):
            labels[k, 5:10, 5:10] = self.LIVER
        labels[7, 5:10, 5:10] = self.PARAVERTEBRAL_MUSCLE
        ct = self._createVolume(np.zeros(labels.shape, np.int16), "ct", spacing=(0.5, 0.5, 5))
        labelmap = self._createVolume(labels, "ct_interactiveBodyComposition", "vtkMRMLLabelMapVolumeNode", (0.5, 0.5, 5))
        for node in (ct, labelmap):
            node.SetIJKToRASDirections(-1, 0, 0, 0, -1, 0, 0, 0, -1)
            node.SetOrigin(10, 10, 100)
        self._showVolume(ct)
        self.assertEqual(self.widget.getCurrentLabelMapNode(), labelmap)
        self._selectStructure("LIVER", "UNDEFINEDTYPE")
        sliceNode = slicer.app.layoutManager().sliceWidget("Red").mrmlSliceNode()
        sliceNode.SetSliceOffset(100)

        def getPositions(button, count):
            positions = []
            for i in range(count):
                button.click()
                positions.append((100 - sliceNode.GetSliceOffset()) / 5)
            return positions

        np.testing.assert_allclose(getPositions(self.widget.btnGoToNextStructure, 4), [1, 2, 5, 1], atol=1e-6)
        np.testing.assert_allclose(getPositions(self.widget.btnGoToPreviousStructure, 3), [5, 2, 1], atol=1e-6)
        # Without a structure, all the slices that contain anything
        self._selectStructure("UNDEFINED", "UNDEFINEDTYPE")
        np.testing.assert_allclose(getPositions(self.widget.btnGoToNextStructure, 3), [2, 5, 7], atol=1e-6)

    def test_navigationWithTransform(self):
        """ The slices are found when the CT has a transform, and the user is told when the slices are not axial """
        if not self._openModule():
            return
        ct = self._createCT()       # Slices of 2 mm
        self._showVolume(ct)
        self._selectStructure("LEFT", "PECTORALISMAJOR")
        mask = np.zeros((5, 40, 40), bool)
        mask[[1, 3], 10:15, 10:15] = True
        self._addToSegment(mask)
        sliceNode = slicer.app.layoutManager().sliceWidget("Red").mrmlSliceNode()

        def checkPositions(expected):
            for button, position in zip([self.widget.btnGoToNextStructure] * 3 + [self.widget.btnGoToPreviousStructure], expected):
                button.click()
                self.assertAlmostEqual(sliceNode.GetSliceOffset(), position, 6)

        sliceNode.SetSliceOffset(0)
        checkPositions([2, 6, 2, 6])
        # Displacement of 100 mm
        transform = slicer.mrmlScene.AddNewNodeByClass("vtkMRMLLinearTransformNode")
        matrix = np.eye(4)
        matrix[2, 3] = 100
        transform.SetMatrixTransformToParent(slicer.util.vtkMatrixFromArray(matrix))
        ct.SetAndObserveTransformNodeID(transform.GetID())
        sliceNode.SetSliceOffset(100)
        checkPositions([102, 106, 102, 106])
        # Upside down
        matrix[1, 1] = matrix[2, 2] = -1
        transform.SetMatrixTransformToParent(slicer.util.vtkMatrixFromArray(matrix))
        sliceNode.SetSliceOffset(100)
        checkPositions([98, 94, 98, 94])

        # Coronal slices
        ct.SetAndObserveTransformNodeID(None)
        ct.SetIJKToRASDirections(-1, 0, 0, 0, 0, -1, 0, -1, 0)
        offset = sliceNode.GetSliceOffset()
        for button in (self.widget.btnGoToNextStructure, self.widget.btnGoToPreviousStructure):
            with unittest.mock.patch("slicer.util.warningDisplay") as warningDisplay:
                button.click()
                self.assertEqual(warningDisplay.call_count, 1)
        self.assertEqual(sliceNode.GetSliceOffset(), offset)

    def test_analysisAndReport(self):
        """ Analyze what was painted, save it and export it to a CSV file """
        if not self._openModule():
            return
        self.assertFalse(self.widget.reportsWidget.saveButton.enabled)
        self._showVolume(self._createCT("case1"))
        # There is nothing painted
        self.widget.analysisButton.click()
        self.assertIsNone(self.widget.lastAnalysisResults)

        self._selectStructure("LEFT", "PECTORALISMAJOR")
        mask = np.zeros((5, 40, 40), bool)
        mask[1:3, 10:15, 10:15] = True
        mask[1:3, 12, 12] = False
        self._addToSegment(mask)
        self.widget.analysisButton.click()
        lean, closed = self._getStats(self.widget.lastAnalysisResults, self.LEFT_PECTORALIS_MAJOR)
        self._checkStat(lean, 48, 14.4, 40, 40, 40, 0, 40, 2)
        self._checkStat(closed, 50, 15, 40, 40, 40, 0, 40, 2)
        model = self.widget.tableView.model()
        rows = [row for row in range(model.rowCount()) if model.index(row, 1).data() == "Left-Pectoralis Major (non lean)"]
        self.assertEqual((model.rowCount(), len(rows)), (18, 1))
        self.assertEqual([model.index(rows[0], column).data() for column in (2, 3, 6, 9)], [50, 15, 40, 2])

        self.assertTrue(self.widget.reportsWidget.saveButton.enabled)
        self.widget.reportsWidget.saveButton.click()
        path = os.path.join(self.folder, "report.csv")
        self.assertTrue(self.widget.reportsWidget.logic.exportCSV(path))
        with open(path, newline="") as f:
            rows = list(csv.DictReader(f))
        self.assertEqual(len(rows), 18)
        self.assertEqual(set(row["caseId"] for row in rows), {"case1"})
        row, = [row for row in rows if row["label"] == "Left-Pectoralis Major (non lean)"]
        self.assertEqual(int(row["regionType"]), self.LEFT_PECTORALIS_MAJOR)
        self.assertEqual([float(row[column]) for column in ("count", "area", "min", "max", "mean", "std", "median", "numSlices")],
                         [50, 15, 40, 40, 40, 0, 40, 2])

    def test_resultsOfAnotherVolume(self):
        """ The results are saved only for the volume and the structures that were analyzed """
        if not self._openModule():
            return
        ct1, ct2 = self._createCT("ct1"), self._createCT("ct2")
        self._showVolume(ct1)
        self._selectStructure("LEFT", "PECTORALISMAJOR")
        mask = np.zeros((5, 40, 40), bool)
        mask[1, 10:15, 10:15] = True
        self._addToSegment(mask)
        self.widget.analysisButton.click()
        self.assertTrue(self.widget.reportsWidget.saveButton.enabled)
        # Going to other structures or other modules does not modify the results
        self._selectStructure("PARAVERTEBRAL", "MUSCLE")
        slicer.util.selectModule("Data")
        slicer.util.selectModule("CIP_BodyComposition")
        self.assertIsNotNone(self.widget.lastAnalysisResults)

        # Another volume
        self.widget.volumeSelector.setCurrentNode(ct2)
        self.assertIsNone(self.widget.lastAnalysisResults)
        self.assertFalse(self.widget.reportsWidget.saveButton.enabled)
        self.assertTrue(self.widget.tableView.isHidden())
        self.widget.onSaveReport()
        self.assertEqual(self.widget.reportsWidget.logic.tableNode.GetNumberOfRows(), 0)

        # The structure is modified
        self.widget.volumeSelector.setCurrentNode(ct1)
        self._selectStructure("LEFT", "PECTORALISMAJOR")
        self.widget.analysisButton.click()
        self.assertIsNotNone(self.widget.lastAnalysisResults)
        mask[2, 10:15, 10:15] = True
        self._addToSegment(mask)
        self.assertIsNone(self.widget.lastAnalysisResults)

    def test_leaveAndEnter(self):
        """ The structures that are painted after coming back to the module, or in another module, are analyzed """
        if not self._openModule():
            return
        self._showVolume(self._createCT())
        self._selectStructure("LEFT", "PECTORALISMAJOR")
        mask = np.zeros((5, 40, 40), bool)

        def checkAnalysis():
            self.widget.analysisButton.click()
            self.assertEqual(self._getStats(self.widget.lastAnalysisResults, self.LEFT_PECTORALIS_MAJOR)[0].Count, np.count_nonzero(mask))

        mask[0, 10:15, 10:15] = True
        self._addToSegment(mask)
        checkAnalysis()
        # Nothing is modified in the other module: the results are kept
        slicer.util.selectModule("Data")
        slicer.util.selectModule("CIP_BodyComposition")
        self.assertFalse(self.widget.isLabelmapOutdated)
        self.assertIsNotNone(self.widget.lastAnalysisResults)
        # Paint after coming back
        mask[1, 10:15, 10:15] = True
        self._addToSegment(mask)
        self.assertIsNone(self.widget.lastAnalysisResults)
        checkAnalysis()
        # The structure is modified in the other module
        slicer.util.selectModule("Data")
        mask[2, 10:15, 10:15] = True
        editor = self.widget.editor
        slicer.util.updateSegmentBinaryLabelmapFromArray(mask.astype(np.uint8), editor.segmentationNode,
                                                         editor.getSegmentID(self.LEFT_PECTORALIS_MAJOR), editor.sourceVolume)
        slicer.util.selectModule("CIP_BodyComposition")
        self.assertIsNone(self.widget.lastAnalysisResults)
        checkAnalysis()

    def test_labelmapModifiedOutside(self):
        """ The changes that a script or another module make in the labelmap are used, and never overwritten """
        if not self._openModule():
            return
        ct = self._createCT()
        self._showVolume(ct)
        self._selectStructure("LEFT", "PECTORALISMAJOR")
        mask = np.zeros((5, 40, 40), bool)
        mask[1:3, 10:15, 10:15] = True
        self._addToSegment(mask)

        def analyze():
            self.widget.analysisButton.click()
            return [self._getStats(self.widget.lastAnalysisResults, label)[0].Count
                    for label in (self.LEFT_PECTORALIS_MAJOR, self.PARAVERTEBRAL_MUSCLE)]

        self.assertEqual(analyze(), [50, 0])
        # Displaying or saving the labelmap is not a change
        labelmap = self.widget.getCurrentLabelMapNode()
        slicer.util.setSliceViewerLayers(label=labelmap)
        slicer.util.saveNode(labelmap, os.path.join(self.folder, "labelmap.nrrd"))
        slicer.app.processEvents()
        slicer.util.setSliceViewerLayers(label=None)
        self.assertIsNotNone(self.widget.lastAnalysisResults)

        # The results do not match the labelmap any more. The new ones do, also after painting something else
        labels = np.zeros((5, 40, 40), np.int16)
        labels[3, 0:3, 0:3] = self.LEFT_PECTORALIS_MAJOR
        slicer.util.updateVolumeFromArray(labelmap, labels)
        self.assertIsNone(self.widget.lastAnalysisResults)
        self.assertFalse(self.widget.reportsWidget.saveButton.enabled)
        self.assertEqual(analyze(), [9, 0])
        self._selectStructure("PARAVERTEBRAL", "MUSCLE")
        mask[:] = False
        mask[0, 20:25, 10:15] = True
        self._addToSegment(mask)
        self.assertEqual(analyze(), [9, 25])
        labels[mask] = self.PARAVERTEBRAL_MUSCLE
        self.assertEqual(self.widget.getCurrentLabelMapNode(), labelmap)
        np.testing.assert_array_equal(slicer.util.arrayFromVolume(labelmap), labels)

        # It is loaded in the editor without pressing any button, and also when it was modified from another module
        slicer.util.arrayFromVolume(labelmap)[4, 0, 0] = labels[4, 0, 0] = self.LIVER
        slicer.util.arrayFromVolumeModified(labelmap)
        end = time.time() + 10
        while self.LIVER not in self.widget.editor.getLabels() and time.time() < end:
            slicer.app.processEvents()
        self.assertIn(self.LIVER, self.widget.editor.getLabels())
        self.assertEqual(analyze(), [9, 25])
        slicer.util.selectModule("Data")
        slicer.util.arrayFromVolume(labelmap)[4, 1] = labels[4, 1] = self.LEFT_PECTORALIS_MAJOR
        slicer.util.arrayFromVolumeModified(labelmap)
        slicer.util.selectModule("CIP_BodyComposition")
        self.assertIsNone(self.widget.lastAnalysisResults)
        self.assertEqual(analyze(), [49, 25])

        # Modified at the same time in both places: nothing is lost
        self._selectStructure("PARAVERTEBRAL", "MUSCLE")
        mask[0, 30:35, 10:15] = True
        self._addToSegment(mask)
        outside = labels.copy()
        outside[2, 2, 2] = self.LIVER
        slicer.util.updateVolumeFromArray(labelmap, outside)
        with unittest.mock.patch("slicer.util.warningDisplay") as warningDisplay:
            self.assertEqual(analyze(), [49, 50])
            self.assertEqual(warningDisplay.call_count, 1)
        labels[mask] = self.PARAVERTEBRAL_MUSCLE
        np.testing.assert_array_equal(slicer.util.arrayFromVolume(labelmap), outside)
        labelmap2 = self.widget.getCurrentLabelMapNode()
        self.assertNotEqual(labelmap2, labelmap)
        np.testing.assert_array_equal(slicer.util.arrayFromVolume(labelmap2), labels)

        # The new contents are not valid
        slicer.util.updateVolumeFromArray(labelmap2, slicer.util.arrayFromVolume(ct))
        with unittest.mock.patch("slicer.util.warningDisplay") as warningDisplay:
            self.assertEqual(analyze(), [49, 50])
            self.assertEqual(warningDisplay.call_count, 1)
        self.assertEqual(slicer.util.arrayFromVolume(labelmap2).min(), -100)

        # The labelmap is removed from the scene
        slicer.mrmlScene.RemoveNode(self.widget.getCurrentLabelMapNode())
        self.widget.volumeSelector.setCurrentNode(self._createCT("ct2"))
        self.widget.volumeSelector.setCurrentNode(ct)
        self.assertEqual(analyze(), [49, 50])
        np.testing.assert_array_equal(slicer.util.arrayFromVolume(self.widget.getCurrentLabelMapNode()), labels)

    def test_changeVolume(self):
        """ Each volume keeps its own structures """
        if not self._openModule():
            return
        ct1, ct2 = self._createCT("ct1"), self._createCT("ct2")
        ct2.GetDisplayNode().AutoWindowLevelOff()
        ct2.GetDisplayNode().SetWindowLevel(1000, -500)
        masks = [np.zeros((5, 40, 40), bool) for i in range(2)]
        masks[0][1, 5:8, 5:8] = True
        masks[1][3, 1:5, 1:5] = True
        for ct, mask in zip((ct1, ct2), masks):
            self._showVolume(ct)
            self._selectStructure("PARAVERTEBRAL", "MUSCLE")
            self._addToSegment(mask)
        # The first one was updated when the volume changed
        for ct, mask in zip((ct1, ct2), masks):
            self.widget.volumeSelector.setCurrentNode(ct)
            slicer.app.processEvents()
            self.assertEqual(self.widget.editor.sourceVolume, ct)
            self.assertEqual(slicer.app.layoutManager().sliceWidget("Red").mrmlSliceCompositeNode().GetBackgroundVolumeID(), ct.GetID())
            labelmap = self.widget.updateLabelmap()
            self.assertEqual(labelmap.GetName(), ct.GetName() + "_interactiveBodyComposition")
            np.testing.assert_array_equal(slicer.util.arrayFromVolume(labelmap), mask * self.PARAVERTEBRAL_MUSCLE)
            visible = [node for node in slicer.util.getNodesByClass("vtkMRMLSegmentationNode") if node.GetDisplayNode().GetVisibility()]
            self.assertEqual(visible, [self.widget.editor.segmentationNode])
        self.assertEqual(slicer.mrmlScene.GetNumberOfNodesByClass("vtkMRMLSegmentationNode"), 2)

        # The contrast is restored when the user leaves the module
        self.assertEqual(ct2.GetDisplayNode().GetWindow(), 140)
        slicer.util.selectModule("Data")
        self.assertEqual((ct2.GetDisplayNode().GetWindow(), ct2.GetDisplayNode().GetLevel()), (1000, -500))
        self.assertTrue(ct1.GetDisplayNode().GetAutoWindowLevel())
        # The module does not react when it is not active, and it continues when the user comes back
        self._showVolume(ct1)
        self.assertEqual(self.widget.editor.sourceVolume, ct2)
        slicer.util.selectModule("CIP_BodyComposition")
        self.assertEqual(self.widget.editor.sourceVolume, ct1)
        self.assertEqual(slicer.mrmlScene.GetNumberOfNodesByClass("vtkMRMLSegmentationNode"), 2)
        # A volume that is removed
        slicer.mrmlScene.RemoveNode(ct1)
        slicer.app.processEvents()
        self.assertNotEqual(self.widget.editor.sourceVolume, ct1)

    def test_scene(self):
        """ Save, close and load the scene """
        if not self._openModule():
            return
        self._showVolume(self._createCT())
        self._selectStructure("PARAVERTEBRAL", "MUSCLE")
        mask = np.zeros((5, 40, 40), bool)
        mask[1, 5:8, 5:8] = True
        self._addToSegment(mask)
        self.widget.updateLabelmap()
        # It is only in the segmentation when the scene is saved
        mask[3, 1:5, 1:5] = True
        self._addToSegment(mask)
        path = os.path.join(self.folder, "scene.mrb")
        self.assertTrue(slicer.util.saveScene(path))

        slicer.mrmlScene.Clear(0)
        slicer.app.processEvents()
        self.assertIsNone(self.widget.getCurrentGrayscaleNode())
        self.assertFalse(self.widget.labelmapTimer.isActive())
        self.assertFalse(self.widget.analysisButton.enabled)
        self.assertIsNone(self.widget.lastAnalysisResults)

        slicer.util.loadScene(path)
        slicer.app.processEvents()
        self.assertEqual(self.widget.getCurrentGrayscaleNode(), slicer.util.getNode("ct"))
        self.assertEqual(slicer.mrmlScene.GetNumberOfNodesByClass("vtkMRMLSegmentationNode"), 1)
        labelmap = self.widget.updateLabelmap()
        self.assertEqual(labelmap, slicer.util.getNode("ct_interactiveBodyComposition"))
        np.testing.assert_array_equal(slicer.util.arrayFromVolume(labelmap), mask * self.PARAVERTEBRAL_MUSCLE)

    def test_addScene(self):
        """ Add a scene to the current one. Slicer does not crash, and the user continues with the same volume and the same structures """
        if not self._openModule():
            return
        self._showVolume(self._createCT("other"))
        scene = os.path.join(self.folder, "scene.mrb")
        slicer.util.selectModule("Data")
        self.assertTrue(slicer.util.saveScene(scene))
        slicer.mrmlScene.Clear(0)
        slicer.app.processEvents()

        # The first volume of the list is not the one that is being edited
        self._createCT("first")
        ct = self._createCT()
        self._showVolume(ct)
        slicer.util.selectModule("CIP_BodyComposition")
        editor, mask = self.widget.editor, np.zeros((5, 40, 40), bool)

        def addScene():
            segmentation = editor.segmentationNode
            slicer.util.loadScene(scene)
            slicer.app.processEvents()
            self.assertEqual((self.widget.volumeSelector.currentNode(), self.widget.getCurrentGrayscaleNode()), (ct, ct))
            self.assertEqual(self.widget.getCurrentSegmentationNode(), segmentation)
            self.assertEqual(slicer.mrmlScene.GetNumberOfNodesByClass("vtkMRMLSegmentationNode"), 1)
            self.assertEqual(slicer.app.layoutManager().sliceWidget("Red").mrmlSliceCompositeNode().GetBackgroundVolumeID(), ct.GetID())

        # Nothing has been painted
        for i in range(2):
            addScene()
        self.assertFalse(self.widget.isLabelmapOutdated)
        self.assertEqual(slicer.mrmlScene.GetNumberOfNodesByClass("vtkMRMLLabelMapVolumeNode"), 0)

        # There are structures that have not been copied to the labelmap yet
        self._selectStructure("LEFT", "PECTORALISMAJOR")
        mask[1, 10:15, 10:15] = True
        self._addToSegment(mask)
        for i in range(3):
            addScene()
            self.assertEqual((editor.currentLabel, editor.widget.activeEffect().name), (self.LEFT_PECTORALIS_MAJOR, "Paint"))
        self.widget.analysisButton.click()
        labelmap = self.widget.getCurrentLabelMapNode()
        np.testing.assert_array_equal(slicer.util.arrayFromVolume(labelmap), mask * self.LEFT_PECTORALIS_MAJOR)

        # The structures are in the labelmap. The results are still valid
        for i in range(2):
            addScene()
            self.assertEqual((self.widget.getCurrentLabelMapNode(), self.widget.labelmapSelector.currentNode()), (labelmap, labelmap))
            self.assertIsNotNone(self.widget.lastAnalysisResults)
        mask[2, 10:15, 10:15] = True
        self._addToSegment(mask)
        self.assertIsNone(self.widget.lastAnalysisResults)
        self.assertEqual(self.widget.updateLabelmap(), labelmap)
        np.testing.assert_array_equal(slicer.util.arrayFromVolume(labelmap), mask * self.LEFT_PECTORALIS_MAJOR)

        # The user is in another module
        segmentation = editor.segmentationNode
        slicer.util.selectModule("Data")
        slicer.util.loadScene(scene)
        slicer.app.processEvents()
        self._showVolume(ct)
        slicer.util.selectModule("CIP_BodyComposition")
        self.assertEqual((self.widget.getCurrentGrayscaleNode(), self.widget.getCurrentSegmentationNode()), (ct, segmentation))
        self.assertEqual(self.widget.updateLabelmap(), labelmap)
        np.testing.assert_array_equal(slicer.util.arrayFromVolume(labelmap), mask * self.LEFT_PECTORALIS_MAJOR)

        # The user can still select another volume, or none
        self.widget.volumeSelector.setCurrentNode(slicer.util.getNode("first"))
        slicer.app.processEvents()
        self.assertEqual(self.widget.getCurrentGrayscaleNode(), slicer.util.getNode("first"))
        self.widget.volumeSelector.setCurrentNode(None)
        slicer.app.processEvents()
        self.assertIsNone(self.widget.getCurrentGrayscaleNode())
        self.assertFalse(self.widget.analysisButton.enabled)
