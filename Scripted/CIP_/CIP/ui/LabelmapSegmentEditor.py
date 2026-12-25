import numpy as np
import qt
import slicer
import vtk

from CIP.logic.EventsTrigger import EventsTrigger


class LabelmapSegmentEditor(EventsTrigger):
    """ Slicer's Segment Editor to edit a CIP labelmap.
    There is one segment for each label. The value of each label is explicit (it is saved in the segment), so any code can be used,
    and it does not depend on the order or the name of the segments. The name and the color are taken from a color table.
    Each label can have its own range of editable intensities, and the user can modify it in the "Masking" section.

    Example:
        self.editor = LabelmapSegmentEditor(self.editorCollapsibleButton, "CIP_BodyComposition", ["Paint", "Erase"])
        self.editor.setColorNode(colorTableNode)
        self.editor.setIntensityRange(13591, (-190, -30))
        self.editor.setSourceVolume(ct)
        self.editor.loadLabelmap(labelmapNode)
        self.editor.selectLabel(13591)
        ...
        self.editor.exportLabelmap(labelmapNode)
    The module has to call enter, exit and cleanup from its own methods.
    """
    # Events. The callback receives the label that is selected (None if there is not any)
    EVENT_LABEL_SELECTED = 1

    LABEL_TAG = "CIP.LabelValue"

    def __init__(self, parentWidget, ownerName, effectNames=None):
        """
        :param parentWidget: widget that will contain the editor. A vertical layout is created if it does not have a layout.
            If it is None, the editor (see "widget" property) has to be added to a layout by the module
        :param ownerName: name of the module. Each module has its own configuration of the editor
        :param effectNames: names of the effects that will be available (by default, all of them). Ex: ["Paint", "Draw", "Erase"]
        """
        EventsTrigger.__init__(self)
        self.setEvents([self.EVENT_LABEL_SELECTED])
        self.ownerName = ownerName
        self.colorNode = None
        self.__sourceVolume__ = None
        self.__intensityRanges__ = {}
        self.__updating__ = False
        self.__maskLabel__ = None       # Label whose intensity range is in the editor
        self.__nodeObserver__ = None

        self.widget = slicer.qMRMLSegmentEditorWidget()
        self.widget.setMRMLScene(slicer.mrmlScene)
        self.widget.setSegmentationNodeSelectorVisible(False)
        self.widget.setSourceVolumeNodeSelectorVisible(False)
        self.widget.setMaximumNumberOfUndoStates(10)
        if effectNames is not None:
            self.widget.setEffectNameOrder(effectNames)
            self.widget.unorderedEffectsVisible = False
        if parentWidget is not None:
            if parentWidget.layout() is None:
                parentWidget.setLayout(qt.QVBoxLayout())
            parentWidget.layout().addWidget(self.widget)

        self.segmentEditorNode = None
        self.__initEditorNode__()

    def __initEditorNode__(self):
        """ Create the node with the configuration of the editor. It is hidden, and it is kept when the scene is closed """
        node = slicer.vtkMRMLSegmentEditorNode()
        node.SetSingletonTag(self.ownerName)
        node.SetHideFromEditors(True)
        node.SetSaveWithScene(False)
        self.segmentEditorNode = slicer.mrmlScene.AddNode(node)
        # The labels are exclusive
        self.segmentEditorNode.SetOverwriteMode(self.segmentEditorNode.OverwriteAllSegments)
        self.widget.setMRMLSegmentEditorNode(self.segmentEditorNode)
        self.__nodeObserver__ = self.segmentEditorNode.AddObserver(vtk.vtkCommand.ModifiedEvent, self.__onEditorNodeModified__)

    ########## Module
    def enter(self):
        """ The user entered in the module """
        self.widget.setupViewObservations()

    def exit(self):
        """ The user left the module. The mouse goes back to its regular use """
        self.setActiveEffect(None)
        self.widget.removeViewObservations()

    def cleanup(self):
        """ The module will not be used any more """
        self.exit()
        self.segmentEditorNode.RemoveObserver(self.__nodeObserver__)
        self.widget.setMRMLSegmentEditorNode(None)
        slicer.mrmlScene.RemoveNode(self.segmentEditorNode)
        self.segmentEditorNode = None

    ########## Volumes
    @property
    def sourceVolume(self):
        """ Volume that is being segmented, or None """
        if self.__sourceVolume__ is not None and self.__sourceVolume__.GetScene() is None:
            # The volume was removed or the scene was closed
            self.__sourceVolume__ = None
        return self.__sourceVolume__

    @property
    def segmentationNode(self):
        """ vtkMRMLSegmentationNode that is being edited, or None """
        return self.segmentEditorNode.GetSegmentationNode()

    def setSourceVolume(self, volumeNode):
        """ Set the volume that is going to be segmented. It must be called before loadLabelmap.
        The current segmentation is not displayed in the editor any more if it belongs to another volume """
        node = self.segmentationNode
        if node is not None and node.GetNodeReference(node.GetReferenceImageGeometryReferenceRole()) != volumeNode:
            self.widget.setSegmentationNode(None)
        self.__sourceVolume__ = volumeNode

    def setColorNode(self, colorNode):
        """ Color table with the names and the colors of the labels
        :param colorNode: vtkMRMLColorTableNode
        """
        self.colorNode = colorNode

    def loadLabelmap(self, labelmapNode=None, segmentationNode=None):
        """ Start editing a labelmap. The labelmap node is not modified until exportLabelmap is called
        :param labelmapNode: labelmap with the same geometry as the source volume. If it is None, start with an empty segmentation
        :param segmentationNode: node that will be used (its segments are removed). By default, a new one
        :return: vtkMRMLSegmentationNode
        """
        volumeNode = self.sourceVolume
        if volumeNode is None:
            raise ValueError("The source volume has not been selected")
        if labelmapNode is not None:
            message = slicer.modules.volumes.logic().CheckForLabelVolumeValidity(volumeNode, labelmapNode)
            if message:
                raise ValueError("The labelmap {} does not match the volume {}. {}".format(
                    labelmapNode.GetName(), volumeNode.GetName(), message))

        if segmentationNode is None:
            segmentationNode = slicer.mrmlScene.AddNewNodeByClass("vtkMRMLSegmentationNode")
            segmentationNode.SetName("{}_segmentation".format(volumeNode.GetName()))
        segmentationNode.GetSegmentation().RemoveAllSegments()
        segmentationNode.CreateDefaultDisplayNodes()
        segmentationNode.SetReferenceImageGeometryParameterFromVolumeNode(volumeNode)
        self.widget.setSegmentationNode(segmentationNode)
        self.widget.setSourceVolumeNode(volumeNode)

        if labelmapNode is not None and labelmapNode.GetImageData() is not None:
            array = slicer.util.arrayFromVolume(labelmapNode)
            for label in np.unique(array):
                if label != 0:
                    segmentID = self.addLabel(int(label))
                    slicer.util.updateSegmentBinaryLabelmapFromArray((array == label).astype(np.uint8), segmentationNode,
                                                                     segmentID, volumeNode)
        return segmentationNode

    def exportLabelmap(self, labelmapNode=None):
        """ Save the segmentation in a labelmap with the geometry of the source volume, using the explicit value of each label.
        :param labelmapNode: node that will be overwritten. By default, a new one
        :return: vtkMRMLLabelMapVolumeNode
        """
        volumeNode, segmentationNode = self.sourceVolume, self.segmentationNode
        if volumeNode is None or segmentationNode is None:
            raise ValueError("There is not any segmentation to export")
        labels = self.getLabels()
        segmentation = segmentationNode.GetSegmentation()
        if len(labels) != segmentation.GetNumberOfSegments():
            raise ValueError("There are segments that do not have a label, or several segments with the same label")

        dataType = np.int16 if max(labels, default=0) <= np.iinfo(np.int16).max else np.int32
        array = np.zeros(slicer.util.arrayFromVolume(volumeNode).shape, dataType)
        for label in labels:
            mask = slicer.util.arrayFromSegmentBinaryLabelmap(segmentationNode, self.getSegmentID(label), volumeNode)
            array[mask > 0] = label

        if labelmapNode is None:
            labelmapNode = slicer.mrmlScene.AddNewNodeByClass("vtkMRMLLabelMapVolumeNode",
                                                              "{}_labelmap".format(volumeNode.GetName()))
        slicer.util.updateVolumeFromArray(labelmapNode, array)
        ijkToRAS = vtk.vtkMatrix4x4()
        volumeNode.GetIJKToRASMatrix(ijkToRAS)
        labelmapNode.SetIJKToRASMatrix(ijkToRAS)
        labelmapNode.SetAndObserveTransformNodeID(volumeNode.GetTransformNodeID())
        labelmapNode.CreateDefaultDisplayNodes()
        if self.colorNode is not None and self.colorNode.GetScene() is not None:
            labelmapNode.GetDisplayNode().SetAndObserveColorNodeID(self.colorNode.GetID())
        return labelmapNode

    ########## Labels
    def __getSegmentLabel__(self, segmentID):
        """ Label of a segment, or None if it was not created by this class """
        segment = self.segmentationNode.GetSegmentation().GetSegment(segmentID) if self.segmentationNode and segmentID else None
        value = vtk.reference("")
        if segment is None or not segment.GetTag(self.LABEL_TAG, value):
            return None
        return int(str(value))

    def getLabels(self):
        """ List of the labels in the current segmentation (they can be empty) """
        if self.segmentationNode is None:
            return []
        labels = [self.__getSegmentLabel__(segmentID) for segmentID in self.segmentationNode.GetSegmentation().GetSegmentIDs()]
        return sorted(set(label for label in labels if label is not None))

    def getSegmentID(self, label):
        """ Id of the segment of a label, or None if it does not exist """
        if self.segmentationNode is not None:
            for segmentID in self.segmentationNode.GetSegmentation().GetSegmentIDs():
                if self.__getSegmentLabel__(segmentID) == label:
                    return segmentID
        return None

    def addLabel(self, label):
        """ Create an empty segment for a label, if it does not exist
        :param label: integer greater than 0
        :return: segment id
        """
        if label <= 0:
            raise ValueError("Label not valid: {}".format(label))
        if self.segmentationNode is None:
            raise ValueError("There is not any segmentation. Call loadLabelmap first")
        segmentID = self.getSegmentID(label)
        if segmentID is not None:
            return segmentID
        name, color = "", None
        if self.colorNode is not None and label < self.colorNode.GetNumberOfColors():
            name = self.colorNode.GetColorName(label) or ""
            rgba = [0.0] * 4
            self.colorNode.GetColor(label, rgba)
            color = rgba[:3]
        if not name or name == "(none)":
            name, color = "Label {}".format(label), None
        segmentation = self.segmentationNode.GetSegmentation()
        segmentID = segmentation.AddEmptySegment("CIP_{}".format(label), name, color)
        segmentation.GetSegment(segmentID).SetTag(self.LABEL_TAG, str(label))
        return segmentID

    @property
    def currentLabel(self):
        """ Label that is selected in the editor, or None """
        return self.__getSegmentLabel__(self.widget.currentSegmentID())

    def selectLabel(self, label):
        """ Select the label that is going to be edited, creating the segment if necessary """
        self.widget.setCurrentSegmentID(self.addLabel(label))

    ########## Editable intensity range
    def getIntensityRange(self, label):
        """ Range of intensities that can be modified when the label is selected, or None if there is no limit """
        return self.__intensityRanges__.get(label)

    def setIntensityRange(self, label, intensityRange):
        """ Set the range of intensities that can be modified when a label is selected.
        :param label: label (the segment may not exist yet)
        :param intensityRange: tuple (minimum, maximum), both included, or None to edit any voxel
        """
        self.__intensityRanges__[label] = None if intensityRange is None else (float(intensityRange[0]), float(intensityRange[1]))
        if label == self.currentLabel:
            self.__applyIntensityRange__()

    def __applyIntensityRange__(self):
        """ Configure the editor with the range of the current label """
        self.__maskLabel__ = self.currentLabel
        intensityRange = self.getIntensityRange(self.__maskLabel__)
        self.__updating__ = True
        try:
            if intensityRange is not None:
                self.segmentEditorNode.SetSourceVolumeIntensityMaskRange(intensityRange[0], intensityRange[1])
            self.segmentEditorNode.SetSourceVolumeIntensityMask(intensityRange is not None)
        finally:
            self.__updating__ = False

    def setActiveEffect(self, effectName):
        """ Select a tool
        :param effectName: "Paint", "Draw", "Erase"... None to go back to the regular mode of the mouse
        Nothing is done when Slicer does not have views (--no-main-window), because the effects would crash
        """
        if effectName and slicer.app.layoutManager() is None:
            return
        self.widget.setActiveEffectByName(effectName if effectName else "")

    ########## Events
    def __onEditorNodeModified__(self, caller, event):
        """ The configuration of the editor changed (current segment, intensity range, etc.) """
        if self.__updating__:
            return
        label = self.currentLabel
        if label != self.__maskLabel__:
            # Another segment was selected
            self.__applyIntensityRange__()
            self.triggerEvent(self.EVENT_LABEL_SELECTED, label)
            return
        if label is None:
            return
        # Remember the range if the user changed it in the editor
        if self.segmentEditorNode.GetSourceVolumeIntensityMask():
            self.__intensityRanges__[label] = tuple(self.segmentEditorNode.GetSourceVolumeIntensityMaskRange())
        else:
            self.__intensityRanges__[label] = None
