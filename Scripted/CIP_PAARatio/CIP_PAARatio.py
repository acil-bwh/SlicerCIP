# -*- coding: utf-8 -*-
import logging
from collections import OrderedDict

import vtk, qt, ctk, slicer
from slicer.ScriptedLoadableModule import *

from CIP.logic.SlicerUtil import SlicerUtil
from CIP.logic import Util, VolumeRulers
from CIP.ui import CaseReportsWidget

#
# CIP_PAARatio
#
class CIP_PAARatio(ScriptedLoadableModule):
    """Uses ScriptedLoadableModule base class, available at:
    https://github.com/Slicer/Slicer/blob/master/Base/Python/slicer/ScriptedLoadableModule.py
    """

    def __init__(self, parent):
        ScriptedLoadableModule.__init__(self, parent)
        self.parent.title = "PAA Ratio"
        self.parent.categories = SlicerUtil.CIP_ModulesCategory
        self.parent.dependencies = [SlicerUtil.CIP_ModuleName]
        self.parent.contributors = ["Jorge Onieva (jonieva@bwh.harvard.edu)", "Applied Chest Imaging Laboratory", "Brigham and Women's Hospital"]
        self.parent.helpText = """Calculate the ratio between pulmonary arterial and aorta.<br>
            A quick tutorial of the module can be found <a href='https://chestimagingplatform.org/files/chestimagingplatform/files/paa_ratio.pdf'>here</a>.<br><br>
            The PAA Ratio biomarker has been proved to predict acute exacerbations of COPD (Wells, J. M., Washko, G. R.,
            Han, M. K., Abbas, N., Nath, H., Mamary, a. J., Dransfield, M. T. (2012).
            Pulmonary Arterial Enlargement and Acute Exacerbations of COPD. New England Journal of Medicine, 367(10), 913-921).
            For more information refer to: <a href='http://www.nejm.org/doi/full/10.1056/NEJMoa1203830'>http://www.nejm.org/doi/full/10.1056/NEJMoa1203830</a>"""
        self.parent.acknowledgementText = SlicerUtil.ACIL_AcknowledgementText

#
# CIP_PAARatioWidget
#

