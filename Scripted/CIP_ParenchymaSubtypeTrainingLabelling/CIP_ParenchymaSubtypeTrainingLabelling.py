'''Module to label the parenchyma of a CT: the user paints regions of the image, and each voxel gets the type, subtype and region that are
selected in the panel. It uses the same types as CIP_ParenchymaSubtypeTraining, but the result is a labelmap.
First version: Jorge Onieva (ACIL, jonieva@bwh.harvard.edu). 11/2014'''

import os, sys
import shutil
import tempfile
import time
import unittest.mock

import numpy as np
import qt, vtk, ctk, slicer
from slicer.ScriptedLoadableModule import *
from slicer.util import VTKObservationMixin

from CIP.logic.SlicerUtil import SlicerUtil
from CIP.logic import Util
from CIP.ui import LabelmapSegmentEditor

# The parameters are in the same folder in the installed extension, but in another one when the module is loaded from the source code
_trainingPath_ = os.path.join(os.path.dirname(os.path.dirname(os.path.realpath(__file__))), "CIP_ParenchymaSubtypeTraining")
if os.path.isdir(_trainingPath_) and _trainingPath_ not in sys.path:
    sys.path.insert(0, _trainingPath_)
from CIP_ParenchymaSubtypeTrainingLogic.SubtypingParameters import SubtypingParameters


class CIP_ParenchymaSubtypeTrainingLabelling(ScriptedLoadableModule):
    """Module that allows to segment different parts of the lungs in a manual or semi-automatic basis"""

    def __init__(self, parent):
        """Constructor for main class"""
        ScriptedLoadableModule.__init__(self, parent)
        self.parent.title = "Parenchyma Subtype Training-Labelling"
        self.parent.categories = SlicerUtil.CIP_ModulesCategory
        self.parent.dependencies = [SlicerUtil.CIP_ModuleName]
        self.parent.contributors = ["Jorge Onieva (jonieva@bwh.harvard.edu)", "Applied Chest Imaging Laboratory", "Brigham and Women's Hospital"]
        self.parent.helpText = """Label the parenchyma of a CT with the help of the Segment Editor.<br>
        Select a type, a subtype and a region, and paint them in the image. Each voxel of the labelmap that is saved is type * 256 + region"""
        self.parent.acknowledgementText = SlicerUtil.ACIL_AcknowledgementText

