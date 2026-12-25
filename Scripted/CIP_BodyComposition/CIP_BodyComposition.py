'''Body Composition is a Slicer module that allows to segment different parts of the lungs in a manual or semi-automatic basis
with the help of the Slicer Segment Editor.
It also performs a set of operations to analyze the different structures of
the volume based on its label map, like Area, Mean, Std.Dev., etc.
First version: Jorge Onieva (ACIL, jonieva@bwh.harvard.edu). 11/2014'''

import os
import time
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
        self.isActive = True
        self.editor.enter()
        # Listen for new volumes and for changes in the volume that the user is watching
        self.addObserver(slicer.mrmlScene, slicer.vtkMRMLScene.NodeAddedEvent, self.__onNodeAdded__)
        self.addObserver(slicer.mrmlScene, slicer.vtkMRMLScene.EndImportEvent, self.__onViewsModified__)
        for node in slicer.util.getNodesByClass("vtkMRMLSliceCompositeNode"):
            self.addObserver(node, vtk.vtkCommand.ModifiedEvent, self.__onViewsModified__)
        self.checkVolumes()
        self.__setStructureProperties__()

    def exit(self):
        """Method that is invoked when the user leaves the module"""
        if not self.isActive:
            return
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
        self.checkTimer.stop()
        self.labelmapTimer.stop()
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
        if len(nodes) != 1 or slicer.modules.volumes.logic().CheckForLabelVolumeValidity(volumeNode, nodes[0]):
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
        else:
            segmentationNode = self.__findSegmentation__(node)
            if segmentationNode is None:
                self.setCurrentLabelMapNode(self.__findLabelmap__(node))
            else:
                self.editor.widget.setSegmentationNode(segmentationNode)
                self.editor.widget.setSourceVolumeNode(node)
                self.__initSegmentation__()
                # It could have been modified in another module
                self.isLabelmapOutdated = True
                self.labelmapTimer.start()
            self.editor.segmentationNode.GetDisplayNode().SetVisibility(True)
            if self.__getDisplayedVolume__() != node:
                SlicerUtil.displayBackgroundVolume(node.GetID())
            slicer.app.applicationLogic().FitSliceToAll()
        self.refreshGUI()

    def setCurrentLabelMapNode(self, node):
        """Edit the structures of a labelmap in the current volume. The current labelmap is updated before.
        :param node: vtkMRMLLabelMapVolumeNode, or None to start a new one
        :return: False if the labelmap does not have the same geometry as the volume"""
        self.updateLabelmap()
        try:
            self.editor.loadLabelmap(node, self.getCurrentSegmentationNode())
        except ValueError as ex:
            slicer.util.errorDisplay(str(ex), windowTitle="Labelmap not valid")
            self.refreshGUI()
            return False
        self.editor.segmentationNode.SetNodeReferenceID(self.LABELMAP_REFERENCE_ROLE, node.GetID() if node is not None else None)
        self.__initSegmentation__()
        if node is not None:
            # The segmentation is displayed instead of the labelmap
            for compositeNode in slicer.util.getNodesByClass("vtkMRMLSliceCompositeNode"):
                if compositeNode.GetLabelVolumeID() == node.GetID():
                    compositeNode.SetLabelVolumeID(None)
        self.refreshGUI()
        return True

    def __initSegmentation__(self):
        """There is a new segmentation in the editor"""
        segmentationNode = self.editor.segmentationNode
        segmentationNode.SetAttribute(self.SEGMENTATION_ATTRIBUTE, "1")
        self.isLabelmapOutdated = False
        self.labelMapSlices = {}
        self.removeObservers(self.__onSegmentationModified__)
        for event in (slicer.vtkSegmentation.SourceRepresentationModified, slicer.vtkSegmentation.SegmentRemoved):
            self.addObserver(segmentationNode.GetSegmentation(), event, self.__onSegmentationModified__)
        self.__setStructureProperties__()

    def __closeSegmentation__(self):
        """Finish the edition of the current segmentation"""
        self.updateLabelmap()
        self.labelmapTimer.stop()
        self.removeObservers(self.__onSegmentationModified__)
        segmentationNode = self.getCurrentSegmentationNode()
        if segmentationNode is not None:
            if self.getCurrentLabelMapNode() is None:
                # Nothing was painted
                self.editor.widget.setSegmentationNode(None)
                slicer.mrmlScene.RemoveNode(segmentationNode)
            elif self.isActive:
                # The user is going to work with another volume
                segmentationNode.GetDisplayNode().SetVisibility(False)

    def updateLabelmap(self):
        """Copy the segmentation to the labelmap if it was modified
        :return: labelmap node (None if nothing has been painted)"""
        self.labelmapTimer.stop()
        segmentationNode = self.getCurrentSegmentationNode()
        if segmentationNode is None:
            return None
        labelmapNode = self.getCurrentLabelMapNode()
        if self.isLabelmapOutdated:
            try:
                exportedNode = self.editor.exportLabelmap(labelmapNode)
            except ValueError as ex:
                # Segments that were added in another module
                self.isLabelmapOutdated = False
                slicer.util.errorDisplay("The labelmap was not updated. {}".format(ex), windowTitle="Labelmap not updated")
                return labelmapNode
            self.isLabelmapOutdated = False
            self.labelMapSlices = {}
            if labelmapNode is None:
                labelmapNode = exportedNode
                labelmapNode.SetName(slicer.mrmlScene.GenerateUniqueName(
                    self.getCurrentGrayscaleNode().GetName() + self.labelmapNodeNameExtension))
                segmentationNode.SetNodeReferenceID(self.LABELMAP_REFERENCE_ROLE, labelmapNode.GetID())
                self.refreshGUI()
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
        slices = self.getCurrentSlicesForCurrentLabel(labelmapNode) if labelmapNode is not None else None
        if slices is None:
            slicer.util.warningDisplay("There are not any structures painted in the volume", windowTitle="No structures")
            return

        # Get the current slice number (we will assume we are in Red Node)
        sliceNode = slicer.app.layoutManager().sliceWidget('Red').mrmlSliceNode()
        # Position of the center of the first slice, and distance between slices in the axial direction. The image can be tilted
        ijkToRAS = vtk.vtkMatrix4x4()
        labelmapNode.GetIJKToRASMatrix(ijkToRAS)
        dimensions = labelmapNode.GetImageData().GetDimensions()
        origin = ijkToRAS.MultiplyPoint([(dimensions[0] - 1) / 2.0, (dimensions[1] - 1) / 2.0, 0, 1])[2]
        distance = ijkToRAS.GetElement(2, 2)
        sliceK = (sliceNode.GetSliceOffset() - origin) / distance

        # Tolerance as an error factor when converting RAS-IJK
        tolerance = distance
        if backwards:
            # Get the previous slice, or the last one (continuous navigation)
            candidates = [x for x in slices if x < sliceK - tolerance]
            nextSlice = max(candidates if candidates else slices)
        else:
            # Get the next slice, or the first one (continuous navigation)
            candidates = [x for x in slices if x > sliceK + tolerance]
            nextSlice = min(candidates if candidates else slices)
        sliceNode.SetSliceOffset(origin + float(nextSlice) * distance)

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
        if self.isActive and not slicer.mrmlScene.IsBatchProcessing():
            self.checkVolumes()

    def __onSegmentationModified__(self, caller, event):
        """The user painted something. The labelmap will be updated when there are no more changes during a while"""
        self.isLabelmapOutdated = True
        self.labelmapTimer.start()

    def onVolumeSelected(self, node):
        """Event when a CT volume is selected"""
        if not self.updatingGUI and not slicer.mrmlScene.IsClosing():
            self.setCurrentGrayscaleNode(node)

    def onLabelmapSelected(self, node):
        """Event when a labelmap is selected"""
        if not self.updatingGUI and not slicer.mrmlScene.IsClosing() and self.getCurrentSegmentationNode() is not None \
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
        if self.updateLabelmap() is None:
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
        self.editor.setSourceVolume(None)
        self.isLabelmapOutdated = False
        self.labelMapSlices = {}
        self.lastAnalysisResults = None
        self.savedDisplays = {}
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
                    closeFilter.Update()
                    # Get the labelmapImageData object for this slice
                    imData = closeFilter.GetOutput()

                    # Convert imData in a numpy array
                    shape = list(imData.GetDimensions())
                    shape.reverse()
                    lArray = vtk.util.numpy_support.vtk_to_numpy(imData.GetPointData().GetScalars()).reshape(shape)

                    # Add to the matrix of numpy arrays
                    label_compound[i, :, :] = lArray[0, :, :]
                    i = + 1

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
    @classmethod
    def setUpClass(cls):
        """ Executed once for all the tests """
        slicer.util.selectModule('CIP_BodyComposition')

    def setUp(self):
        """ Run before every test """
        slicer.mrmlScene.Clear(0)
        # Layout should be axial by default
        lm = slicer.app.layoutManager()
        self.assertTrue(lm.layout == 6)
        
        # Get the main objects
        self.widget = slicer.modules.cip_bodycomposition.widgetRepresentation()
        self.widgetClass = self.widget.self()
        self.logic = self.widgetClass.logic

        # Prevent dialogs
        self.widgetClass.preventDialogs(True)

    def runTest(self):
        """Run as few or as many tests as needed here.
        """
        self.setUp()
        self.test_CIP_BodyComposition()

    def test_CIP_BodyComposition(self):
        # Load a sample volume
        volume = SlicerUtil.downloadVolumeForTests(widget=self.widget, tryUsingACILNavigator=False)
        self.assertFalse(volume is None)
        
        # Actions
        # Make sure that the right volumes are selected
        editorMasterVolumeSelector = SlicerUtil.findChildren(widget=self.widget, name='MasterVolumeNodeSelector')[0]
        currentNode = editorMasterVolumeSelector.currentNode()
        self.assertFalse(currentNode is None)

        labelmapVolumeSelector = SlicerUtil.findChildren(widget=self.widget, name='MergeVolumeNodeSelector')[0]
        currentLabelmapNode = labelmapVolumeSelector.currentNode()
        self.assertTrue(currentNode.GetName() + self.widgetClass.labelmapNodeNameExtension == currentLabelmapNode.GetName(),
            "Expected: {0}; Real: {1}".format(currentNode.GetName() + self.widgetClass.labelmapNodeNameExtension, currentLabelmapNode.GetName()))

        # Check that the window contrast level changes
        # Select a region / type (left / pectoralis major)
        regionComboBox = SlicerUtil.findChildren(widget=self.widget, name='regionComboBox')[0]
        typeComboBox = SlicerUtil.findChildren(widget=self.widget, name='typeComboBox')[0]
        regionComboBox.currentIndex = 1

        expectedWindowRange = self.logic.getWindowRange(regionComboBox.itemData(1), typeComboBox.itemData(0))
        displayNode = currentNode.GetDisplayNode()
        window = displayNode.GetWindow()
        level = displayNode.GetLevel()
        self.assertTrue(window == expectedWindowRange[0] and level==expectedWindowRange[1],
                        "Unexpected window level range. Current range: {0}-{1}. Expected: {2}-{3}".format(
                            window, level, expectedWindowRange[0], expectedWindowRange[1]))

        # Draw a big rectangle so that we are sure that we label something
        # Click the Rectangle Effect in the Editor
        rectangleEffectButton = SlicerUtil.findChildren(widget=self.widget, name='RectangleEffectToolButton')[0]
        rectangleEffectButton.click()
        redWidget = slicer.app.layoutManager().sliceWidget('Red')

        # Check that the labelmap node does not contain data
        a = slicer.util.array(currentLabelmapNode.GetID())
        self.assertTrue(a.max() == 0, "Labelmap should be empty as we still didn't label anything")
        # Paint
        l = slicer.ScriptedLoadableModule.ScriptedLoadableModuleLogic()
        l.clickAndDrag(redWidget, start=(0,0), end=(5000, 5000))
        # Check that the labelmap node does contain data
        self.assertTrue(a.max() > 0, "Labelmap should not be empty, we draw a region")
        self.assertTrue(a.min() == 0, "Labelmap should not be totally filled. Thresholding are likely not working")

        # TODO: Undo labeling
        # IMPORTANT. This will not work using "Reload and test" button. There must be something
        # in the Editor initialization that prevents the "Undo/Redo" buttons working after Reloading
        #undoButton = SlicerUtil.findChildren(widget=self.widget, name='PreviousCheckPointToolButton')[0]
        #undoButton.click()
        # Check that the labelmap node does not contain data
        #self.assertTrue(a.max() == 0, "Labelmap should be empty. Undo mechanism didn't work")

        # Paint again
        # l.clickAndDrag(redWidget, start=(30, 500), end=(330, 330))

        # Run Analysis
        analysisButton = SlicerUtil.findChildren(widget=self.widget, name='analysisButton')[0]
        analysisButton.click()
        # Save the results
        saveResultsButton = SlicerUtil.findChildren(widget=self.widget, name='reportSaveButton')[0]
        saveResultsButton.click()
        # Open the report
        openReportButton = SlicerUtil.findChildren(widget=self.widget, name='reportOpenButton')[0]
        openReportButton.click()
        # Export the results
        filePath = os.path.join(slicer.app.temporaryPath, "bodyCompositionReport.csv")
        logging.info("Saving report in " + filePath)
        self.assertTrue(self.widgetClass.reportsWidget.logic.exportCSV(filePath))

        # Close the reports window
        #reportWindow = SlicerUtil.findChildren(name='caseReportsWindow')[0]
        #reportWindow.hide()
        self.delayDisplay('Test passed!')

    def tearDown(self):
        self.widgetClass.preventDialogs(False)

