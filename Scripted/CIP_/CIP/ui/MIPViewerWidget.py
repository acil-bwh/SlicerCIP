import os
from collections import OrderedDict
from __main__ import vtk, qt, ctk, slicer


from CIP.logic.SlicerUtil import SlicerUtil

class MIPViewerWidget(object):
    CONTEXT_UNKNOWN = 0
    CONTEXT_VASCULATURE = 1
    CONTEXT_EMPHYSEMA = 2

    LAYOUT_DEFAULT = -1
    LAYOUT_RED_ONLY = 6
    LAYOUT_SIDE_BY_SIDE = 29
    LAYOUT_THREE_OVER_THREE = 21
    LAYOUT_COMPARE = 3

    OPERATION_MIP = 0
    OPERATION_MinIP = 1
    OPERATION_MIP_MinIP = 2
    OPERATION_MEAN = 3
    OPERATION_NONE = -1

    PLANE_AXIAL = 0
    PLANE_SAGITTAL = 1
    PLANE_CORONAL = 2


    def __init__(self, parentWidget, context=CONTEXT_UNKNOWN):
        """ Widget constructor
        :param parentWidget: parent widget where the CaseNavigatorWidget will be embedded. If none, a blank widget will be created
        :param context: one of the values in "contexts" property. When context==CONTEXT.UNKNOWN
            the widget will display all the components.
            Otherwise, just some components will be displayed, depending on the context.
        """
        if parentWidget is None:
            self.parent = slicer.qMRMLWidget()
            self.parent.setLayout(qt.QVBoxLayout())
            self.parent.setMRMLScene(slicer.mrmlScene)
        else:
            self.parent = parentWidget
            if self.parent.layout() is None:
                self.parent.setLayout(qt.QVBoxLayout())
        self.layout = self.parent.layout()

        # If no context is set, display the whole widget
        self.fullModeOn = (context == self.CONTEXT_UNKNOWN)
        self.currentContext = context

        # State of the views before the first change made by this widget (None when the widget has not changed anything)
        self.__savedState__ = None
        self.__savedCrosshairMode__ = None
        self.__applyWhenEnter__ = False
        self.__observers__ = []

    ####
    # PROPERTIES
    @property
    def contexts(self):
        return {
            self.CONTEXT_UNKNOWN: "Not selected",
            self.CONTEXT_VASCULATURE: "Vasculature",
            self.CONTEXT_EMPHYSEMA: "Emphysema"
        }

    @property
    def operations(self):
        return OrderedDict({
            self.OPERATION_MIP: "MIP",
            self.OPERATION_MinIP: "MinIP",
            self.OPERATION_MIP_MinIP: "MIP + MinIP",
            self.OPERATION_MEAN: "Mean"
        })

    @property
    def planes(self):
        return {
            self.PLANE_AXIAL: "Axial",
            self.PLANE_SAGITTAL: "Sagittal",
            self.PLANE_CORONAL: "Coronal"
        }

    @property
    def currentLayout(self):
        button = self.layoutsButtonGroup.checkedButton()
        if button is None or button == self.nullLayoutButton:
            return self.LAYOUT_DEFAULT
        return self.layoutsButtonGroup.checkedId()
    @currentLayout.setter
    def currentLayout(self, value):
        # The buttons are exclusive, so one of them must be always checked
        button = self.nullLayoutButton if value == self.LAYOUT_DEFAULT else self.layoutsButtonGroup.button(value)
        button.setChecked(True)
    # @property
    # def currentContext(self):
    #     return self.contextComboBox.currentIndex
    # @currentContext.setter
    # def currentContext(self, value):
    #     self.contextComboBox.blockSignals(True)
    #     self.contextComboBox.currentIndex = value
    #     self.contextComboBox.blockSignals(False)

    @property
    def currentPlane(self):
        p = self.planesButtonGroup.checkedId()
        if p not in self.planes:
            return self.PLANE_AXIAL     # Default
        return p
    @currentPlane.setter
    def currentPlane(self, value):
        if value == self.PLANE_AXIAL: self.axialButton.setChecked(True)
        elif value == self.PLANE_SAGITTAL: self.sagittalButton.setChecked(True)
        elif value == self.PLANE_CORONAL: self.coronalButton.setChecked(True)

    @property
    def currentOperation(self):
        return self.operationComboBox.currentIndex
    @currentOperation.setter
    def currentOperation(self, value):
        self.operationComboBox.blockSignals(True)
        self.operationComboBox.currentIndex = value
        self.operationComboBox.blockSignals(False)

    @property
    def isCrosshairEnabled(self):
        return self.crosshairCheckbox.isChecked()
    @isCrosshairEnabled.setter
    def isCrosshairEnabled(self, value):
        self.crosshairCheckbox.setChecked(value)

    @property
    def isActive(self):
        """ True if the views are being controlled by this widget. The previous state is restored by resetLayout, exit and cleanup """
        return self.__savedState__ is not None

    # PUBLIC METHODS
    def setup(self):
        """This is called one time when the module GUI is initialized
        """
        # Declare ALL the GUI components (depending on the context we will add different ones to the layout)
        self.widgetMainFrame = qt.QFrame()
        self.widgetMainLayout = qt.QGridLayout()
        self.widgetMainFrame.setLayout(self.widgetMainLayout)
        self.layout.addWidget(self.widgetMainFrame)

        ## Context
        self.contextLabel = qt.QLabel("Context")
        self.contextComboBox = qt.QComboBox()
        for context in self.contexts.values():
            self.contextComboBox.addItem(context)

        ## Operation
        self.operationLabel = qt.QLabel("Optimization")
        self.operationComboBox = qt.QComboBox()
        for operation in self.operations.values():
            if operation != self.OPERATION_NONE:
                self.operationComboBox.addItem(operation)
        ## Plane
        self.planeLabel = qt.QLabel("Plane")
        # Buttons group
        self.planesButtonGroup = qt.QButtonGroup()
        # Axial
        self.axialButton = qt.QPushButton()
        self.axialButton.setCheckable(True)
        self.axialButton.toolTip = "Axial plane"
        self.axialButton.setFixedSize(40, 40)
        self.axialButton.setIcon(SlicerUtil.getIcon("axial.png"))
        self.planesButtonGroup.addButton(self.axialButton, self.PLANE_AXIAL)
        # Sagittal
        self.sagittalButton = qt.QPushButton()
        self.sagittalButton.setCheckable(True)
        self.sagittalButton.toolTip = "Sagittal plane"
        self.sagittalButton.setFixedSize(40, 40)
        self.sagittalButton.setIcon(SlicerUtil.getIcon("sagittal.png"))
        self.widgetMainLayout.addWidget(self.sagittalButton, 2, 2, SlicerUtil.ALIGNMENT_HORIZONTAL_CENTER)
        self.planesButtonGroup.addButton(self.sagittalButton, self.PLANE_SAGITTAL)
        # Coronal
        self.coronalButton = qt.QPushButton()
        self.coronalButton.setCheckable(True)
        self.coronalButton.toolTip = "coronal plane"
        self.coronalButton.setFixedSize(40, 40)
        self.coronalButton.setIcon(SlicerUtil.getIcon("coronal.png"))
        self.planesButtonGroup.addButton(self.coronalButton, self.PLANE_CORONAL)
        # Null button (to uncheck all)
        self.nullPlaneButton = qt.QPushButton()
        self.nullPlaneButton.setCheckable(True)
        self.planesButtonGroup.addButton(self.nullPlaneButton, -1)
        # Buttons labels
        self.axialButtonLabel = qt.QLabel("Axial")
        self.axialButtonLabel.setStyleSheet("margin-bottom: 10px")
        self.sagittalButtonLabel = qt.QLabel("Sagittal")
        self.sagittalButtonLabel.setStyleSheet("margin-bottom: 10px")
        self.coronalButtonLabel = qt.QLabel("Coronal")
        self.coronalButtonLabel.setStyleSheet("margin-bottom: 10px")

        ## Layout
        self.layoutLabel = qt.QLabel("Layout")
        # Buttons group
        self.layoutsButtonGroup = qt.QButtonGroup()
        # Single slice Button
        self.singleSlideViewButton = qt.QPushButton()
        self.singleSlideViewButton.setCheckable(True)
        self.singleSlideViewButton.toolTip = "Single slice view"
        self.singleSlideViewButton.setFixedSize(40, 40)
        self.singleSlideViewButton.setIcon(qt.QIcon(":/Icons/LayoutOneUpRedSliceView.png"))
        self.layoutsButtonGroup.addButton(self.singleSlideViewButton, self.LAYOUT_RED_ONLY)
        # Side by side Button
        self.sideBySideViewButton = qt.QPushButton()
        self.sideBySideViewButton.setCheckable(True)
        self.sideBySideViewButton.toolTip = "Side by side view"
        self.sideBySideViewButton.setFixedSize(40, 40)
        self.sideBySideViewButton.setIcon(qt.QIcon(":/Icons/LayoutSideBySideView.png"))
        self.layoutsButtonGroup.addButton(self.sideBySideViewButton, self.LAYOUT_SIDE_BY_SIDE)
        # Three over three button
        self.threeOverThreeViewButton = qt.QPushButton()
        self.threeOverThreeViewButton.setCheckable(True)
        self.threeOverThreeViewButton.toolTip = "Compare 2 images in their 3 planes"
        self.threeOverThreeViewButton.setFixedSize(40, 40)
        self.threeOverThreeViewButton.setIcon(qt.QIcon(":/Icons/LayoutThreeOverThreeView.png"))
        self.layoutsButtonGroup.addButton(self.threeOverThreeViewButton, self.LAYOUT_THREE_OVER_THREE)
        # Comparative MIP-MinIP button
        self.maxMinCompareViewButton = qt.QPushButton()
        self.maxMinCompareViewButton.setCheckable(True)
        self.maxMinCompareViewButton.toolTip = "MIP and MinIP comparison"
        self.maxMinCompareViewButton.setFixedSize(40, 40)
        self.maxMinCompareViewButton.setIcon(qt.QIcon(":/Icons/LayoutFourUpView.png"))
        self.layoutsButtonGroup.addButton(self.maxMinCompareViewButton, self.LAYOUT_COMPARE)
        # Null button (to uncheck all)
        self.nullLayoutButton = qt.QPushButton()
        self.nullLayoutButton.setCheckable(True)
        self.layoutsButtonGroup.addButton(self.nullLayoutButton, -2)
        # Reset Button
        self.resetViewButton = qt.QPushButton()
        self.resetViewButton.toolTip = "Go back to the original layout"
        self.resetViewButton.setFixedSize(40,40)
        # self.resetViewButton.setIconSize(qt.QSize(24, 24))
        self.resetViewButton.setIcon(qt.QIcon(os.path.join(SlicerUtil.CIP_ICON_DIR, "Reload.png")))
        # Buttons labels
        self.singleSlideButtonLabel = qt.QLabel("Single")
        self.sideBySideButtonLabel = qt.QLabel("Side by side")
        self.threeOverThreeButtonLabel = qt.QLabel("3x3")
        self.maxMinCompareButtonLabel = qt.QLabel("MIP+MinIP")
        self.resetLabel = qt.QLabel("Reset")
        self.resetLabel.setStyleSheet("font-weight: bold")

        # Number of slices (different for each operation). The size of the slider also changes
        self.spacingSliderItems = OrderedDict()
        spacingLabel = qt.QLabel("Slice size " + self.operations[self.OPERATION_MIP])
        spacingSlider = qt.QSlider()
        spacingSlider.orientation = 1
        spacingSlider.setTickPosition(2)
        spacingSlider.minimum = 0
        spacingSlider.maximum = 1000
        spacingSlider.setPageStep(50)
        spacingMmLabel = qt.QLabel()
        self.spacingSliderItems[self.OPERATION_MIP] = (spacingLabel, spacingSlider, spacingMmLabel)
        self.setCurrentSpacingInMm(self.OPERATION_MIP, 20)

        spacingLabel = qt.QLabel("Slice size " + self.operations[self.OPERATION_MinIP])
        spacingSlider = qt.QSlider()
        spacingSlider.orientation = 1
        spacingSlider.setTickPosition(2)
        spacingSlider.minimum = 0
        spacingSlider.maximum = 200
        spacingSlider.setPageStep(50)
        spacingMmLabel = qt.QLabel()
        self.spacingSliderItems[self.OPERATION_MinIP] = (spacingLabel, spacingSlider, spacingMmLabel)
        self.setCurrentSpacingInMm(self.OPERATION_MinIP, 5)

        spacingLabel = qt.QLabel("Slice size " + self.operations[self.OPERATION_MEAN])
        spacingSlider = qt.QSlider()
        spacingSlider.orientation = 1
        spacingSlider.setTickPosition(2)
        spacingSlider.minimum = 0
        spacingSlider.maximum = 200
        spacingSlider.setPageStep(50)
        spacingMmLabel = qt.QLabel()
        self.spacingSliderItems[self.OPERATION_MEAN] = (spacingLabel, spacingSlider, spacingMmLabel)
        self.setCurrentSpacingInMm(self.OPERATION_MEAN, 20)

        # Crosshair
        self.crosshairCheckbox = qt.QCheckBox()
        self.crosshairCheckbox.setText("Crosshair cursor")
        self.crosshairCheckbox.toolTip = "Activate/Desactivate the crosshair cursor for a better visualization"
        self.crosshairCheckbox.setStyleSheet("margin-top:10px")

        # Center button
        self.centerButton = qt.QPushButton()
        self.centerButton.setText("Center volumes")
        self.centerButton.setFixedSize(100, 40)
        self.centerButton.setStyleSheet("margin-top:10px")


        if self.fullModeOn:
            ###### FULL MODE
            # Context
            self.widgetMainLayout.addWidget(self.contextLabel, 0, 0)
            self.widgetMainLayout.addWidget(self.contextComboBox, 0, 1, 1, 3)
            # Operation
            self.widgetMainLayout.addWidget(self.operationLabel, 1, 0)
            self.widgetMainLayout.addWidget(self.operationComboBox, 1, 1, 1, 3)
            # Plane
            self.widgetMainLayout.addWidget(self.planeLabel, 2, 0)
            self.widgetMainLayout.addWidget(self.axialButton, 2, 1, SlicerUtil.ALIGNMENT_HORIZONTAL_CENTER)
            self.widgetMainLayout.addWidget(self.coronalButton, 2, 3, SlicerUtil.ALIGNMENT_HORIZONTAL_CENTER)
            self.widgetMainLayout.addWidget(self.axialButtonLabel, 3, 1, SlicerUtil.ALIGNMENT_HORIZONTAL_CENTER)
            self.widgetMainLayout.addWidget(self.sagittalButtonLabel, 3, 2, SlicerUtil.ALIGNMENT_HORIZONTAL_CENTER)
            self.widgetMainLayout.addWidget(self.coronalButtonLabel, 3, 3, SlicerUtil.ALIGNMENT_HORIZONTAL_CENTER)
            # Layout
            self.widgetMainLayout.addWidget(self.layoutLabel, 4, 0)
            self.widgetMainLayout.addWidget(self.singleSlideViewButton, 4, 1, SlicerUtil.ALIGNMENT_HORIZONTAL_CENTER)
            self.widgetMainLayout.addWidget(self.sideBySideViewButton, 4, 2, SlicerUtil.ALIGNMENT_HORIZONTAL_CENTER)
            self.widgetMainLayout.addWidget(self.threeOverThreeViewButton, 4, 3, SlicerUtil.ALIGNMENT_HORIZONTAL_CENTER)
            self.widgetMainLayout.addWidget(self.maxMinCompareViewButton, 4, 4, SlicerUtil.ALIGNMENT_HORIZONTAL_CENTER)
            self.widgetMainLayout.addWidget(self.resetViewButton, 4, 5, SlicerUtil.ALIGNMENT_HORIZONTAL_CENTER)
            self.widgetMainLayout.addWidget(self.singleSlideButtonLabel, 5, 1, SlicerUtil.ALIGNMENT_HORIZONTAL_CENTER)
            self.widgetMainLayout.addWidget(self.sideBySideButtonLabel, 5, 2, SlicerUtil.ALIGNMENT_HORIZONTAL_CENTER)
            self.widgetMainLayout.addWidget(self.threeOverThreeButtonLabel, 5, 3, SlicerUtil.ALIGNMENT_HORIZONTAL_CENTER)
            self.widgetMainLayout.addWidget(self.maxMinCompareButtonLabel, 5, 4, SlicerUtil.ALIGNMENT_HORIZONTAL_CENTER)
            self.widgetMainLayout.addWidget(self.resetLabel, 5, 5, SlicerUtil.ALIGNMENT_HORIZONTAL_CENTER)
            # Number of slices
            row = 6
            for structure in self.spacingSliderItems.values():
                self.widgetMainLayout.addWidget(structure[0], row, 0, 1, 2)
                self.widgetMainLayout.addWidget(structure[1], row, 2, 1, 3)
                self.widgetMainLayout.addWidget(structure[2], row, 5)
                row += 1
            self.widgetMainLayout.addWidget(self.crosshairCheckbox, row, 0, 1, 2)
            self.crosshairCheckbox.setChecked(True)
            self.widgetMainLayout.addWidget(self.centerButton, row, 2, 1, 2)

        else:
            ##### COLLAPSED MODE
            # Plane
            self.widgetMainLayout.addWidget(self.planeLabel, 0, 0)
            self.widgetMainLayout.addWidget(self.axialButton, 0, 1, SlicerUtil.ALIGNMENT_HORIZONTAL_CENTER)
            self.widgetMainLayout.addWidget(self.sagittalButton, 0, 2, SlicerUtil.ALIGNMENT_HORIZONTAL_CENTER)
            self.widgetMainLayout.addWidget(self.coronalButton, 0, 3, SlicerUtil.ALIGNMENT_HORIZONTAL_CENTER)
            self.widgetMainLayout.addWidget(self.threeOverThreeViewButton, 0, 4, SlicerUtil.ALIGNMENT_HORIZONTAL_CENTER)
            self.widgetMainLayout.addWidget(self.axialButtonLabel, 1, 1, SlicerUtil.ALIGNMENT_HORIZONTAL_CENTER)
            self.widgetMainLayout.addWidget(self.sagittalButtonLabel, 1, 2, SlicerUtil.ALIGNMENT_HORIZONTAL_CENTER)
            self.widgetMainLayout.addWidget(self.coronalButtonLabel, 1, 3, SlicerUtil.ALIGNMENT_HORIZONTAL_CENTER)
            self.widgetMainLayout.addWidget(self.threeOverThreeButtonLabel, 1, 4, SlicerUtil.ALIGNMENT_HORIZONTAL_CENTER)
            # Number of slices
            row = 2
            for structure in self.spacingSliderItems.values():
                self.widgetMainLayout.addWidget(structure[0], row, 0)
                self.widgetMainLayout.addWidget(structure[1], row, 1, 1, 3)
                self.widgetMainLayout.addWidget(structure[2], row, 4)
                row += 1
            self.widgetMainLayout.addWidget(self.crosshairCheckbox, row, 0)
            self.widgetMainLayout.addWidget(self.centerButton, row, 1, 1, 2)

        self.layout.addStretch(1)

        self.__refreshUI__()

        # Connections
        self.contextComboBox.connect("currentIndexChanged (int)", self.__onContextIndexChanged__)
        self.operationComboBox.connect("currentIndexChanged (int)", self.__onOperationIndexChanged__)
        self.planesButtonGroup.connect("idClicked(int)", self.__onPlaneButtonClicked__)
        self.singleSlideViewButton.connect("clicked()", self.__onSingleSlideButtonClicked__)
        self.sideBySideViewButton.connect("clicked()", self.__onSideBySideButtonClicked__)
        self.threeOverThreeViewButton.connect("clicked()", self.__onThreeOverThreeViewButtonClicked__)
        self.maxMinCompareViewButton.connect("clicked()", self.__onMaxMinCompareViewButtonClicked__)
        self.resetViewButton.connect("clicked()", self.__onResetViewButtonClicked__)
        for slider in (item[1] for item in self.spacingSliderItems.values()):
            slider.connect('valueChanged(int)', self.__onNumberOfSlicesChanged__)
        self.crosshairCheckbox.connect("stateChanged(int)", self.__onCrosshairCheckChanged__)
        self.centerButton.connect("clicked()", self.__onCenterButtonClicked__)

    def enter(self):
        """This is invoked every time that we select this module as the active module in Slicer (not only the first time).
        If the views were being controlled by this widget when the user left the module, apply the settings again"""
        if self.isActive:
            return
        self.__setCrosshair__()
        if self.__applyWhenEnter__:
            self.__applyWhenEnter__ = False
            self.executeCurrentSettings()

    def exit(self):
        """This is invoked every time that we switch to another module (not only when Slicer is closed).
        Leave the views as they were before using the widget"""
        if self.isActive:
            self.__applyWhenEnter__ = True
            self.__restoreState__()
        self.__restoreCrosshair__()

    def cleanup(self):
        """This is invoked as a destructor of the GUI when the module is no longer going to be used"""
        if self.isActive:
            self.__restoreState__()
        self.__restoreCrosshair__()

    def activateEnhacedVisualization(self, active):
        """ Set on/off the enhanced visualization for the current context
        :param active: boolean
        """
        self.crosshairCheckbox.setChecked(active)
        if active:
            self.__setContext__(self.currentContext)
        else:
            self.resetLayout()



    def executeCurrentSettings(self):
        """ Based on the current GUI settings, configure the viewer.
        It also forces some GUI decisions for incompatible settings (example: comparing operations in a 3x3 layout)
        """
        # Active volumes
        compNode = slicer.mrmlScene.GetNodeByID("vtkMRMLSliceCompositeNodeRed")
        backgroundVolumeID = compNode.GetBackgroundVolumeID() if compNode else None
        if not backgroundVolumeID:
            # No volumes are active. Nothing to do
            return
        labelmapVolumeID = compNode.GetLabelVolumeID()
        foregroundVolumeID = compNode.GetForegroundVolumeID()

        if not self.isActive:
            self.__saveState__()

        if self.currentLayout == self.LAYOUT_DEFAULT:
            # The projection needs one of the layouts of the widget
            self.currentLayout = self.LAYOUT_RED_ONLY

        # Unlink all the controls (the link will be done manually)
        for compNode in SlicerUtil.getNodesByClass("vtkMRMLSliceCompositeNode"):
            compNode.SetLinkedControl(False)

        isComparison = self.currentOperation == self.OPERATION_MIP_MinIP or self.currentLayout == self.LAYOUT_COMPARE
        if isComparison:
            # Compare MIP-MinIP. Force GUI
            self.currentLayout = self.LAYOUT_COMPARE
            self.currentOperation = self.OPERATION_MIP_MinIP

        # Set the layout and later the operation (the layout can create new 2D windows)
        SlicerUtil.changeLayout(self.currentLayout)

        # Make sure that the same volume is displayed in all 2D windows
        for compNode in SlicerUtil.getNodesByClass("vtkMRMLSliceCompositeNode"):
            compNode.SetLabelVolumeID(labelmapVolumeID)
            compNode.SetForegroundVolumeID(foregroundVolumeID)
            compNode.SetBackgroundVolumeID(backgroundVolumeID)

        # Start with regular slices in all the windows
        for sliceNode in SlicerUtil.getNodesByClass("vtkMRMLSliceNode"):
            self.__resliceNode__(sliceNode, self.OPERATION_NONE)

        if isComparison:
            # Red window
            sliceNode = slicer.mrmlScene.GetNodeByID('vtkMRMLSliceNodeRed')
            sliceNode.SetOrientation(self.planes[self.currentPlane])
            # Bottom-left (Yellow). MIP
            sliceNode = slicer.mrmlScene.GetNodeByID('vtkMRMLSliceNodeYellow')
            sliceNode.SetOrientation(self.planes[self.currentPlane])
            self.__resliceNode__(sliceNode, self.OPERATION_MIP)
            # Bottom-right (Green). MinIP
            sliceNode = slicer.mrmlScene.GetNodeByID('vtkMRMLSliceNodeGreen')
            sliceNode.SetOrientation(self.planes[self.currentPlane])
            self.__resliceNode__(sliceNode, self.OPERATION_MinIP)
        else:
            if self.currentLayout == self.LAYOUT_RED_ONLY:
                # Red window
                sliceNode = slicer.mrmlScene.GetNodeByID('vtkMRMLSliceNodeRed')
                sliceNode.SetOrientation(self.planes[self.currentPlane])
                self.__resliceNode__(sliceNode, self.currentOperation)
            elif self.currentLayout == self.LAYOUT_SIDE_BY_SIDE:
                # Red window
                sliceNode = slicer.mrmlScene.GetNodeByID('vtkMRMLSliceNodeRed')
                sliceNode.SetOrientation(self.planes[self.currentPlane])
                # Yellow window
                sliceNode = slicer.mrmlScene.GetNodeByID('vtkMRMLSliceNodeYellow')
                sliceNode.SetOrientation(self.planes[self.currentPlane])
                self.__resliceNode__(sliceNode, self.currentOperation)
            elif self.currentLayout == self.LAYOUT_THREE_OVER_THREE:
                # Top row (no reslice)
                sliceNode = slicer.mrmlScene.GetNodeByID('vtkMRMLSliceNodeRed')
                sliceNode.SetOrientationToAxial()
                sliceNode = slicer.mrmlScene.GetNodeByID('vtkMRMLSliceNodeYellow')
                sliceNode.SetOrientationToSagittal()
                sliceNode = slicer.mrmlScene.GetNodeByID('vtkMRMLSliceNodeGreen')
                sliceNode.SetOrientationToCoronal()
                # Bottom row (reslice)
                sliceNode = slicer.mrmlScene.GetNodeByID('vtkMRMLSliceNodeRed+')
                sliceNode.SetOrientationToAxial()
                self.__resliceNode__(sliceNode, self.currentOperation)
                sliceNode = slicer.mrmlScene.GetNodeByID('vtkMRMLSliceNodeYellow+')
                sliceNode.SetOrientationToSagittal()
                self.__resliceNode__(sliceNode, self.currentOperation)
                sliceNode = slicer.mrmlScene.GetNodeByID('vtkMRMLSliceNodeGreen+')
                sliceNode.SetOrientationToCoronal()
                self.__resliceNode__(sliceNode, self.currentOperation)

        # Relink all the controls
        for compNode in SlicerUtil.getNodesByClass("vtkMRMLSliceCompositeNode"):
            compNode.SetLinkedControl(True)

        self.__addObservers__()

        # Refresh windows to show changes
        SlicerUtil.refreshActiveWindows()
        self.__refreshUI__()


    def setCurrentSpacingInMm(self, operation, value):
        """ Set the value of the spacing slider and the corresponding label from a value in mm
        :param operation: operation (from self.operations)
        :param value: spacing in mm
        """
        # Set the value
        self.spacingSliderItems[operation][2].setText("{0} mm".format(value))
        self.spacingSliderItems[operation][1].value = value * 10


    def resetLayout(self):
        """ Return to the layout, orientation and slab that were active before using the widget
        """
        if self.isActive:
            self.__restoreState__()
        self.currentLayout = self.LAYOUT_DEFAULT


    #####
    # PRIVATE METHODS
    #####
    def __refreshUI__(self):
        """ Show/hide GUI elements based on the current configuration
        """
        # Disable operation if we are comparing MIP and MinIP
        self.operationComboBox.enabled = (self.currentLayout != self.LAYOUT_COMPARE)

        for operation, controls in self.spacingSliderItems.items():
            for elem in controls:
                elem.visible = False
        if self.currentOperation in (self.OPERATION_MIP, self.OPERATION_MinIP, self.OPERATION_MEAN):
            for elem in self.spacingSliderItems[self.currentOperation]:
                elem.visible = True
        elif self.currentOperation == self.OPERATION_MIP_MinIP:
            for elem in self.spacingSliderItems[self.OPERATION_MIP]:
                elem.visible = True
            for elem in self.spacingSliderItems[self.OPERATION_MinIP]:
                elem.visible = True

        self.__setCrosshair__()

    def __setCrosshair__(self):
        """ Show or hide the crosshair, and remember the original state """
        crosshairNode = slicer.mrmlScene.GetFirstNodeByClass('vtkMRMLCrosshairNode')
        if crosshairNode is None:
            return
        if self.__savedCrosshairMode__ is None:
            self.__savedCrosshairMode__ = crosshairNode.GetCrosshairMode()
        SlicerUtil.setCrosshairCursor(self.crosshairCheckbox.isChecked())

    def __restoreCrosshair__(self):
        """ Set the crosshair as it was before using the widget """
        crosshairNode = slicer.mrmlScene.GetFirstNodeByClass('vtkMRMLCrosshairNode')
        if crosshairNode is not None and self.__savedCrosshairMode__ is not None:
            crosshairNode.SetCrosshairMode(self.__savedCrosshairMode__)
        self.__savedCrosshairMode__ = None

    def __setContext__(self, context):
        """ Configure the widget for a particular context. Fix operation, plane, layout and optionally number of slices
        :param context: element of "contexts" list
        """
        self.currentContext = context
        # if context == self.CONTEXT_UNKNOWN:
        #     return

        if context == self.CONTEXT_VASCULATURE:
            # MIP, Axial, Side by side
            self.currentLayout = self.__getDefaultLayoutForContext__(context)
            self.currentPlane = self.PLANE_AXIAL
            self.currentOperation = self.OPERATION_MIP
            self.setCurrentSpacingInMm(self.currentOperation, 20)
            SlicerUtil.changeContrastWindow(1400, -500)
        elif context == self.CONTEXT_EMPHYSEMA:
            # MinIP, Axial, Side by side
            self.currentLayout = self.__getDefaultLayoutForContext__(context)
            self.currentPlane = self.PLANE_AXIAL
            self.currentOperation = self.OPERATION_MinIP
            self.setCurrentSpacingInMm(self.currentOperation, 5)
            SlicerUtil.changeContrastWindow(1400, -500)
        elif not self.isActive:
            # No context and no projection selected yet. Nothing to do
            return

        self.executeCurrentSettings()

    def __getDefaultLayoutForContext__(self, context):
        """ Get the default layout for a concrete context.
        :param context:
        :return:
        """
        if context == self.CONTEXT_UNKNOWN:
            return self.LAYOUT_DEFAULT
        # Right now all the contexts have the same default layout (side by side)
        return self.LAYOUT_SIDE_BY_SIDE

    def __saveState__(self):
        """ Save the current settings of the views to be able to restore them later """
        layoutManager = slicer.app.layoutManager()
        self.__savedState__ = {
            "layout": layoutManager.layout if layoutManager is not None else None,
            "slices": {},
            "links": {}
        }
        for sliceNode in SlicerUtil.getNodesByClass("vtkMRMLSliceNode"):
            sliceToRAS = vtk.vtkMatrix4x4()
            sliceToRAS.DeepCopy(sliceNode.GetSliceToRAS())
            self.__savedState__["slices"][sliceNode.GetID()] = {
                "sliceToRAS": sliceToRAS,
                "volumeID": self.__getBackgroundVolumeID__(sliceNode),
                "slab": (sliceNode.GetSlabReconstructionEnabled(), sliceNode.GetSlabReconstructionType(),
                         sliceNode.GetSlabReconstructionThickness(), sliceNode.GetSlabReconstructionOversamplingFactor())
            }
        for compNode in SlicerUtil.getNodesByClass("vtkMRMLSliceCompositeNode"):
            self.__savedState__["links"][compNode.GetID()] = compNode.GetLinkedControl()

    def __restoreState__(self):
        """ Restore the settings of the views that were saved by __saveState__ """
        self.__removeObservers__()
        state = self.__savedState__
        self.__savedState__ = None

        for compNode in SlicerUtil.getNodesByClass("vtkMRMLSliceCompositeNode"):
            compNode.SetLinkedControl(False)
        if state["layout"] is not None:
            SlicerUtil.changeLayout(state["layout"])

        for sliceNode in SlicerUtil.getNodesByClass("vtkMRMLSliceNode"):
            saved = state["slices"].get(sliceNode.GetID())
            if saved is None:
                # The window was created by the layouts of this widget
                self.__resliceNode__(sliceNode, self.OPERATION_NONE)
                continue
            wasModifying = sliceNode.StartModify()
            enabled, slabType, thickness, oversamplingFactor = saved["slab"]
            sliceNode.SetSlabReconstructionType(slabType)
            sliceNode.SetSlabReconstructionThickness(thickness)
            sliceNode.SetSlabReconstructionOversamplingFactor(oversamplingFactor)
            sliceNode.SetSlabReconstructionEnabled(enabled)
            sliceNode.GetSliceToRAS().DeepCopy(saved["sliceToRAS"])
            sliceNode.UpdateMatrices()
            sliceNode.EndModify(wasModifying)
            if saved["volumeID"] != self.__getBackgroundVolumeID__(sliceNode):
                # The user is watching another volume, so the saved position could be out of it
                sliceLogic = slicer.app.applicationLogic().GetSliceLogic(sliceNode)
                if sliceLogic is not None:
                    sliceLogic.FitSliceToBackground()

        for compNode in SlicerUtil.getNodesByClass("vtkMRMLSliceCompositeNode"):
            compNode.SetLinkedControl(state["links"].get(compNode.GetID(), False))

    def __getBackgroundVolumeID__(self, sliceNode):
        """ Volume displayed in a 2D window (None if there is not any) """
        sliceLogic = slicer.app.applicationLogic().GetSliceLogic(sliceNode)
        compNode = sliceLogic.GetSliceCompositeNode() if sliceLogic is not None else None
        return compNode.GetBackgroundVolumeID() if compNode is not None else None

    def __resliceNode__(self, sliceNode, operation):
        """ Apply a reslicing operation in the specified window
        :param sliceNode: vktMRMLSliceNode that represents the 2D window
        :param operation: reslicing operation (MIP, MinIP, Mean...)
        """
        if operation == self.OPERATION_NONE:
            sliceNode.SetSlabReconstructionEnabled(False)
            return

        if operation == self.OPERATION_MIP:
            slabType = vtk.VTK_IMAGE_SLAB_MAX
        elif operation == self.OPERATION_MinIP:
            slabType = vtk.VTK_IMAGE_SLAB_MIN
        else:
            slabType = vtk.VTK_IMAGE_SLAB_MEAN
        wasModifying = sliceNode.StartModify()
        sliceNode.SetSlabReconstructionType(slabType)
        # Get the value (mm) from the slider matching this operation
        sliceNode.SetSlabReconstructionThickness(self.spacingSliderItems[operation][1].value / 10.0)
        self.__updateOversamplingFactor__(sliceNode)
        sliceNode.SetSlabReconstructionEnabled(True)
        sliceNode.EndModify(wasModifying)

    def __updateOversamplingFactor__(self, sliceNode):
        """ Slicer takes int(thickness / sliceSpacing) samples that are separated by
        sliceSpacing * sliceSpacing / oversamplingFactor mm (see vtkMRMLSliceLogic::UpdateReconstructionSlab), where sliceSpacing is the
        separation of the slices of the volume in the direction of the view. The slab has the thickness (mm) displayed in the slider only
        if the oversampling factor is the slice spacing
        """
        sliceLogic = slicer.app.applicationLogic().GetSliceLogic(sliceNode)
        if sliceLogic is None or not self.__getBackgroundVolumeID__(sliceNode):
            return
        sliceSpacing = sliceLogic.GetLowestVolumeSliceSpacing()[2]
        if sliceSpacing > 0:
            sliceNode.SetSlabReconstructionOversamplingFactor(sliceSpacing)

    def __addObservers__(self):
        """ The slab has to be adjusted when the user selects another volume or changes the orientation of a window """
        self.__removeObservers__()
        for className in ("vtkMRMLSliceNode", "vtkMRMLSliceCompositeNode"):
            for node in SlicerUtil.getNodesByClass(className):
                self.__observers__.append((node, node.AddObserver(vtk.vtkCommand.ModifiedEvent, self.__onViewModified__)))

    def __removeObservers__(self):
        for node, tag in self.__observers__:
            node.RemoveObserver(tag)
        self.__observers__ = []

    #################
    # EVENTS
    #################
    def __onViewModified__(self, caller, event):
        """ The volume or the orientation of a window could have changed """
        for sliceNode in SlicerUtil.getNodesByClass("vtkMRMLSliceNode"):
            if sliceNode.GetSlabReconstructionEnabled():
                self.__updateOversamplingFactor__(sliceNode)

    def __onContextIndexChanged__(self, index):
        """ Change the context
        :param index:
        """
        self.__setContext__(index)

    # def __onPlaneIndexChanged__(self, index):
    #     """ Change the active plane
    #     :param index:
    #     """
    #     # self.currentPlane = index
    #     self.executeCurrentSettings()

    def __onOperationIndexChanged__(self, index):
        """ Change the operation. If it is OPERATION_MIP_MinIP, the layout is forced
        :param index: selected operation
        """
        self.currentOperation = index
        if self.currentOperation == self.OPERATION_MIP_MinIP:
            # Force the layout
            self.maxMinCompareViewButton.checked = True
        self.executeCurrentSettings()

    def __onPlaneButtonClicked__(self, index):
        self.currentPlane = index
        if self.currentLayout == self.LAYOUT_DEFAULT:
            # Default: Axial view
            self.currentLayout = self.LAYOUT_RED_ONLY
            self.singleSlideViewButton.setChecked(True)
        if not self.fullModeOn:
            # Activate the current default layout
            self.currentLayout = self.__getDefaultLayoutForContext__(self.currentContext)
        self.executeCurrentSettings()

    def __onSingleSlideButtonClicked__(self):
        """ Switch to side by side in the selected operation and plane
        """
        self.currentLayout = self.LAYOUT_RED_ONLY
        if self.currentOperation == self.OPERATION_MIP_MinIP:
            # Force a default operation (MIP) because side by side and MIP+MinIP is not a valid combination
            self.currentOperation = self.OPERATION_MIP
        self.executeCurrentSettings()

    def __onSideBySideButtonClicked__(self):
        """ Switch to side by side in the selected operation and plane
        """
        self.currentLayout = self.LAYOUT_SIDE_BY_SIDE
        if self.currentOperation == self.OPERATION_MIP_MinIP:
            # Force a default operation (MIP) because side by side and MIP+MinIP is not a valid combination
            self.currentOperation = self.OPERATION_MIP
        self.executeCurrentSettings()

    def __onThreeOverThreeViewButtonClicked__(self):
        """ Switch to three over three in the selected operation and plane
        """
        self.currentLayout = self.LAYOUT_THREE_OVER_THREE
        # Uncheck all the plane buttons
        self.nullPlaneButton.setChecked(True)

        if self.currentOperation == self.OPERATION_MIP_MinIP:
            # Force a default operation (MIP) because 3x3 and MIP+MinIP is not a valid combination
            self.currentOperation = self.OPERATION_MIP
        self.executeCurrentSettings()

    def __onMaxMinCompareViewButtonClicked__(self):
        """ Show MIP and MinIP at the same time. Force the operation to MIP+MinIP
        """
        self.currentLayout = self.LAYOUT_COMPARE
        # Force the operation (just one is possible)
        self.currentOperation = self.OPERATION_MIP_MinIP
        self.executeCurrentSettings()

    def __onResetViewButtonClicked__(self):
        """ Return to the layout that was active when the user loaded the module
        """
        self.resetLayout()


    def __onNumberOfSlicesChanged__(self, number):
        """ The slider that control the number of slices was modified
        :param number: value of the slider
        """
        for row in self.spacingSliderItems.values():
            row[2].setText("{0} mm".format(row[1].value / 10.0))
        if self.isActive:
            self.executeCurrentSettings()

    def __onCrosshairCheckChanged__(self, checkedState):
        self.__setCrosshair__()

    def __onCenterButtonClicked__(self):
        SlicerUtil.centerAllVolumes()
