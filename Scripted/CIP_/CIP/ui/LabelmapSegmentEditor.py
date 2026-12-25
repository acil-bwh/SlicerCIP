import json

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

    The labels belong to the voxels of the source volume. If the position of the volume is modified (a transform is applied, removed or
    hardened, or its origin, spacing or orientation change), the segmentation moves with it, so the labels stay in the same voxels.
    """
    # Events. The callback receives the label that is selected (None if there is not any)
    EVENT_LABEL_SELECTED = 1

    LABEL_TAG = "CIP.LabelValue"
    # Attribute of the segmentation with the position of the volume the last time that it was checked. It is saved with the scene
    GEOMETRY_ATTRIBUTE = "CIP.VolumeGeometry"
    REFERENCE_GEOMETRY_PARAMETER = "Reference image geometry"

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
        self.__isFollowing__ = False    # The segmentation is being moved by this class
        self.__maskLabel__ = None       # Label whose intensity range is in the editor
        self.__nodeObserver__ = None
        self.__geometryObservers__ = []     # List of (node, observer)
        self.__images__ = {}                # Voxels of the volume of each segmentation (weak references). Key: id of the segmentation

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
        self.__removeGeometryObservers__()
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
        self.__addGeometryObservers__()

    def setColorNode(self, colorNode):
        """ Color table with the names and the colors of the labels
        :param colorNode: vtkMRMLColorTableNode
        """
        self.colorNode = colorNode

    def loadLabelmap(self, labelmapNode=None, segmentationNode=None):
        """ Start editing a labelmap. The labelmap node is not modified until exportLabelmap is called.
        If the labelmap is not valid, a ValueError is raised and the current segmentation does not change
        :param labelmapNode: labelmap with the same geometry as the source volume. If it is None, start with an empty segmentation.
            Its transform must be the one of the volume. It can also have none, because the files do not contain it
        :param segmentationNode: node that will be used (its segments are removed). By default, a new one
        :return: vtkMRMLSegmentationNode
        """
        volumeNode = self.sourceVolume
        if volumeNode is None:
            raise ValueError("The source volume has not been selected")
        if labelmapNode is not None:
            message = self.checkLabelmapGeometry(volumeNode, labelmapNode)
            if message:
                raise ValueError("The labelmap {} does not match the volume {}. {}".format(
                    labelmapNode.GetName(), volumeNode.GetName(), message))
            # Check the labels before anything is modified. Otherwise, the user would lose the current segments
            labels = self.__getArrayLabels__(labelmapNode)

        if segmentationNode is None:
            segmentationNode = slicer.mrmlScene.AddNewNodeByClass("vtkMRMLSegmentationNode")
            segmentationNode.SetName("{}_segmentation".format(volumeNode.GetName()))
        segmentationNode.GetSegmentation().RemoveAllSegments()
        segmentationNode.CreateDefaultDisplayNodes()
        # Start with the current position of the volume. The transform must be set before the reference geometry, which is relative to it
        segmentationNode.RemoveAttribute(self.GEOMETRY_ATTRIBUTE)
        segmentationNode.SetAndObserveTransformNodeID(volumeNode.GetTransformNodeID())
        segmentationNode.SetReferenceImageGeometryParameterFromVolumeNode(volumeNode)
        self.editSegmentation(segmentationNode)

        if labelmapNode is not None and labelmapNode.GetImageData() is not None:
            array = slicer.util.arrayFromVolume(labelmapNode)
            for label in labels:
                slicer.util.updateSegmentBinaryLabelmapFromArray((array == label).astype(np.uint8), segmentationNode,
                                                                 self.addLabel(label), volumeNode)
        return segmentationNode

    @staticmethod
    def __getArrayLabels__(labelmapNode):
        """ Get the labels of a labelmap node, without the background. All of them must be positive integers, in any type of data.
        :return: list of integers
        """
        if labelmapNode.GetImageData() is None:
            return []
        values = np.unique(slicer.util.arrayFromVolume(labelmapNode))
        if not np.all(np.isfinite(values)) or np.any(values < 0) or np.any(values != np.floor(values)):
            raise ValueError("The volume {} is not a labelmap, because it has values that are negative or not integer".format(
                labelmapNode.GetName()))
        return [int(value) for value in values if value != 0]

    def editSegmentation(self, segmentationNode):
        """ Continue editing a segmentation of the source volume that was created before by loadLabelmap
        :param segmentationNode: vtkMRMLSegmentationNode
        """
        self.widget.setSegmentationNode(segmentationNode)
        self.widget.setSourceVolumeNode(self.sourceVolume)
        self.__addGeometryObservers__()
        self.__onGeometryModified__(None, None)

    def exportLabelmap(self, labelmapNode=None):
        """ Save the segmentation in a labelmap with the geometry of the source volume, using the explicit value of each label.
        :param labelmapNode: node that will be overwritten. By default, a new one
        :return: vtkMRMLLabelMapVolumeNode
        """
        volumeNode, segmentationNode = self.sourceVolume, self.segmentationNode
        if volumeNode is None or segmentationNode is None:
            raise ValueError("There is not any segmentation to export")
        self.__followVolume__()
        labels = self.getLabels()
        segmentation = segmentationNode.GetSegmentation()
        if len(labels) != segmentation.GetNumberOfSegments():
            raise ValueError("There are segments that do not have a label, or several segments with the same label")

        dataType = np.int16 if max(labels, default=0) <= np.iinfo(np.int16).max else np.int32
        array = np.zeros(slicer.util.arrayFromVolume(volumeNode).shape, dataType)
        for label in labels:
            mask = self.__getSegmentArray__(self.getSegmentID(label), *self.__getGeometry__(volumeNode))
            if mask is not None:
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

    def __getSegmentArray__(self, segmentID, dimensions, ijkToRAS):
        """ Voxels of the source volume that belong to a segment. The transforms are not used, because the volume and the segmentation
        have the same one
        :param segmentID: id of the segment
        :param dimensions: dimensions of the volume
        :param ijkToRAS: IJK to RAS matrix of the volume
        :return: numpy array with the shape of the volume, or None if the segment is empty
        """
        segmentationNode = self.segmentationNode
        image = slicer.vtkOrientedImageData()
        extent = [0, -1, 0, -1, 0, -1]
        if not segmentationNode.GetBinaryLabelmapRepresentation(segmentID, image) or image.IsEmpty() \
                or not slicer.vtkOrientedImageDataResample.CalculateEffectiveExtent(image, extent):
            return None
        # Check that the segment is not out of the volume. Otherwise, the labels would be lost without any error
        segmentToWorld = vtk.vtkMatrix4x4()
        image.GetImageToWorldMatrix(segmentToWorld)
        corners = np.array([(i, j, k, 1) for i in (extent[0] - 0.5, extent[1] + 0.5) for j in (extent[2] - 0.5, extent[3] + 0.5)
                            for k in (extent[4] - 0.5, extent[5] + 0.5)])
        corners = (np.linalg.inv(ijkToRAS) @ slicer.util.arrayFromVTKMatrix(segmentToWorld) @ corners.T)[:3]
        if np.any(corners.max(axis=1) <= -0.5) or np.any(corners.min(axis=1) >= np.array(dimensions) - 0.5):
            raise ValueError("The segment {} is out of the volume {}".format(
                segmentationNode.GetSegmentation().GetSegment(segmentID).GetName(), self.sourceVolume.GetName()))

        reference = slicer.vtkOrientedImageData()
        reference.SetExtent(0, dimensions[0] - 1, 0, dimensions[1] - 1, 0, dimensions[2] - 1)
        reference.SetImageToWorldMatrix(slicer.util.vtkMatrixFromArray(ijkToRAS))
        resampled = slicer.vtkOrientedImageData()
        if not slicer.vtkOrientedImageDataResample.ResampleOrientedImageToReferenceOrientedImage(image, reference, resampled):
            raise RuntimeError("The segment {} could not be exported".format(segmentID))
        array = vtk.util.numpy_support.vtk_to_numpy(resampled.GetPointData().GetScalars())
        return array.reshape(dimensions[::-1])

    ########## Position of the volume
    @staticmethod
    def __getGeometry__(volumeNode):
        """ Get a tuple with the dimensions of a volume and its IJK to RAS matrix in a numpy array (without the parent transform) """
        ijkToRAS = vtk.vtkMatrix4x4()
        volumeNode.GetIJKToRASMatrix(ijkToRAS)
        return list(volumeNode.GetImageData().GetDimensions()), slicer.util.arrayFromVTKMatrix(ijkToRAS)

    @staticmethod
    def __isMoved__(matrix, newMatrix, dimensions):
        """ True if a voxel changes its position more than a thousandth of a voxel """
        difference = np.abs(np.linalg.inv(matrix) @ newMatrix - np.eye(4))[:3]
        return bool(np.any(difference @ np.append(dimensions, 1) > 1e-3))

    @staticmethod
    def checkLabelmapGeometry(volumeNode, labelmapNode):
        """ Check if a labelmap has the same voxels as a volume. CheckForLabelVolumeValidity cannot be used with the nodes, because it
        reports a mismatch when they have a transform, also if it is the same one
        :return: text with the differences (empty if there are not any)
        """
        if labelmapNode.GetTransformNodeID() and labelmapNode.GetTransformNodeID() != volumeNode.GetTransformNodeID():
            return "They have different transforms"
        # Compare two nodes without transform that share the voxels
        nodes = []
        for node in (volumeNode, labelmapNode):
            copy = slicer.vtkMRMLLabelMapVolumeNode() if node.IsA("vtkMRMLLabelMapVolumeNode") else slicer.vtkMRMLScalarVolumeNode()
            copy.SetAndObserveImageData(node.GetImageData())
            ijkToRAS = vtk.vtkMatrix4x4()
            node.GetIJKToRASMatrix(ijkToRAS)
            copy.SetIJKToRASMatrix(ijkToRAS)
            nodes.append(copy)
        return slicer.modules.volumes.logic().CheckForLabelVolumeValidity(*nodes)

    def hasVolumeGeometry(self, labelmapNode):
        """ True if a labelmap is in the current position of the source volume, with the same transform. Otherwise it has to be exported
        again, although the segmentation has not been edited """
        volumeNode = self.sourceVolume
        if volumeNode.GetImageData() is None or labelmapNode.GetImageData() is None \
                or labelmapNode.GetTransformNodeID() != volumeNode.GetTransformNodeID():
            return False
        (dimensions, matrix), (labelmapDimensions, labelmapMatrix) = self.__getGeometry__(volumeNode), self.__getGeometry__(labelmapNode)
        return dimensions == labelmapDimensions and not self.__isMoved__(matrix, labelmapMatrix, dimensions)

    def __addGeometryObservers__(self):
        """ Observe the position of the current volume and its segmentation """
        self.__removeGeometryObservers__()
        transformModifiedEvent = slicer.vtkMRMLTransformableNode.TransformModifiedEvent
        for node, event, callback in ((self.sourceVolume, vtk.vtkCommand.ModifiedEvent, self.__onGeometryModified__),
                                      (self.sourceVolume, transformModifiedEvent, self.__onGeometryModified__),
                                      (self.segmentationNode, transformModifiedEvent, self.__onSegmentationTransformModified__)):
            if node is not None:
                self.__geometryObservers__.append((node, node.AddObserver(event, callback)))

    def __removeGeometryObservers__(self):
        for node, observer in self.__geometryObservers__:
            node.RemoveObserver(observer)
        self.__geometryObservers__ = []

    def __onSegmentationTransformModified__(self, caller, event):
        """ The segmentation was moved. Slicer crashes if the transform is modified again before it finishes, so do it later """
        if not self.__isFollowing__:
            qt.QTimer.singleShot(0, lambda: self.__onGeometryModified__(None, None))

    def __onGeometryModified__(self, caller, event):
        """ The volume or its segmentation may have moved """
        if self.__isFollowing__ or self.segmentEditorNode is None or slicer.mrmlScene.IsClosing() or slicer.mrmlScene.IsImporting():
            return
        try:
            self.__followVolume__(True)
        except ValueError:
            # The labels cannot follow the volume. The user will be informed when they are exported
            pass

    def __followVolume__(self, isEvent=False):
        """ Move the segmentation to the position of its volume if this has changed, so that the labels stay in the same voxels.
        A ValueError is raised if it is not possible
        :param isEvent: True if the position could be changing right now (ex: the transform is being hardened)
        """
        volumeNode, segmentationNode = self.sourceVolume, self.segmentationNode
        if volumeNode is None or segmentationNode is None or volumeNode.GetImageData() is None:
            return
        segmentation = segmentationNode.GetSegmentation()
        dimensions, matrix = self.__getGeometry__(volumeNode)
        # Position of the voxels of the volume in the segmentation
        position = matrix
        attribute = segmentationNode.GetAttribute(self.GEOMETRY_ATTRIBUTE)
        self.__isFollowing__ = True
        try:
            if attribute:
                state = json.loads(attribute)
                if state["dimensions"] != dimensions:
                    raise ValueError("The number of voxels of the volume {} has changed. The labels do not match the new ones".format(
                        volumeNode.GetName()))
                position = np.array(state["matrix"])
                # When a transform is hardened, Slicer also moves the reference geometry of the segmentation
                reference = segmentation.GetConversionParameter(self.REFERENCE_GEOMETRY_PARAMETER)
                isHardened = state["transform"] is not None and segmentationNode.GetParentTransformNode() is None \
                    and reference != state["reference"]
                if state["transform"] == "linear":
                    if isHardened:
                        position = self.__getReferenceMatrix__(reference) @ np.linalg.inv(self.__getReferenceMatrix__(state["reference"])) \
                            @ position
                elif state["transform"] is not None:
                    previousImage = self.__images__.get(segmentationNode.GetID())
                    isVolumeHardened = volumeNode.GetParentTransformNode() is None and previousImage is not None \
                        and previousImage.Get() is not volumeNode.GetImageData()
                    if isVolumeHardened:
                        # Slicer created new voxels for the deformed volume, so the labels must be deformed too
                        self.__hardenSegmentation__(dimensions, position)
                        position = matrix
                    elif isEvent and (isHardened or (volumeNode.GetParentTransformNode() is not None
                                                     and self.__isMoved__(position, matrix, dimensions))):
                        # The transform is being hardened. Wait until it finishes
                        return
                    elif isHardened:
                        raise ValueError("The transform of the segmentation was hardened. Please harden also the transform of the volume {}"
                                         .format(volumeNode.GetName()))
            if self.__isMoved__(position, matrix, dimensions):
                transform = vtk.vtkTransform()
                transform.SetMatrix(slicer.util.vtkMatrixFromArray(matrix @ np.linalg.inv(position)))
                segmentation.ApplyLinearTransform(transform)
                self.__clearUndoStates__()
                position = matrix
            if segmentationNode.GetTransformNodeID() != volumeNode.GetTransformNodeID():
                segmentationNode.SetAndObserveTransformNodeID(volumeNode.GetTransformNodeID())
            transformNode = volumeNode.GetParentTransformNode()
            state = {"dimensions": dimensions, "matrix": position.tolist(),
                     "transform": None if transformNode is None else "linear" if transformNode.IsTransformToWorldLinear() else "nonlinear",
                     "reference": segmentation.GetConversionParameter(self.REFERENCE_GEOMETRY_PARAMETER)}
            attribute = json.dumps(state)
            if attribute != segmentationNode.GetAttribute(self.GEOMETRY_ATTRIBUTE):
                segmentationNode.SetAttribute(self.GEOMETRY_ATTRIBUTE, attribute)
            self.__images__[segmentationNode.GetID()] = vtk.vtkWeakReference()
            self.__images__[segmentationNode.GetID()].Set(volumeNode.GetImageData())
        finally:
            self.__isFollowing__ = False

    def __hardenSegmentation__(self, dimensions, ijkToRAS):
        """ Harden the transform of the segmentation, with the same voxels that Slicer creates when it hardens the one of the volume
        :param dimensions: dimensions of the volume
        :param ijkToRAS: IJK to RAS matrix of the volume before the transform was hardened
        """
        segmentationNode = self.segmentationNode
        transformID = segmentationNode.GetTransformNodeID()
        if transformID is None:
            # The user has already hardened it
            return
        arrays = [(segmentID, self.__getSegmentArray__(segmentID, dimensions, ijkToRAS))
                  for segmentID in segmentationNode.GetSegmentation().GetSegmentIDs()]
        segmentationNode.SetAndObserveTransformNodeID(None)
        segmentationNode.SetReferenceImageGeometryParameterFromVolumeNode(self.sourceVolume)
        for segmentID, array in arrays:
            if array is None:
                continue
            labelmapNode = slicer.mrmlScene.AddNewNodeByClass("vtkMRMLLabelMapVolumeNode", "__temp__")
            try:
                slicer.util.updateVolumeFromArray(labelmapNode, array)
                labelmapNode.SetIJKToRASMatrix(slicer.util.vtkMatrixFromArray(ijkToRAS))
                labelmapNode.SetAndObserveTransformNodeID(transformID)
                labelmapNode.HardenTransform()
                slicer.util.updateSegmentBinaryLabelmapFromArray(slicer.util.arrayFromVolume(labelmapNode), segmentationNode, segmentID,
                                                                 labelmapNode)
            finally:
                slicer.mrmlScene.RemoveNode(labelmapNode)
        self.__clearUndoStates__()

    def __clearUndoStates__(self):
        """ The undo states have the previous position of the segments """
        self.widget.setUndoEnabled(False)
        self.widget.setUndoEnabled(True)

    @staticmethod
    def __getReferenceMatrix__(reference):
        """ Get the matrix of a reference geometry of a segmentation (16 values of the matrix and the extent, separated by ;) """
        return np.array([float(value) for value in reference.split(";")[:16]]).reshape(4, 4)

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
