import os
import logging
import re
from shutil import copyfile
import time
import xml.etree.ElementTree as et
from collections import OrderedDict

import numpy as np
import vtk, qt, ctk, slicer
from slicer.ScriptedLoadableModule import *
from slicer.util import VTKObservationMixin

from CIP.logic.SlicerUtil import SlicerUtil
from CIP.logic import Util
from CIP.logic import geometry_topology_data as gtd

#
# CIP_PointsLabelling
#
class CIP_PointsLabelling(ScriptedLoadableModule):
    """Uses ScriptedLoadableModule base class, available at:
    https://github.com/Slicer/Slicer/blob/master/Base/Python/slicer/ScriptedLoadableModule.py
    """
    def __init__(self, parent):
        ScriptedLoadableModule.__init__(self, parent)
        self.parent.title = "Points labelling"
        self.parent.categories = SlicerUtil.CIP_ModulesCategory
        self.parent.dependencies = [SlicerUtil.CIP_ModuleName]
        self.parent.contributors = ["Jorge Onieva (jonieva@bwh.harvard.edu)", "Applied Chest Imaging Laboratory", "Brigham and Women's Hospital"]
        self.parent.helpText = """Training for a subtype of emphysema done quickly by an expert"""
        self.parent.acknowledgementText = SlicerUtil.ACIL_AcknowledgementText
        self.parent.hidden = True  # Hide the module. It just works as a parent for child modules

