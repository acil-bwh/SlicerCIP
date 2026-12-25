# -*- coding: utf-8 -*-
import logging
import os
import re
import shutil
import tempfile
import unittest.mock

import numpy as np
import vtk, qt, ctk, slicer
from slicer.ScriptedLoadableModule import *

from CIP.logic.SlicerUtil import SlicerUtil
from CIP.logic import Util, VolumeRulers
from CIP.ui import CaseReportsWidget, CaseReportsStorageError
from CIP.ui import PdfReporter

#
# CIP_AVRatio
#
class CIP_AVRatio(ScriptedLoadableModule):
    """Uses ScriptedLoadableModule base class, available at:
    https://github.com/Slicer/Slicer/blob/master/Base/Python/slicer/ScriptedLoadableModule.py
    """

    def __init__(self, parent):
        ScriptedLoadableModule.__init__(self, parent)
        self.parent.title = "AV Ratio"
        self.parent.categories = SlicerUtil.CIP_ModulesCategory
        self.parent.dependencies = [SlicerUtil.CIP_ModuleName]
        self.parent.contributors = ["Pietro Nardelli (pnardelli@bwh.harvard.edu)", "Applied Chest Imaging Laboratory", "Brigham and Women's Hospital"]
        self.parent.helpText = """Calculate the ratio between pulmonary airway and vessel.<br>
            A quick tutorial of the module can be found <a href='https://s3.amazonaws.com/acil-public/SlicerCIP+Tutorials/AV_Ratio.pptx'>here</a>.<br><br>
            """
        self.parent.acknowledgementText = SlicerUtil.ACIL_AcknowledgementText