class CIP_PAARatioWidget(ScriptedLoadableModuleWidget):
    """Uses ScriptedLoadableModuleWidget base class, available at:
    https://github.com/Slicer/Slicer/blob/master/Base/Python/slicer/ScriptedLoadableModule.py
    """

    @property
    def currentVolumeId(self):
        return self.volumeSelector.currentNodeID

    def __init__(self, parent):
        ScriptedLoadableModuleWidget.__init__(self, parent)
        self.moduleName = "CIP_PAARatio"
        from functools import partial
        def __onNodeAddedObserver__(self, caller, eventId, callData):
            """Node added to the Slicer scene"""
            if callData.GetClassName() == 'vtkMRMLScalarVolumeNode' and not slicer.mrmlScene.IsImporting():
                self.volumeSelector.setCurrentNode(callData)
                SlicerUtil.changeContrastWindow(350, 40)

        self.__onNodeAddedObserver__ = partial(__onNodeAddedObserver__, self)
        self.__onNodeAddedObserver__.CallDataType = vtk.VTK_OBJECT

        def __onNodeRemovedObserver__(self, caller, eventId, callData):
            """Node removed from the Slicer scene"""
            if callData.IsA(VolumeRulers.LINE_CLASS) and not slicer.mrmlScene.IsBatchProcessing():
                # The user could have removed a ruler in another panel
                self.refreshTextboxes()

        self.__onNodeRemovedObserver__ = partial(__onNodeRemovedObserver__, self)
        self.__onNodeRemovedObserver__.CallDataType = vtk.VTK_OBJECT

    def setup(self):
        """This is called one time when the module GUI is initialized
        """
        ScriptedLoadableModuleWidget.setup(self)

        # Create objects that can be used anywhere in the module. Example: in most cases there should be just one
        # object of the logic class
        self.logic = CIP_PAARatioLogic()

        #
        # Create all the widgets. Example Area
        mainAreaCollapsibleButton = ctk.ctkCollapsibleButton()
        mainAreaCollapsibleButton.text = "Main parameters"
        self.layout.addWidget(mainAreaCollapsibleButton)
        self.mainAreaLayout = qt.QGridLayout(mainAreaCollapsibleButton)

        self.label = qt.QLabel("Select the volume")
        self.label.setStyleSheet("margin:10px 0 20px 7px")
        self.mainAreaLayout.addWidget(self.label, 0, 0)

        self.volumeSelector = slicer.qMRMLNodeComboBox()
        self.volumeSelector.nodeTypes = ( "vtkMRMLScalarVolumeNode", "" )
        self.volumeSelector.name = "paa_volumeSelector"
        self.volumeSelector.selectNodeUponCreation = True
        self.volumeSelector.autoFillBackground = True
        self.volumeSelector.addEnabled = True
        self.volumeSelector.noneEnabled = False
        self.volumeSelector.removeEnabled = False
        self.volumeSelector.showHidden = False
        self.volumeSelector.showChildNodeTypes = False
        self.volumeSelector.setMRMLScene( slicer.mrmlScene )
        self.volumeSelector.setStyleSheet("margin:0px 0 0px 0; padding:2px 0 2px 5px")
        self.mainAreaLayout.addWidget(self.volumeSelector, 0, 1)

        self.jumptToTemptativeSliceButton = ctk.ctkPushButton()
        self.jumptToTemptativeSliceButton.name = "jumptToTemptativeSliceButton"
        self.jumptToTemptativeSliceButton.text = "Jump to temptative slice"
        self.jumptToTemptativeSliceButton.toolTip = "Jump to the best estimated slice to place the rulers"
        self.jumptToTemptativeSliceButton.setIcon(qt.QIcon("{0}/ruler.png".format(SlicerUtil.CIP_ICON_DIR)))
        self.jumptToTemptativeSliceButton.setIconSize(qt.QSize(20, 20))
        self.jumptToTemptativeSliceButton.setStyleSheet("font-weight: bold;")
        # self.jumptToTemptativeSliceButton.setFixedWidth(140)
        self.mainAreaLayout.addWidget(self.jumptToTemptativeSliceButton, 1, 1)

        ### Structure Selector
        self.structuresGroupbox = qt.QGroupBox("Select the structure")
        self.groupboxLayout = qt.QVBoxLayout()
        self.structuresGroupbox.setLayout(self.groupboxLayout)
        self.mainAreaLayout.addWidget(self.structuresGroupbox, 2, 0)


        self.structuresButtonGroup=qt.QButtonGroup()
        # btn = qt.QRadioButton("None")
        # btn.visible = False
        # self.structuresButtonGroup.addButton(btn)
        # self.groupboxLayout.addWidget(btn)

        btn = qt.QRadioButton("Both")
        btn.name = "paaButton"
        btn.checked = True

        self.structuresButtonGroup.addButton(btn, 0)
        self.groupboxLayout.addWidget(btn)

        btn = qt.QRadioButton("Pulmonary Arterial")
        btn.name = "paRadioButton"
        self.structuresButtonGroup.addButton(btn, 1)
        self.groupboxLayout.addWidget(btn)

        btn = qt.QRadioButton("Aorta")
        btn.name = "aortaRadioButton"
        self.structuresButtonGroup.addButton(btn, 2)
        self.groupboxLayout.addWidget(btn)

        ### Buttons toolbox
        self.buttonsToolboxFrame = qt.QFrame()
        self.buttonsToolboxLayout = qt.QGridLayout()
        self.buttonsToolboxFrame.setLayout(self.buttonsToolboxLayout)
        self.mainAreaLayout.addWidget(self.buttonsToolboxFrame, 2, 1)


        self.placeRulersButton = ctk.ctkPushButton()
        self.placeRulersButton.text = "Place ruler/s"
        self.placeRulersButton.name = "placeRulersButton"
        self.placeRulersButton.toolTip = "Place the ruler/s for the selected structure/s in the current slice"
        self.placeRulersButton.setIcon(qt.QIcon("{0}/ruler.png".format(SlicerUtil.CIP_ICON_DIR)))
        self.placeRulersButton.setIconSize(qt.QSize(20,20))
        self.placeRulersButton.setFixedWidth(105)
        self.placeRulersButton.setStyleSheet("font-weight:bold")
        self.buttonsToolboxLayout.addWidget(self.placeRulersButton, 0, 0)

        self.moveUpButton = ctk.ctkPushButton()
        self.moveUpButton.text = "Move up"
        self.moveUpButton.toolTip = "Move the selected ruler/s one slice up"
        self.moveUpButton.setIcon(qt.QIcon("{0}/move_up.png".format(SlicerUtil.CIP_ICON_DIR)))
        self.moveUpButton.setIconSize(qt.QSize(20,20))
        self.moveUpButton.setFixedWidth(95)
        self.buttonsToolboxLayout.addWidget(self.moveUpButton, 0, 1)

        self.moveDownButton = ctk.ctkPushButton()
        self.moveDownButton.text = "Move down"
        self.moveDownButton.toolTip = "Move the selected ruler/s one slice down"
        self.moveDownButton.setIcon(qt.QIcon("{0}/move_down.png".format(SlicerUtil.CIP_ICON_DIR)))
        self.moveDownButton.setIconSize(qt.QSize(20,20))
        self.moveDownButton.setFixedWidth(95)
        self.buttonsToolboxLayout.addWidget(self.moveDownButton, 0, 2)

        self.removeButton = ctk.ctkPushButton()
        self.removeButton.text = "Remove ALL rulers"
        self.removeButton.toolTip = "Remove all the rulers for this volume"
        self.removeButton.setIcon(qt.QIcon("{0}/delete.png".format(SlicerUtil.CIP_ICON_DIR)))
        self.removeButton.setIconSize(qt.QSize(20,20))
        self.buttonsToolboxLayout.addWidget(self.removeButton, 1, 1, 1, 2, 2)

        ### Textboxes
        self.textboxesFrame = qt.QFrame()
        self.textboxesLayout = qt.QFormLayout()
        self.textboxesFrame.setLayout(self.textboxesLayout)
        self.textboxesFrame.setFixedWidth(190)
        self.mainAreaLayout.addWidget(self.textboxesFrame, 3, 0)

        self.paTextBox = qt.QLineEdit()
        self.paTextBox.setReadOnly(True)
        self.textboxesLayout.addRow("PA (mm):  ", self.paTextBox)

        self.aortaTextBox = qt.QLineEdit()
        self.aortaTextBox.setReadOnly(True)
        self.textboxesLayout.addRow("Aorta (mm):  ", self.aortaTextBox)

        self.ratioTextBox = qt.QLineEdit()
        self.ratioTextBox.name = "ratioTextBox"
        self.ratioTextBox.setReadOnly(True)
        self.textboxesLayout.addRow("Ratio PA/A: ", self.ratioTextBox)

        # Save case data
        self.reportsCollapsibleButton = ctk.ctkCollapsibleButton()
        self.reportsCollapsibleButton.text = "Reporting"
        self.layout.addWidget(self.reportsCollapsibleButton)
        self.reportsLayout = qt.QHBoxLayout(self.reportsCollapsibleButton)

        self.storedColumnNames = ["caseId", "paDiameterMm", "aortaDiameterMm",
                                  "pa1r", "pa1a", "pa1s", "pa2r", "pa2a", "pa2s",
                                  "a1r", "a1a", "a1s", "a2r", "a2a", "a2s"]
        columns = CaseReportsWidget.getColumnKeysNormalizedDictionary(self.storedColumnNames)
        self.reportsWidget = CaseReportsWidget(self.moduleName, columns, parentWidget=self.reportsCollapsibleButton)
        self.reportsWidget.setup()

        # Init state
        self.resetModuleState()

        self.preventSavingState = False
        self.saveStateBeforeEnteringModule()
        self.preventSavingState = True

        self.switchToRedView()

        #####
        # Case navigator
        if SlicerUtil.isSlicerACILLoaded():
            caseNavigatorAreaCollapsibleButton = ctk.ctkCollapsibleButton()
            caseNavigatorAreaCollapsibleButton.text = "Case navigator"
            self.layout.addWidget(caseNavigatorAreaCollapsibleButton, 0x0020)
            # caseNavigatorLayout = qt.QVBoxLayout(caseNavigatorAreaCollapsibleButton)

            # Add a case list navigator
            from ACIL.ui import CaseNavigatorWidget
            self.caseNavigatorWidget = CaseNavigatorWidget(self.moduleName, caseNavigatorAreaCollapsibleButton)
            self.caseNavigatorWidget.setup()

        self.layout.addStretch()


        # Connections
        self.observers = []

        self.volumeSelector.connect('currentNodeChanged(vtkMRMLNode*)', self.onVolumeSelectorChanged)
        self.jumptToTemptativeSliceButton.connect('clicked()', self.onJumpToTemptativeSliceButtonClicked)
        self.placeRulersButton.connect('clicked()', self.onPlaceRulersClicked)
        self.moveUpButton.connect('clicked()', self.onMoveUpRulerClicked)
        self.moveDownButton.connect('clicked()', self.onMoveDownRulerClicked)
        self.removeButton.connect('clicked()', self.onRemoveRulerClicked)

        self.reportsWidget.addObservable(self.reportsWidget.EVENT_SAVE_BUTTON_CLICKED, self.onSaveReport)

        # Init state
        self.resetModuleState()

        self.preventSavingState = False
        self.saveStateBeforeEnteringModule()
        self.preventSavingState = True

        if getattr(self.parent, "isEntered", False):
            # The module has been reloaded while it was open. Slicer does not call to enter in this case
            self.enter()

    def enter(self):
        """This is invoked every time that we select this module as the active module in Slicer (not only the first time)"""
        # Save state
        self.saveStateBeforeEnteringModule()

        # Start listening again to scene events
        self.__addSceneObservables__()

        # Show the current volume and its rulers (if existing)
        self.updateRulers()

        # This module always works in Axial
        SlicerUtil.changeLayoutToAxial()

        self.changeToDefaultContrastLevel()

    def exit(self):
        """This is invoked every time that we switch to another module (not only when Slicer is closed)."""
        # Stop listening to Scene events
        self.__removeSceneObservables()
        self.logic.rulers.removeObservers()

        # Hide rulers
        if self.currentVolumeId:
            self.logic.rulersVisible(self.currentVolumeId, False)

        # Load previous state
        self.restoreStateBeforeExitingModule()

    def cleanup(self):
        """This is invoked as a destructor of the GUI when the module is no longer going to be used"""
        self.__removeSceneObservables()
        self.logic.rulers.removeObservers()
        self.reportsWidget.cleanup()
        self.reportsWidget = None

    def saveStateBeforeEnteringModule(self):
        """Save the state of the module regarding labelmap, etc. This state will be saved/loaded when
        exiting/entering the module
        """
        if self.preventSavingState:
            # Avoid that the first time that the module loads, the state is saved twice
            self.preventSavingState = False
            return

        # Save existing layout
        self.savedLayout = None
        if slicer.app.layoutManager() is not None:
            self.savedLayout = slicer.app.layoutManager().layout

        # Get the active volume (it it exists)
        activeVolumeId = SlicerUtil.getFirstActiveVolumeId()
        if activeVolumeId is None:
            # Reset state
            self.resetModuleState()
        else:
            # There is a Volume loaded. Save state
            try:
                self.savedVolumeID = activeVolumeId
                displayNode = SlicerUtil.getNode(activeVolumeId).GetDisplayNode()
                self.savedContrastLevel = (displayNode.GetWindow(), displayNode.GetLevel())
                # activeLabelmapId = SlicerUtil.getFirstActiveLabelmapId()
                # self.savedLabelmapID = activeLabelmapId
                # if activeLabelmapId is None:
                #     self.savedLabelmapOpacity = None
                # else:
                #     self.savedLabelmapOpacity = SlicerUtil.getLabelmapOpacity()
                #     # Hide any labelmap
                #     SlicerUtil.displayLabelmapVolume(None)
            except:
                Util.print_last_exception()
                # Not action really needed
                pass

    def restoreStateBeforeExitingModule(self):
        """Load the last state of the module when the user exited (labelmap, opacity, contrast window, etc.)
        """
        try:
            if self.savedVolumeID:
                # There is a previously saved valid state.
                SlicerUtil.setActiveVolumeIds(self.savedVolumeID)
                SlicerUtil.changeContrastWindow(self.savedContrastLevel[0], self.savedContrastLevel[1])
                # if self.savedLabelmapID:
                #     print "Restoring active labelmap: " + self.savedLabelmapID
                #     # There was a valid labelmap. Restore it
                #     SlicerUtil.displayLabelmapVolume(self.savedLabelmapID)
                #     # Restore previous opacity
                #     SlicerUtil.changeLabelmapOpacity(self.savedLabelmapOpacity)
                # else:
                #     # Hide labelmap
                #     print "No labelmap saved. Hide all"
                #     SlicerUtil.displayLabelmapVolume(None)
            # else:
            #     # Hide labelmap
            #     print "No volume saved. Hide labelmap"
            #     SlicerUtil.displayLabelmapVolume(None)

            # Restore layout
            SlicerUtil.changeLayout(self.savedLayout)
        except:
            Util.print_last_exception()
            pass

    def resetModuleState(self):
        """ Reset all the module state variables
        """
        self.savedVolumeID = None  # Active grayscale volume ID
        self.savedLabelmapID = None  # Active labelmap node ID
        self.savedLabelmapOpacity = None  # Labelmap opacity
        self.savedContrastLevel = (None, None)  # Contrast window/level that the user had when entering the module
        SlicerUtil.changeContrastWindow(350, 40)

    def changeToDefaultContrastLevel(self):
        # Preferred contrast
        SlicerUtil.changeContrastWindow(1000, 200)

    def jumpToTemptativeSlice(self, volumeId):
        """ Jump the red window to a predefined slice based on the size of the volume
        :param volumeId:
        """
        # Get the default coordinates of the ruler
        aorta1, aorta2, pa1, pa2 = self.logic.getDefaultCoords(volumeId)
        # The zoom always starts from the whole slice, so that it does not depend on the number of times that the button is clicked
        slicer.app.layoutManager().sliceWidget('Red').sliceLogic().FitSliceToAll()
        # Set the display in the right slice
        self.moveRedWindowToSlice(aorta1[2])

        redSliceNode = slicer.util.getFirstNodeByClassByName("vtkMRMLSliceNode", "Red")

        factor = 0.5
        newFOVx = redSliceNode.GetFieldOfView()[0] * factor
        newFOVy = redSliceNode.GetFieldOfView()[1] * factor
        newFOVz = redSliceNode.GetFieldOfView()[2]
        # Move the camera up to fix the view
        redSliceNode.SetXYZOrigin(0, 50, 0)
        # Update the FOV (zoom in)
        redSliceNode.SetFieldOfView(newFOVx, newFOVy, newFOVz)
        # Refresh the data in the viewer
        redSliceNode.UpdateMatrices()

    def placeRuler(self):
        """ Place one or the two rulers in the current visible slice in Red node
        """
        volumeId = self.volumeSelector.currentNodeID
        if volumeId == '':
            self.showUnselectedVolumeWarningMessage()
            return

        selectedStructure = self.getCurrentSelectedStructure()
        if selectedStructure == self.logic.NONE:
            slicer.util.warningDisplay('Please select Pulmonary Arterial, Aorta or both to place the right ruler/s', windowTitle='Review structure')
            return

        self.__displayVolume__(volumeId)
        # Get the current slice
        currentSlice = self.getCurrentRedWindowSlice()

        if selectedStructure == self.logic.BOTH:
            structures = [self.logic.PA, self.logic.AORTA]
        else:
            structures = [selectedStructure]

        for structure in structures:
            self.logic.placeRulerInSlice(volumeId, structure, currentSlice, self.onRulerUpdated)

        self.refreshTextboxes()


    def getCurrentSelectedStructure(self):
        """ Get the current selected structure id
        :return: self.logic.AORTA or self.logic.PA
        """
        selectedStructureText = self.structuresButtonGroup.checkedButton().text
        if selectedStructureText == "Aorta": return self.logic.AORTA
        elif selectedStructureText == "Pulmonary Arterial": return  self.logic.PA
        elif selectedStructureText == "Both": return self.logic.BOTH
        return self.logic.NONE

    def stepSlice(self, offset):
        """ Move the selected structure one slice up or down
        :param offset: +1 or -1
        :return:
        """
        volumeId = self.volumeSelector.currentNodeID

        if volumeId == '':
            self.showUnselectedVolumeWarningMessage()
            return

        selectedStructure = self.getCurrentSelectedStructure()
        if selectedStructure == self.logic.NONE:
            self.showUnselectedStructureWarningMessage()
            return

        structures = [self.logic.AORTA, self.logic.PA] if selectedStructure == self.logic.BOTH else [selectedStructure]
        newSlices = [self.logic.stepSlice(volumeId, structure, offset) for structure in structures]
        newSlices = [newSlice for newSlice in newSlices if newSlice is not None]
        if len(newSlices) == 0:
            slicer.util.warningDisplay('There are no rulers to move. Please place the ruler/s first', windowTitle='Move ruler/s')
            return
        self.moveRedWindowToSlice(newSlices[-1])

    def removeRulers(self):
        """ Remove all the rulers related to the current volume node
        :return:
        """
        self.logic.removeRulers(self.volumeSelector.currentNodeID)
        self.refreshTextboxes(reset=True)


    def __displayVolume__(self, volumeId):
        """ Display a volume in the slice views """
        volume = slicer.mrmlScene.GetNodeByID(volumeId) if volumeId else None
        # The volumes do not have a display node while they are being loaded
        if volume is not None and volume.GetDisplayNode() is not None:
            SlicerUtil.displayBackgroundVolume(volumeId)

    def updateRulers(self):
        """ Display the selected volume with its rulers, and refresh the measurements """
        volumeId = self.volumeSelector.currentNodeID
        # The rulers have to be placed over the image of the selected volume, and the rulers of the other volumes must not be visible
        self.__displayVolume__(volumeId)
        self.logic.hideAllRulers()
        self.logic.rulersVisible(volumeId, True)
        self.logic.observeRulers(volumeId, self.onRulerUpdated)
        self.refreshTextboxes()

    def getCurrentRedWindowSlice(self):
        """ Get the current slice (in RAS) of the Red window
        :return:
        """
        redNodeSliceNode = slicer.app.layoutManager().sliceWidget('Red').sliceLogic().GetSliceNode()
        return redNodeSliceNode.GetSliceOffset()

    def moveRedWindowToSlice(self, newSlice):
        """ Moves the red display to the specified RAS slice
        :param newSlice: slice to jump (RAS format)
        :return:
        """
        redNodeSliceNode = slicer.app.layoutManager().sliceWidget('Red').sliceLogic().GetSliceNode()
        redNodeSliceNode.JumpSlice(0,0,newSlice)

    def refreshTextboxes(self, reset=False):
        """ Update the information of the textboxes that give information about the measurements
        """
        # The boxes are empty when there is not any measurement
        self.aortaTextBox.setText("")
        self.paTextBox.setText("")
        self.ratioTextBox.setText("")
        self.ratioTextBox.setStyleSheet("")

        volumeId = self.volumeSelector.currentNodeID
        # if volumeId not in self.logic.currentVolumesLoaded:
        #     return

        if volumeId:
            self.logic.changeActiveRulersColor(volumeId, self.logic.defaultColor)
        aorta = None
        pa = None
        if not reset:
            aorta = self.logic.getRulerLength(volumeId, self.logic.AORTA)
            pa = self.logic.getRulerLength(volumeId, self.logic.PA)
            if aorta is not None:
                self.aortaTextBox.setText(str(aorta))
            if pa is not None:
                self.paTextBox.setText(str(pa))
            if pa is not None and aorta is not None and aorta != 0:
                try:
                    ratio = pa / aorta
                    self.ratioTextBox.setText(str(ratio))
                    if ratio > 1.0:
                        # Switch colors ("alarm")
                        st = " QLineEdit {{ background-color: rgb({0}, {1}, {2}); color: white }}". \
                                                        format(int(self.logic.defaultWarningColor[0]*255),
                                                                int(self.logic.defaultWarningColor[1]*255),
                                                                int(self.logic.defaultWarningColor[2]*255))
                        self.ratioTextBox.setStyleSheet(st)
                        self.logic.changeActiveRulersColor(volumeId, self.logic.defaultWarningColor)
                except Exception:
                    Util.print_last_exception()

        # The numbers are longer than the boxes. Display the first digits
        for textBox in (self.aortaTextBox, self.paTextBox, self.ratioTextBox):
            textBox.setCursorPosition(0)

    def showUnselectedVolumeWarningMessage(self):
        slicer.util.warningDisplay('Please select a volume', windowTitle='Select a volume')

    def showUnselectedStructureWarningMessage(self):
        slicer.util.warningDisplay('Please select Aorta, Pulmonary Arterial or Both to place the right ruler/s', windowTitle='Review structure')

    def switchToRedView(self):
        """ Switch the layout to Red slice only
        :return:
        """
        layoutManager = slicer.app.layoutManager()
        # Test the layout manager is not none in case the module is initialized without a main window
        # This happens for example in automatic tests
        if layoutManager is not None:
            layoutManager.setLayout(6)

    def __addSceneObservables__(self):
        self.observers.append(slicer.mrmlScene.AddObserver(slicer.vtkMRMLScene.NodeAddedEvent, self.__onNodeAddedObserver__))
        self.observers.append(slicer.mrmlScene.AddObserver(slicer.vtkMRMLScene.NodeRemovedEvent, self.__onNodeRemovedObserver__))
        self.observers.append(slicer.mrmlScene.AddObserver(slicer.vtkMRMLScene.EndCloseEvent, self.__onSceneClosed__))
        # The rulers of old scenes are identified by an observer with priority -20 (see LegacyRulersImporter)
        self.observers.append(slicer.mrmlScene.AddObserver(slicer.vtkMRMLScene.EndImportEvent, self.__onSceneImported__, -30.0))

    def __removeSceneObservables(self):
        for observer in self.observers:
            slicer.mrmlScene.RemoveObserver(observer)
        self.observers = []

    #########
    # EVENTS
    def onVolumeSelectorChanged(self, node):
        logging.info("Volume selector node changed: {0}".format(
            '(None)' if node is None else node.GetName()
        ))
        if not self.observers:
            # The module is not active. Everything will be updated in the enter method
            return
        self.updateRulers()
        # Preferred contrast (TODO: set right level)
        SlicerUtil.changeContrastWindow(1144, 447)

    def onJumpToTemptativeSliceButtonClicked(self):
        volumeId = self.volumeSelector.currentNodeID
        if volumeId == '':
            self.showUnselectedVolumeWarningMessage()
            return
        self.jumpToTemptativeSlice(volumeId)

    def onRulerUpdated(self, node, event):
        self.refreshTextboxes()

    def onPlaceRulersClicked(self):
        self.placeRuler()

    def onMoveUpRulerClicked(self):
        self.stepSlice(1)

    def onMoveDownRulerClicked(self):
        self.stepSlice(-1)

    def onRemoveRulerClicked(self):
        if slicer.util.confirmYesNoDisplay('Are you sure you want to remove all the rulers from this volume?',
                                           windowTitle='Remove rulers'):
            self.logic.removeRulers(self.volumeSelector.currentNodeID)
            self.refreshTextboxes()

    def onSaveReport(self):
        """ Save the current values in a persistent csv file
        :return:
        """
        volumeId = self.volumeSelector.currentNodeID
        if volumeId:
            caseName = slicer.mrmlScene.GetNodeByID(volumeId).GetName()
            # None (it is stored as an empty value) if the ruler has not been placed
            pa = self.logic.getRulerLength(volumeId, self.logic.PA)
            aorta = self.logic.getRulerLength(volumeId, self.logic.AORTA)
            if pa is None and aorta is None:
                slicer.util.warningDisplay('There is nothing to save. Please place the ruler/s first', windowTitle='Data not saved')
                return
            pa1 = pa2 = a1 = a2 = None
            # PA
            endpoints = self.logic.getRulerEndpoints(volumeId, self.logic.PA)
            if endpoints is not None:
                pa1, pa2 = endpoints
            # AORTA
            endpoints = self.logic.getRulerEndpoints(volumeId, self.logic.AORTA)
            if endpoints is not None:
                a1, a2 = endpoints
            # If the data cannot be saved, the error is displayed by the reports widget
            self.reportsWidget.insertRow(
                caseId=caseName,
                paDiameterMm=pa,
                aortaDiameterMm=aorta,
                pa1r = pa1[0] if pa1 is not None else '',
                pa1a = pa1[1] if pa1 is not None else '',
                pa1s = pa1[2] if pa1 is not None else '',
                pa2r = pa2[0] if pa2 is not None else '',
                pa2a = pa2[1] if pa2 is not None else '',
                pa2s = pa2[2] if pa2 is not None else '',
                a1r = a1[0] if a1 is not None else '',
                a1a = a1[1] if a1 is not None else '',
                a1s = a1[2] if a1 is not None else '',
                a2r = a2[0] if a2 is not None else '',
                a2a = a2[1] if a2 is not None else '',
                a2s = a2[2] if a2 is not None else ''
            )
            message = 'The data were saved successfully'
            if pa is None or aorta is None:
                message += '.\n\nThe {} ruler has not been placed, so its values are empty'.format('Pulmonary Arterial' if pa is None else 'Aorta')
            slicer.util.infoDisplay(message, windowTitle='Data saved')
        else:
            self.showUnselectedVolumeWarningMessage()

    def __onSceneClosed__(self, arg1, arg2):
        """ Scene closed. Reset currently loaded volumes
        :param arg1:
        :param arg2:
        :return:
        """
        self.logic.currentActiveVolumeId = None
        self.updateRulers()

    def __onSceneImported__(self, caller, event):
        """ There can be rulers in the scene that has been loaded """
        if not self.volumeSelector.currentNodeID:
            volume = SlicerUtil.getNode(SlicerUtil.getFirstActiveVolumeId()) or SlicerUtil.getFirstScalarNode()
            self.volumeSelector.setCurrentNode(volume)
        self.updateRulers()