#
# CIP_PointsLabellingWidget
#
class CIP_PointsLabellingWidget(ScriptedLoadableModuleWidget):
    """Uses ScriptedLoadableModuleWidget base class, available at:
    https://github.com/Slicer/Slicer/blob/master/Base/Python/slicer/ScriptedLoadableModule.py
    """

    def __init__(self, parent):
        ScriptedLoadableModuleWidget.__init__(self, parent)

        from functools import partial
        def __onNodeAddedObserver__(self, caller, eventId, callData):
            """Node added to the Slicer scene"""
            # The volumes of a scene are handled when all the nodes have been loaded (see __onSceneImported__)
            if callData.GetClassName() == 'vtkMRMLScalarVolumeNode' and self.isEntered \
                    and not caller.IsImporting() and not callData.GetHideFromEditors():
                self.__onNewVolumeLoaded__(callData)
            # elif callData.GetClassName() == 'vtkMRMLLabelMapVolumeNode':
            #     self.__onNewLabelmapLoaded__(callData)


        self.__onNodeAddedObserver__ = partial(__onNodeAddedObserver__, self)
        self.__onNodeAddedObserver__.CallDataType = vtk.VTK_OBJECT
        self.additionalFileTypes = OrderedDict()
        self.observers = []
        self.isEntered = False      # The module is the one that is displayed

        self.customFileName = None

    def _initLogic_(self):
        """Create a new logic object for the plugin"""
        self.logic = CIP_PointsLabellingLogic()


    def setup(self):
        """This is called one time when the module GUI is initialized
        """
        ScriptedLoadableModuleWidget.setup(self)

        # Create objects that can be used anywhere in the module. Example: in most cases there should be just one
        # object of the logic class
        self._initLogic_()
        self.currentVolumeLoaded = None
        self.blockNodeEvents = False

        ##########
        # Volume selection
        self.volumeSelectionCollapsibleButton = ctk.ctkCollapsibleButton()
        self.volumeSelectionCollapsibleButton.text = "Volume selection"
        self.layout.addWidget(self.volumeSelectionCollapsibleButton)
        self.volumeSelectionLayout = qt.QFormLayout(self.volumeSelectionCollapsibleButton)

        # Node selector
        # volumeLabel = qt.QLabel("Active volume: ")
        # volumeLabel.setStyleSheet("margin-left:5px")
        # self.mainLayout.addWidget(volumeLabel, 0, 0)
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
        # self.volumeSelector.setFixedWidth(250)
        # self.volumeSelector.setStyleSheet("margin: 15px 0")
        # self.volumeSelector.selectNodeUponCreation = False
        #self.volumeSelectionLayout.addWidget(self.volumeSelector, 0, 1, 1, 3)
        self.volumeSelectionLayout.addRow("Active volume:", self.volumeSelector)
        self.volumeSelector.connect('currentNodeChanged(vtkMRMLNode*)', self.__onCurrentNodeChanged__)

        ##########
        # Main area
        self.mainAreaCollapsibleButton = ctk.ctkCollapsibleButton()
        self.mainAreaCollapsibleButton.text = "Main area"
        self.layout.addWidget(self.mainAreaCollapsibleButton, SlicerUtil.ALIGNMENT_VERTICAL_TOP)
        self.mainLayout = qt.QGridLayout(self.mainAreaCollapsibleButton)



        # Radio buttons frame. This will be filled by every child module
        self.radioButtonsFrame = qt.QFrame()
        self.mainLayout.addWidget(self.radioButtonsFrame, 2, 0, 1, 3, SlicerUtil.ALIGNMENT_VERTICAL_TOP)


        # Load caselist button
        self.loadButton = ctk.ctkPushButton()
        self.loadButton.text = "Load fiducials file"
        self.loadButton.setIcon(qt.QIcon("{0}/open_file.png".format(SlicerUtil.CIP_ICON_DIR)))
        self.loadButton.setIconSize(qt.QSize(20, 20))
        self.loadButton.setFixedWidth(135)
        self.mainLayout.addWidget(self.loadButton, 3, 0)
        self.loadButton.connect('clicked()', self.openFiducialsFile)

        # Remove fiducial button
        self.removeLastFiducialButton = ctk.ctkPushButton()
        self.removeLastFiducialButton.text = "Remove last fiducial"
        self.removeLastFiducialButton.toolTip = "Remove the last fiducial added"
        self.removeLastFiducialButton.setIcon(qt.QIcon("{0}/delete.png".format(SlicerUtil.CIP_ICON_DIR)))
        self.removeLastFiducialButton.setIconSize(qt.QSize(20, 20))
        self.removeLastFiducialButton.setFixedWidth(200)
        self.mainLayout.addWidget(self.removeLastFiducialButton, 3, 1)
        self.removeLastFiducialButton.connect('clicked()', self.__onRemoveLastFiducialButtonClicked__)


        # Save results button
        self.saveResultsButton = ctk.ctkPushButton()
        self.saveResultsButton.setText("Save markups")
        self.saveResultsButton.toolTip = "Save the markups in the specified directory"
        self.saveResultsButton.setIcon(qt.QIcon("{0}/Save.png".format(SlicerUtil.CIP_ICON_DIR)))
        self.saveResultsButton.setIconSize(qt.QSize(20,20))
        self.saveResultsButton.setFixedWidth(135)
        self.mainLayout.addWidget(self.saveResultsButton, 4, 0)
        self.saveResultsButton.connect('clicked()', self.__onSaveResultsButtonClicked__)


        # Save results directory button
        defaultPath = os.path.join(SlicerUtil.getSettingsDataFolder(self.moduleName), "results")     # Assign a default path for the results
        path = SlicerUtil.settingGetOrSetDefault(self.moduleName, "SaveResultsDirectory", defaultPath)
        self.saveResultsDirectoryButton = ctk.ctkDirectoryButton()
        self.saveResultsDirectoryButton.directory = path
        self.saveResultsDirectoryButton.setMaximumWidth(375)
        self.mainLayout.addWidget(self.saveResultsDirectoryButton, 4, 1, 1, 2)
        self.saveResultsDirectoryButton.connect("directoryChanged (QString)", self.__onSaveResultsDirectoryChanged__)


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
            for key,value in self.additionalFileTypes.items():
                self.caseNavigatorWidget.additionalFileTypes[key] = value
            self.caseNavigatorWidget.setup()
            # Listen for the event of loading a new labelmap
            # self.caseNavigatorWidget.addObservable(self.caseNavigatorWidget.EVENT_LABELMAP_LOADED, self.__onNewILDClassificationLabelmapLoaded__)
            self.caseNavigatorWidget.addObservable(self.caseNavigatorWidget.EVENT_BUNDLE_CASE_FINISHED, self._onFinishCaseBundleLoad_)


        self.layout.addStretch()

        # Extra Connections
        self._createSceneObservers_()
        # When the module is reloaded, Slicer does not call "enter" although the module is displayed
        qt.QTimer.singleShot(0, self._enterIfSelected_)

    def _enterIfSelected_(self):
        if not self.isEntered and self.observers and slicer.util.mainWindow() is not None \
                and slicer.util.selectedModule() == self.moduleName:
            self.enter()

    def _createSceneObservers_(self):
        """
        Create the observers for the scene in this module
        """
        self.observers = []
        self.observers.append(
            slicer.mrmlScene.AddObserver(slicer.vtkMRMLScene.NodeAddedEvent, self.__onNodeAddedObserver__))
        self.observers.append(slicer.mrmlScene.AddObserver(slicer.vtkMRMLScene.EndCloseEvent, self.__onSceneClosed__))
        self.observers.append(slicer.mrmlScene.AddObserver(slicer.vtkMRMLScene.EndImportEvent, self.__onSceneImported__))

    def saveResultsCurrentNode(self):
        """ Get current active node and save the xml fiducials file
        :return: True if the file was saved. Otherwise, the user has already been informed
        """
        if self.currentVolumeLoaded is None:
            slicer.util.warningDisplay("Please load a volume first")
            return False
        d = self.saveResultsDirectoryButton.directory
        if not os.path.isdir(d):
            # Ask the user if he wants to create the folder
            if not slicer.util.confirmYesNoDisplay("The directory '{0}' does not exist. Do you want to create it?".format(d),
                                                   windowTitle="Create directory?"):
                # Abort process
                SlicerUtil.logDevelop("Saving results process aborted", includePythonConsole=True)
                return False
            try:
                os.makedirs(d)
                # Make sure that everybody has write permissions (sometimes there are problems because of umask)
                os.chmod(d, 0o777)
            except OSError as ex:
                slicer.util.errorDisplay("The results were not saved.\nThe folder '{0}' could not be created: {1}.\n"
                                         "Please select a valid directory".format(d, ex), windowTitle="Directory incorrect")
                return False

        if SlicerUtil.isSlicerACILLoaded():
            question = qt.QMessageBox.question(slicer.util.mainWindow(), "Save results remotely?",
                    "Your results will be saved locally. Do you also want to save your results in your remote server? (MAD, etc.)",
                    qt.QMessageBox.Yes | qt.QMessageBox.No | qt.QMessageBox.Cancel)
            if question == qt.QMessageBox.Cancel:
                return False
            saveInRemoteRepo = question == qt.QMessageBox.Yes
        else:
            saveInRemoteRepo = False

        try:
            if not self.customFileName:
                fileName = self.currentVolumeLoaded.GetName() + Util.file_conventions_extensions[self.logic._xmlFileExtensionKey_]
            else:
                fileName = self.customFileName

            localFilePath = os.path.join(d, fileName)
            try:
                isSameVolume = self.logic.isGeometryCompatible(self.currentVolumeLoaded, localFilePath)
            except (et.ParseError, ValueError, AttributeError):
                # It is not a valid file of fiducials
                isSameVolume = False
            if not isSameVolume and not slicer.util.confirmYesNoDisplay(
                    "The file '{0}' already exists, and it was not saved for this volume (it has another size or position, or it cannot "
                    "be read). Do you want to replace it?\n(A copy of the current file will be kept in the same folder)"
                    .format(localFilePath)):
                return False
            self.logic.saveCurrentFiducials(localFilePath, caseNavigatorWidget=self.caseNavigatorWidget,
                                            callbackFunction=self.uploadFileResult, saveInRemoteRepo=saveInRemoteRepo,
                                            volumeNode=self.currentVolumeLoaded)
        except Exception as ex:
            Util.print_last_exception()
            slicer.util.errorDisplay("The results were not saved: {0}".format(ex), windowTitle="Error when saving the results")
            return False
        slicer.util.infoDisplay("The results have been saved in '{0}'".format(localFilePath), windowTitle="Results saved")
        return True

    def uploadFileResult(self, result):
        """Callback method that will be invoked by the CaseNavigator after uploading a file remotely"""
        if result != Util.OK:
            slicer.util.warningDisplay(
                "There was an error when uploading the fiducials file. This doesn't mean that your file wasn't saved locally!\n" +
                "Please review the console for more information", windowTitle="Error when uploading fiducials")

    def openFiducialsFile(self):
        volumeNode = self.currentVolumeLoaded
        if volumeNode is None:
            slicer.util.warningDisplay('Please load a volume first', windowTitle='Select a volume')
            return

        f = qt.QFileDialog.getOpenFileName(slicer.util.mainWindow(), "Load fiducials file",
                                           self.saveResultsDirectoryButton.directory, "Fiducials files (*.xml);;All files (*)")
        if f:
            self.loadFiducialsFile(volumeNode, f)

    def loadFiducialsFile(self, volumeNode, f):
        """ Load the fiducials of a volume from a file
        :param volumeNode: volume node
        :param f: full path of the xml file
        :return: True if the file was loaded. Otherwise, the user has already been informed
        """
        try:
            if not self.logic.isGeometryCompatible(volumeNode, f) and not slicer.util.confirmYesNoDisplay(
                    "The file '{0}' was saved for a volume with another size or position. Do you want to load it for the volume '{1}'?"
                    .format(f, volumeNode.GetName())):
                return False
            self.logic.loadFiducialsXml(volumeNode, f)
        except Exception as ex:
            Util.print_last_exception()
            slicer.util.errorDisplay("The file '{0}' could not be loaded: {1}".format(f, ex))
            return False
        self.activateSelectedTypes()
        self.saveResultsDirectoryButton.directory = os.path.dirname(f)
        slicer.util.infoDisplay("File loaded successfully", windowTitle="File loaded")
        return True

    ## PROTECTED/PRIVATE METHODS
    def _setCurrentVolume_(self, volumeNode):
        """ Display a volume and its fiducials. The fiducials of the other volumes are hidden, and they are kept in the scene
        @param volumeNode: volume node or None
        """
        if volumeNode is not None:
            SlicerUtil.setActiveVolumeIds(volumeNode.GetID())
        self.currentVolumeLoaded = volumeNode
        self.logic.setCurrentVolume(volumeNode)
        self.updateState()
        if self.isEntered:
            # Without a volume, the fiducials would not belong to any of the lists of the module
            SlicerUtil.setFiducialsCursorMode(volumeNode is not None, True)

    def _checkNewVolume_(self, newVolumeNode):
        """ New volume loaded in the scene in some way.
        If it's really a new volume, offer to save the fiducials of the current one
        @param newVolumeNode:
        """
        if self.blockNodeEvents or newVolumeNode == self.currentVolumeLoaded:
            # "Semaphore" to avoid duplicated events
            return

        self.blockNodeEvents = True
        try:
            volume = self.currentVolumeLoaded
            if volume is not None and newVolumeNode is not None and not self.logic.isVolumeSaved(volume):
                # Ask the user if he wants to save the previously loaded volume
                if slicer.util.confirmYesNoDisplay(
                        "The fiducials for the volume '{0}' have not been saved. Do you want to save them?"
                        .format(volume.GetName()), windowTitle="Save results?"):
                    self.saveResultsCurrentNode()
            self._setCurrentVolume_(newVolumeNode)
        finally:
            self.blockNodeEvents = False


    def _getColorTable_(self):
        """ Color table for this module for a better labelmap visualization.
        This must be implemented by child classes"""
        raise NotImplementedError("This method should be implemented by child classes")


    ## EVENTS
    def enter(self):
        """This is invoked every time that we select this module as the active module in Slicer (not only the first time)"""
        self.isEntered = True
        self.blockNodeEvents = False
        self._checkNewVolume_(self.volumeSelector.currentNode())
        # Activate the list again, because the user could have used other markups
        self._setCurrentVolume_(self.currentVolumeLoaded)

    def exit(self):
        """This is invoked every time that we switch to another module (not only when Slicer is closed)."""
        self.isEntered = False
        self.blockNodeEvents = True
        SlicerUtil.setFiducialsCursorMode(False)

    def cleanup(self):
        """This is invoked as a destructor of the GUI when the module is no longer going to be used"""
        if self.isEntered:
            self.exit()
        for observer in self.observers:
            slicer.mrmlScene.RemoveObserver(observer)
        self.observers = []
        self.logic.removeObservers()

    def __onNewVolumeLoaded__(self, newVolumeNode):
        """ Added a new node in the scene
        :param newVolumeNode:
        :return:
        """
        if newVolumeNode.GetImageData() is None:
            # The volume is still being created. Wait until it can be displayed
            qt.QTimer.singleShot(0, lambda: self._onEmptyVolumeAdded_(newVolumeNode))
            return
        self._checkNewVolume_(newVolumeNode)
        self.blockNodeEvents = True
        self.volumeSelector.setCurrentNode(newVolumeNode)
        self.blockNodeEvents = False

    def _onEmptyVolumeAdded_(self, volumeNode):
        """ A volume that did not have an image was added. Display it if it has been completed """
        if self.isEntered and volumeNode.GetScene() is not None and volumeNode.GetImageData() is not None:
            self.__onNewVolumeLoaded__(volumeNode)

    def __onCurrentNodeChanged__(self, volumeNode):
        if slicer.mrmlScene.IsClosing() or slicer.mrmlScene.IsImporting():
            # The nodes of the scene are not complete. See __onSceneClosed__ and __onSceneImported__
            return
        self._checkNewVolume_(volumeNode)

    def _onFinishCaseBundleLoad_(self, result, id, ids, additionalFilePaths):
        """
        Event triggered after a volume and the additional files have been loaded for a case.
        In this case, it is important to load a previously existing xml file
        @param result:
        @param id:
        @param ids:
        @param additionalFilePaths:
        @return:
        """
        if result == Util.OK and additionalFilePaths and os.path.exists(additionalFilePaths[0]):
            # Try to load a previously existing fiducials file downloaded with the ACIL case navigator
            self.logic.loadFiducialsXml(SlicerUtil.getNode(id), additionalFilePaths[0])
            self.activateSelectedTypes()

    def __onRemoveLastFiducialButtonClicked__(self):
        if not self.logic.removeLastFiducial():
            slicer.util.infoDisplay("There are no fiducials to remove")

    def __onSaveResultsDirectoryChanged__(self, directory):
        # f = qt.QFileDialog.getExistingDirectory()
        # if f:
        #     self.saveResultsDirectoryText.setText(f)
        SlicerUtil.setSetting(self.moduleName, "SaveResultsDirectory", directory)

    def __onSaveResultsButtonClicked__(self):
        self.saveResultsCurrentNode()

    def __onSceneClosed__(self, arg1, arg2):
        self.currentVolumeLoaded = None
        self.logic.removeObservers()
        self._initLogic_()

    def __onSceneImported__(self, arg1, arg2):
        """ A scene was loaded. It could contain fiducials of the current volume """
        if self.isEntered:
            self._checkNewVolume_(self.volumeSelector.currentNode())
            self._setCurrentVolume_(self.currentVolumeLoaded)

    def updateState(self):
        """ Refresh the GUI and activate the list where the fiducials will be added.
        This base module does not have any types. It must be implemented by child classes"""
        pass

    def activateSelectedTypes(self):
        """ Activate the list that corresponds to the types that are selected in the GUI, without modifying the GUI.
        It must be implemented by child classes"""
        pass

