'''Module to label the parenchyma of a CT: the user paints regions of the image, and each voxel gets the type, subtype and region that are
selected in the panel. It uses the same types as CIP_ParenchymaSubtypeTraining, but the result is a labelmap.
First version: Jorge Onieva (ACIL, jonieva@bwh.harvard.edu). 11/2014'''

import os, sys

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
            self.updateLabelmap()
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

    def _editSegmentation_(self, volumeNode):
        """ Use the segmentation of a volume in the editor, creating it if necessary """
        segmentationNode = self.logic.getSegmentation(volumeNode)
        if segmentationNode is None:
            segmentationNode = slicer.mrmlScene.AddNewNodeByClass("vtkMRMLSegmentationNode")
            self.logic.linkSegmentation(segmentationNode, volumeNode)
            labelmapNode = self.logic.findLabelmap(volumeNode)
            try:
                self._loadInEditor_(labelmapNode, segmentationNode)
                if labelmapNode is not None:
                    self.logic.linkLabelmap(labelmapNode, volumeNode)
            except ValueError as ex:
                slicer.util.errorDisplay("The labelmap will not be used. {}".format(ex))
                self._loadInEditor_(None, segmentationNode)
        else:
            self.logic.followVolumeTransform(segmentationNode, volumeNode)
            self.editor.widget.setSegmentationNode(segmentationNode)
            self.editor.widget.setSourceVolumeNode(volumeNode)

    def _loadInEditor_(self, labelmapNode, segmentationNode):
        """ Start editing a labelmap of the current volume. The voxels must be the same, without taking the transforms into account:
        the files do not have them, and Slicer always reports a mismatch when the volumes have one, although it is the same.
        If the labelmap is not valid it raises a ValueError, and nothing is modified
        :param labelmapNode: labelmap node, or None to start with an empty segmentation
        :param segmentationNode: segmentation of the current volume
        """
        transformID = self.currentVolumeLoaded.GetTransformNodeID()
        labelmapTransformID = None if labelmapNode is None else labelmapNode.GetTransformNodeID()
        if labelmapTransformID not in (None, transformID):
            raise ValueError("The transform of the labelmap {} is not the one of the volume {}".format(
                labelmapNode.GetName(), self.currentVolumeLoaded.GetName()))
        self.currentVolumeLoaded.SetAndObserveTransformNodeID(None)
        if labelmapNode is not None:
            labelmapNode.SetAndObserveTransformNodeID(None)
        try:
            self.editor.loadLabelmap(labelmapNode, segmentationNode)
            labelmapTransformID = transformID
        finally:
            self.currentVolumeLoaded.SetAndObserveTransformNodeID(transformID)
            if labelmapNode is not None:
                labelmapNode.SetAndObserveTransformNodeID(labelmapTransformID)

    def updateLabelmap(self):
        """ Copy the segmentation to the labelmap node of the current volume, if there are changes
        :return: labelmap node
        """
        segmentationNode, volumeNode = self.editor.segmentationNode, self.currentVolumeLoaded
        if segmentationNode is None or self.editor.sourceVolume is None:
            # The volume was removed
            return None
        labelmapNode = self.logic.getLabelmap(volumeNode)
        if labelmapNode is None or self.logic.isModified(segmentationNode):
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
            self.logic.setModified(segmentationNode, False)
        return labelmapNode

    def loadLabelmap(self, labelmapNode):
        """ Replace the segmentation of the current volume with the contents of a labelmap
        :param labelmapNode: labelmap node. It becomes the labelmap of the volume
        :return: True if the labelmap was loaded. Otherwise, the user has already been informed
        """
        previousLabelmapNode = self.logic.getLabelmap(self.currentVolumeLoaded)
        self.isLoadingLabels = True
        try:
            self._loadInEditor_(labelmapNode, self.editor.segmentationNode)
        except ValueError as ex:
            slicer.util.errorDisplay(str(ex))
            return False
        finally:
            self.isLoadingLabels = False
        if previousLabelmapNode is not None and previousLabelmapNode != labelmapNode:
            slicer.mrmlScene.RemoveNode(previousLabelmapNode)
        self.logic.linkLabelmap(labelmapNode, self.currentVolumeLoaded)
        self.logic.setModified(self.editor.segmentationNode, False)
        self.selectCurrentLabel()
        return True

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
        if self.isEntered and slicer.app.layoutManager() is not None:
            # The effects of Slicer need the slice views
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
        self.updateLabelmap()
        self.editor.exit()

    def cleanup(self):
        if self.isEntered:
            self.exit()
        for observer in self.observers:
            slicer.mrmlScene.RemoveObserver(observer)
        self.observers = []
        self.logic.removeObservers()
        self.editor.cleanup()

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

    def __init__(self):
        """Constructor. """
        ScriptedLoadableModuleLogic.__init__(self)
        VTKObservationMixin.__init__(self)
        self.params = SubtypingParameters()
        self.modifiedSegmentations = {}     # Segmentation id: False if the labelmap has the same contents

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
        self.followVolumeTransform(segmentationNode, volumeNode)

    def followVolumeTransform(self, segmentationNode, volumeNode):
        """ Apply always the transform of a volume to its segmentation (ex: Slicer adds one to the CTs with a variable distance
        between slices). Otherwise, the labels would be in other voxels, or out of the volume """
        if segmentationNode.GetTransformNodeID() != volumeNode.GetTransformNodeID():
            segmentationNode.SetAndObserveTransformNodeID(volumeNode.GetTransformNodeID())
            self.setModified(segmentationNode, True)
        if not self.hasObserver(volumeNode, volumeNode.TransformModifiedEvent, self._onVolumeTransformModified_):
            self.addObserver(volumeNode, volumeNode.TransformModifiedEvent, self._onVolumeTransformModified_)

    def _onVolumeTransformModified_(self, volumeNode, event):
        segmentationNode = self.getSegmentation(volumeNode)
        if segmentationNode is not None:
            self.followVolumeTransform(segmentationNode, volumeNode)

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
        labelmapNode.SetName(self.getLabelmapName(volumeNode))
        labelmapNode.SetNodeReferenceID(self.VOLUME_REFERENCE_ROLE, volumeNode.GetID())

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

    def isModified(self, segmentationNode):
        """ True if the segmentation has changes that are not in the labelmap """
        return self.modifiedSegmentations.get(segmentationNode.GetID(), True)

    def setModified(self, segmentationNode, modified):
        self.modifiedSegmentations[segmentationNode.GetID()] = modified

    def hasLabels(self, segmentationNode):
        """ True if there is any voxel labelled in the segmentation """
        segmentation = segmentationNode.GetSegmentation()
        for segmentID in segmentation.GetSegmentIDs():
            if np.any(slicer.util.arrayFromSegmentInternalBinaryLabelmap(segmentationNode, segmentID)):
                return True
        return False