# CIP_PAARatioLogic
#
class CIP_PAARatioLogic(ScriptedLoadableModuleLogic):
    """This class should implement all the actual
    computation done by your module.    The interface
    should be such that other python code can import
    this class and make use of the functionality without
    requiring an instance of the Widget.
    Uses ScriptedLoadableModuleLogic base class, available at:
    https://github.com/Slicer/Slicer/blob/master/Base/Python/slicer/ScriptedLoadableModule.py
    """

    NONE = 0
    AORTA = 1
    PA = 2
    BOTH = 3
    SLICEFACTOR = 0.6

    # KNOWN ISSUE (see Docs/KnownIssues.md): these are voxel indices for a matrix of 512x512, so the rulers can be outside of smaller images
    # Default XY coordinates for Aorta and PA (the Z will be estimated depending on the number of slices)
    defaultAorta1 = [220, 170, 0]
    defaultAorta2 = [275, 175, 0]
    defaultPA1 = [280, 175, 0]
    defaultPA2 = [320, 190, 0]

    defaultColor = [0.5, 0.5, 1.0]
    defaultWarningColor = [1.0, 0.0, 0.0]

    # Role of the ruler of each structure. They are saved with the scene, so they should not be changed
    ROLES = {AORTA: "A", PA: "PA"}

    def __init__(self):
        self.currentActiveVolumeId = None
        self.rulers = VolumeRulers("CIP_PAARatio", "PAA ratio rulers")

    def getRuler(self, volumeId, structureId):
        """ Search for the ruler of a structure in a volume
        :param volumeId:
        :param structureId: Aorta (1), PA (2)
        :return: vtkMRMLMarkupsLineNode or None
        """
        return self.rulers.find(volumeId, self.ROLES[structureId])

    def getRulerLength(self, volumeId, structureId):
        """ Get the length of the ruler of a structure in mm, or None if there is not a complete ruler """
        return self.rulers.getLength(self.getRuler(volumeId, structureId))

    def getRulerEndpoints(self, volumeId, structureId):
        """ Get the RAS coordinates of the two ends of the ruler of a structure, or None if there is not a complete ruler """
        return self.rulers.getEndpoints(self.getRuler(volumeId, structureId))

    def observeRulers(self, volumeId, callback):
        """ Call a function every time that any of the rulers of the volume is modified
        :param volumeId:
        :param callback: function(node, event)
        """
        self.rulers.removeObservers()
        if volumeId:
            for node in self.rulers.findAll(volumeId):
                self.rulers.addObserver(node, callback)

    def hideAllRulers(self):
        """
        Hide the rulers of this module in all the volumes
        :return:
        """
        self.rulers.hideAll()

    def rulersVisible(self, volumeId, visible):
        """ Show or hide all the ruler nodes
        """
        self.rulers.setVisible(volumeId, visible)

    def changeActiveRulersColor(self, volumeId, color):
        """ Change the color for all the rulers in this volume
        :param volumeId:
        :param color:
        :return:
        """
        for node in self.rulers.findAll(volumeId):
            self.rulers.setColor(node, color)

    def stepSlice(self, volumeId, structureId, sliceStep):
        """ Move the selected ruler up or down one slice.
        :param volumeId:
        :param structureId:
        :param sliceStep: +1 or -1
        :return: new slice in RAS format, or None if there is no ruler
        """
        # Calculate the RAS coords of the slice where we should jump to
        endpoints = self.getRulerEndpoints(volumeId, structureId)
        if endpoints is None:
            # The ruler has not been created. This op doesn't make sense
            return None
        coords = endpoints[0] + [1]

        # Get the transformation matrixes
        rastoijk=vtk.vtkMatrix4x4()
        ijktoras=vtk.vtkMatrix4x4()
        scalarVolumeNode = slicer.mrmlScene.GetNodeByID(volumeId)
        scalarVolumeNode.GetRASToIJKMatrix(rastoijk)
        scalarVolumeNode.GetIJKToRASMatrix(ijktoras)

        # Get the current slice (Z). It will be the same in both positions
        ijkCoords = list(rastoijk.MultiplyPoint(coords))

        # Add/substract the offset to Z
        ijkCoords[2] += sliceStep
        # Convert back to RAS, just replacing the Z
        newSlice = ijktoras.MultiplyPoint(ijkCoords)[2]

        self._placeRulerInSlice_(self.getRuler(volumeId, structureId), structureId, volumeId, newSlice)

        return newSlice


    def placeRulerInSlice(self, volumeId, structureId, newSlice, callbackWhenUpdated=None):
        """ Move the ruler to the specified slice (in RAS format)
        :param volumeId:
        :param structureId:
        :param newSlice: slice in RAS format
        """
        role = self.ROLES[structureId]
        rulerNode, newNode = self.rulers.getOrCreate(volumeId, role, role, self.defaultColor)
        if callbackWhenUpdated is not None:
            self.rulers.addObserver(rulerNode, callbackWhenUpdated)

        # Move the ruler
        self._placeRulerInSlice_(rulerNode, structureId, volumeId, newSlice)

    def _placeRulerInSlice_(self, rulerNode, structureId, volumeId, newSlice):
        """ Move the ruler to the specified slice (in RAS format)
        :param rulerNode: node of type vtkMRMLMarkupsLineNode
        :param newSlice: slice in RAS format
        """
        endpoints = self.rulers.getEndpoints(rulerNode)
        if endpoints is None:
            # New node, get default coordinates depending on the structure
            defaultCoords = self.getDefaultCoords(volumeId)
            endpoints = defaultCoords[0:2] if structureId == self.AORTA else defaultCoords[2:4]
        coords1, coords2 = endpoints

        # Set the slice of the coordinate
        coords1[2] = coords2[2] = newSlice
        self.rulers.setEndpoints(rulerNode, coords1, coords2)

    def getDefaultCoords(self, volumeId):
        """ Get the default coords for aorta and PA in this volume (RAS format)
        :param volumeId:
        :return: (aorta1, aorta2, pa1, pa2). All of them lists of 3 positions in RAS format
        """
        volume = slicer.mrmlScene.GetNodeByID(volumeId)
        rasBounds = [0,0,0,0,0,0]
        volume.GetRASBounds(rasBounds)
        # Get the slice (Z)
        ijk = self.RAStoIJK(volume, [0, 0, rasBounds[5]])
        slice = int(ijk[2] * self.SLICEFACTOR)       # Empiric estimation

        # Get the default coords, converting from IJK to RAS
        aorta1 = list(self.defaultAorta1)
        aorta1[2] = slice
        aorta1 = self.IJKtoRAS(volume, aorta1)
        aorta2 = list(self.defaultAorta2)
        aorta2[2] = slice
        aorta2 = self.IJKtoRAS(volume, aorta2)

        pa1 = list(self.defaultPA1)
        pa1[2] = slice
        pa1 = self.IJKtoRAS(volume, pa1)
        pa2 = list(self.defaultPA2)
        pa2[2] = slice
        pa2 = self.IJKtoRAS(volume, pa2)

        return aorta1, aorta2, pa1, pa2


    def removeRulers(self, volumeId):
        """ Remove all the rulers for the selected volume
        :param volumeId:
        """
        self.rulers.removeAll(volumeId)

    def RAStoIJK(self, volumeNode, rasCoords):
        """ Transform a list of RAS coords in IJK for a volume
        :return: list of IJK coordinates
        """
        rastoijk=vtk.vtkMatrix4x4()
        volumeNode.GetRASToIJKMatrix(rastoijk)
        rasCoords.append(1)
        return list(rastoijk.MultiplyPoint(rasCoords))

    def IJKtoRAS(self, volumeNode, ijkCoords):
        """ Transform a list of IJK coords in RAS for a volume
        :return: list of RAS coordinates
        """
        ijktoras=vtk.vtkMatrix4x4()
        volumeNode.GetIJKToRASMatrix(ijktoras)
        ijkCoords.append(1)
        return list(ijktoras.MultiplyPoint(ijkCoords))