######################################
# CIP_StructuresDetectionWidget
#######################################
class CIP_ParenchymaSubtypeTrainingLabellingWidget(ScriptedLoadableModuleWidget):
    """GUI object"""
    def __init__(self, parent):
        ScriptedLoadableModuleWidget.__init__(self, parent)

        self.logic = None
        self.editor = None
        self.observers = []
        self.isEntered = False          # The module is the one that is displayed
        self.currentVolumeLoaded = None
        self.isLoadingLabels = False    # The editor selects a segment when it loads a segmentation, but the user did not
        self.savedFiles = {}            # Files that were saved or loaded in this scene, with the id of their volume

    ################
    # Main methods
    ################
    def setup(self):
        """Init the widget """
        # self.firstLoad = True
        ScriptedLoadableModuleWidget.setup(self)

        # Update the labelmap once, a second after the last change
        self.labelmapTimer = qt.QTimer()
        self.labelmapTimer.setSingleShot(True)
        self.labelmapTimer.setInterval(1000)
        self.labelmapTimer.connect("timeout()", self._tryUpdateLabelmap_)

        # Create objects that can be used anywhere in the module. Example: in most cases there should be just one
        # object of the logic class
        self._initLogic_()

        ##########
        # Main area
        self.mainAreaCollapsibleButton = ctk.ctkCollapsibleButton()
        self.mainAreaCollapsibleButton.text = "Main area"
        self.layout.addWidget(self.mainAreaCollapsibleButton, SlicerUtil.ALIGNMENT_VERTICAL_TOP)
        self.mainLayout = qt.QGridLayout(self.mainAreaCollapsibleButton)

        # Node selector
        volumeLabel = qt.QLabel("Active volume: ")
        volumeLabel.setStyleSheet("margin-left:5px")
        self.mainLayout.addWidget(volumeLabel, 0, 0)
        self.volumeSelector = slicer.qMRMLNodeComboBox()
        self.volumeSelector.nodeTypes = ("vtkMRMLScalarVolumeNode", "")
        self.volumeSelector.selectNodeUponCreation = True
        self.volumeSelector.autoFillBackground = True
        self.volumeSelector.addEnabled = False
        self.volumeSelector.noneEnabled = False
        self.volumeSelector.removeEnabled = False
        self.volumeSelector.showHidden = False
        self.volumeSelector.showChildNodeTypes = False
        self.volumeSelector.setMRMLScene(slicer.mrmlScene)
        self.volumeSelector.setMinimumWidth(150)
        self.volumeSelector.setStyleSheet("margin: 15px 0")
        # self.volumeSelector.selectNodeUponCreation = False
        self.mainLayout.addWidget(self.volumeSelector, 0, 1, 1, 2)
        self.volumeSelector.connect('currentNodeChanged(vtkMRMLNode*)', self._onCurrentNodeChanged_)


        ### Radio buttons frame
        self.radioButtonsFrame = qt.QFrame()
        self.radioButtonsLayout = qt.QHBoxLayout(self.radioButtonsFrame)
        self.typesFrame = qt.QFrame()
        self.radioButtonsLayout.addWidget(self.typesFrame)
        self.typesLayout = qt.QVBoxLayout(self.typesFrame)

        labelsStyle = "font-weight: bold; margin: 0 0 10px 0px;"
        # Types Radio Buttons
        typesLabel = qt.QLabel("Select type")
        typesLabel.setStyleSheet(labelsStyle)
        self.typesLayout.addWidget(typesLabel)
        self.typesRadioButtonGroup = qt.QButtonGroup()
        for key in self.logic.params.mainTypes.keys():
            rbitem = qt.QRadioButton(self.logic.params.getMainTypeLabel(key))
            self.typesRadioButtonGroup.addButton(rbitem, key)
            self.typesLayout.addWidget(rbitem)
        self.typesRadioButtonGroup.buttons()[0].setChecked(True)

        # Subtypes Radio buttons
        # The content will be loaded dynamically every time the main type is modified
        self.subtypesFrame = qt.QFrame()
        self.radioButtonsLayout.addWidget(self.subtypesFrame)
        self.subtypesLayout = qt.QVBoxLayout(self.subtypesFrame)
        subtypesLabel = qt.QLabel("Select subtype")
        subtypesLabel.setStyleSheet(labelsStyle)
        self.subtypesLayout.addWidget(subtypesLabel)
        self.subtypesLayout.setAlignment(SlicerUtil.ALIGNMENT_VERTICAL_TOP)
        self.subtypesRadioButtonGroup = qt.QButtonGroup()
        # Add all the subtypes (we will filter later in "updateState" function)
        for key in self.logic.params.subtypes.keys():
            # Build the description
            rbitem = qt.QRadioButton(self.logic.params.getSubtypeLabel(key))
            self.subtypesRadioButtonGroup.addButton(rbitem, key)
            self.subtypesLayout.addWidget(rbitem, SlicerUtil.ALIGNMENT_VERTICAL_TOP)
        self.subtypesLayout.addStretch()

        # Region radio buttons
        self.regionsFrame = qt.QFrame()
        self.radioButtonsLayout.addWidget(self.regionsFrame)
        self.regionsLayout = qt.QVBoxLayout(self.regionsFrame)
        regionsLabel = qt.QLabel("Select region")
        regionsLabel.setStyleSheet(labelsStyle)
        self.regionsLayout.addWidget(regionsLabel)
        self.regionsLayout.setAlignment(SlicerUtil.ALIGNMENT_VERTICAL_TOP)
        self.regionsLayout.setStretch(0, 0)
        self.regionsRadioButtonGroup = qt.QButtonGroup()
        self.regionsFrame = qt.QFrame()
        # Add all the regions
        for key in self.logic.params.regions.keys():
            # Build the description
            rbitem = qt.QRadioButton(self.logic.params.getRegionLabel(key))
            self.regionsRadioButtonGroup.addButton(rbitem, key)
            self.regionsLayout.addWidget(rbitem, SlicerUtil.ALIGNMENT_VERTICAL_TOP)
        self.regionsLayout.addStretch()
        self.regionsRadioButtonGroup.buttons()[0].setChecked(True)

        self.typesLayout.setAlignment(SlicerUtil.ALIGNMENT_VERTICAL_TOP)
        self.typesLayout.addStretch()

        # Connections
        self.typesRadioButtonGroup.connect("buttonClicked (QAbstractButton*)", self.__onTypesRadioButtonClicked__)
        self.subtypesRadioButtonGroup.connect("buttonClicked (QAbstractButton*)",
                                              self.__onSecondaryRadioButtonClicked__)
        self.regionsRadioButtonGroup.connect("buttonClicked (QAbstractButton*)", self.__onSecondaryRadioButtonClicked__)

        self.mainLayout.addWidget(self.radioButtonsFrame, 2, 0, 1, 3, SlicerUtil.ALIGNMENT_VERTICAL_TOP)

        # Load results button
        self.loadResultsButton = ctk.ctkPushButton()
        self.loadResultsButton.setText("Load results")
        self.loadResultsButton.toolTip = "Load a labelmap that was saved before for the active volume, to continue working on it"
        self.loadResultsButton.setIcon(qt.QIcon("{0}/open_file.png".format(SlicerUtil.CIP_ICON_DIR)))
        self.loadResultsButton.setIconSize(qt.QSize(20, 20))
        self.loadResultsButton.setFixedWidth(135)
        self.mainLayout.addWidget(self.loadResultsButton, 3, 0)
        self.loadResultsButton.connect('clicked()', self._onLoadResultsButtonClicked_)

        # Save results button
        self.saveResultsButton = ctk.ctkPushButton()
        self.saveResultsButton.setText("Save results")
        self.saveResultsButton.toolTip = "Save the results labelmap in the specified directory"
        self.saveResultsButton.setIcon(qt.QIcon("{0}/Save.png".format(SlicerUtil.CIP_ICON_DIR)))
        self.saveResultsButton.setIconSize(qt.QSize(20, 20))
        self.saveResultsButton.setFixedWidth(135)
        self.mainLayout.addWidget(self.saveResultsButton, 4, 0)
        self.saveResultsButton.connect('clicked()', self._onSaveResultsButtonClicked_)

        # Save results directory button
        path, previousPath = SlicerUtil.getResultsDirectory(self.moduleName)
        self.saveResultsDirectoryButton = ctk.ctkDirectoryButton()
        self.saveResultsDirectoryButton.directory = path
        self.saveResultsDirectoryButton.setMaximumWidth(440)
        self.mainLayout.addWidget(self.saveResultsDirectoryButton, 4, 1, 1, 2)
        self.saveResultsDirectoryButton.connect("directoryChanged (QString)", self._onSaveResultsDirectoryChanged_)

        if previousPath:
            slicer.util.infoDisplay("The results will be saved in {}.\nThe files saved before are still in {}".format(path, previousPath))

        # Segment editor
        self.editorCollapsibleButton = ctk.ctkCollapsibleButton()
        self.editorCollapsibleButton.text = "Editor"
        self.layout.addWidget(self.editorCollapsibleButton)
        self.editor = LabelmapSegmentEditor(self.editorCollapsibleButton, self.moduleName,
                                            ['Paint', 'Draw', 'Erase', 'Threshold', 'Grow from seeds', 'Scissors'])
        # The segments are created with the radio buttons, because each one must have the value of a type and a region
        self.editor.widget.setAddRemoveSegmentButtonsVisible(False)
        self.editor.widget.setSwitchToSegmentationsButtonVisible(False)
        self.editor.addObservable(self.editor.EVENT_LABEL_SELECTED, self._onLabelSelected_)

        #####
        # Case navigator
        self.caseNavigatorWidget = None
        if SlicerUtil.isSlicerACILLoaded():
            caseNavigatorAreaCollapsibleButton = ctk.ctkCollapsibleButton()
            caseNavigatorAreaCollapsibleButton.text = "Case navigator"
            self.layout.addWidget(caseNavigatorAreaCollapsibleButton, 0x0020)
            # caseNavigatorLayout = qt.QVBoxLayout(caseNavigatorAreaCollapsibleButton)

            # Add a case list navigator
            from ACIL.ui import CaseNavigatorWidget
            self.caseNavigatorWidget = CaseNavigatorWidget(self.moduleName, caseNavigatorAreaCollapsibleButton)
            self.caseNavigatorWidget.setup()
            # Listen for event in order to save the current labelmap before moving to the next case
            self.caseNavigatorWidget.addObservable(self.caseNavigatorWidget.EVENT_PRE_NEXT, self._checkSaveChanges_)
            self.caseNavigatorWidget.addObservable(self.caseNavigatorWidget.EVENT_PRE_PREVIOUS, self._checkSaveChanges_)
            self.caseNavigatorWidget.addObservable(self.caseNavigatorWidget.EVENT_LABELMAP_LOADED, self._onNavigatorLabelmapLoaded_)

        self.layout.addStretch()

        # Extra Connections
        self._createSceneObservers_()

        self.setMainTypeGUIProperties()
        # When the module is reloaded, Slicer does not call "enter" although the module is displayed
        qt.QTimer.singleShot(0, self._enterIfSelected_)

    def _enterIfSelected_(self):
        if not self.isEntered and self.observers and slicer.util.mainWindow() is not None \
                and slicer.util.selectedModule() == self.moduleName:
            self.enter()

    def _initLogic_(self):
        """Create a new logic object for the plugin"""
        self.logic = CIP_ParenchymaSubtypeTrainingLabellingLogic()
        self.logic.modifiedCallback = self._onSegmentationModified_

    def _createSceneObservers_(self):
        """
        Create the observers for the scene in this module
        """
        for event, callback in ((slicer.vtkMRMLScene.EndCloseEvent, self.__onSceneClosed__),
                                (slicer.vtkMRMLScene.EndImportEvent, self.__onSceneImported__)):
            self.observers.append(slicer.mrmlScene.AddObserver(event, callback))

    @property
    def colorNode(self):
        nodeName =  "{}_colorNode".format(self.moduleName)
        colorTableNode = SlicerUtil.getNode(nodeName)
        if colorTableNode is None:
            colorTableNode = self.logic.params.createColormapNode(nodeName)
        return colorTableNode

    def setCurrentVolume(self, volumeNode):
        """ Edit the segmentation of a volume. The segmentations of the other volumes are kept in the scene, but they are hidden
        :param volumeNode: volume node or None
        """
        if self.currentVolumeLoaded is not None and volumeNode != self.currentVolumeLoaded:
            self._tryUpdateLabelmap_()
        self.currentVolumeLoaded = volumeNode
        for node in self.logic.getSegmentations():
            node.SetDisplayVisibility(self.logic.isLinked(node, volumeNode))
        self.editor.setColorNode(self.colorNode)
        self.editor.setSourceVolume(volumeNode)
        if volumeNode is None:
            return
        SlicerUtil.setActiveVolumeIds(volumeNode.GetID())
        self.isLoadingLabels = True
        try:
            self._editSegmentation_(volumeNode)
        finally:
            self.isLoadingLabels = False
        self.logic.observeSegmentation(self.editor.segmentationNode)
        self.selectCurrentLabel()
        if self.logic.isLabelmapModifiedOutside(self.editor.segmentationNode, self.logic.getLabelmap(volumeNode)):
            # It will be loaded again
            self.labelmapTimer.start()

    def _editSegmentation_(self, volumeNode):
        """ Use the segmentation of a volume in the editor, creating it if necessary """
        segmentationNode = self.logic.getSegmentation(volumeNode)
        if segmentationNode is None:
            segmentationNode = slicer.mrmlScene.AddNewNodeByClass("vtkMRMLSegmentationNode")
            self.logic.linkSegmentation(segmentationNode, volumeNode)
            labelmapNode = self.logic.findLabelmap(volumeNode)
            try:
                if labelmapNode is not None:
                    self.logic.checkLabelmapValues(labelmapNode)
                self.editor.loadLabelmap(labelmapNode, segmentationNode)
                if labelmapNode is not None:
                    self.logic.linkLabelmap(labelmapNode, volumeNode)
                    self.logic.setUpdated(segmentationNode, labelmapNode)
            except ValueError as ex:
                slicer.util.errorDisplay("The labelmap will not be used. {}".format(ex))
                self.editor.loadLabelmap(None, segmentationNode)
        else:
            self.editor.editSegmentation(segmentationNode)

    def updateLabelmap(self):
        """ Copy the segmentation to the labelmap node of the current volume, if there are changes or the volume was moved.
        If the labelmap was modified out of this panel, it is loaded in the editor before.
        A ValueError is raised if it is not possible
        :return: labelmap node
        """
        self.labelmapTimer.stop()
        segmentationNode, volumeNode = self.editor.segmentationNode, self.currentVolumeLoaded
        if segmentationNode is None or self.editor.sourceVolume is None:
            # The volume was removed
            return None
        self._checkLabelmapModifiedOutside_()
        labelmapNode = self.logic.getLabelmap(volumeNode)
        if labelmapNode is None or self.logic.isModified(segmentationNode) or not self.editor.hasVolumeGeometry(labelmapNode):
            isNew = labelmapNode is None
            slicer.app.setOverrideCursor(qt.Qt.WaitCursor)
            try:
                labelmapNode = self.editor.exportLabelmap(labelmapNode)
            finally:
                slicer.app.restoreOverrideCursor()
            if isNew:
                self.logic.linkLabelmap(labelmapNode, volumeNode)
                # Register the labelmap in the case navigator so that it is removed when moving to another case
                if self.caseNavigatorWidget is not None:
                    self.caseNavigatorWidget.registerVolumeId(labelmapNode.GetID())
            self.logic.setUpdated(segmentationNode, labelmapNode)
            self.labelmapTimer.stop()
        return labelmapNode

    def _checkLabelmapModifiedOutside_(self):
        """ If the labelmap was modified out of this panel (a script, another module...), continue with its new contents. It is never
        overwritten if that is not possible, or if there are also changes in the panel. In that case the labels of the panel will be
        stored in another labelmap """
        segmentationNode, labelmapNode = self.editor.segmentationNode, self.logic.getLabelmap(self.currentVolumeLoaded)
        if not self.logic.isLabelmapModifiedOutside(segmentationNode, labelmapNode):
            return
        reason = "There are also changes in the panel."
        if not self.logic.isModified(segmentationNode):
            try:
                self._loadLabels_(labelmapNode)
                slicer.util.showStatusMessage("The labelmap {} was modified, and it was loaded again".format(labelmapNode.GetName()), 5000)
                return
            except ValueError as ex:
                reason = str(ex)
        self.logic.unlinkLabelmap(labelmapNode, segmentationNode)
        slicer.util.warningDisplay(
            "The labelmap {0} was modified out of this panel. {1}\nThe labelmap {0} will be kept as it is, and the labels of the panel "
            "will be stored in another labelmap".format(labelmapNode.GetName(), reason), windowTitle="Labelmap modified")

    def _tryUpdateLabelmap_(self):
        """ Update the labelmap after the user paints something, or when he goes to another volume or module.
        If there is an error, the user is told and the segmentation is kept """
        try:
            self.updateLabelmap()
        except ValueError as ex:
            slicer.util.errorDisplay("The labelmap was not updated. {}".format(ex))

    def loadLabelmap(self, labelmapNode):
        """ Replace the segmentation of the current volume with the contents of a labelmap
        :param labelmapNode: labelmap node. It becomes the labelmap of the volume
        :return: True if the labelmap was loaded. Otherwise, the user has already been informed and nothing is modified
        """
        previousLabelmapNode = self.logic.getLabelmap(self.currentVolumeLoaded)
        try:
            self._loadLabels_(labelmapNode)
        except ValueError as ex:
            slicer.util.errorDisplay(str(ex))
            return False
        if previousLabelmapNode is not None and previousLabelmapNode != labelmapNode:
            slicer.mrmlScene.RemoveNode(previousLabelmapNode)
        self.logic.linkLabelmap(labelmapNode, self.currentVolumeLoaded)
        return True

    def _loadLabels_(self, labelmapNode):
        """ Replace the labels in the editor with the ones of a labelmap. If it is not valid, a ValueError is raised and nothing is
        modified """
        self.isLoadingLabels = True
        try:
            # Check it before the editor removes the current labels
            self.logic.checkLabelmapValues(labelmapNode)
            self.editor.loadLabelmap(labelmapNode, self.editor.segmentationNode)
        finally:
            self.isLoadingLabels = False
        self.logic.setUpdated(self.editor.segmentationNode, labelmapNode)
        self.selectCurrentLabel()

    def loadResults(self, filePath):
        """ Load a file with a labelmap of the current volume
        :param filePath: full path of the file
        :return: True if the labelmap was loaded. Otherwise, the user has already been informed
        """
        if self.currentVolumeLoaded is None:
            slicer.util.warningDisplay("Please load a volume first")
            return False
        if self.logic.hasLabels(self.editor.segmentationNode) and not slicer.util.confirmYesNoDisplay(
                "The current labels of the volume '{}' will be replaced. Do you want to continue?".format(self.currentVolumeLoaded.GetName())):
            return False
        try:
            labelmapNode = slicer.util.loadLabelVolume(filePath)
        except RuntimeError as ex:
            slicer.util.errorDisplay("The file '{}' could not be loaded: {}".format(filePath, ex))
            return False
        if not self.loadLabelmap(labelmapNode):
            slicer.mrmlScene.RemoveNode(labelmapNode)
            return False
        self.savedFiles[os.path.realpath(filePath)] = self.currentVolumeLoaded.GetID()
        return True

    def setMainTypeGUIProperties(self):
        """Show/Hide the right Radio Buttons and set the right label for drawing based on the selected type-subtype"""
        self._showSubtypes_()
        # Check first element by default
        self.subtypesRadioButtonGroup.buttons()[0].setChecked(True)
        self.selectCurrentLabel()

    def _showSubtypes_(self):
        """ Show only the subtypes of the selected type """
        # Load the subtypes for this type
        subtypesDict = self.logic.getSubtypes(self.typesRadioButtonGroup.checkedId())

        # Hide/Show the subtypes for this type
        for b in self.subtypesRadioButtonGroup.buttons():
            id = self.subtypesRadioButtonGroup.id(b)
            if id in subtypesDict:
                b.show()
            else:
                b.hide()

    def getSelectedLabel(self):
        """ Label for the type, subtype and region that are selected in the panel """
        return self.logic.getLabel(self.typesRadioButtonGroup.checkedId(), self.subtypesRadioButtonGroup.checkedId(),
                                   self.regionsRadioButtonGroup.checkedId())

    def selectCurrentLabel(self):
        """ Paint with the label for the type, subtype and region that are selected in the panel """
        if self.currentVolumeLoaded is None:
            return
        self.editor.selectLabel(self.getSelectedLabel())
        if self.isEntered:
            self.editor.setActiveEffect("Paint")

    def saveResults(self):
        """ Save the labelmap of the current volume in the results directory
        :return: True if the file was saved. Otherwise, the user has already been informed
        """
        if self.currentVolumeLoaded is None:
            slicer.util.warningDisplay("Please load a volume first")
            return False
        try:
            directory = self.saveResultsDirectoryButton.directory
            localPath = os.path.join(directory, self.logic.getLabelmapName(self.currentVolumeLoaded) + ".nrrd")
            if os.path.exists(localPath) and self.savedFiles.get(os.path.realpath(localPath)) != self.currentVolumeLoaded.GetID() \
                    and not slicer.util.confirmYesNoDisplay(
                        "The file '{}' already exists, and it was not saved or loaded for this volume. Do you want to replace it?".format(localPath)):
                return False
            if SlicerUtil.isSlicerACILLoaded():
                saveResultsRemotely = qt.QMessageBox.question(slicer.util.mainWindow(), "Save volume remotely?",
                                                          "Do you want to save the results remotely?",
                                                          qt.QMessageBox.Yes | qt.QMessageBox.No) == qt.QMessageBox.Yes
            else:
                saveResultsRemotely = False
            os.makedirs(directory, exist_ok=True)
            labelmap = self.updateLabelmap()
            if saveResultsRemotely:
                # Save also locally to the results directory (as a backup)
                self.caseNavigatorWidget.uploadVolume(labelmap, callbackFunction=self._uploadFileCallback_, localPath=localPath)
                return True
            if not slicer.util.saveNode(labelmap, localPath):
                raise IOError("the file '{}' could not be written".format(localPath))
        except Exception as ex:
            Util.print_last_exception()
            slicer.util.errorDisplay("The results were not saved: {}".format(ex))
            return False
        self.savedFiles[os.path.realpath(localPath)] = self.currentVolumeLoaded.GetID()
        slicer.util.infoDisplay("Results saved to '{}'".format(localPath))
        return True


    ##############
    # Aux methods
    ##############
    def _onNavigatorLabelmapLoaded_(self, volumeNode, region, type):
        """When a labelmap is loaded in the CaseNavigator, use it instead of the current one"""
        if self.currentVolumeLoaded is not None:
            self.loadLabelmap(volumeNode)

    def _onLabelSelected_(self, label):
        """ The user selected a segment in the editor. Select its type, subtype and region in the panel, so that both always match
        :param label: value of the segment, or None
        """
        if self.isLoadingLabels or label is None or label == self.getSelectedLabel():
            return
        types = self.logic.getTypes(label)
        if types is None:
            # Label of another module
            return
        typeId, subtypeId, regionId = types
        self.typesRadioButtonGroup.button(typeId).setChecked(True)
        self._showSubtypes_()
        self.subtypesRadioButtonGroup.button(subtypeId).setChecked(True)
        self.regionsRadioButtonGroup.button(regionId).setChecked(True)

    def _uploadFileCallback_(self, result):
        """
        Callback after uploading a file (xml/labelmap) to the remote server
        @param result:
        """
        if result == Util.OK:
            qt.QMessageBox.information(slicer.util.mainWindow(), "Results saved successfully",
                                       "Results saved successfully")
        else:
            qt.QMessageBox.warning(slicer.util.mainWindow(), "Error when uploading the data",
                                   "There was an error when uploading the results file to the remote server.\n "
                                   "This doesn't mean that your file wasn't saved locally!\n"
                                   "Please review the console for more information")

    def _checkSaveChanges_(self):
        """ New volume loaded in the scene in some way.
        If it's really a new volume, try to save and close the current one
        @param newVolumeNode:
        """
        if self.currentVolumeLoaded is not None:
            # Ask the user if he wants to save the previously loaded volume
            if qt.QMessageBox.question(slicer.util.mainWindow(), "Save results?",
                    "Do you want to save changes for volume {0}?".format(self.currentVolumeLoaded.GetName()),
                    qt.QMessageBox.Yes|qt.QMessageBox.No) == qt.QMessageBox.Yes:
                self.saveResults()

    #########
    # Events
    #########
    def enter(self):
        """Method that is invoked when we switch to the module in slicer user interface"""
        self.isEntered = True
        self.editor.enter()
        self.setCurrentVolume(self.volumeSelector.currentNode())
        SlicerUtil.centerAllVolumes()

    def exit(self):
        self.isEntered = False
        # The other modules can use the labelmap
        self._tryUpdateLabelmap_()
        self.editor.exit()

    def cleanup(self):
        if self.isEntered:
            self.exit()
        for observer in self.observers:
            slicer.mrmlScene.RemoveObserver(observer)
        self.observers = []
        self.labelmapTimer.stop()
        self.logic.removeObservers()
        self.editor.cleanup()

    def _onSegmentationModified_(self, segmentationNode):
        """ The user painted something, or the labelmap was modified out of this panel. The labelmap node is updated when there are no more changes during a while, so it can be saved
        at any moment """
        if self.isEntered and not self.isLoadingLabels and segmentationNode == self.editor.segmentationNode:
            self.labelmapTimer.start()

    def _onCurrentNodeChanged_(self, volumeNode):
        """ A volume was changed in the main volume selector """
        if slicer.mrmlScene.IsClosing() or slicer.mrmlScene.IsImporting() or not self.isEntered:
            # See __onSceneClosed__, __onSceneImported__ and enter
            return
        if volumeNode != self.currentVolumeLoaded:
            self.setCurrentVolume(volumeNode)
            SlicerUtil.centerAllVolumes()

    def __onTypesRadioButtonClicked__(self, button):
        """ One of the radio buttons has been pressed
        :param button:
        :return:
        """
        self.setMainTypeGUIProperties()

    def __onSecondaryRadioButtonClicked__(self, button):
        """ One of the subtype radio buttons has been pressed
        :param button:
        :return:
        """
        self.selectCurrentLabel()

    def _onSaveResultsDirectoryChanged_(self, directory):
        SlicerUtil.setSetting(self.moduleName, "SaveResultsDirectory", directory)

    def _onSaveResultsButtonClicked_(self):
        self.saveResults()

    def _onLoadResultsButtonClicked_(self):
        f = qt.QFileDialog.getOpenFileName(slicer.util.mainWindow(), "Load results", self.saveResultsDirectoryButton.directory,
                                           "Labelmaps (*.nrrd *.nhdr);;All files (*)")
        if f:
            self.loadResults(f)

    def __onSceneClosed__(self, arg1, arg2):
        self.labelmapTimer.stop()
        self.currentVolumeLoaded = None
        self.savedFiles = {}
        self.logic.removeObservers()
        self._initLogic_()

    def __onSceneImported__(self, arg1, arg2):
        """ A scene was loaded. It could contain the segmentation of the current volume """
        if self.isEntered:
            self.setCurrentVolume(self.volumeSelector.currentNode())