#
# CIP_AVRatioWidget
#
class CIP_AVRatioWidget(ScriptedLoadableModuleWidget):
    """Uses ScriptedLoadableModuleWidget base class, available at:
    https://github.com/Slicer/Slicer/blob/master/Base/Python/slicer/ScriptedLoadableModule.py
    """
    AXIAL = 6
    SAGITTAL = 7
    CORONAL = 8

    @property
    def currentVolumeId(self):
        return self.volumeSelector.currentNodeID

    def __init__(self, parent):
        ScriptedLoadableModuleWidget.__init__(self, parent)
        self.moduleName = "CIP_AVRatio"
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

        # Timer for dynamic zooming
        self.zoomToSeedTimer = qt.QTimer()
        self.zoomToSeedTimer.setInterval(50)
        self.zoomToSeedTimer.timeout.connect(self.zoomToSeed)

        self.interactor = None

        self.initialFOV = None      # Field of view before the zoom
        # self.initialRAS = self.getInitialRAS()
        self.initialRAS = [0.0, 0.0, 0.0]
        self.zoomed = False
        self.savedLayout = None

        self.shortcuts = []
        self.activeRuler = None

    def setup(self):
        """This is called one time when the module GUI is initialized
        """
        ScriptedLoadableModuleWidget.setup(self)

        # Create objects that can be used anywhere in the module. Example: in most cases there should be just one
        # object of the logic class
        self.logic = CIP_AVRatioLogic()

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
        self.volumeSelector.name = "av_volumeSelector"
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

        #
        # Buttons to enlarge views upon request
        #
        self.viewsGroupBox = qt.QGroupBox("Choose the view")
        self.viewsGroupBox.setLayout(qt.QHBoxLayout())
        self.mainAreaLayout.addWidget(self.viewsGroupBox, 1, 1)

        #
        # Red Slice Button
        #
        self.redViewButton = qt.QToolButton()
        self.redViewButton.toolTip = "Red slice only."
        self.redViewButton.setToolButtonStyle(3)
        self.redViewButton.enabled = True
        self.redViewButton.setFixedSize(60, 43)
        redIcon = qt.QIcon(":/Icons/LayoutOneUpRedSliceView.png")
        self.redViewButton.setIcon(redIcon)
        self.redViewButton.setText('Axial')
        # self.redViewButton.setStyleSheet("font-weight:bold")
        self.viewsGroupBox.layout().addWidget(self.redViewButton)


        #
        # Yellow Slice Button
        #
        self.yellowViewButton = qt.QToolButton()
        self.yellowViewButton.toolTip = "Yellow slice only."
        self.yellowViewButton.setToolButtonStyle(3)
        self.yellowViewButton.enabled = True
        self.yellowViewButton.setFixedSize(60, 43)
        yellowIcon = qt.QIcon(":/Icons/LayoutOneUpYellowSliceView.png")
        self.yellowViewButton.setIcon(yellowIcon)
        self.yellowViewButton.setText('Sagittal')
        # self.yellowViewButton.setStyleSheet("font-weight:bold")
        self.viewsGroupBox.layout().addWidget(self.yellowViewButton)

        #
        # Green Slice Button
        #
        self.greenViewButton = qt.QToolButton()
        self.greenViewButton.toolTip = "Green slice only."
        self.greenViewButton.setToolButtonStyle(3)
        self.greenViewButton.enabled = True
        self.greenViewButton.setFixedSize(60, 43)
        greenIcon = qt.QIcon(":/Icons/LayoutOneUpGreenSliceView.png")
        self.greenViewButton.setIcon(greenIcon)
        self.greenViewButton.setText('Coronal')
        # self.greenViewButton.setStyleSheet("font-weight:bold")
        self.viewsGroupBox.layout().addWidget(self.greenViewButton)

        # Structure Selector
        self.structuresGroupbox = qt.QGroupBox("Select the structure")
        self.groupboxLayout = qt.QVBoxLayout()
        self.structuresGroupbox.setLayout(self.groupboxLayout)
        self.structuresGroupbox.setFixedHeight(100)
        self.mainAreaLayout.addWidget(self.structuresGroupbox, 2, 0)

        self.structuresButtonGroup=qt.QButtonGroup()

        self.btnBoth = qt.QRadioButton("Both")
        self.btnBoth.name = "avButton"
        self.btnBoth.checked = True
        self.structuresButtonGroup.addButton(self.btnBoth, 0)
        self.groupboxLayout.addWidget(self.btnBoth)

        self.btnA = qt.QRadioButton("Airway")
        self.btnA.name = "airwayRadioButton"
        self.structuresButtonGroup.addButton(self.btnA, 1)
        self.groupboxLayout.addWidget(self.btnA)

        self.btnV = qt.QRadioButton("Vessel")
        self.btnV.name = "vesselRadioButton"
        self.structuresButtonGroup.addButton(self.btnV, 2)
        self.groupboxLayout.addWidget(self.btnV)

        ### Buttons toolbox
        self.buttonsToolboxFrame = qt.QFrame()
        self.buttonsToolboxLayout = qt.QGridLayout()
        self.buttonsToolboxFrame.setLayout(self.buttonsToolboxLayout)
        self.mainAreaLayout.addWidget(self.buttonsToolboxFrame, 2, 1)

        self.zoomToPlaceButton = ctk.ctkPushButton()
        self.zoomToPlaceButton.text = "Zoom in on region"
        self.zoomToPlaceButton.toolTip = "Zoom to clicked region"
        self.zoomToPlaceButton.setIcon(qt.QIcon("{0}/zoom_in.png".format(SlicerUtil.CIP_ICON_DIR)))
        self.zoomToPlaceButton.setIconSize(qt.QSize(20, 20))
        # self.zoomToPlaceButton.setFixedWidth(123)
        self.buttonsToolboxLayout.addWidget(self.zoomToPlaceButton, 0, 0)

        self.zoomBackButton = ctk.ctkPushButton()
        self.zoomBackButton.text = "Zoom out"
        self.zoomBackButton.toolTip = "Zoom out"
        self.zoomBackButton.setIcon(qt.QIcon("{0}/zoom_out.png".format(SlicerUtil.CIP_ICON_DIR)))
        self.zoomBackButton.setIconSize(qt.QSize(20, 20))
        self.zoomBackButton.setFixedWidth(116)
        self.buttonsToolboxLayout.addWidget(self.zoomBackButton, 0, 1)

        self.placeLongAirwayRulerButton = ctk.ctkPushButton()
        self.placeLongAirwayRulerButton.text = "Long airway ruler"
        self.placeLongAirwayRulerButton.name = "placeLongAirwayRulerButton"
        self.placeLongAirwayRulerButton.toolTip = "Activate the ruler for the long diameter airway"
        self.placeLongAirwayRulerButton.setIcon(qt.QIcon("{0}/ruler.png".format(SlicerUtil.CIP_ICON_DIR)))
        self.placeLongAirwayRulerButton.setIconSize(qt.QSize(20, 20))
        self.placeLongAirwayRulerButton.setFixedWidth(132)
        self.placeLongAirwayRulerButton.setStyleSheet("font-weight:bold")
        self.buttonsToolboxLayout.addWidget(self.placeLongAirwayRulerButton, 2, 0)

        self.placeShortAirwayRulerButton = ctk.ctkPushButton()
        self.placeShortAirwayRulerButton.text = "Short airway ruler"
        self.placeShortAirwayRulerButton.name = "placeShortAirwayRulerButton"
        self.placeShortAirwayRulerButton.toolTip = "Activate the ruler for the short diameter airway"
        self.placeShortAirwayRulerButton.setIcon(qt.QIcon("{0}/ruler.png".format(SlicerUtil.CIP_ICON_DIR)))
        self.placeShortAirwayRulerButton.setIconSize(qt.QSize(20, 20))
        self.placeShortAirwayRulerButton.setFixedWidth(132)
        self.placeShortAirwayRulerButton.setStyleSheet("font-weight:bold")
        self.buttonsToolboxLayout.addWidget(self.placeShortAirwayRulerButton, 2, 1)

        self.placeLongVesselRulerButton = ctk.ctkPushButton()
        self.placeLongVesselRulerButton.text = "Long vessel ruler"
        self.placeLongVesselRulerButton.name = "placeLongVesselRulerButton"
        self.placeLongVesselRulerButton.toolTip = "Activate the ruler for the long diameter vessel"
        self.placeLongVesselRulerButton.setIcon(qt.QIcon("{0}/ruler.png".format(SlicerUtil.CIP_ICON_DIR)))
        self.placeLongVesselRulerButton.setIconSize(qt.QSize(20, 20))
        self.placeLongVesselRulerButton.setFixedWidth(132)
        self.placeLongVesselRulerButton.setStyleSheet("font-weight:bold")
        self.buttonsToolboxLayout.addWidget(self.placeLongVesselRulerButton, 3, 0)

        self.placeShortVesselRulerButton = ctk.ctkPushButton()
        self.placeShortVesselRulerButton.text = "Short vessel ruler"
        self.placeShortVesselRulerButton.name = "placeShortVesselRulerButton"
        self.placeShortVesselRulerButton.toolTip = "Activate the ruler for the short diameter vessel"
        self.placeShortVesselRulerButton.setIcon(qt.QIcon("{0}/ruler.png".format(SlicerUtil.CIP_ICON_DIR)))
        self.placeShortVesselRulerButton.setIconSize(qt.QSize(20, 20))
        self.placeShortVesselRulerButton.setFixedWidth(132)
        self.placeShortVesselRulerButton.setStyleSheet("font-weight:bold")
        self.buttonsToolboxLayout.addWidget(self.placeShortVesselRulerButton, 3, 1)

        self.removeButton = ctk.ctkPushButton()
        self.removeButton.text = "Remove ALL rulers"
        self.removeButton.toolTip = "Remove all the rulers for this volume"
        self.removeButton.setIcon(qt.QIcon("{0}/delete.png".format(SlicerUtil.CIP_ICON_DIR)))
        self.removeButton.setIconSize(qt.QSize(20, 20))
        self.removeButton.setFixedWidth(132)
        # self.buttonsToolboxLayout.addWidget(self.removeButton, 1, 1, 1, 2, 2)
        self.buttonsToolboxLayout.addWidget(self.removeButton, 1, 2)

        # Textboxes
        # self.longtextboxesFrame = qt.QFrame()
        # self.longtextboxesLayout = qt.QFormLayout()
        # self.longtextboxesFrame.setLayout(self.longtextboxesLayout)
        # self.longtextboxesFrame.setFixedWidth(190)
        # self.mainAreaLayout.addWidget(self.longtextboxesFrame, 3, 0)
        #
        # self.airwayLongTextBox = qt.QLineEdit()
        # self.airwayLongTextBox.setReadOnly(True)
        # self.longtextboxesLayout.addRow("Airway Long (mm):  ", self.airwayLongTextBox)
        #
        # self.vesselLongTextBox = qt.QLineEdit()
        # self.vesselLongTextBox.setReadOnly(True)
        # self.longtextboxesLayout.addRow("Vessel Long (mm):  ", self.vesselLongTextBox)
        #
        # self.ratioLongTextBox = qt.QLineEdit()
        # self.ratioLongTextBox.name = "ratioTextBox"
        # self.ratioLongTextBox.setReadOnly(True)
        # self.longtextboxesLayout.addRow("A/V Ratio Long: ", self.ratioLongTextBox)
        #
        # self.shorttextboxesFrame = qt.QFrame()
        # self.shorttextboxesLayout = qt.QFormLayout()
        # self.shorttextboxesFrame.setLayout(self.shorttextboxesLayout)
        # self.shorttextboxesFrame.setFixedWidth(190)
        # self.mainAreaLayout.addWidget(self.shorttextboxesFrame, 3, 1)
        #
        # self.airwayShortTextBox = qt.QLineEdit()
        # self.airwayShortTextBox.setReadOnly(True)
        # self.shorttextboxesLayout.addRow("Airway Short (mm):  ", self.airwayShortTextBox)
        #
        # self.vesselShortTextBox = qt.QLineEdit()
        # self.vesselShortTextBox.setReadOnly(True)
        # self.shorttextboxesLayout.addRow("Vessel Short (mm):  ", self.vesselShortTextBox)
        #
        # self.ratioShortTextBox = qt.QLineEdit()
        # self.ratioShortTextBox.name = "ratioTextBox"
        # self.ratioShortTextBox.setReadOnly(True)
        # self.shorttextboxesLayout.addRow("A/V Ratio Short: ", self.ratioShortTextBox)

        self.activateShortcutButton = ctk.ctkPushButton()
        self.activateShortcutButton.text = "Ctrl-X Shortcut"
        self.activateShortcutButton.toolTip = "Activate automatic rulers selection using the Ctrl-X shortcut " \
                                              "in this order: airway long, airway short, vessel long, vessel short. " \
                                              "Once all rulers are placed, a new Ctrl-X will start a new set " \
                                              "of rulers. To deactivate the shortcut, press the button again."
        self.activateShortcutButton.setIcon(qt.QIcon("{0}/shortcut.png".format(SlicerUtil.CIP_ICON_DIR)))
        self.activateShortcutButton.setIconSize(qt.QSize(20, 20))
        self.activateShortcutButton.setCheckable(True)
        self.activateShortcutButton.setFixedWidth(120)
        self.buttonsToolboxLayout.addWidget(self.activateShortcutButton, 4, 2)

        self.meantextboxesFrame = qt.QFrame()
        self.meantextboxesLayout = qt.QFormLayout()
        self.meantextboxesFrame.setLayout(self.meantextboxesLayout)
        self.meantextboxesFrame.setFixedWidth(190)
        self.mainAreaLayout.addWidget(self.meantextboxesFrame, 3, 0)

        self.airwayMeanTextBox = qt.QLineEdit()
        self.airwayMeanTextBox.setReadOnly(True)
        self.meantextboxesLayout.addRow("Airway Mean (mm):  ", self.airwayMeanTextBox)

        self.vesselMeanTextBox = qt.QLineEdit()
        self.vesselMeanTextBox.setReadOnly(True)
        self.meantextboxesLayout.addRow("Vessel Mean (mm):  ", self.vesselMeanTextBox)

        self.ratioMeanTextBox = qt.QLineEdit()
        self.ratioMeanTextBox.name = "ratioTextBox"
        self.ratioMeanTextBox.setReadOnly(True)
        self.meantextboxesLayout.addRow("A/V Ratio Mean: ", self.ratioMeanTextBox)

        # Save case data
        self.reportsCollapsibleButton = ctk.ctkCollapsibleButton()
        self.reportsCollapsibleButton.text = "Reporting"
        self.layout.addWidget(self.reportsCollapsibleButton)
        self.reportsLayout = qt.QHBoxLayout(self.reportsCollapsibleButton)

        self.storedColumnNames = ["caseId", "airwayLongDiameterMm", "vesselLongDiameterMm", "avRatioLongMm",
                                  "airwayShortDiameterMm", "vesselShortDiameterMm", "avRatioShortMm",
                                  "airwayMeanDiameterMm", "vesselMeanDiameterMm", "AVRationMeanMm",
                                  "a1_long_r", "a1_long_a", "a1_long_s", "a2_long_r", "a2_long_a", "a2_long_s",
                                  "a1_short_r", "a1_short_a", "a1_short_s", "a2_short_r", "a2_short_a", "a2_short_s",
                                  "v1_long_r", "v1_long_a", "v1_long_s", "v2_long_r", "v2_long_a", "v2_long_s",
                                  "v1_short_r", "v1_short_a", "v1_short_s", "v2_short_r", "v2_short_a", "v2_short_s"]
        columns = CaseReportsWidget.getColumnKeysNormalizedDictionary(self.storedColumnNames)

        dbPath = os.path.join(SlicerUtil.getSettingsDataFolder(), "CIP_AVRatio.db")
        self.reportsWidget = CaseReportsWidget(self.moduleName, columns, parentWidget=self.reportsCollapsibleButton,
                                               dbFilePath=dbPath)
        self.reportsWidget.setup()
        # By default, the Print button is hidden
        self.reportsWidget.showPrintButton(True)

        # Init state
        self.resetModuleState()

        self.preventSavingState = False
        self.saveStateBeforeEnteringModule()
        self.preventSavingState = True

        self.switchToRedView() # By default the Red view is used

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
        self.zoomObserver = []

        self.volumeSelector.connect('currentNodeChanged(vtkMRMLNode*)', self.onVolumeSelectorChanged)
        self.redViewButton.connect('clicked()', self.onRedViewButton)
        self.yellowViewButton.connect('clicked()', self.onYellowViewButton)
        self.greenViewButton.connect('clicked()', self.onGreenViewButton)

        self.btnBoth.connect('clicked()', self.onRadioButtonBoth)
        self.btnA.connect('clicked()', self.onRadioButtonAirway)
        self.btnV.connect('clicked()', self.onRadioButtonVessel)

        # self.placeRulersButton.connect('clicked()', self.onPlaceRulersClicked)
        self.placeLongAirwayRulerButton.connect('clicked()', self.onPlaceLongAirwayRulerClicked)
        self.placeShortAirwayRulerButton.connect('clicked()', self.onPlaceShortAirwayRulerClicked)
        self.placeLongVesselRulerButton.connect('clicked()', self.onPlaceLongVesselRulerClicked)
        self.placeShortVesselRulerButton.connect('clicked()', self.onPlaceShortVesselRulerClicked)
        self.removeButton.connect('clicked()', self.onRemoveRulerClicked)
        self.zoomToPlaceButton.connect('clicked()', self.onJumpToPlaceButtonClicked)
        self.zoomBackButton.connect('clicked()', self.onJumpBackButtonClicked)
        self.activateShortcutButton.connect('clicked()', self.onKeyShortcutClicked)

        self.reportsWidget.addObservable(self.reportsWidget.EVENT_SAVE_BUTTON_CLICKED, self.onSaveReport)
        self.reportsWidget.addObservable(self.reportsWidget.EVENT_PRINT_BUTTON_CLICKED, self.onPrintReportToPDF)

        # Init state
        self.resetModuleState()

        self.preventSavingState = False
        self.saveStateBeforeEnteringModule()
        self.preventSavingState = True

        if getattr(self.parent, "isEntered", False):
            # The module has been reloaded while it was open. Slicer does not call to enter in this case
            self.enter()

    def enter(self):
        """This is invoked every time that we select this module as the active module in Slicer
        (not only the first time)"""
        # Save state
        self.saveStateBeforeEnteringModule()

        # Start listening again to scene events
        self.__addSceneObservables__()

        self.updateRulers()
        if self.volumeSelector.currentNodeID:
            SlicerUtil.changeLayout(3)
            SlicerUtil.centerAllVolumes()

        SlicerUtil.changeLayoutToAxial()
        self.changeToDefaultContrastLevel()

    def exit(self):
        """This is invoked every time that we switch to another module (not only when Slicer is closed)."""
        # Stop listening to Scene events
        self.__removeSceneObservables()
        self.__stopInteraction__()

        # Hide rulers
        if self.currentVolumeId:
            self.logic.rulersVisible(self.currentVolumeId, False)

        # Load previous state
        self.restoreStateBeforeExitingModule()

    def cleanup(self):
        """This is invoked as a destructor of the GUI when the module is no longer going to be used"""
        self.__removeSceneObservables()
        self.__stopInteraction__()
        self.removeShortcutKeys()
        self.reportsWidget.cleanup()
        self.reportsWidget = None

    def saveStateBeforeEnteringModule(self):
        """Save the state of the module regarding labelmap, etc. This state will be saved/loaded when
        exiting/entering the module
        """
        if slicer.app.commandOptions().noMainWindow:
           return

        if self.preventSavingState:
            # Avoid that the first time that the module loads, the state is saved twice
            self.preventSavingState = False
            return

        # Save existing layout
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
                # self.savedContrastLevel = (displayNode.GetWindow(), displayNode.GetLevel())
                self.savedContrastLevel = (1500, -450)
            except:
                Util.print_last_exception()
                # Not action really needed
                pass

    def getInitialFOV(self):
        sliceNode = slicer.mrmlScene.GetNodeByID('vtkMRMLSliceNodeRed')
        return sliceNode.GetFieldOfView()

    def getInitialRAS(self):
        sliceWidget = self.getSliceWidget()
        width = sliceWidget.width
        height = sliceWidget.height

        centralXY = [int(width / 2.0), int(height / 2.0)]
        xyzw = [centralXY[0], centralXY[1], 0, 1]
        rasw = [0.0, 0.0, 0.0, 1.0]

        sliceNode = self.getSliceNode()
        sliceNode.GetXYToRAS().MultiplyPoint(xyzw, rasw)

        return rasw

    def onRadioButtonBoth(self):
        self.placeLongAirwayRulerButton.enabled = True
        self.placeShortAirwayRulerButton.enabled = True
        self.placeLongVesselRulerButton.enabled = True
        self.placeShortVesselRulerButton.enabled = True

    def onRadioButtonAirway(self):
        self.placeLongAirwayRulerButton.enabled = True
        self.placeShortAirwayRulerButton.enabled = True
        self.placeLongVesselRulerButton.enabled = False
        self.placeShortVesselRulerButton.enabled = False

    def onRadioButtonVessel(self):
        self.placeLongAirwayRulerButton.enabled = False
        self.placeShortAirwayRulerButton.enabled = False
        self.placeLongVesselRulerButton.enabled = True
        self.placeShortVesselRulerButton.enabled = True

    def restoreStateBeforeExitingModule(self):
        """Load the last state of the module when the user exited (labelmap, opacity, contrast window, etc.)
        """
        try:
            if self.savedVolumeID:
                # There is a previously saved valid state.
                SlicerUtil.setActiveVolumeIds(self.savedVolumeID)
                SlicerUtil.changeContrastWindow(self.savedContrastLevel[0], self.savedContrastLevel[1])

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
        SlicerUtil.changeContrastWindow(1500, -450)

    def changeToDefaultContrastLevel(self):
        # Preferred contrast
        SlicerUtil.changeContrastWindow(1500, -450)

    def onDefaultLayoutButton(self):
        SlicerUtil.changeLayoutToFourUp()

    def onRedViewButton(self):
        SlicerUtil.changeLayoutToAxial()

    def onYellowViewButton(self):
        SlicerUtil.changeLayoutToSagittal()

    def onGreenViewButton(self):
        SlicerUtil.changeLayoutToCoronal()

    def startRulerPlacement(self, rulerType, button):
        """ The user will place the two ends of a ruler with the mouse
        :param rulerType: 'AL', 'AS', 'VL' or 'VS' (airway/vessel, long/short)
        :param button: button of this type of ruler
        """
        self.removeZoomObserver()
        self.resetAVButtonsColor()
        volumeId = self.volumeSelector.currentNodeID
        if volumeId == '':
            self.showUnselectedVolumeWarningMessage()
            return

        button.setStyleSheet("background-color: rgb(255,255,200); color: black; font-weight:bold")
        self.activeRuler = rulerType
        self.__displayVolume__(volumeId)
        # Do not keep the rulers that were not finished
        self.logic.rulers.removeIncomplete()
        currentSet = self.logic.getCurrentSet(volumeId)
        if self.logic.getRuler(volumeId, rulerType, currentSet) is not None:
            # This type of ruler already exists in the current set. Start a new one
            currentSet += 1
        ruler = self.logic.startRulerPlacement(volumeId, rulerType, currentSet)
        self.logic.rulers.addObserver(ruler, self.onRulerUpdated)

    def getCurrentSelectedStructure(self):
        """ Get the current selected structure id
        :return: self.logic.AIRWAY or self.logic.VESSEL
        """
        selectedStructureText = self.structuresButtonGroup.checkedButton().text
        if selectedStructureText == "Airway": return self.logic.AIRWAY
        elif selectedStructureText == "Vessel": return self.logic.VESSEL
        elif selectedStructureText == "Both": return self.logic.BOTH
        return self.logic.NONE

    def removeRulers(self):
        """ Remove all the rulers related to the current volume node
        :return:
        """
        self.logic.removeRulers(self.volumeSelector.currentNodeID)
        self.resetAVButtonsColor()
        self.refreshTextboxes(reset=True)

    def refreshTextboxes(self, reset=False):
        """
         Update the information of the textboxes that give information about the measurements
        """
        # The boxes are empty when there is not any measurement
        self.airwayMeanTextBox.setText("")
        self.vesselMeanTextBox.setText("")
        self.ratioMeanTextBox.setText("")
        self.ratioMeanTextBox.setStyleSheet("")

        volumeId = self.volumeSelector.currentNodeID

        # if volumeId:
        #     self.logic.changeActiveRulersColor(volumeId)

        meanAirwayDiameter = None
        meanVesselDiameter = None
        if not reset:
            # The boxes show the last set
            currentSet = self.logic.getCurrentSet(volumeId)
            meanAirwayDiameter = self.logic.getMeanDiameter(volumeId, self.logic.AIRWAY, currentSet)
            if meanAirwayDiameter is not None:
                self.airwayMeanTextBox.setText(str(meanAirwayDiameter))

            meanVesselDiameter = self.logic.getMeanDiameter(volumeId, self.logic.VESSEL, currentSet)
            if meanVesselDiameter is not None:
                self.vesselMeanTextBox.setText(str(meanVesselDiameter))
            ratio = self.logic.getMeanRatio(meanAirwayDiameter, meanVesselDiameter)
            if ratio is not None:
                self.ratioMeanTextBox.setText(str(ratio))

    def showUnselectedVolumeWarningMessage(self):
        slicer.util.warningDisplay('Please select a volume', windowTitle='Select a volume')

    def showUnselectedStructureWarningMessage(self):
        slicer.util.warningDisplay('Please select Airway, Vessel, or Both to place the right ruler/s', windowTitle='Review structure')

    def switchToRedView(self):
        """ Switch the layout to Red slice only
        :return:
        """
        layoutManager = slicer.app.layoutManager()
        # Test the layout manager is not none in case the module is initialized without a main window
        # This happens for example in automatic tests
        if layoutManager is not None:
            SlicerUtil.changeLayoutToAxial()

    def zoomToSeed(self):
        """
        Dynamic zoom to the center of the current view in all the 2D windows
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

    def zoomBack(self):
        """
        Dynamic zoom to the center of the current view in all the 2D windows
        @return:
        """
        sliceNodes = slicer.util.getNodes('vtkMRMLSliceNode*')
        for sliceNode in list(sliceNodes.values()):
            sliceNode.SetFieldOfView(self.initialFOV[0], self.initialFOV[1], self.initialFOV[2])

        self.zoomed = False

    def __addSceneObservables__(self):
        self.observers.append(slicer.mrmlScene.AddObserver(slicer.vtkMRMLScene.NodeAddedEvent,
                                                           self.__onNodeAddedObserver__))
        self.observers.append(slicer.mrmlScene.AddObserver(slicer.vtkMRMLScene.NodeRemovedEvent, self.__onNodeRemovedObserver__))
        self.observers.append(slicer.mrmlScene.AddObserver(slicer.vtkMRMLScene.EndCloseEvent, self.__onSceneClosed__))
        # The rulers of old scenes are identified by an observer with priority -20 (see LegacyRulersImporter)
        self.observers.append(slicer.mrmlScene.AddObserver(slicer.vtkMRMLScene.EndImportEvent, self.__onSceneImported__, -30.0))

    def __removeSceneObservables(self):
        for observer in self.observers:
            slicer.mrmlScene.RemoveObserver(observer)
        self.observers = []

    def __stopInteraction__(self):
        """ Stop everything that depends on the mouse or on the rulers """
        self.logic.rulers.removeObservers()
        self.logic.rulers.removeIncomplete()    # The placement that was not finished is cancelled
        self.zoomToSeedTimer.stop()
        self.removeZoomObserver()
        self.resetAVButtonsColor()
        for shortcut in self.shortcuts:
            shortcut.setEnabled(False)

    def __displayVolume__(self, volumeId):
        """ Display a volume in the slice views """
        volume = slicer.mrmlScene.GetNodeByID(volumeId) if volumeId else None
        # The volumes do not have a display node while they are being loaded
        if volume is not None and volume.GetDisplayNode() is not None:
            SlicerUtil.displayBackgroundVolume(volumeId)

    def __cancelPlacement__(self):
        """ Cancel the placement of the rulers that were not finished. They are removed later, because the volume selector may be updating
        its list of nodes, and it would not work any more if the scene is modified before it finishes """
        rulers = [node for node in self.logic.rulers.findAll() if not self.logic.rulers.isComplete(node)]
        for node in rulers:
            self.logic.rulers.cancelPlacement(node)

        def removeRulers():
            for node in rulers:
                if node.GetScene() is not None and not self.logic.rulers.isComplete(node):
                    self.logic.rulers.remove(node)
            if self.observers:
                # The module is still active. The current set may be another one now
                self.refreshTextboxes()

        if rulers:
            qt.QTimer.singleShot(0, removeRulers)

    def updateRulers(self):
        """ Display the selected volume with its rulers, and refresh the measurements """
        # A ruler that was not finished could belong to another volume
        self.__cancelPlacement__()
        self.activeRuler = None
        self.resetAVButtonsColor()
        for shortcut in self.shortcuts:
            shortcut.setEnabled(True)
        volumeId = self.volumeSelector.currentNodeID
        # The rulers have to be placed over the image of the selected volume, and the rulers of the other volumes must not be visible
        self.__displayVolume__(volumeId)
        self.logic.hideAllRulers()
        self.logic.rulersVisible(volumeId, True)
        self.logic.observeRulers(volumeId, self.onRulerUpdated)
        self.refreshTextboxes()

    def nextRuler(self):
        if self.activeRuler is None:
            self.onPlaceLongAirwayRulerClicked()
        elif self.activeRuler == 'AL':
            self.onPlaceShortAirwayRulerClicked()
        elif self.activeRuler == 'AS':
            self.onPlaceLongVesselRulerClicked()
        elif self.activeRuler == 'VL':
            self.onPlaceShortVesselRulerClicked()
        elif self.activeRuler == 'VS':
            # self.onSaveReport()
            self.activeRuler = None
            self.onPlaceLongAirwayRulerClicked()

    def removeShortcutKeys(self):
        for shortcut in self.shortcuts:
            shortcut.disconnect('activated()')
            shortcut.setParent(None)
        self.shortcuts = []

    ##########
    # EVENTS #
    ##########
    def onVolumeSelectorChanged(self, node):
        logging.info("Volume selector node changed: {0}".format(
            '(None)' if node is None else node.GetName()
        ))
        if not self.observers:
            # The module is not active. Everything will be updated in the enter method
            return
        self.updateRulers()
        # Preferred contrast
        SlicerUtil.centerAllVolumes()
        self.zoomed = False
        SlicerUtil.changeContrastWindow(1500, -450)

    def onRulerUpdated(self, node, event):
        """ The points of a ruler have been placed, moved or removed """
        if self.logic.rulers.isComplete(node):
            self.resetAVButtonsColor()
        self.refreshTextboxes()

    def resetAVButtonsColor(self):
        self.placeLongAirwayRulerButton.setStyleSheet("font-weight:bold")
        self.placeShortAirwayRulerButton.setStyleSheet("font-weight:bold")
        self.placeLongVesselRulerButton.setStyleSheet("font-weight:bold")
        self.placeShortVesselRulerButton.setStyleSheet("font-weight:bold")

    def onPlaceLongAirwayRulerClicked(self):
        self.startRulerPlacement('AL', self.placeLongAirwayRulerButton)

    def onPlaceShortAirwayRulerClicked(self):
        self.startRulerPlacement('AS', self.placeShortAirwayRulerButton)

    def onPlaceLongVesselRulerClicked(self):
        self.startRulerPlacement('VL', self.placeLongVesselRulerButton)

    def onPlaceShortVesselRulerClicked(self):
        self.startRulerPlacement('VS', self.placeShortVesselRulerButton)

    # def onMoveUpRulerClicked(self):
    #     self.stepSlice(1)
    #
    # def onMoveDownRulerClicked(self):
    #     self.stepSlice(-1)

    def onRemoveRulerClicked(self):
        if slicer.util.confirmYesNoDisplay('Are you sure you want to remove all the rulers from this volume?',
                                           windowTitle='Remove rulers'):
            self.removeRulers()
            self.refreshTextboxes()
            self.activeRuler = None

    def onKeyShortcutClicked(self):
        if self.activateShortcutButton.checked:
            self.shortcuts = []
            volumeId = self.volumeSelector.currentNodeID
            if volumeId == '':
                self.showUnselectedVolumeWarningMessage()
                self.activateShortcutButton.checked = False
                return

            Key_Ctrl = [0x04000000, 0x10000000]  # From QKeySequence enum. Note: On Mac OS X, the ControlModifier value
                                                 # corresponds to the Command keys on the Macintosh keyboard, and the
                                                 # MetaModifier value corresponds to the Control key
            Key_X = 0x58

            for key in Key_Ctrl:
                shortcut = qt.QShortcut(qt.QKeySequence(key+Key_X), slicer.util.mainWindow())
                shortcut.connect('activated()', self.nextRuler)
                self.shortcuts.append(shortcut)
        else:
            self.removeShortcutKeys()

    def onSaveReport(self):
        """ Save the current values in a persistent csv file
        :return:
        """
        volumeId = self.volumeSelector.currentNodeID
        if volumeId:
            caseName = slicer.mrmlScene.GetNodeByID(volumeId).GetName()
            rows = []
            notSaved = []       # Names of the rulers whose structure does not have the other diameter
            for rr in self.logic.getSets(volumeId):
                # The values that were not measured are stored empty
                a1_long = a2_long = v1_long = v2_long = None
                a1_short = a2_short = v1_short = v2_short = None
                airwayLongMm = airwayShortMm = vesselLongMm = vesselShortMm = None
                avRatioLong = avRatioShort = None

                # AIRWAY
                longAirwayRuler, shortAirwayRuler = self.logic.getRulerNodesForStructure(volumeId, self.logic.AIRWAY, rr)

                if self.logic.rulers.isComplete(longAirwayRuler) and self.logic.rulers.isComplete(shortAirwayRuler):
                    airwayLongMm = round(self.logic.rulers.getLength(longAirwayRuler), 2)
                    airwayShortMm = round(self.logic.rulers.getLength(shortAirwayRuler), 2)
                    a1_long, a2_long = self.logic.rulers.getEndpoints(longAirwayRuler)
                    a1_short, a2_short = self.logic.rulers.getEndpoints(shortAirwayRuler)
                    meanAirwayDiameter = self.logic.getMeanDiameter(volumeId, self.logic.AIRWAY, rr)
                else:
                    meanAirwayDiameter = None

                # VESSEL
                longVesselRuler, shortVesselRuler = self.logic.getRulerNodesForStructure(volumeId, self.logic.VESSEL, rr)

                if self.logic.rulers.isComplete(longVesselRuler) and self.logic.rulers.isComplete(shortVesselRuler):
                    vesselLongMm = round(self.logic.rulers.getLength(longVesselRuler), 2)
                    vesselShortMm = round(self.logic.rulers.getLength(shortVesselRuler), 2)
                    v1_long, v2_long = self.logic.rulers.getEndpoints(longVesselRuler)
                    v1_short, v2_short = self.logic.rulers.getEndpoints(shortVesselRuler)
                    meanVesselDiameter = self.logic.getMeanDiameter(volumeId, self.logic.VESSEL, rr)
                else:
                    meanVesselDiameter = None

                for mean, rulers in ((meanAirwayDiameter, (longAirwayRuler, shortAirwayRuler)),
                                     (meanVesselDiameter, (longVesselRuler, shortVesselRuler))):
                    if mean is None:
                        notSaved += [ruler.GetName() for ruler in rulers if self.logic.rulers.isComplete(ruler)]

                if meanAirwayDiameter is None and meanVesselDiameter is None:
                    # There is nothing measured in this set
                    continue
                if airwayLongMm and vesselLongMm:
                    avRatioLong = round(airwayLongMm / vesselLongMm, 2)
                if airwayShortMm and vesselShortMm:
                    avRatioShort = round(airwayShortMm / vesselShortMm, 2)
                avRatioMean = self.logic.getMeanRatio(meanAirwayDiameter, meanVesselDiameter)

                rows.append(dict(
                    caseId=caseName,
                    airwayLongDiameterMm=airwayLongMm,
                    vesselLongDiameterMm=vesselLongMm,
                    avRatioLongMm=avRatioLong,
                    airwayShortDiameterMm=airwayShortMm,
                    vesselShortDiameterMm=vesselShortMm,
                    avRatioShortMm=avRatioShort,
                    airwayMeanDiameterMm=meanAirwayDiameter,
                    vesselMeanDiameterMm=meanVesselDiameter,
                    AVRationMeanMm=avRatioMean,
                    a1_long_r=round(a1_long[0], 2) if a1_long is not None else '',
                    a1_long_a=round(a1_long[1], 2) if a1_long is not None else '',
                    a1_long_s=round(a1_long[2], 2) if a1_long is not None else '',
                    a2_long_r=round(a2_long[0], 2) if a2_long is not None else '',
                    a2_long_a=round(a2_long[1], 2) if a2_long is not None else '',
                    a2_long_s=round(a2_long[2], 2) if a2_long is not None else '',
                    a1_short_r=round(a1_short[0], 2) if a1_short is not None else '',
                    a1_short_a=round(a1_short[1], 2) if a1_short is not None else '',
                    a1_short_s=round(a1_short[2], 2) if a1_short is not None else '',
                    a2_short_r=round(a2_short[0], 2) if a2_short is not None else '',
                    a2_short_a=round(a2_short[1], 2) if a2_short is not None else '',
                    a2_short_s=round(a2_short[2], 2) if a2_short is not None else '',
                    v1_long_r=round(v1_long[0], 2) if v1_long is not None else '',
                    v1_long_a=round(v1_long[1], 2) if v1_long is not None else '',
                    v1_long_s=round(v1_long[2], 2) if v1_long is not None else '',
                    v2_long_r=round(v2_long[0], 2) if v2_long is not None else '',
                    v2_long_a=round(v2_long[1], 2) if v2_long is not None else '',
                    v2_long_s=round(v2_long[2], 2) if v2_long is not None else '',
                    v1_short_r=round(v1_short[0], 2) if v1_short is not None else '',
                    v1_short_a=round(v1_short[1], 2) if v1_short is not None else '',
                    v1_short_s=round(v1_short[2], 2) if v1_short is not None else '',
                    v2_short_r=round(v2_short[0], 2) if v2_short is not None else '',
                    v2_short_a=round(v2_short[1], 2) if v2_short is not None else '',
                    v2_short_s=round(v2_short[2], 2) if v2_short is not None else ''
                ))
            if len(rows) == 0:
                slicer.util.warningDisplay('There is nothing to save. Please place the long and short rulers of an airway or a vessel',
                                           windowTitle='Data not saved')
                return
            # KNOWN ISSUE (see Docs/KnownIssues.md): each time that the data are saved, all the sets of the volume are stored again, so
            # there can be repeated rows, that are also displayed in the PDF report
            # If the data cannot be saved, the error is displayed by the reports widget
            self.reportsWidget.insertRows(rows)
            message = 'The data were saved successfully'
            incomplete = sum(1 for row in rows if row["airwayMeanDiameterMm"] is None or row["vesselMeanDiameterMm"] is None)
            if incomplete > 0:
                message += '.\n\n{} of the {} sets of rulers saved do not have the four rulers, so their ratio is empty'.format(
                    incomplete, len(rows))
            if len(notSaved) > 0:
                message += '.\n\nThese rulers were NOT saved, because the long and the short diameters of the airway or the vessel ' \
                           'are needed: {}'.format(', '.join(notSaved))
            slicer.util.infoDisplay(message, windowTitle='Data saved')
            # self.removeRulers()
            self.activeRuler = None
        else:
            self.resetAVButtonsColor()
            self.showUnselectedVolumeWarningMessage()
            return

    def onPrintReportToPDF(self):
        """
        Print a pdf report
        """
        volumeId = self.volumeSelector.currentNodeID
        if volumeId:
            pdfReporter = PdfReporter()

            scalarVolumeNode = slicer.mrmlScene.GetNodeByID(volumeId)
            caseName = scalarVolumeNode.GetName()

            # Get the values that are going to be inserted in the html template
            values = dict()
            values["@@PATH_TO_STATIC@@"] = os.path.join(os.path.dirname(os.path.realpath(__file__)), "Resources/")
            values["@@SUBJECT@@"] = "Subject: " + str(caseName)
            values["@@SUMMARY@@"] = "Level of Bronchiectasis: "

            reportsWidgetLogic = self.reportsWidget.logic
            tableNode = reportsWidgetLogic.tableNode

            pdfRows = """"""
            for rr in range(tableNode.GetNumberOfRows()):
                # Values of the row by column. The ones that were not measured are empty (0 in old versions)
                row = dict((description, tableNode.GetCellText(rr, i))
                           for i, description in enumerate(reportsWidgetLogic.columnsDict.values()))
                if row["caseId"] == caseName:
                    date = row[reportsWidgetLogic.TIMESTAMP_COLUMN_KEY].split(' ')[0]
                    meanAirwayDiameter = float(row["airwayMeanDiameterMm"] or 0)
                    meanVesselDiameter = float(row["vesselMeanDiameterMm"] or 0)
                    # Old versions stored the ratio of another set of rulers, but the mean diameters are right
                    meanRatio = self.logic.getMeanRatio(meanAirwayDiameter, meanVesselDiameter)

                    ijkLocation = "-"
                    if meanAirwayDiameter:
                        # Center of the long ruler of the airway
                        rasLocation = np.mean([[float(row["{}_long_{}".format(point, axis)]) for axis in "ras"]
                                               for point in ("a1", "a2")], axis=0)
                        rasLocation = rasLocation.tolist()

                        ijkCoords = self.RAStoIJK(scalarVolumeNode, rasLocation)
                        ijkLocation = str([int(ijkCoords[0]), int(ijkCoords[1]), int(ijkCoords[2])])

                    pdfRows += """<tr>
                      <td align="center">{} </td>
                      <td align="center">{} </td>
                      <td align="center">{} </td>
                      <td align="center">{} </td>
                      <td align="center">{} </td>
                    </tr>""".format(date, ijkLocation, *["{:.2f}".format(value) if value else "-"
                                                         for value in (meanAirwayDiameter, meanVesselDiameter, meanRatio)])

            values["@@TABLE_ROWS@@"] = pdfRows

            # Get the path to the html template
            htmlTemplatePath = os.path.join(os.path.dirname(os.path.realpath(__file__)),
                                            "Resources/CIP_AVRatioReport.html")
            # Get a list of image absolute paths that may be needed for the report. In this case, we get the ACIL logo
            imagesFileList = [SlicerUtil.ACIL_LOGO_PATH]

            # Print the report. Remember that we can optionally specify the absolute path where the report is going to
            # be stored
            pdfReporter.printPdf(htmlTemplatePath, values, self.reportPrinted, imagesFileList=imagesFileList)
        else:
            self.resetAVButtonsColor()
            self.showUnselectedVolumeWarningMessage()
            return

    def reportPrinted(self, reportPath):
        Util.openFile(reportPath)

    def RAStoIJK(self, volumeNode, rasCoords):
        """ Transform a list of RAS coords in IJK for a volume
        :return: list of IJK coordinates
        """
        rastoijk = vtk.vtkMatrix4x4()
        volumeNode.GetRASToIJKMatrix(rastoijk)
        rasCoords.append(1.0)
        return list(rastoijk.MultiplyPoint(rasCoords))

    def getSliceWidget(self):
        activeWindow = self.getActiveWindow()
        lm = slicer.app.layoutManager()
        if activeWindow == self.AXIAL:
            sliceWidget = lm.sliceWidget('Red')
        elif activeWindow == self.SAGITTAL:
            sliceWidget = lm.sliceWidget('Yellow')
        else:
            sliceWidget = lm.sliceWidget('Green')

        return sliceWidget

    def getActiveWindow(self):
        lm = slicer.app.layoutManager()
        return lm.layout

    def removeZoomObserver(self):
        for interactor, tag in self.zoomObserver:
            interactor.RemoveObserver(tag)
        self.zoomObserver = []

    def zoomToPosition(self, observee, event):
        if event == 'LeftButtonPressEvent' and not self.zoomed:
            self.initialRAS = self.getInitialRAS()
            self.initialFOV = self.getInitialFOV()
            sliceNode = self.getSliceNode()

            xy = self.interactor.GetLastEventPosition()
            xyzw = [xy[0], xy[1], 0, 1]
            rasw = [0.0, 0.0, 0.0, 1.0]

            sliceNode.GetXYToRAS().MultiplyPoint(xyzw, rasw)
            SlicerUtil.jumpToSeed(rasw)

            self.zoomToSeedTimer.start()
            self.removeZoomObserver()
            self.zoomed = True

    def getSliceNode(self):
        sliceNodes = slicer.util.getNodes('vtkMRMLSliceNode*')

        activeWindow = self.getActiveWindow()
        if activeWindow == self.AXIAL:
            sliceNode = sliceNodes['Red']
        elif activeWindow == self.SAGITTAL:
            sliceNode = sliceNodes['Yellow']
        else:
            sliceNode = sliceNodes['Green']

        return sliceNode

    def resetRulerMode(self):
        applicationLogic = slicer.app.applicationLogic()
        interactionNode = applicationLogic.GetInteractionNode()
        interactionNode.Reset(None)
        self.resetAVButtonsColor()
        self.activeRuler = None
        # if self.activeRuler == 'AL':
        #     self.onPlaceLongAirwayRulerClicked()
        # elif self.activeRuler == 'AS':
        #     self.onPlaceShortAirwayRulerClicked()
        # elif self.activeRuler == 'VL':
        #     self.onPlaceLongVesselRulerClicked()
        # elif self.activeRuler == 'VS':
        #     self.onPlaceShortVesselRulerClicked()

    def onJumpToPlaceButtonClicked(self):
        """
        Zoom to the area around the clicked point
        """
        self.resetRulerMode()
        self.removeZoomObserver()
        sliceWidget = self.getSliceWidget()
        self.interactor = sliceWidget.sliceView().interactor()

        style = sliceWidget.sliceView().interactorStyle().GetInteractor()
        tag = style.AddObserver('LeftButtonPressEvent', self.zoomToPosition, 2)
        self.zoomObserver.append([style, tag])

    def onJumpBackButtonClicked(self):
        """
        Zoom to the area around the clicked point
        """
        self.zoomToSeedTimer.stop()
        self.removeZoomObserver()
        if self.zoomed:
            self.zoomBack()
            SlicerUtil.jumpToSeed(self.initialRAS)
        else:
            # The field of view before the zoom is unknown. Display the current slices completely
            layoutManager = slicer.app.layoutManager()
            for name in layoutManager.sliceViewNames():
                sliceLogic = layoutManager.sliceWidget(name).sliceLogic()
                offset = sliceLogic.GetSliceOffset()
                sliceLogic.FitSliceToAll()
                sliceLogic.SetSliceOffset(offset)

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


# CIP_AVRatioLogic
#
class CIP_AVRatioLogic(ScriptedLoadableModuleLogic):
    """This class should implement all the actual
    computation done by your module.    The interface
    should be such that other python code can import
    this class and make use of the functionality without
    requiring an instance of the Widget.
    Uses ScriptedLoadableModuleLogic base class, available at:
    https://github.com/Slicer/Slicer/blob/master/Base/Python/slicer/ScriptedLoadableModule.py
    """

    NONE = 0
    AIRWAY = 1
    VESSEL = 2
    BOTH = 3

    SLICEFACTOR = 0.6
    AXIAL = 6
    SAGITTAL = 7
    CORONAL = 8

    defaultColor = [0.3, 1.0, 0.0]
    defaultAirwayColor = [0.0, 0.0, 1.0]
    defaultVesselColor = [1.0, 0.0, 0.0]
    defaultWarningColor = [1.0, 1.0, 0.0]

    def __init__(self):
        self.currentActiveVolumeId = None
        # The role of each ruler is AL_n, AS_n, VL_n or VS_n (airway/vessel, long/short, number of the set). It is saved with the
        # scene, so it should not be changed
        self.rulers = VolumeRulers("CIP_AVRatio", "AV ratio rulers")

    def getRuler(self, volumeId, rulerType, ruler_id):
        """ Search for a ruler
        :param rulerType: 'AL', 'AS', 'VL' or 'VS'
        :param ruler_id: number of the set
        :return: vtkMRMLMarkupsLineNode or None
        """
        return self.rulers.find(volumeId, '{}_{}'.format(rulerType, ruler_id))

    def getSets(self, volumeId):
        """ Sorted list with the numbers of the sets of rulers of a volume """
        if not volumeId:
            return []
        matches = [re.match(r'^(AL|AS|VL|VS)_(\d+)$', role or '') for role in self.rulers.getRoles(volumeId)]
        return sorted(set(int(match.group(2)) for match in matches if match))

    def getCurrentSet(self, volumeId):
        """ Number of the last set of rulers of a volume (0 if there are no rulers yet) """
        return max(self.getSets(volumeId), default=0)

    def startRulerPlacement(self, volumeId, rulerType, ruler_id):
        """ The user will place the two ends of the ruler with the mouse
        See getRuler for the parameters
        :return: vtkMRMLMarkupsLineNode
        """
        role = '{}_{}'.format(rulerType, ruler_id)
        color = self.defaultAirwayColor if rulerType in ('AL', 'AS') else self.defaultVesselColor
        return self.rulers.startPlacement(volumeId, role, role, color)

    def getRulerNodesForStructure(self, volumeId, structureId, ruler_id):
        """ Search for the two rulers of a structure (Airway or Vessel) in a volume.
        :param volumeId:
        :param structureId: Airway (1), Vessel (2)
        :param ruler_id: number of the set
        :return: tuple with the long and the short ruler (None if it does not exist)
        """
        if structureId == self.AIRWAY:  # Airway
            longRole = 'AL_{}'.format(str(ruler_id))
            shortRole = 'AS_{}'.format(str(ruler_id))
        elif structureId == self.VESSEL:  # Vessel:
            longRole = 'VL_{}'.format(str(ruler_id))
            shortRole = 'VS_{}'.format(str(ruler_id))
        else:
            return None, None

        return self.rulers.find(volumeId, longRole), self.rulers.find(volumeId, shortRole)

    def getMeanDiameter(self, volumeId, structureId, ruler_id):
        """ Mean of the long and short diameters of a structure in mm, or None if any of the two rulers is not complete
        See getRulerNodesForStructure for the parameters
        """
        longDiameter, shortDiameter = [self.rulers.getLength(node)
                                       for node in self.getRulerNodesForStructure(volumeId, structureId, ruler_id)]
        if longDiameter is None or shortDiameter is None:
            return None
        return round((longDiameter + shortDiameter) / 2.0, 2)

    @staticmethod
    def getMeanRatio(meanAirwayDiameter, meanVesselDiameter):
        """ Ratio between the mean diameters of the airway and the vessel, or None if any of them was not measured """
        if not meanAirwayDiameter or not meanVesselDiameter:
            return None
        return round(meanAirwayDiameter / meanVesselDiameter, 2)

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


class CIP_AVRatioTest(ScriptedLoadableModuleTest):
    """ Self test of the module. It uses synthetic data only: no network, external data or CLI modules are needed """

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.skipped = []   # Tests that could not be run, and the reason. It is displayed by Testing/run_tests_in_slicer.py

    def setUp(self):
        slicer.mrmlScene.Clear(0)
        self.folder = tempfile.mkdtemp(prefix="CIP_AVRatioTest")
        # The results of the user are never modified
        SlicerUtil.setSettingsDataFolderOverride(os.path.join(self.folder, "data"))
        self.messages = []      # Name of the function and text of the messages displayed to the user
        self.patches = []
        for name in ("infoDisplay", "warningDisplay", "errorDisplay", "confirmYesNoDisplay"):
            self._patch(slicer.util, name, lambda text, name=name, **kwargs: self.messages.append((name, text)) or True)
        self.widget = None

    def tearDown(self):
        self._closeWidget()
        for patch in self.patches:
            patch.stop()
        SlicerUtil.setSettingsDataFolderOverride(None)
        slicer.mrmlScene.Clear(0)
        shutil.rmtree(self.folder, ignore_errors=True)

    def _skip(self, reason):
        self.skipped.append(reason)
        logging.warning("Test skipped: {}".format(reason))

    def _patch(self, target, name, function):
        patch = unittest.mock.patch.object(target, name, function)
        patch.start()
        self.patches.append(patch)

    def _openWidget(self):
        """ Open a panel of the module that stores the results in the folder of the test """
        self.parentWidget = slicer.qMRMLWidget()
        self.parentWidget.setLayout(qt.QVBoxLayout())
        self.parentWidget.setMRMLScene(slicer.mrmlScene)
        self.widget = CIP_AVRatioWidget(self.parentWidget)
        self.widget.setup()
        self.widget.enter()
        return self.widget

    def _closeWidget(self):
        if self.widget is not None:
            self.widget.exit()
            self.widget.cleanup()
            self.widget = None
            self.parentWidget.deleteLater()

    def _createVolume(self, name):
        """ Volume with the axes of a regular axial CT and slices of 2.5 mm between S = 0 and S = 47.5 """
        volume = slicer.util.addVolumeFromArray(np.zeros((20, 512, 512), np.int16), name=name)
        volume.SetIJKToRASDirections(-1, 0, 0, 0, -1, 0, 0, 0, 1)
        volume.SetSpacing(0.5, 0.5, 2.5)
        volume.SetOrigin(128, 128, 0)
        return volume

    def _getRows(self):
        """ Saved results: list of dictionaries by column name """
        logic = self.widget.reportsWidget.logic
        return [dict((name, logic.tableNode.GetCellText(row, i)) for i, name in enumerate(logic.columnsDict.values()))
                for row in range(logic.tableNode.GetNumberOfRows())]

    def _saveScene(self, volumes, fileName):
        """ Save a scene in the current format (.mrb), or in .mrml to keep the nodes of the Annotations module """
        filePath = os.path.join(self.folder, fileName)
        if fileName.endswith(".mrb"):
            self.assertTrue(slicer.util.saveScene(filePath))
        else:
            slicer.mrmlScene.SetRootDirectory(self.folder)
            for volume in volumes:
                self.assertTrue(slicer.util.saveNode(volume, os.path.join(self.folder, volume.GetName() + ".nrrd")))
            self.assertTrue(slicer.mrmlScene.Commit(filePath))
        return filePath

    def _createAnnotationRuler(self, volume, suffix, name, start, end):
        """ Ruler in the hierarchy that was created by the versions of the module that used the Annotations module """
        parentName = volume.GetID() + suffix
        parent = slicer.mrmlScene.GetFirstNodeByName(parentName)
        if parent is None:
            parent = slicer.mrmlScene.AddNewNodeByClass("vtkMRMLAnnotationHierarchyNode", parentName)
        ruler = slicer.mrmlScene.AddNewNodeByClass("vtkMRMLAnnotationRulerNode")
        ruler.SetName(name)
        ruler.SetPosition1(start)
        ruler.SetPosition2(end)
        wrapper = slicer.mrmlScene.AddNewNodeByClass("vtkMRMLAnnotationHierarchyNode")
        wrapper.SetParentNodeID(parent.GetID())
        wrapper.SetAssociatedNodeID(ruler.GetID())

    TYPES = ("AL", "AS", "VL", "VS")

    def _addSet(self, lengths):
        """ Emulate that the user places the rulers of a set with the buttons of the panel
        :param lengths: length in mm of the rulers AL, AS, VL and VS (None if the ruler is not placed)
        """
        widget = self.widget
        for y, (rulerType, length) in enumerate(zip(self.TYPES, lengths)):
            if length is not None:
                self._click(rulerType)
                ruler = [n for n in widget.logic.rulers.findAll(widget.currentVolumeId) if not widget.logic.rulers.isComplete(n)][0]
                self.assertEqual(widget.logic.rulers.getRole(ruler)[:3], rulerType + "_")
                widget.logic.rulers.setEndpoints(ruler, [10, 10 * y, 5], [10 + length, 10 * y, 5])
                slicer.app.applicationLogic().GetInteractionNode().SwitchToViewTransformMode()

    def _getButton(self, rulerType):
        name = dict(zip(self.TYPES, ("LongAirway", "ShortAirway", "LongVessel", "ShortVessel")))[rulerType]
        return SlicerUtil.findChild(self.parentWidget, name="place{}RulerButton".format(name))

    def _click(self, rulerType):
        self._getButton(rulerType).click()

    def _setLength(self, volume, role, length):
        """ Emulate that the user moves the second point of a ruler """
        rulers = self.widget.logic.rulers
        start = rulers.getEndpoints(rulers.find(volume, role))[0]
        rulers.setEndpoints(rulers.find(volume, role), start, [start[0] + length, start[1], start[2]])

    def _checkBoxes(self, airway, vessel, ratio):
        """ Check the values displayed ("" if the box has to be empty) """
        self.assertEqual([box.text for box in (self.widget.airwayMeanTextBox, self.widget.vesselMeanTextBox, self.widget.ratioMeanTextBox)],
                         [airway, vessel, ratio])

    def test_ratio(self):
        """ The means and the ratio are the ones of the current set, and they are updated when any ruler is edited """
        ct = self._createVolume("ct")
        widget = self._openWidget()
        self._checkBoxes("", "", "")
        self._addSet([10, 8, None, None])
        self._checkBoxes("9.0", "", "")
        self._addSet([None, None, 6, 6])
        self.assertEqual(widget.logic.getSets(ct.GetID()), [0])
        self._checkBoxes("9.0", "6.0", "1.5")
        self._setLength(ct, "AL_0", 16)
        self._checkBoxes("12.0", "6.0", "2.0")
        self._addSet([4, 4, 8, 8])
        self.assertEqual(widget.logic.getSets(ct.GetID()), [0, 1])
        self._checkBoxes("4.0", "8.0", "0.5")
        # Remove a ruler in another panel, and place only its first point again
        slicer.mrmlScene.RemoveNode(widget.logic.getRuler(ct.GetID(), "VS", 1))
        self._checkBoxes("4.0", "", "")
        self._click("VS")
        widget.logic.getRuler(ct.GetID(), "VS", 1).AddControlPointWorld(vtk.vtkVector3d(1, 2, 3))
        self._checkBoxes("4.0", "", "")
        widget.onRemoveRulerClicked()
        self._checkBoxes("", "", "")
        self.assertEqual(slicer.util.getNodesByClass("vtkMRMLMarkupsLineNode"), [])

    def test_sets(self):
        """ The rulers that are not finished are removed, and they do not change the set of the next ruler """
        ct = self._createVolume("ct")
        widget = self._openWidget()
        logic = widget.logic
        def getRoles():
            return sorted(logic.rulers.getRoles(ct))
        self._addSet([10, 8, None, None])
        self._click("AL")
        self.assertEqual(getRoles(), ["AL_0", "AL_1", "AS_0"])
        self.assertIn("rgb", self._getButton("AL").styleSheet)
        self._addSet([None, None, 6, None])
        self.assertEqual(getRoles(), ["AL_0", "AS_0", "VL_0"])
        self.assertNotIn("rgb", self._getButton("VL").styleSheet)
        # Shortcut: AL, AS, VL, VS, and a new set
        self._click("VS")
        for role in ("AL_1", "AS_1", "VL_1", "VS_1", "AL_2"):
            if role == "AL_1":
                logic.rulers.setEndpoints(logic.rulers.find(ct, "VS_0"), [0, 0, 0], [6, 0, 0])
            widget.nextRuler()
            ruler = logic.rulers.find(ct, role)
            self.assertFalse(logic.rulers.isComplete(ruler), role)
            self.assertTrue(logic.rulers.isPlacing(ruler), role)
            if role != "AL_2":
                logic.rulers.setEndpoints(ruler, [0, 0, 0], [5, 0, 0])
        # Nothing is waiting for the mouse after the module is closed
        widget.exit()
        self.assertEqual(len(getRoles()), 8)
        interactionNode = slicer.app.applicationLogic().GetInteractionNode()
        self.assertEqual(interactionNode.GetCurrentInteractionMode(), interactionNode.ViewTransform)
        widget.enter()

    def test_mouse(self):
        """ Place a ruler and zoom with the mouse """
        layoutManager = slicer.app.layoutManager()
        if layoutManager is None:
            return self._skip("The placement of rulers with the mouse needs the main window")
        ct = self._createVolume("ct")
        widget = self._openWidget()
        slicer.app.processEvents()
        interactor = layoutManager.sliceWidget("Red").sliceView().interactor()
        sliceNode = layoutManager.sliceWidget("Red").mrmlSliceNode()

        def click(x, y):
            """ Click in a position relative to the size of the view, and get its RAS coordinates """
            width, height = interactor.GetSize()
            x, y = int(width * x), int(height * y)
            interactor.SetEventInformation(x, y)
            interactor.EnterEvent()
            interactor.MouseMoveEvent()
            slicer.app.processEvents()
            ras = sliceNode.GetXYToRAS().MultiplyPoint((x, y, 0, 1))[:3]
            interactor.SetEventInformation(x, y)
            interactor.LeftButtonPressEvent()
            interactor.LeftButtonReleaseEvent()
            slicer.app.processEvents()
            return ras

        points = {}
        for i, rulerType in enumerate(self.TYPES):
            self._click(rulerType)
            points[rulerType] = [click(0.4, 0.3 + i / 10.0), click(0.5 + i / 50.0, 0.3 + i / 10.0)]
            self.assertNotIn("rgb", self._getButton(rulerType).styleSheet)
        lengths = [np.linalg.norm(np.subtract(*points[rulerType])) for rulerType in self.TYPES]
        self.assertGreater(min(lengths), 1)
        self.assertEqual(len(widget.logic.rulers.findAll(ct)), 4)
        airway, vessel = (lengths[0] + lengths[1]) / 2, (lengths[2] + lengths[3]) / 2
        self.assertAlmostEqual(float(widget.airwayMeanTextBox.text), airway, delta=0.011)
        self.assertAlmostEqual(float(widget.vesselMeanTextBox.text), vessel, delta=0.011)
        self.assertAlmostEqual(float(widget.ratioMeanTextBox.text), airway / vessel, delta=0.011)

        # Zoom. The click does not create any ruler
        fieldOfView = sliceNode.GetFieldOfView()
        widget.zoomToPlaceButton.click()
        ras = click(0.6, 0.6)
        self.assertTrue(widget.zoomToSeedTimer.active)
        widget.zoomToSeed()
        self.assertLess(sliceNode.GetFieldOfView()[0], fieldOfView[0])
        np.testing.assert_allclose([sliceNode.GetSliceToRAS().GetElement(i, 3) for i in (0, 1)], ras[:2], atol=1e-3)
        widget.zoomBackButton.click()
        self.assertFalse(widget.zoomToSeedTimer.active)
        np.testing.assert_allclose(sliceNode.GetFieldOfView(), fieldOfView)
        # Zoom out when there is no zoom: the slice does not change
        sliceNode.SetSliceOffset(30)
        widget.zoomBackButton.click()
        self.assertAlmostEqual(sliceNode.GetSliceOffset(), 30, places=4)
        self.assertEqual(len(slicer.util.getNodesByClass("vtkMRMLMarkupsLineNode")), 4)

    def _checkRow(self, row, **expected):
        for name, value in expected.items():
            self.assertEqual(row[name], value, name)

    def test_save(self):
        """ Each row has the values of its own set, and nothing is stored for the structures that were not measured """
        ct = self._createVolume("ct")
        widget = self._openWidget()
        widget.reportsWidget.saveButton.click()
        self.assertEqual(self._getRows(), [])
        self._addSet([10, 8, 6, 4])
        self._addSet([4, 4, 8, 8])
        self._addSet([None, None, 5, 5])
        self._addSet([7, None, None, None])     # The airway of the last set only has one ruler, so it is not measured
        widget.reportsWidget.saveButton.click()
        self.assertEqual([m[0] for m in self.messages], ["warningDisplay", "infoDisplay"])
        rows = self._getRows()
        self.assertEqual(len(rows), 3)
        self._checkRow(rows[0], caseId="ct", airwayLongDiameterMm="10.0", airwayShortDiameterMm="8.0", airwayMeanDiameterMm="9.0",
                       vesselLongDiameterMm="6.0", vesselShortDiameterMm="4.0", vesselMeanDiameterMm="5.0",
                       avRatioLongMm="1.67", avRatioShortMm="2.0", AVRationMeanMm="1.8",
                       a1_long_r="10.0", a1_long_a="0.0", a1_long_s="5.0", a2_long_r="20.0", a2_long_a="0.0", a2_long_s="5.0",
                       a1_short_a="10.0", a2_short_r="18.0", v1_long_a="20.0", v2_long_r="16.0", v1_short_a="30.0", v2_short_r="14.0")
        self._checkRow(rows[1], caseId="ct", airwayMeanDiameterMm="4.0", vesselMeanDiameterMm="8.0",
                       avRatioLongMm="0.5", avRatioShortMm="0.5", AVRationMeanMm="0.5")
        self._checkRow(rows[2], caseId="ct", vesselLongDiameterMm="5.0", vesselShortDiameterMm="5.0", vesselMeanDiameterMm="5.0", v2_long_r="15.0")
        for name, value in rows[2].items():
            if name.startswith(("airway", "avRatio", "AVRation", "a1", "a2")):
                self.assertEqual(value, "", name)

        # Save again after a ruler of the first set is edited
        self._setLength(ct, "AL_0", 16)
        widget.reportsWidget.saveButton.click()
        rows = self._getRows()
        self.assertEqual(len(rows), 6)
        self._checkRow(rows[3], airwayLongDiameterMm="16.0", airwayMeanDiameterMm="12.0", vesselMeanDiameterMm="5.0", AVRationMeanMm="2.4")
        self._checkRow(rows[4], AVRationMeanMm="0.5")

        # The data cannot be saved: the user is not told that they were
        del self.messages[:]
        def insertRows(rows):
            raise CaseReportsStorageError("read only")
        self._patch(widget.reportsWidget, "insertRows", insertRows)
        widget.reportsWidget.saveButton.click()
        self.assertEqual([m[0] for m in self.messages], ["errorDisplay"])

    def test_rulersNotSaved(self):
        """ The user is told which rulers were not saved because their structure is not measured """
        self._createVolume("ct")
        widget = self._openWidget()
        self._addSet([10, 8, 6, 6])
        widget.reportsWidget.saveButton.click()
        self.assertEqual(self.messages[-1], ("infoDisplay", "The data were saved successfully"))
        self._addSet([9, 9, 4, None])       # The set is saved without the vessel
        self._addSet([12, None, 6, None])   # Nothing is saved
        widget.reportsWidget.saveButton.click()
        name, text = self.messages[-1]
        self.assertEqual(name, "infoDisplay")
        self.assertIn("1 of the 2 sets", text)
        self.assertTrue(text.endswith(": VL_1, AL_2, VL_2"), text)
        self.assertEqual(len(self._getRows()), 3)

    def test_twoVolumes(self):
        """ The rulers and the results of each volume are independent """
        cts = [self._createVolume(name) for name in ("ct1", "ct2")]
        widget = self._openWidget()
        logic = widget.logic
        widget.volumeSelector.setCurrentNode(cts[0])
        self._addSet([10, 8, 6, 6])
        self._addSet([4, 4, 8, 8])
        self._click("AL")   # The volume is changed before placing the ruler
        widget.volumeSelector.setCurrentNode(cts[1])
        interactionNode = slicer.app.applicationLogic().GetInteractionNode()
        self.assertEqual(interactionNode.GetCurrentInteractionMode(), interactionNode.ViewTransform)
        slicer.app.processEvents()
        self.assertEqual([len(logic.rulers.findAll(ct)) for ct in cts], [8, 0])
        # There is nothing for the second volume
        self._checkBoxes("", "", "")
        widget.onSaveReport()
        self.assertEqual(self._getRows(), [])
        self._addSet([6, 6, 5, 5])
        self.assertEqual(logic.getSets(cts[1].GetID()), [0])
        self._checkBoxes("6.0", "5.0", "1.2")
        widget.onSaveReport()
        rows = self._getRows()
        self.assertEqual(len(rows), 1)
        self._checkRow(rows[0], caseId="ct2", airwayMeanDiameterMm="6.0", vesselMeanDiameterMm="5.0", AVRationMeanMm="1.2")

        widget.volumeSelector.setCurrentNode(cts[0])
        self._checkBoxes("4.0", "8.0", "0.5")
        # The rulers that already existed are observed again, and the ones of the other volume are not displayed
        self._setLength(cts[0], "AL_1", 12)
        self._checkBoxes("8.0", "8.0", "1.0")
        self._setLength(cts[1], "AL_0", 20)
        self._checkBoxes("8.0", "8.0", "1.0")
        for i, visible in ((0, 1), (1, 0)):
            self.assertEqual(set(n.GetDisplayVisibility() for n in logic.rulers.findAll(cts[i])), {visible})
        if slicer.app.layoutManager() is not None:
            self.assertEqual(SlicerUtil.getActiveVolumeIdInRedSlice(), cts[0].GetID())
        widget.onRemoveRulerClicked()
        self.assertEqual([len(logic.rulers.findAll(ct)) for ct in cts], [0, 4])

    def test_scenes(self):
        """ The rulers are available after loading a scene, also the ones that were saved by old versions of the module """
        cts = [self._createVolume(name) for name in ("ct1", "ct2")]
        widget = self._openWidget()
        lengths = ([10, 8, 6, 6], [4, 4, 8, 8])
        for ct in cts:
            widget.volumeSelector.setCurrentNode(ct)
            self._addSet(lengths[cts.index(ct)])
            self._addSet([6, 6, 5, 5])
        newScene = self._saveScene(cts, "new.mrb")

        slicer.mrmlScene.Clear(0)
        self._checkBoxes("", "", "")
        cts = [self._createVolume(name) for name in ("ct1", "ct2")]
        for i, ct in enumerate(cts):
            # The numbers were not repeated in different volumes
            for n, values in enumerate((lengths[i], [6, 6, 5, 5])):
                for rulerType, length in zip(self.TYPES, values):
                    self._createAnnotationRuler(ct, "_avRulersNode", "{}_{}".format(rulerType, 2 * i + n), [0, 0, 0], [length, 0, 0])
        oldScene = self._saveScene(cts, "old.mrml")

        slicer.mrmlScene.Clear(0)
        for scene in (newScene, oldScene):
            # The module is open while the scene is loaded
            slicer.util.loadScene(scene)
            self.assertNotEqual(widget.currentVolumeId, "")
            n = len(self._getRows())
            for name, airway, vessel, ratio in (("ct1", "9.0", "6.0", "1.5"), ("ct2", "4.0", "8.0", "0.5")):
                ct = slicer.util.getNode(name)
                widget.volumeSelector.setCurrentNode(ct)
                self._checkBoxes("6.0", "5.0", "1.2")
                # The boxes are updated when a ruler that was loaded with the scene is edited
                role = "AL_{}".format(widget.logic.getSets(ct.GetID())[-1])
                self._setLength(ct, role, 14)
                self._checkBoxes("10.0", "5.0", "2.0")
                self._setLength(ct, role, 6)
                self._checkBoxes("6.0", "5.0", "1.2")
                widget.onSaveReport()
                rows = self._getRows()[-2:]
                self._checkRow(rows[0], caseId=name, airwayMeanDiameterMm=airway, vesselMeanDiameterMm=vessel, AVRationMeanMm=ratio)
                self._checkRow(rows[1], caseId=name, AVRationMeanMm="1.2")
                # Next set
                sets = widget.logic.getSets(ct.GetID())
                self._addSet([9, 9, 3, 3])
                self._checkBoxes("9.0", "3.0", "3.0")
                self.assertEqual(widget.logic.getSets(ct.GetID()), sets + [sets[-1] + 1])
            self.assertEqual(len(self._getRows()), n + 4)
            slicer.mrmlScene.Clear(0)

    def test_addScene(self):
        """ Add a scene to the current one while a ruler is being placed. The volume selector still works """
        scene = self._saveScene([self._createVolume("other")], "other.mrb")
        slicer.mrmlScene.Clear(0)
        cts = [self._createVolume(name) for name in ("ct1", "ct2")]
        widget = self._openWidget()
        slicer.app.processEvents()
        widget.volumeSelector.setCurrentNode(cts[1])
        self._addSet([10, 8, 6, 6])
        self._click("AL")
        slicer.util.loadScene(scene)
        slicer.app.processEvents()
        self.assertEqual(widget.volumeSelector.nodeCount(), 3)
        self.assertNotEqual(widget.currentVolumeId, "")
        for name, boxes in (("ct1", ("", "", "")), ("other", ("", "", "")), ("ct2", ("9.0", "6.0", "1.5"))):
            ct = slicer.util.getNode(name)
            widget.volumeSelector.setCurrentNode(ct)
            self.assertEqual(widget.currentVolumeId, ct.GetID())
            self._checkBoxes(*boxes)
        # The ruler that was not finished was removed
        self.assertEqual(sorted(widget.logic.rulers.getRoles(cts[1])), ["AL_0", "AS_0", "VL_0", "VS_0"])
        self.assertEqual(len(widget.logic.rulers.findAll()), 4)
        interactionNode = slicer.app.applicationLogic().GetInteractionNode()
        self.assertEqual(interactionNode.GetCurrentInteractionMode(), interactionNode.ViewTransform)
        self._addSet([4, 4, 8, 8])
        self._checkBoxes("4.0", "8.0", "0.5")

    def test_report(self):
        """ The report can be printed when there are incomplete sets, and it does not trust the ratio saved by old versions """
        ct = self._createVolume("ct")
        widget = self._openWidget()
        self._addSet([10, 8, 6, 6])
        self._addSet([7, 7, None, None])
        widget.onSaveReport()
        # Set without airway saved by an old version: it has the position and the ratio of another set
        widget.reportsWidget.insertRow(caseId="ct", airwayMeanDiameterMm="0.0", vesselMeanDiameterMm="4.0", AVRationMeanMm="1.5",
                                       a1_long_r="10.0", a1_long_a="0.0", a1_long_s="5.0", a2_long_r="20.0", a2_long_a="0.0", a2_long_s="5.0")
        # Old set without rulers of the airway, and complete set with the ratio of another set
        widget.reportsWidget.insertRow(caseId="ct", airwayMeanDiameterMm="0.0", vesselMeanDiameterMm="0.0", AVRationMeanMm="0")
        widget.reportsWidget.insertRow(caseId="ct", airwayMeanDiameterMm="4.0", vesselMeanDiameterMm="8.0", AVRationMeanMm="1.5",
                                       a1_long_r="10.0", a1_long_a="0.0", a1_long_s="5.0", a2_long_r="20.0", a2_long_a="0.0", a2_long_s="5.0")
        widget.reportsWidget.insertRow(caseId="other", airwayMeanDiameterMm="1.0", vesselMeanDiameterMm="1.0")

        reports, values = [], []
        self._patch(Util, "openFile", reports.append)
        printPdf = PdfReporter.printPdf
        def printPdfAndKeepValues(reporter, template, templateValues, *args, **kwargs):
            values.append(templateValues)
            return printPdf(reporter, template, templateValues, *args, **kwargs)
        self._patch(PdfReporter, "printPdf", printPdfAndKeepValues)
        SlicerUtil.findChild(self.parentWidget, name="reportPrintButton").click()
        self.assertEqual(len(reports), 1)
        with open(reports[0], "rb") as f:
            self.assertEqual(f.read(4), b"%PDF")
        cells = [re.findall(r"<td[^>]*>(.*?) </td>", row)[1:] for row in values[0]["@@TABLE_ROWS@@"].split("</tr>")[:-1]]
        # Location: R = 15 and 13.5, A = 0, S = 5 -> i = (128 - R) / 0.5, j = 128 / 0.5, k = 5 / 2.5
        self.assertEqual(cells, [["[226, 256, 2]", "9.00", "6.00", "1.50"],
                                 ["[229, 256, 2]", "7.00", "-", "-"],
                                 ["-", "-", "4.00", "-"],
                                 ["-", "-", "-", "-"],
                                 ["[226, 256, 2]", "4.00", "8.00", "0.50"]])

    def test_module(self):
        """ Open, leave and reload the panel of the module """
        ct = self._createVolume("ct")
        if slicer.app.layoutManager() is None:
            slicer.modules.cip_avratio.widgetRepresentation()
        else:
            slicer.util.selectModule("CIP_AVRatio")
        slicer.util.reloadScriptedModule("CIP_AVRatio")
        slicer.app.processEvents()
        widget = slicer.modules.CIP_AVRatioWidget
        self.assertEqual(widget.currentVolumeId, ct.GetID())
        if slicer.app.layoutManager() is None:
            return
        self.assertGreater(len(widget.observers), 0)
        slicer.util.selectModule("Welcome")
        self.assertEqual(widget.observers, [])
        # The scene changes while the module is not active
        slicer.mrmlScene.Clear(0)
        ct2 = self._createVolume("ct2")
        widget.volumeSelector.setCurrentNode(ct2)
        self.assertEqual(widget.observers, [])
        slicer.util.selectModule("CIP_AVRatio")
        self.assertEqual(widget.currentVolumeId, ct2.GetID())
        self.assertGreater(len(widget.observers), 0)
        slicer.util.selectModule("Welcome")