class CIP_PAARatioTest(ScriptedLoadableModuleTest):
    @classmethod
    def setUpClass(cls):
        """ Executed once for all the tests """
        slicer.util.selectModule('CIP_PAARatio')

    def setUp(self):
        """ Do whatever is needed to reset the state - typically a scene clear will be enough.
        """
        slicer.mrmlScene.Clear(0)

    def runTest(self):
        """Run as few or as many tests as needed here.
        """
        self.setUp()
        self.test_CIP_PAARatio()

    def test_CIP_PAARatio(self):
        self.assertIsNotNone(slicer.modules.cip_paaratio)

        # Get the widget
        widget = slicer.modules.cip_paaratio.widgetRepresentation()
        volume = SlicerUtil.downloadVolumeForTests(widget=widget)

        self.assertFalse(volume is None)

        # Get the logic
        logging.info("Getting logic...")
        logic = widget.self().logic

        # Actions
        # Make sure that the right volume is selected
        volumeSelector = SlicerUtil.findChildren(widget=widget, name='paa_volumeSelector')[0]
        volumeSelector.setCurrentNode(volume)
        button = SlicerUtil.findChildren(widget=widget, name='jumptToTemptativeSliceButton')[0]
        # Place default rulers
        button.click()
        logging.info("Default rulers placed...OK")
        # Get rulers
        aorta = logic.getRulerNodeForVolumeAndStructure(volume.GetID(), logic.AORTA, createIfNotExist=False)[0]
        pa = logic.getRulerNodeForVolumeAndStructure(volume.GetID(), logic.PA, createIfNotExist=False)[0]
        # Make sure that rulers are in default color
        color = aorta.GetNthDisplayNode(0).GetColor()
        for i in range(3):
            self.assertEqual(color[i], logic.defaultColor[i])
        logging.info("Default color...OK")
        # Check that the rulers are properly positioned
        coordsAorta1 = [0,0,0]
        coordsPa1 = [0,0,0]
        aorta.GetPosition1(coordsAorta1)
        pa.GetPosition1(coordsPa1)
        # Aorta ruler should be on the left
        self.assertTrue(coordsAorta1[0] > coordsPa1[0])
        # Aorta and PA should be in the same slice
        self.assertTrue(coordsAorta1[2] == coordsPa1[2])
        logging.info("Default position...OK")

        # Change Slice of the Aorta ruler
        layoutManager = slicer.app.layoutManager()
        redWidget = layoutManager.sliceWidget('Red')
        style = redWidget.interactorStyle()
        style.MoveSlice(1)
        # Click in the radio button
        button = SlicerUtil.findChildren(widget=widget, name='aortaRadioButton')[0]
        button.click()
        # click in the place ruler button
        button = SlicerUtil.findChildren(widget=widget, name='placeRulersButton')[0]
        button.click()
        # Make sure that the slice of the ruler has changed
        aorta.GetPosition1(coordsAorta1)
        self.assertTrue(coordsAorta1[2] != coordsPa1[2])
        logging.info("Position changed...OK")

        # Force PAA ratio > 1
        coordsAorta2 = [0,0,0]
        coordsPa2 = [0,0,0]
        aorta.GetPosition2(coordsAorta2)
        pa.GetPosition2(coordsPa2)
        currentRatio = pa.GetDistanceMeasurement() / aorta.GetDistanceMeasurement()
        # Calculate how much do we have to increase the position of the pa marker
        delta = 1 - currentRatio + 0.2
        pa.SetPosition2(coordsPa2[0] + coordsPa2[0]*delta, coordsPa2[1], coordsPa2[2])

        # Make sure that rulers are red now
        color = aorta.GetNthDisplayNode(0).GetColor()
        for i in range(3):
            self.assertEqual(color[i], logic.defaultWarningColor[i])
        logging.info("Red color...OK")
        self.delayDisplay('Test passed!')