# CIP_StructuresDetectionLogic
# This class makes all the operations not related with the user interface (download and handle volumes, etc.)
#
class CIP_ParenchymaSubtypeTrainingLabellingLogic(ScriptedLoadableModuleLogic, VTKObservationMixin):
    """ Each volume has a segmentation (what the user edits) and a labelmap (the result, that is a copy of the segmentation).
    Both have a reference to the volume, that is saved with the scene.
    """
    VOLUME_REFERENCE_ROLE = "CIP.ParenchymaTrainingLabelling.Volume"
    # Changes in the voxels of a labelmap (slicer.util.arrayFromVolumeModified only invokes ModifiedEvent)
    LABELMAP_EVENTS = (slicer.vtkMRMLVolumeNode.ImageDataModifiedEvent, vtk.vtkCommand.ModifiedEvent)

    def __init__(self):
        """Constructor. """
        ScriptedLoadableModuleLogic.__init__(self)
        VTKObservationMixin.__init__(self)
        self.params = SubtypingParameters()
        self.modifiedSegmentations = {}     # Segmentation id: False if the labelmap has the same contents
        self.labelmapStates = {}            # Segmentation id: labelmap and its modification time when both had the same contents
        self.modifiedCallback = None        # Function that is called with the segmentation node when it or its labelmap are modified

    ########## Labels
    def getSubtypes(self, typeId):
        """ Get all the subtypes for the specified type
        :param typeId: type id
        :return: Dictionary with Key=subtype_id and Value=tuple with subtypes features """
        return self.params.getSubtypes(typeId)

    def getLabel(self, typeId, subtypeId, regionId):
        """ Value of the voxels in the labelmap: the type (or the subtype, unless it is "Any") in the high byte, and the region in the
        low one """
        return ((typeId if subtypeId == 0 else subtypeId) << 8) + regionId

    def getTypes(self, label):
        """ Get the types for a value of the labelmap
        :param label: value of the voxels
        :return: tuple (type, subtype, region), or None if the value is not one of the values of this module
        """
        effectiveType, regionId = label >> 8, label & 255
        if regionId not in self.params.regions:
            return None
        if effectiveType in self.params.mainTypes:
            # KNOWN ISSUE (see Docs/KnownIssues.md): 86 is the main type "Nodule" and also the subtype "Nodule" of ILD
            return effectiveType, 0, regionId
        typeId = self.params.getMainTypeForSubtype(effectiveType)
        return None if typeId is None else (typeId, effectiveType, regionId)

    ########## Nodes
    def isLinked(self, node, volumeNode):
        """ True if a segmentation or a labelmap belongs to a volume """
        return volumeNode is not None and node.GetNodeReferenceID(self.VOLUME_REFERENCE_ROLE) == volumeNode.GetID()

    def getSegmentations(self):
        """ Segmentations of this module, for all the volumes """
        return [node for node in slicer.util.getNodesByClass("vtkMRMLSegmentationNode")
                if node.GetNodeReferenceID(self.VOLUME_REFERENCE_ROLE)]

    def getSegmentation(self, volumeNode):
        """ Segmentation of a volume, or None """
        for node in self.getSegmentations():
            if self.isLinked(node, volumeNode):
                return node
        return None

    def linkSegmentation(self, segmentationNode, volumeNode):
        """ Make a segmentation the one of a volume """
        segmentationNode.SetName("{}_parenchymaTraining".format(volumeNode.GetName()))
        segmentationNode.SetNodeReferenceID(self.VOLUME_REFERENCE_ROLE, volumeNode.GetID())

    def getLabelmapName(self, volumeNode):
        """ Name of the labelmap node and of the file for a volume """
        return volumeNode.GetName() + os.path.splitext(Util.file_conventions_extensions["ParenchymaTrainingLabelMap"])[0]

    def getLabelmap(self, volumeNode):
        """ Labelmap of a volume, or None """
        for node in slicer.util.getNodesByClass("vtkMRMLLabelMapVolumeNode"):
            if self.isLinked(node, volumeNode):
                return node
        return None

    def linkLabelmap(self, labelmapNode, volumeNode):
        """ Make a labelmap the one of a volume """
        name = self.getLabelmapName(volumeNode)
        if any(node.GetName() == name and node != labelmapNode for node in slicer.util.getNodesByClass("vtkMRMLLabelMapVolumeNode")):
            # Slicer would propose the same file for both
            name = slicer.mrmlScene.GenerateUniqueName(name)
        labelmapNode.SetName(name)
        labelmapNode.SetNodeReferenceID(self.VOLUME_REFERENCE_ROLE, volumeNode.GetID())

    def unlinkLabelmap(self, labelmapNode, segmentationNode):
        """ The labelmap does not belong to a volume any more. The labels in the segmentation will be stored in a new one """
        for event in self.LABELMAP_EVENTS:
            self.removeObserver(labelmapNode, event, self._onLabelmapModified_)
        labelmapNode.SetNodeReferenceID(self.VOLUME_REFERENCE_ROLE, None)
        self.labelmapStates.pop(segmentationNode.GetID(), None)
        self.setModified(segmentationNode, True)

    def findLabelmap(self, volumeNode):
        """ Labelmap of a volume, that can also be a node that the user has loaded from a file.
        In the second case it is identified by its name, and only if there is no doubt about the volume
        :return: labelmap node or None
        """
        labelmapNode = self.getLabelmap(volumeNode)
        if labelmapNode is not None:
            return labelmapNode
        volumes = [node for node in SlicerUtil.getNodesByClass("vtkMRMLScalarVolumeNode") if node.GetName() == volumeNode.GetName()]
        candidates = [node for node in slicer.util.getNodesByClass("vtkMRMLLabelMapVolumeNode")
                      if node.GetName() == self.getLabelmapName(volumeNode) and not node.GetNodeReferenceID(self.VOLUME_REFERENCE_ROLE)]
        return candidates[0] if len(volumes) == 1 and len(candidates) == 1 else None

    def checkLabelmapValues(self, labelmapNode):
        """ Raise a ValueError if a labelmap does not contain labels (ex: a CT that was loaded as a labelmap) """
        if labelmapNode.GetImageData() is None:
            return
        array = slicer.util.arrayFromVolume(labelmapNode)
        if array.min() < 0 or (np.issubdtype(array.dtype, np.floating) and np.any(array != np.floor(array))):
            raise ValueError("The volume '{}' is not a labelmap, because it has values that are negative or not integer".format(
                labelmapNode.GetName()))

    ########## Changes
    def observeSegmentation(self, segmentationNode):
        """ Start detecting the changes in a segmentation """
        segmentation = segmentationNode.GetSegmentation()
        for event in (segmentation.SourceRepresentationModified, segmentation.SegmentRemoved):
            if not self.hasObserver(segmentation, event, self._onSegmentationModified_):
                self.addObserver(segmentation, event, self._onSegmentationModified_)

    def _onSegmentationModified_(self, segmentation, event):
        for node in self.getSegmentations():
            if node.GetSegmentation() == segmentation:
                self.setModified(node, True)
                if self.modifiedCallback is not None:
                    self.modifiedCallback(node)

    def isModified(self, segmentationNode):
        """ True if the segmentation has changes that are not in the labelmap """
        return self.modifiedSegmentations.get(segmentationNode.GetID(), True)

    def setModified(self, segmentationNode, modified):
        self.modifiedSegmentations[segmentationNode.GetID()] = modified

    def setUpdated(self, segmentationNode, labelmapNode):
        """ The segmentation and its labelmap have the same contents now. Start detecting the changes in the labelmap """
        self.setModified(segmentationNode, False)
        self.labelmapStates[segmentationNode.GetID()] = self._getLabelmapState_(labelmapNode)
        for event in self.LABELMAP_EVENTS:
            if not self.hasObserver(labelmapNode, event, self._onLabelmapModified_):
                self.addObserver(labelmapNode, event, self._onLabelmapModified_)

    @staticmethod
    def _getLabelmapState_(labelmapNode):
        """ Value that is different when the voxels of the labelmap are modified """
        image = labelmapNode.GetImageData()
        return labelmapNode.GetID(), image.GetMTime() if image is not None else None

    def isLabelmapModifiedOutside(self, segmentationNode, labelmapNode):
        """ True if the voxels of the labelmap were modified after it was read or written by this module """
        state = self.labelmapStates.get(segmentationNode.GetID())
        return state is not None and labelmapNode is not None and state != self._getLabelmapState_(labelmapNode)

    def _onLabelmapModified_(self, labelmapNode, event):
        segmentationNode = self.getSegmentation(labelmapNode.GetNodeReference(self.VOLUME_REFERENCE_ROLE))
        if segmentationNode is not None and self.modifiedCallback is not None \
                and self.isLabelmapModifiedOutside(segmentationNode, labelmapNode):
            self.modifiedCallback(segmentationNode)

    def hasLabels(self, segmentationNode):
        """ True if there is any voxel labelled in the segmentation """
        segmentation = segmentationNode.GetSegmentation()
        for segmentID in segmentation.GetSegmentIDs():
            if np.any(slicer.util.arrayFromSegmentInternalBinaryLabelmap(segmentationNode, segmentID)):
                return True
        return False