#
# CIP_PointsLabellingLogic
#
class CIP_PointsLabellingLogic(ScriptedLoadableModuleLogic, VTKObservationMixin):
    """ The fiducials of a volume are stored in several markups nodes (one per combination of types).
    Each node has a reference to its volume, and the name is only used to display it. All of it is saved with the scene.
    """
    OWNER_ATTRIBUTE = "CIP.PointsLabelling.Owner"               # Class that created the list
    TYPES_ATTRIBUTE = "CIP.PointsLabelling.Types"               # Combination of types of the list (see getListKey)
    VOLUME_REFERENCE_ROLE = "CIP.PointsLabelling.Volume"

    def __init__(self):
        ScriptedLoadableModuleLogic.__init__(self)
        VTKObservationMixin.__init__(self)
        self._params_ = None
        self.markupsLogic = slicer.modules.markups.logic()

        self.currentVolumeId = None
        self.currentTypesList = None
        self.savedPoints = {}                   # Volume id: points that are in the last file saved or loaded (see _getPoints_)
        self.geometryTopologyDataObjects = {}   # Volume id: last GeometryTopologyData object that was loaded or saved
        self.addedPoints = []                   # (Volume id, list id, point id) in the order in which the user added the points

    @property
    def _xmlFileExtensionKey_(self):
        """Key of the dictionary of file conventions that will be used in this module"""
        raise NotImplementedError("This method should be implemented by child classes")

    @property
    def params(self):
        if self._params_ is None:
            raise NotImplementedError("Object _params_ should be initialized in a child class")
        return self._params_

    def _createFiducialsListNode_(self, nodeName, typesList):
        """
        Create a fiducials node based on the types list specified.
        Depending on the child class, the number of types-subtypes will change, so every child class should
        have its own implementation
        :param nodeName:
        :param typesList: list of types
        :return: fiducials list node
        """
        raise NotImplementedError("This method should be implemented by a child class")

    def getListKey(self, typesList):
        """
        Text that identifies the fiducials list node where the points of these types are stored. The name of the node was
        VolumeName_fiducials_Key in previous versions, so the format cannot be changed
        :param typesList: list of types-subtypes. It can be a region-type-artifact or any other combination
        :return: str
        """
        raise NotImplementedError("This method should be implemented by a child class")

    def getFiducialsListNodes(self, volumeNode):
        """ Get all the fiducials list nodes of this module that belong to a volume
        :param volumeNode: volume node. If it is None, get the nodes of all the volumes
        :return: list of vtkMRMLMarkupsFiducialNode
        """
        return [node for node in slicer.util.getNodesByClass("vtkMRMLMarkupsFiducialNode")
                if node.GetAttribute(self.OWNER_ATTRIBUTE) == type(self).__name__
                and (volumeNode is None or node.GetNodeReferenceID(self.VOLUME_REFERENCE_ROLE) == volumeNode.GetID())]

    def getFiducialsListNode(self, volumeNode, listKey):
        """ Get the fiducials list node of a volume for a combination of types
        :param volumeNode: volume node
        :param listKey: value returned by getListKey
        :return: vtkMRMLMarkupsFiducialNode, or None if it does not exist
        """
        for node in self.getFiducialsListNodes(volumeNode):
            if node.GetAttribute(self.TYPES_ATTRIBUTE) == listKey:
                return node
        return None

    def getOrCreateFiducialsListNode(self, volumeNode, typesList):
        """ Get the fiducials list node of a volume where the points of these types are stored, creating it if necessary
        :param volumeNode: volume node
        :param typesList: list of types-subtypes. It can be a region-type-artifact or any other combination
        :return: vtkMRMLMarkupsFiducialNode
        """
        listKey = self.getListKey(typesList)
        fiducialsNode = self.getFiducialsListNode(volumeNode, listKey)
        if fiducialsNode is None:
            nodeName = "{}_fiducials_{}".format(volumeNode.GetName(), listKey)
            SlicerUtil.logDevelop("DEBUG: creating a new fiducials node: " + nodeName)
            activeListID = self.markupsLogic.GetActiveListID()
            fiducialsNode = self._createFiducialsListNode_(nodeName, typesList)
            # Slicer activates the new nodes. Restore the list where the user is adding points
            self.markupsLogic.SetActiveList(slicer.mrmlScene.GetNodeByID(activeListID))
            self.linkFiducialsListNode(fiducialsNode, volumeNode, listKey)
            self._observeFiducialsListNode_(fiducialsNode)
        return fiducialsNode

    def linkFiducialsListNode(self, fiducialsNode, volumeNode, listKey):
        """ Make a markups node one of the lists of a volume """
        fiducialsNode.SetAttribute(self.OWNER_ATTRIBUTE, type(self).__name__)
        fiducialsNode.SetAttribute(self.TYPES_ATTRIBUTE, listKey)
        fiducialsNode.SetNodeReferenceID(self.VOLUME_REFERENCE_ROLE, volumeNode.GetID())

    def setCurrentVolume(self, volumeNode):
        """ Show the fiducials of a volume and hide the ones of the other volumes
        :param volumeNode: volume node or None
        """
        if volumeNode is not None:
            self._linkListsFromPreviousVersions_(volumeNode)
        currentLists = [] if volumeNode is None else self.getFiducialsListNodes(volumeNode)
        for node in self.getFiducialsListNodes(None):
            if node.GetDisplayNode() is not None:
                node.GetDisplayNode().SetVisibility(node in currentLists)
        for node in currentLists:
            # The nodes of a scene do not have observers yet
            self._observeFiducialsListNode_(node)
        self.currentVolumeId = None if volumeNode is None else volumeNode.GetID()
        self.currentTypesList = None
        for node in currentLists:
            self._labelNewPoints_(node)

    def _linkListsFromPreviousVersions_(self, volumeNode):
        """ In the scenes saved by previous versions, the lists are identified only by the name of the volume.
        They are not used if there are several volumes with that name, because it is not possible to know which one is the right one
        """
        name = volumeNode.GetName()
        if len([node for node in SlicerUtil.getNodesByClass("vtkMRMLScalarVolumeNode") if node.GetName() == name]) != 1:
            return
        for node in slicer.util.getNodesByClass("vtkMRMLMarkupsFiducialNode"):
            match = re.match("^" + re.escape(name) + r"_fiducials_(\d+_\d+_\d+)$", node.GetName())
            if match and node.GetAttribute(self.OWNER_ATTRIBUTE) is None \
                    and self.getFiducialsListNode(volumeNode, match.group(1)) is None:
                self.linkFiducialsListNode(node, volumeNode, match.group(1))

    def _observeFiducialsListNode_(self, fiducialsNode):
        """ Listen to the new markups of a list """
        if not self.hasObserver(fiducialsNode, fiducialsNode.PointPositionDefinedEvent, self.onMarkupAdded):
            self.addObserver(fiducialsNode, fiducialsNode.PointPositionDefinedEvent, self.onMarkupAdded)

    def getPointDescription(self, typesList):
        """
        Description of a point, where its types are stored (see getPointMetadataFromFiducialDescription)
        :param typesList: list of types-subtypes. It can be a region-type-artifact or any other combination
        :return: str
        """
        raise NotImplementedError("This method should be implemented by a child class")

    def getTypesListFromListKey(self, listKey):
        """
        Types that are common to all the points of a list
        :param listKey: value returned by getListKey
        :return: list of types
        """
        raise NotImplementedError("This method should be implemented by a child class")

    @staticmethod
    def isPointDefined(fiducialsNode, i):
        """ False if the point does not have a position yet (ex: the one that follows the mouse before the user clicks) """
        return fiducialsNode.GetNthControlPointPositionStatus(i) == fiducialsNode.PositionDefined

    def _labelNewPoints_(self, fiducialsNode):
        """ Set the types of the points of a list that do not have them yet. The other points are never modified, so the types of a
        point do not change when any point is moved or removed, or when the user selects other types
        """
        volumeID = fiducialsNode.GetNodeReferenceID(self.VOLUME_REFERENCE_ROLE)
        listKey = fiducialsNode.GetAttribute(self.TYPES_ATTRIBUTE)
        typesList = self.currentTypesList
        if typesList is None or volumeID != self.currentVolumeId or self.getListKey(typesList) != listKey:
            # The point was not added to the active list (ex: from the Markups module)
            typesList = self.getTypesListFromListKey(listKey)
        for i in range(fiducialsNode.GetNumberOfControlPoints()):
            if self.isPointDefined(fiducialsNode, i) and not fiducialsNode.GetNthControlPointDescription(i):
                # Use the description to store the type of the fiducial that will be saved in the GeometryTopolyData object
                fiducialsNode.SetNthControlPointDescription(i, self.getPointDescription(typesList))
                fiducialsNode.SetNthControlPointLabel(i, self.getMarkupLabel(typesList))
                self.addedPoints.append((volumeID, fiducialsNode.GetID(), fiducialsNode.GetNthControlPointID(i)))

    def onMarkupAdded(self, markupListNode, event):
        """ New markup added. It will be renamed based on its types
        :param markupListNode: Markup LIST Node where it was added
        :param event:
        """
        self._labelNewPoints_(markupListNode)

    def setActiveFiducialsListNode(self, volumeNode, typesList, createIfNotExists=True):
        """
        Activate the fiducials list node corresponding to this volume and this type list. The new points will be added there
        :param volumeNode: Scalar volume node
        :param typesList: list of types-subtypes. It can be a region-type-artifact or any other combination
        :param createIfNotExists: create the fiducials node if it doesn't exist yet for this subtype list
        :return: fiducials volume node
        """
        if volumeNode is None:
            return None
        if createIfNotExists:
            fiducialsNode = self.getOrCreateFiducialsListNode(volumeNode, typesList)
        else:
            fiducialsNode = self.getFiducialsListNode(volumeNode, self.getListKey(typesList))
        self.currentVolumeId = volumeNode.GetID()
        self.currentTypesList = typesList
        # Mark the node list as the active one
        self.markupsLogic.SetActiveList(fiducialsNode)
        return fiducialsNode

    def getMarkupLabel(self, typesList):
        """
        Get the text that will be displayed in the fiducial for the corresponding types-subtypes combination
        :param typesList: list of types-subtypes. It can be a region-type-artifact or any other combination
        :return: label string for this fiducial
        """
        raise NotImplementedError("This method should be implemented by a child class")


    def getTypesListFromXmlPoint(self, geometryTopologyDataPoint):
        """
        Get a list of types that the module will use to operate from a Point object in a GeometryTopologyData object
        :param geometryTopologyDataPoint: GeometryTopologyData.Point object
        :return: list of types
        """
        raise NotImplementedError("This method should be implemented by a child class")


    def loadFiducialsXml(self, volumeNode, fileName):
        """ Load from disk a list of fiducials for a particular volume node
        :param volumeNode: Volume (scalar node)
        :param fileName: full path of the file to load the fiducials where
        """
        geometryTopologyData = self.readXmlFile(fileName)
        # Read everything before adding any point, so that a file with errors is not loaded partially
        points = []
        for point in geometryTopologyData.points:
            typesList = self.getTypesListFromXmlPoint(point)
            # Check if the coordinate system is RAS (and make the corresponding transform otherwise)
            if geometryTopologyData.coordinate_system == geometryTopologyData.LPS:
                coord = Util.lps_to_ras(point.coordinate)
            elif geometryTopologyData.coordinate_system == geometryTopologyData.IJK:
                coord = Util.ijk_to_ras(volumeNode, point.coordinate)
            else:
                # Try default mode (RAS)
                coord = point.coordinate
            # The file is always saved in LPS. The id, date and user of the point are found by its coordinates
            point.coordinate = Util.ras_to_lps(coord)
            points.append((point, typesList, coord, self.getMarkupLabel(typesList)))
        if geometryTopologyData.coordinate_system != geometryTopologyData.LPS and geometryTopologyData.bounding_boxes:
            logging.warning("The bounding boxes of {} will not be saved, because their coordinates are not LPS".format(fileName))
            geometryTopologyData.bounding_boxes = []

        # Do not duplicate the points that are already in the scene (ex: if the same file is loaded twice)
        def getKey(description, coord):
            # The files have 6 significant digits
            return (description,) + tuple("{:g}".format(c + 0.0) for c in coord)

        previousPoints = set(getKey(point[0], point[1:]) for point in self._getPoints_(volumeNode))
        for point, typesList, coord, label in points:
            description = self.getPointDescription(typesList)
            if getKey(description, coord) in previousPoints:
                continue
            # Get the fiducials list based on the type list. The active list does not change, because it is the one of the types
            # that are selected in the GUI
            fidListNode = self.getOrCreateFiducialsListNode(volumeNode, typesList)
            # Add the fiducial. The observer sets the types of the list, but the point can also have a subtype
            i = fidListNode.AddControlPoint(coord[0], coord[1], coord[2])
            fidListNode.SetNthControlPointDescription(i, description)
            fidListNode.SetNthControlPointLabel(i, label)

        if self.currentVolumeId is None:
            self.currentVolumeId = volumeNode.GetID()
        previousData = self.geometryTopologyDataObjects.get(volumeNode.GetID())
        if previousData is not None:
            self._mergeStructures_(previousData, geometryTopologyData)
        else:
            self.geometryTopologyDataObjects[volumeNode.GetID()] = geometryTopologyData
        if not previousPoints:
            # There are not any changes
            self.savedPoints[volumeNode.GetID()] = self._getPoints_(volumeNode)

    @staticmethod
    def readXmlFile(fileName):
        """ Read a xml file, including the ones saved by the first versions, where the structures did not have an id
        :param fileName: full path of the file
        :return: GeometryTopologyData object
        """
        with open(fileName, "rb") as f:
            content = f.read()
        try:
            xml = content.decode("utf-8-sig")
        except UnicodeDecodeError:
            # Previous versions used the encoding of the system in Windows
            xml = content.decode("latin-1")
        root = et.fromstring(xml)
        structures = root.findall("Point") + root.findall("BoundingBox")
        lastId = max([int(structure.findtext("Id")) for structure in structures if structure.findtext("Id")], default=0)
        for structure in structures:
            if not structure.findtext("Id"):
                lastId += 1
                for node in structure.findall("Id"):
                    structure.remove(node)
                et.SubElement(structure, "Id").text = str(lastId)
        return gtd.GeometryTopologyData.from_xml(et.tostring(root, encoding="unicode"))

    @staticmethod
    def _mergeStructures_(data, newData):
        """ Add to a GeometryTopologyData object the structures of another one. The ids are changed only if they are already used """
        hashTable = data.get_hashtable()
        ids = set(structure.id for structure in data.points + data.bounding_boxes)
        nextId = max([data.seed_id, newData.seed_id])
        for structures, newStructures in ((data.points, newData.points), (data.bounding_boxes, newData.bounding_boxes)):
            for structure in newStructures:
                if structure.get_hash() in hashTable:
                    continue
                if structure.id in ids:
                    structure.__id__ = nextId
                    nextId += 1
                ids.add(structure.id)
                structures.append(structure)
        data.seed_id = nextId

    def getPointMetadataFromFiducialDescription(self, description):
        """
        Get the main metadata for a GeometryTopologyObject Point object (region, type, feature, description) from a
        fiducial description
        :param description: fiducial description
        :return: (region, type, feature, description) tuple for a point initalization
        """
        raise NotImplementedError("This method should be implemented by a child class")


    def saveCurrentFiducials(self, localFilePath, caseNavigatorWidget=None, callbackFunction=None, saveInRemoteRepo=False,
                             volumeNode=None):
        """ Save all the fiducials of a volume.
        The name of the file will be VolumeName_parenchymaTraining.xml"
        :param filePath: destination file (local)
        :param caseNavigatorWidget: case navigator widget (optional)
        :param callbackFunction: function to invoke when the file has been uploaded to the server (optional)
        :param volumeNode: volume node (by default, the current one)
        """
        volume = volumeNode if volumeNode is not None else slicer.mrmlScene.GetNodeByID(self.currentVolumeId)
        #fileName = volume.GetName() + Util.file_conventions_extensions[self._xmlFileExtensionKey_]
        #localFilePath = os.path.join(directory, fileName)

        # KNOWN ISSUE (see Docs/KnownIssues.md): the transform of the volume (if any) is not applied. The points and the matrix are
        # consistent only if the volume is not transformed
        # Iterate over all the fiducials list nodes
        pos = [0,0,0]
        geometryTopologyData = gtd.GeometryTopologyData()
        geometryTopologyData.coordinate_system = geometryTopologyData.LPS
        # Get the transformation matrix LPS-->IJK
        matrix = Util.get_lps_to_ijk_transformation_matrix(volume)
        geometryTopologyData.lps_to_ijk_transformation_matrix = Util.convert_vtk_matrix_to_list(matrix)
        # Save spacing and origin of the volume
        # KNOWN ISSUE (see Docs/KnownIssues.md): the origin is written in RAS, although the coordinate system of the file is LPS
        geometryTopologyData.origin = volume.GetOrigin()
        geometryTopologyData.spacing = volume.GetSpacing()
        geometryTopologyData.dimensions = volume.GetImageData().GetDimensions()

        # Get the hashtable and seed from previously loaded GeometryTopologyData object (if available)
        previousData = self.geometryTopologyDataObjects.get(volume.GetID())
        hashTable = {}
        if previousData is not None:
            # There can be several points with the same position and types. Each one keeps its own id
            for structure in previousData.points:
                hashTable.setdefault(structure.get_hash(), []).append(structure)
            geometryTopologyData.seed_id = previousData.seed_id
            # The module does not modify the bounding boxes, but they are kept in the file
            geometryTopologyData.bounding_boxes = list(previousData.bounding_boxes)

        # Get a timestamp that will be used for all the points
        timestamp = gtd.GeometryTopologyData.get_timestamp()

        for fidListNode in self.getFiducialsListNodes(volume):
            # Get all the markups
            for i in range(fidListNode.GetNumberOfControlPoints()):
                if not self.isPointDefined(fidListNode, i):
                    continue
                fidListNode.GetNthControlPointPosition(i, pos)
                # Get the type from the description (region will always be 0)
                desc = fidListNode.GetNthControlPointDescription(i)
                try:
                    pointMetadata = self.getPointMetadataFromFiducialDescription(desc)
                except (ValueError, IndexError):
                    raise ValueError("The types of the point '{}' of the list '{}' are not valid ('{}'). Please remove it and add it again"
                                     .format(fidListNode.GetNthControlPointLabel(i), fidListNode.GetName(), desc))
                # Switch coordinates from RAS to LPS
                lps_coords = Util.ras_to_lps(list(pos))
                p = gtd.Point(pointMetadata[0], pointMetadata[1], pointMetadata[2], lps_coords, description=pointMetadata[3])
                key = p.get_hash()
                if hashTable.get(key):
                    # Add previously existing point
                    geometryTopologyData.add_point(hashTable[key].pop(0), fill_auto_fields=False)
                else:
                    # Add a new point with a precalculated timestamp
                    # KNOWN ISSUE (see Docs/KnownIssues.md): the names of the user and the computer are also written
                    geometryTopologyData.add_point(p, fill_auto_fields=True)
                    p.timestamp = timestamp

        # Save the file. The previous one is replaced only when the new one is complete
        temporaryFilePath = localFilePath + ".tmp"
        try:
            geometryTopologyData.to_xml_file(temporaryFilePath)
            # If there is already a xml file in the results directory, make a copy for history purposes
            if os.path.isfile(localFilePath):
                copyfile(localFilePath, localFilePath + "." + time.strftime("%Y%m%d.%H%M%S"))
            os.replace(temporaryFilePath, localFilePath)
        finally:
            if os.path.exists(temporaryFilePath):
                os.remove(temporaryFilePath)

        # Use the new object as the current GeometryTopologyData
        self.geometryTopologyDataObjects[volume.GetID()] = geometryTopologyData

        # Mark the current volume as saved
        self.savedPoints[volume.GetID()] = self._getPoints_(volume)

        # Upload to MAD if we are using the ACIL case navigator
        if saveInRemoteRepo:
             caseNavigatorWidget.uploadFile(localFilePath, callbackFunction=callbackFunction)

    def removeLastFiducial(self):
        """ Remove the last markup that was added to the current volume, whatever its types are.
        :return: True if a markup was removed
        """
        for item in reversed(self.addedPoints):
            volumeID, listID, pointID = item
            if volumeID != self.currentVolumeId:
                continue
            self.addedPoints.remove(item)
            fiducialsList = slicer.mrmlScene.GetNodeByID(listID)
            index = -1 if fiducialsList is None else fiducialsList.GetNthControlPointIndexByID(pointID)
            # The user could have removed it already in another module
            if index >= 0:
                break
        else:
            # The order is not known (ex: the points were loaded with the scene). Use the last one of the active list
            fiducialsList = slicer.mrmlScene.GetNodeByID(self.markupsLogic.GetActiveListID())
            if fiducialsList not in self.getFiducialsListNodes(None) \
                    or fiducialsList.GetNodeReferenceID(self.VOLUME_REFERENCE_ROLE) != self.currentVolumeId:
                return False
            defined = [i for i in range(fiducialsList.GetNumberOfControlPoints()) if self.isPointDefined(fiducialsList, i)]
            if not defined:
                return False
            index = defined[-1]
        fiducialsList.RemoveNthControlPoint(index)
        return True

    def isVolumeSaved(self, volumeNode):
        """ True if there are no markups unsaved for this volume
        :param volumeNode: volume node
        :return:
        """
        return self._getPoints_(volumeNode) == self.savedPoints.get(volumeNode.GetID(), [])

    def _getPoints_(self, volumeNode):
        """ Contents of all the points of a volume, to know if there are changes: points added, moved, removed or with other types
        :param volumeNode: volume node
        :return: sorted list of (description, x, y, z)
        """
        points = []
        for fidListNode in self.getFiducialsListNodes(volumeNode):
            for i in range(fidListNode.GetNumberOfControlPoints()):
                if self.isPointDefined(fidListNode, i):
                    points.append((fidListNode.GetNthControlPointDescription(i),) + tuple(fidListNode.GetNthControlPointPosition(i)))
        return sorted(points)

    def isGeometryCompatible(self, volumeNode, fileName):
        """ Check if a file of fiducials could have been saved for a volume, comparing the size and the position of the image.
        :param volumeNode: volume node
        :param fileName: full path of the xml file
        :return: False only if the file belongs to another volume. True if it does not exist or if it does not have this information
        """
        if not os.path.isfile(fileName):
            return True
        data = self.readXmlFile(fileName)
        if data.dimensions is not None and list(data.dimensions) != list(volumeNode.GetImageData().GetDimensions()):
            return False
        if data.lps_to_ijk_transformation_matrix is None:
            return True
        matrix = Util.convert_vtk_matrix_to_list(Util.get_lps_to_ijk_transformation_matrix(volumeNode))
        # The values of the file have 6 significant digits
        return np.allclose(data.lps_to_ijk_transformation_matrix, matrix, rtol=1e-5, atol=1e-5)


class CIP_PointsLabellingTest(ScriptedLoadableModuleTest):
    def setUp(self):
        """ Do whatever is needed to reset the state - typically a scene clear will be enough.
        """
        slicer.mrmlScene.Clear(0)

    def runTest(self):
        """Run as few or as many tests as needed here.
        """
        self.setUp()
        self.test_CIP_PointsLabelling()

    def test_CIP_PointsLabelling(self):
        self.fail("Test not implemented!")