class CIP_ParenchymaSubtypeTrainingLabellingTest(ScriptedLoadableModuleTest):
    def __init__(self, *args, **kwargs):
        ScriptedLoadableModuleTest.__init__(self, *args, **kwargs)
        self.skipped = []       # Tests that were not run, and the reason

    def setUp(self):
        if slicer.util.mainWindow() is not None:
            # The tests create their own panel, and the one of the user would also react to the new volumes
            slicer.util.selectModule("Welcome")
        slicer.mrmlScene.Clear(0)
        self.folder = tempfile.mkdtemp(prefix="CIP_ParenchymaSubtypeTrainingLabelling")
        SlicerUtil.setSettingsDataFolderOverride(os.path.join(self.folder, "data"))
        self.setting = "CIP_ParenchymaSubtypeTrainingLabelling/SaveResultsDirectory"
        self.resultsSetting = slicer.app.settings().value(self.setting)
        slicer.app.settings().remove(self.setting)
        self.representation = None
        # Answer of the user to the questions
        self.answer = True
        self.questions = []

        def confirm(text, *args, **kwargs):
            self.questions.append(text)
            return self.answer
        self.originalConfirm = slicer.util.confirmYesNoDisplay
        slicer.util.confirmYesNoDisplay = confirm

    def tearDown(self):
        slicer.util.confirmYesNoDisplay = self.originalConfirm
        self._closeWidget()
        SlicerUtil.setSettingsDataFolderOverride(None)
        slicer.app.settings().remove(self.setting)
        if self.resultsSetting is not None:
            slicer.app.settings().setValue(self.setting, self.resultsSetting)
        shutil.rmtree(self.folder, ignore_errors=True)

    ########## Aux methods
    def _createWidget(self):
        self.representation = slicer.modules.cip_parenchymasubtypetraininglabelling.createNewWidgetRepresentation()
        return self.representation.self()

    def _closeWidget(self):
        if self.representation is not None:
            self.representation.self().cleanup()
            self.representation.deleteLater()
            self.representation = None

    def _createVolume(self, name, shape=(6, 8, 10), nodeClass="vtkMRMLScalarVolumeNode"):
        """ Volume with an oblique orientation """
        volumeNode = getattr(slicer, nodeClass)()
        volumeNode.SetName(name)
        slicer.util.updateVolumeFromArray(volumeNode, np.full(shape, -850, np.int16))
        volumeNode.SetSpacing(0.5, 0.75, 2)
        volumeNode.SetOrigin(10, -20, 30)
        volumeNode.SetIJKToRASDirections(-0.8, 0.6, 0, -0.6, -0.8, 0, 0, 0, 1)
        return slicer.mrmlScene.AddNode(volumeNode)

    def _hasViews(self, testName):
        """ The effects of the Segment Editor cannot be used without the slice views """
        if slicer.app.layoutManager() is None:
            self.skipped.append("{} (it needs the main window)".format(testName))
            return False
        return True

    @staticmethod
    def _select(widget, typeId=None, subtypeId=None, regionId=None):
        for group, value in ((widget.typesRadioButtonGroup, typeId), (widget.subtypesRadioButtonGroup, subtypeId),
                             (widget.regionsRadioButtonGroup, regionId)):
            if value is not None:
                group.button(value).click()

    @staticmethod
    def _paint(widget, region):
        """ Paint in the selected segment, in the same way as the effects of the editor
        :param region: slices of the numpy array
        """
        mask = np.zeros(slicer.util.arrayFromVolume(widget.currentVolumeLoaded).shape, np.uint8)
        mask[region] = 1
        effect = widget.editor.widget.activeEffect()
        ijkToRAS = vtk.vtkMatrix4x4()
        widget.currentVolumeLoaded.GetIJKToRASMatrix(ijkToRAS)
        image = slicer.vtkOrientedImageData()
        image.SetDimensions(*reversed(mask.shape))
        image.SetImageToWorldMatrix(ijkToRAS)
        image.AllocateScalars(vtk.VTK_UNSIGNED_CHAR, 1)
        image.GetPointData().SetScalars(vtk.util.numpy_support.numpy_to_vtk(mask.ravel(), deep=True))
        effect.modifySelectedSegmentByLabelmap(image, effect.ModificationModeAdd)

    def _readFile(self, filePath):
        """ Array and matrix of a file, without the module """
        node = slicer.util.loadLabelVolume(filePath, {"show": False})
        array = slicer.util.arrayFromVolume(node).copy()
        matrix = vtk.vtkMatrix4x4()
        node.GetIJKToRASMatrix(matrix)
        slicer.mrmlScene.RemoveNode(node)
        return array, slicer.util.arrayFromVTKMatrix(matrix)

    ########## Tests
    def test_labels(self):
        """ Values of the labelmap: type or subtype * 256 + region """
        logic = CIP_ParenchymaSubtypeTrainingLabellingLogic()
        for types, label in (((84, 0, 0), 21504), ((84, 6, 4), 1540), ((4, 16, 8), 4104), ((3, 100, 76), 25676), ((1, 0, 0), 256)):
            self.assertEqual(logic.getLabel(*types), label)
            self.assertEqual(logic.getTypes(label), types)
        self.assertIsNone(logic.getTypes(255))
        self.assertIsNone(logic.getTypes(97 << 8))
        # Names of the color table
        colorNode = logic.params.createColormapNode("colors")
        self.assertEqual([colorNode.GetColorName(label) for label in (0, 21504, 1540, 256)],
                         ["Background", "ILD", "ILD-Reticular (Ret)-Right Superior Lobe", "Normal parenchyma"])

    def test_workflow(self):
        """ Label two volumes, save them and continue working with the files """
        if not self._hasViews("test_workflow"):
            return
        widget = self._createWidget()
        volume1, volume2 = self._createVolume("case_10"), self._createVolume("case_11")
        widget.enter()
        widget.volumeSelector.setCurrentNode(volume1)
        self.assertEqual(widget.currentVolumeLoaded, volume1)
        folder = widget.saveResultsDirectoryButton.directory
        self.assertEqual(folder, os.path.join(self.folder, "data", "CIP_ParenchymaSubtypeTrainingLabelling", "results"))
        self._select(widget, typeId=84)
        self._select(widget, subtypeId=6, regionId=4)
        self._paint(widget, np.s_[1:3, 2:4, 3:6])
        self._select(widget, typeId=4)          # The subtype is "Any" again
        self._paint(widget, np.s_[2:4, 3:5, 5:8])
        expected1 = np.zeros((6, 8, 10), np.int16)
        expected1[1:3, 2:4, 3:6] = 6 * 256 + 4
        expected1[2:4, 3:5, 5:8] = 4 * 256 + 4      # Each voxel has only one label

        # Each volume has its own labels
        widget.volumeSelector.setCurrentNode(volume2)
        self._paint(widget, np.s_[0, 0, 0])
        expected2 = np.zeros((6, 8, 10), np.int16)
        expected2[0, 0, 0] = 4 * 256 + 4
        self.assertTrue(widget.saveResults())
        widget.volumeSelector.setCurrentNode(volume1)
        self.assertTrue(widget.saveResults())
        self.assertEqual((volume1.GetName(), volume2.GetName()), ("case_10", "case_11"))
        matrix = vtk.vtkMatrix4x4()
        volume1.GetIJKToRASMatrix(matrix)
        paths = [os.path.join(folder, "case_1{}_parenchymaTrainingLabelMap.nrrd".format(i)) for i in range(2)]
        for filePath, expected in zip(paths, (expected1, expected2)):
            array, fileMatrix = self._readFile(filePath)
            np.testing.assert_array_equal(array, expected)
            self.assertEqual(array.dtype, np.int16)
            np.testing.assert_allclose(fileMatrix, slicer.util.arrayFromVTKMatrix(matrix), atol=1e-6)
        self.assertEqual(self.questions, [])

        # The changes after saving are in the file when it is saved again
        self._paint(widget, np.s_[5, 7, 9])
        expected1[5, 7, 9] = 4 * 256 + 4
        self.assertTrue(widget.saveResults())
        np.testing.assert_array_equal(self._readFile(paths[0])[0], expected1)

        # Continue in another session
        slicer.mrmlScene.Clear(0)
        self.assertIsNone(widget.currentVolumeLoaded)
        self.assertFalse(widget.saveResults())
        volume1 = self._createVolume("case_10")
        self.assertEqual(widget.currentVolumeLoaded, volume1)
        self.answer = False
        self.assertFalse(widget.saveResults())      # Do not replace the previous work with an empty labelmap
        self.assertEqual(len(self.questions), 1)
        np.testing.assert_array_equal(self._readFile(paths[0])[0], expected1)
        self.assertTrue(widget.loadResults(paths[0]))
        self._select(widget, typeId=3, regionId=0)
        self._paint(widget, np.s_[0, 0, 0])
        expected1[0, 0, 0] = 3 * 256
        self.assertFalse(widget.loadResults(paths[0]))      # There are labels, and the answer is "no"
        self.assertTrue(widget.saveResults())
        np.testing.assert_array_equal(self._readFile(paths[0])[0], expected1)
        self.assertEqual(len(self.questions), 2)

        # Files that are not valid
        self.answer = True
        self.assertFalse(widget.loadResults(os.path.join(self.folder, "doesNotExist.nrrd")))
        other = self._createVolume("other", (3, 4, 5), "vtkMRMLLabelMapVolumeNode")
        otherPath = os.path.join(self.folder, "other.nrrd")
        slicer.util.saveNode(other, otherPath)
        self.assertFalse(widget.loadResults(otherPath))
        np.testing.assert_array_equal(slicer.util.arrayFromVolume(widget.updateLabelmap()), expected1)
        # The folder cannot be created
        fileName = os.path.join(self.folder, "file")
        open(fileName, "w").close()
        widget.saveResultsDirectoryButton.directory = os.path.join(fileName, "results")
        self.assertFalse(widget.saveResults())

    def _wait(self, condition):
        """ Wait until a condition is met (10 seconds as maximum) """
        end = time.time() + 10
        while not condition() and time.time() < end:
            slicer.app.processEvents()
        self.assertTrue(condition())

    def test_updateLabelmapAfterPainting(self):
        """ The labelmap node is updated without pressing any button, so it can be saved from the menu of Slicer at any moment """
        if not self._hasViews("test_updateLabelmapAfterPainting"):
            return
        widget = self._createWidget()
        volumeNode = self._createVolume("case")
        widget.enter()
        self.assertIsNone(widget.logic.getLabelmap(volumeNode))
        expected = np.zeros((6, 8, 10), np.int16)
        for typeId, region in ((1, np.s_[1:3, 2:4, 3:6]), (4, np.s_[4, 4, 4])):
            self._select(widget, typeId=typeId)
            self._paint(widget, region)
            expected[region] = typeId * 256
            self._wait(lambda: not widget.logic.isModified(widget.editor.segmentationNode))
            filePath = os.path.join(self.folder, "labelmap.nrrd")
            self.assertTrue(slicer.util.saveNode(widget.logic.getLabelmap(volumeNode), filePath))
            np.testing.assert_array_equal(self._readFile(filePath)[0], expected)
        # The timer does nothing after the module or the scene is closed
        for action in (widget.exit, lambda: slicer.mrmlScene.Clear(0)):
            widget.enter()
            self._paint(widget, np.s_[0, 0, 0])
            self.assertTrue(widget.labelmapTimer.isActive())
            action()
            self.assertFalse(widget.labelmapTimer.isActive())

    def test_labelmapModifiedOutside(self):
        """ The changes that a script or another module make in the labelmap are used, and never overwritten """
        if not self._hasViews("test_labelmapModifiedOutside"):
            return
        widget = self._createWidget()
        volumeNode = self._createVolume("case")
        other = self._createVolume("other")
        widget.enter()
        widget.volumeSelector.setCurrentNode(volumeNode)
        self._select(widget, typeId=1)
        self._paint(widget, np.s_[1:3, 2:4, 3:6])
        labelmapNode = widget.updateLabelmap()
        expected = slicer.util.arrayFromVolume(labelmapNode).copy()

        def modify(region, label):
            slicer.util.arrayFromVolume(labelmapNode)[region] = label
            slicer.util.arrayFromVolumeModified(labelmapNode)

        # It is loaded in the editor without pressing any button
        expected[1] = 0
        expected[5] = 1540
        modify(np.s_[1], 0)
        modify(np.s_[5], 1540)
        self._wait(lambda: 1540 in widget.editor.getLabels())
        self.assertEqual(widget.editor.currentLabel, 256)
        self._paint(widget, np.s_[0, 0, 0])
        expected[0, 0, 0] = 256
        self.assertEqual(widget.updateLabelmap(), labelmapNode)
        np.testing.assert_array_equal(slicer.util.arrayFromVolume(labelmapNode), expected)
        # Modified while the user is in other module or volume
        for leave, comeBack in ((widget.exit, widget.enter), (lambda: widget.volumeSelector.setCurrentNode(other),
                                                              lambda: widget.volumeSelector.setCurrentNode(volumeNode))):
            leave()
            expected[4, 4] += 256
            modify(np.s_[4, 4], expected[4, 4])
            comeBack()
            self._wait(lambda: not widget.labelmapTimer.isActive())
            self._paint(widget, np.s_[3, 3, 3])
            expected[3, 3, 3] = 256
            self.assertEqual(widget.updateLabelmap(), labelmapNode)
            np.testing.assert_array_equal(slicer.util.arrayFromVolume(labelmapNode), expected)

        # Modified at the same time in both places: nothing is lost
        self._paint(widget, np.s_[0, 1, 1])
        modify(np.s_[2, 2, 2], 9999)
        outside = slicer.util.arrayFromVolume(labelmapNode).copy()
        expected[0, 1, 1] = 256
        with unittest.mock.patch("slicer.util.warningDisplay") as warningDisplay:
            self.assertTrue(widget.saveResults())
            self.assertEqual(warningDisplay.call_count, 1)
        filePath = os.path.join(widget.saveResultsDirectoryButton.directory, "case_parenchymaTrainingLabelMap.nrrd")
        np.testing.assert_array_equal(self._readFile(filePath)[0], expected)
        np.testing.assert_array_equal(slicer.util.arrayFromVolume(labelmapNode), outside)
        previousNode, labelmapNode = labelmapNode, widget.logic.getLabelmap(volumeNode)
        self.assertNotEqual(previousNode, labelmapNode)
        self.assertNotEqual(previousNode.GetName(), labelmapNode.GetName())

        # The new contents are not valid
        modify(np.s_[2, 2, 2], -1000)
        with unittest.mock.patch("slicer.util.warningDisplay") as warningDisplay:
            np.testing.assert_array_equal(slicer.util.arrayFromVolume(widget.updateLabelmap()), expected)
            self.assertEqual(warningDisplay.call_count, 1)
        self.assertEqual(slicer.util.arrayFromVolume(labelmapNode)[2, 2, 2], -1000)

    def test_loadCT(self):
        """ The labels and the file are kept when the user tries to load the file of the CT as the results """
        if not self._hasViews("test_loadCT"):
            return
        widget = self._createWidget()
        volumeNode = self._createVolume("case")
        ctPath = os.path.join(self.folder, "ct.nrrd")
        slicer.util.saveNode(volumeNode, ctPath)
        widget.enter()
        self._select(widget, typeId=1)
        self._paint(widget, np.s_[1:3, 2:4, 3:6])
        self.assertTrue(widget.saveResults())
        filePath = os.path.join(widget.saveResultsDirectoryButton.directory, "case_parenchymaTrainingLabelMap.nrrd")
        self._paint(widget, np.s_[4, 4, 4])
        expected = np.zeros((6, 8, 10), np.int16)
        expected[1:3, 2:4, 3:6] = expected[4, 4, 4] = 256
        labelmapNode = widget.logic.getLabelmap(volumeNode)
        with unittest.mock.patch("slicer.util.errorDisplay") as errorDisplay:
            self.assertFalse(widget.loadResults(ctPath))
            self.assertEqual(errorDisplay.call_count, 1)
        self.assertEqual(widget.logic.getLabelmap(volumeNode), labelmapNode)
        self.assertEqual(widget.editor.currentLabel, 256)
        self.assertEqual(slicer.mrmlScene.GetNumberOfNodesByClass("vtkMRMLLabelMapVolumeNode"), 1)
        self.assertTrue(widget.saveResults())
        np.testing.assert_array_equal(self._readFile(filePath)[0], expected)

    def test_selection(self):
        """ The panel and the editor always have the same label """
        if not self._hasViews("test_selection"):
            return
        widget = self._createWidget()
        self._createVolume("case")
        widget.enter()
        self.assertEqual(widget.editor.currentLabel, 84 * 256)
        self._select(widget, typeId=4)
        self._select(widget, subtypeId=16, regionId=8)
        self.assertEqual(widget.editor.currentLabel, 16 * 256 + 8)
        self.assertEqual(widget.editor.widget.activeEffect().name, "Paint")
        # Select a segment in the table of the editor
        widget.editor.widget.setCurrentSegmentID(widget.editor.getSegmentID(84 * 256))
        self.assertEqual(widget.getSelectedLabel(), 84 * 256)
        widget.editor.widget.setCurrentSegmentID(widget.editor.getSegmentID(16 * 256 + 8))
        self.assertEqual((widget.typesRadioButtonGroup.checkedId(), widget.subtypesRadioButtonGroup.checkedId(),
                          widget.regionsRadioButtonGroup.checkedId()), (4, 16, 8))
        # The ILD nodules and the nodules have the same value
        self._select(widget, typeId=84, regionId=0)
        self._select(widget, subtypeId=86)
        self.assertEqual(widget.editor.currentLabel, 86 * 256)
        self.assertEqual(widget.typesRadioButtonGroup.checkedId(), 84)

    def test_enterExitScene(self):
        """ The labels are not lost when the module is closed or when the scene is saved """
        if not self._hasViews("test_enterExitScene"):
            return
        widget = self._createWidget()
        volumeNode = self._createVolume("case")
        self._createVolume("other")
        # A labelmap that the user loaded before
        labelmapNode = self._createVolume("case_parenchymaTrainingLabelMap", nodeClass="vtkMRMLLabelMapVolumeNode")
        array = np.zeros((6, 8, 10), np.int16)
        array[1, 1, 1], array[2, 2, 2] = 1540, 9999
        slicer.util.updateVolumeFromArray(labelmapNode, array)
        widget.enter()
        widget.volumeSelector.setCurrentNode(volumeNode)
        self._select(widget, typeId=1, regionId=0)
        self._paint(widget, np.s_[3, 3, 3])
        array[3, 3, 3] = 256
        widget.exit()
        self.assertEqual(widget.logic.getLabelmap(volumeNode), labelmapNode)
        np.testing.assert_array_equal(slicer.util.arrayFromVolume(labelmapNode), array)
        interactionNode = slicer.app.applicationLogic().GetInteractionNode()
        self.assertEqual(interactionNode.GetCurrentInteractionMode(), interactionNode.ViewTransform)
        self.assertIsNone(widget.editor.widget.activeEffect())

        # Reload the module
        logic = widget.logic
        widget.enter()
        self._closeWidget()
        self.assertEqual((widget.observers, logic.Observations), ([], []))
        widget = self._createWidget()
        widget.enter()
        widget.volumeSelector.setCurrentNode(volumeNode)
        self.assertEqual(widget.editor.segmentationNode, logic.getSegmentation(volumeNode))
        # The selection of the panel does not change when a segmentation is loaded
        self.assertEqual((widget.getSelectedLabel(), widget.editor.currentLabel), (84 * 256, 84 * 256))
        self._select(widget, typeId=1)
        self._paint(widget, np.s_[4, 4, 4])
        array[4, 4, 4] = 256

        # The scene is saved without leaving the module
        scenePath = os.path.join(self.folder, "scene.mrb")
        self.assertTrue(slicer.util.saveScene(scenePath))
        slicer.mrmlScene.Clear(0)
        slicer.util.loadScene(scenePath)
        volumes = dict((node.GetName(), node) for node in SlicerUtil.getNodesByClass("vtkMRMLScalarVolumeNode"))
        self.assertEqual(sorted(volumes), ["case", "other"])
        widget.volumeSelector.setCurrentNode(volumes["other"])
        widget.volumeSelector.setCurrentNode(volumes["case"])
        self.assertEqual(len(widget.logic.getSegmentations()), 2)
        self.assertTrue(widget.editor.segmentationNode.GetDisplayVisibility())
        self.assertFalse(widget.logic.getSegmentation(volumes["other"]).GetDisplayVisibility())
        np.testing.assert_array_equal(slicer.util.arrayFromVolume(widget.updateLabelmap()), array)

        # Remove the volume that is being edited
        slicer.mrmlScene.RemoveNode(volumes["case"])
        self.assertEqual(widget.currentVolumeLoaded, volumes["other"])
        self._paint(widget, np.s_[0, 0, 0])
        self.assertEqual(np.count_nonzero(slicer.util.arrayFromVolume(widget.updateLabelmap())), 1)

    def test_sameName(self):
        """ The file of a volume is not replaced with the one of another volume with the same name without asking """
        widget = self._createWidget()
        volume1, volume2 = self._createVolume("case"), self._createVolume("case")
        widget.enter()
        widget.volumeSelector.setCurrentNode(volume1)
        self.assertTrue(widget.saveResults())
        self.assertTrue(widget.saveResults())
        self.assertEqual(self.questions, [])
        widget.volumeSelector.setCurrentNode(volume2)
        self.answer = False
        self.assertFalse(widget.saveResults())
        self.assertEqual(len(self.questions), 1)

    def test_transform(self):
        """ The labels do not move to other voxels when a transform is applied to the volume """
        if not self._hasViews("test_transform"):
            return
        widget = self._createWidget()
        volumeNode = self._createVolume("case")
        transformNode = slicer.mrmlScene.AddNewNodeByClass("vtkMRMLLinearTransformNode")
        transformNode.SetMatrixTransformToParent(
            slicer.util.vtkMatrixFromArray(np.array([[0, -1, 0, 500], [1, 0, 0, 20], [0, 0, 1, 7], [0, 0, 0, 1]], float)))
        expected = np.zeros((6, 8, 10), np.int16)
        widget.enter()
        self._select(widget, typeId=1)
        self._paint(widget, np.s_[1:3, 2:4, 3:6])
        expected[1:3, 2:4, 3:6] = 256
        np.testing.assert_array_equal(slicer.util.arrayFromVolume(widget.updateLabelmap()), expected)
        for transformID in (transformNode.GetID(), None):
            volumeNode.SetAndObserveTransformNodeID(transformID)
            labelmapNode = widget.updateLabelmap()
            np.testing.assert_array_equal(slicer.util.arrayFromVolume(labelmapNode), expected)
            self.assertEqual(labelmapNode.GetTransformNodeID(), transformID)
            self.assertEqual(widget.editor.segmentationNode.GetTransformNodeID(), transformID)

        # A labelmap with another transform is not valid, and the current labels are kept
        volumeNode.SetAndObserveTransformNodeID(None)
        other = self._createVolume("other", nodeClass="vtkMRMLLabelMapVolumeNode")
        other.SetAndObserveTransformNodeID(transformNode.GetID())
        self.assertFalse(widget.loadLabelmap(other))
        np.testing.assert_array_equal(slicer.util.arrayFromVolume(widget.updateLabelmap()), expected)

        # Load a labelmap for a volume that already has a transform
        volumeNode.SetAndObserveTransformNodeID(transformNode.GetID())
        self.assertTrue(widget.saveResults())
        filePath = os.path.join(widget.saveResultsDirectoryButton.directory, "case_parenchymaTrainingLabelMap.nrrd")
        self.assertTrue(widget.loadResults(filePath))
        np.testing.assert_array_equal(slicer.util.arrayFromVolume(widget.updateLabelmap()), expected)
        self.assertEqual(volumeNode.GetTransformNodeID(), transformNode.GetID())
        self.assertEqual(widget.updateLabelmap().GetTransformNodeID(), transformNode.GetID())
        widget.logic.setModified(widget.editor.segmentationNode, True)
        np.testing.assert_array_equal(slicer.util.arrayFromVolume(widget.updateLabelmap()), expected)

        # The labels are kept, and the user is told, when they do not match the volume any more
        slicer.util.updateVolumeFromArray(volumeNode, np.zeros((7, 8, 10), np.int16))
        self.assertFalse(widget.saveResults())
        with unittest.mock.patch("slicer.util.errorDisplay") as errorDisplay:
            widget.volumeSelector.setCurrentNode(self._createVolume("case2"))
            self.assertEqual(errorDisplay.call_count, 1)
        self.assertEqual(widget.currentVolumeLoaded.GetName(), "case2")
        self.assertTrue(widget.logic.hasLabels(widget.logic.getSegmentation(volumeNode)))

    def test_mouse(self):
        """ Paint and erase with the mouse in the axial view """
        if not self._hasViews("test_mouse"):
            return
        SlicerUtil.changeLayoutToFourUp()
        widget = self._createWidget()
        self._createVolume("case", (6, 80, 100))
        widget.enter()
        SlicerUtil.centerAllVolumes()
        slicer.app.processEvents()
        self._select(widget, typeId=4)
        self._select(widget, subtypeId=16, regionId=8)
        interactor = slicer.app.layoutManager().sliceWidget("Red").sliceView().interactor()

        def click():
            # Always in the center: the size of the view can change if the main window has just been resized
            width, height = interactor.GetSize()
            interactor.SetEventInformation(width // 2, height // 2)
            for event in ("MouseMoveEvent", "LeftButtonPressEvent", "LeftButtonReleaseEvent"):
                interactor.InvokeEvent(event)
            slicer.app.processEvents()
        click()
        array = slicer.util.arrayFromVolume(widget.updateLabelmap())
        self.assertEqual(np.unique(array).tolist(), [0, 16 * 256 + 8])
        self.assertEqual(len(np.unique(np.nonzero(array)[0])), 1)       # Only the slice that is displayed
        widget.editor.setActiveEffect("Erase")
        click()
        self.assertFalse(np.any(slicer.util.arrayFromVolume(widget.updateLabelmap())))
