import os
import shutil
import tempfile
import unittest

import numpy as np
import slicer
import vtk
from vtk.util.numpy_support import vtk_to_numpy


class RegionTypeDisplayTest(unittest.TestCase):
    """ Test of the module that displays the chest regions and types with synthetic labelmaps """

    def setUp(self):
        slicer.mrmlScene.Clear(0)
        self.folder = tempfile.mkdtemp()
        self.widget = None
        self.createWidget()

    def tearDown(self):
        self.widget.delete()
        slicer.mrmlScene.Clear(0)
        slicer.app.processEvents()
        shutil.rmtree(self.folder, ignore_errors=True)

    # ------------------------------------------------------------------ Helpers
    def createWidget(self):
        """ Create the panel of the module, instead of the current one """
        if self.widget is not None:
            self.widget.setMRMLScene(None)
            self.widget.delete()
        self.widget = slicer.modules.regiontype.createNewWidgetRepresentation()
        self.widget.setMRMLScene(slicer.mrmlScene)
        self.inputSelector = slicer.util.findChild(self.widget, "InputVolumeComboBox")
        self.outputSelector = slicer.util.findChild(self.widget, "OutputVolumeComboBox")
        self.regions = slicer.util.findChild(self.widget, "RegionLabelsComboBox")
        self.types = slicer.util.findChild(self.widget, "TypeLabelsComboBox")
        slicer.app.processEvents()

    def createLabelMap(self, values, name="labelmap", spacing=(1., 1., 1.), origin=(0., 0., 0.), dtype=np.uint16):
        array = np.zeros((4, 5, 6), dtype)
        array.flat[:len(values)] = values
        node = slicer.mrmlScene.AddNewNodeByClass("vtkMRMLLabelMapVolumeNode", name)
        node.CreateDefaultDisplayNodes()
        slicer.util.updateVolumeFromArray(node, array)
        node.SetSpacing(spacing)
        node.SetOrigin(origin)
        return node

    def values(self, node):
        return [int(value) for value in np.unique(vtk_to_numpy(node.GetImageData().GetPointData().GetScalars()))]

    def selectInput(self, node):
        self.inputSelector.setCurrentNode(None)
        self.inputSelector.setCurrentNode(node)
        slicer.app.processEvents()
        return self.outputSelector.currentNode()

    def displayedColor(self, node, value):
        """ RGBA of the image that the slice views get, in the voxel with this value """
        displayNode = node.GetDisplayNode()
        connection = displayNode.GetOutputImageDataConnection()
        connection.GetProducer().Update()
        image = connection.GetProducer().GetOutputDataObject(0)
        labels = vtk_to_numpy(node.GetImageData().GetPointData().GetScalars())
        colors = vtk_to_numpy(image.GetPointData().GetScalars())
        return tuple(int(c) for c in colors[list(labels).index(value)])

    def items(self, comboBox):
        return [comboBox.itemText(i) for i in range(comboBox.count)]

    # ------------------------------------------------------------------ Tests
    def test_selectLabels(self):
        airway = 2 << 8
        output = self.selectInput(self.createLabelMap([1, 3, airway + 3, airway + 1, airway + 2]))
        self.assertEqual(self.items(self.regions), ["ALL REGIONS", "UndefinedRegion", "WholeLung", "RightLung", "LeftLung"])
        self.assertEqual(self.items(self.types), ["ALL TYPES", "UndefinedType", "Airway"])
        self.assertTrue(output.IsA("vtkMRMLRegionTypeNode"))
        self.assertTrue(output.GetDisplayNode().IsA("vtkMRMLRegionTypeDisplayNode"))
        self.assertTrue(output.GetDisplayNode().IsA("vtkMRMLLabelMapVolumeDisplayNode"))

        def visible():
            return [value for value in self.values(output) if self.displayedColor(output, value)[3] > 0]

        self.assertEqual(visible(), [1, 3, airway + 1, airway + 2, airway + 3])
        self.regions.setCurrentText("LeftLung")
        self.assertEqual(visible(), [3, airway + 3])
        self.types.setCurrentText("Airway")
        self.assertEqual(visible(), [airway + 3])
        self.regions.setCurrentText("ALL REGIONS")
        self.assertEqual(visible(), [airway + 1, airway + 2, airway + 3])
        self.types.setCurrentText("ALL TYPES")
        self.assertEqual(visible(), [1, 3, airway + 1, airway + 2, airway + 3])
        # The largest value has the color of its region and not the color of other label
        self.assertEqual(self.displayedColor(output, airway + 3), self.displayedColor(output, 3))
        self.assertNotEqual(self.displayedColor(output, airway + 3), self.displayedColor(output, airway + 2))
        # The color of the type
        slicer.util.findChild(self.widget, "RegionTypeSlider").setValue(100)
        self.assertEqual(self.displayedColor(output, airway + 3), self.displayedColor(output, airway + 2))
        self.assertNotEqual(self.displayedColor(output, airway + 3), self.displayedColor(output, 3))

    def test_unknownLabels(self):
        output = self.selectInput(self.createLabelMap([250, (240 << 8) + 1, 65535]))
        self.assertIn("Region 250", self.items(self.regions))
        self.assertIn("Type 240", self.items(self.types))
        self.assertGreater(self.displayedColor(output, 65535)[3], 0)
        # Other types of voxel
        for dtype in (np.uint8, np.int16, np.int32):
            output = self.selectInput(self.createLabelMap([1, 3], dtype.__name__, dtype=dtype))
            self.assertEqual(self.items(self.regions), ["ALL REGIONS", "UndefinedRegion", "WholeLung", "LeftLung"])
        empty = slicer.mrmlScene.AddNewNodeByClass("vtkMRMLLabelMapVolumeNode", "empty")
        self.selectInput(empty)
        self.selectInput(self.createLabelMap([]))
        self.assertEqual(self.items(self.regions), ["ALL REGIONS", "UndefinedRegion"])

    def test_outputBelongsToInput(self):
        """ The labelmaps of two patients are not mixed """
        a = self.createLabelMap([2, 3], "A")
        b = self.createLabelMap([1, 515], "B", (0.7, 0.7, 2.), (-100., 50., 30.))
        fileA = os.path.join(self.folder, "A.nrrd")
        self.assertTrue(slicer.util.saveNode(a, fileA))
        outputA = self.selectInput(a)
        self.assertEqual(outputA.GetName(), "A_RegionType")
        self.assertEqual(self.items(self.regions), ["ALL REGIONS", "UndefinedRegion", "RightLung", "LeftLung"])
        outputB = self.selectInput(b)
        self.assertEqual(outputB.GetName(), "B_RegionType")
        self.assertNotEqual(outputA.GetID(), outputB.GetID())
        for labelMap, output, values in ((a, outputA, [0, 2, 3]), (b, outputB, [0, 1, 515])):
            self.assertEqual(self.values(output), values)
            for expected, actual in ((labelMap.GetSpacing(), output.GetSpacing()), (labelMap.GetOrigin(), output.GetOrigin())):
                np.testing.assert_allclose(actual, expected)
            # Saving the output must not replace the file of the input
            self.assertNotEqual(output.GetStorageNodeID() or "", labelMap.GetStorageNodeID() or "none")
            self.assertNotEqual(output.GetDisplayNodeID(), labelMap.GetDisplayNodeID())
        self.assertNotEqual(outputA.GetDisplayNode().GetColorNodeID(), outputB.GetDisplayNode().GetColorNodeID())

        # Selecting an output shows it, without copying the current input
        self.outputSelector.setCurrentNode(outputA)
        self.assertEqual(self.values(outputA), [0, 2, 3])
        self.assertEqual(self.items(self.regions), ["ALL REGIONS", "UndefinedRegion", "RightLung", "LeftLung"])
        # The output of a labelmap is used again, with the current values
        slicer.util.updateVolumeFromArray(a, np.full((4, 5, 6), 1, np.uint16))
        self.assertEqual(self.selectInput(a).GetID(), outputA.GetID())
        self.assertEqual(self.values(outputA), [1])
        self.assertEqual(self.values(outputB), [0, 1, 515])
        self.assertEqual(slicer.mrmlScene.GetNumberOfNodesByClass("vtkMRMLRegionTypeNode"), 2)

    def test_removeNodes(self):
        output = self.selectInput(self.createLabelMap([2, 3]))
        slicer.mrmlScene.RemoveNode(output)
        slicer.app.processEvents()
        slicer.util.findChild(self.widget, "RegionTypeSlider").setValue(50)
        self.selectInput(self.createLabelMap([1]))
        slicer.mrmlScene.Clear(0)
        slicer.app.processEvents()
        self.assertEqual(self.regions.count, 0)
        slicer.util.findChild(self.widget, "RegionTypeSlider").setValue(20)

    def test_scene(self):
        output = self.selectInput(self.createLabelMap([2, 515], "A"))
        self.regions.setCurrentText("LeftLung")
        name = output.GetName()
        color = self.displayedColor(output, 515)
        self.assertTrue(slicer.util.saveScene(os.path.join(self.folder, "scene.mrb")))
        slicer.mrmlScene.Clear(0)
        slicer.util.loadScene(os.path.join(self.folder, "scene.mrb"))
        nodes = slicer.util.getNodesByClass("vtkMRMLRegionTypeNode")
        self.assertEqual([node.GetName() for node in nodes], [name])
        self.assertEqual(self.values(nodes[0]), [0, 2, 515])
        # After loading a scene, Slicer sets the colors of any labelmap with the first event of its display node
        nodes[0].GetDisplayNode().Modified()
        self.assertEqual(self.displayedColor(nodes[0], 515), color)
        self.assertEqual(self.displayedColor(nodes[0], 2)[3], 0)

    def test_visibleLabelsAreKept(self):
        """ Showing an output again does not change its visible regions and types, or their colors """
        slider = slicer.util.findChild(self.widget, "RegionTypeSlider")
        a = self.createLabelMap([2, 515], "A")
        b = self.createLabelMap([2, 515], "B")
        outputA = self.selectInput(a)
        self.regions.setCurrentText("LeftLung")
        self.types.setCurrentText("Airway")
        slider.setValue(40)
        colors = [self.displayedColor(outputA, value) for value in (2, 515)]
        self.assertEqual([color[3] for color in colors], [0, 255])

        def check(output):
            self.assertEqual([self.displayedColor(output, value) for value in (2, 515)], colors)
            self.assertEqual((self.regions.currentText, self.types.currentText), ("LeftLung", "Airway"))
            self.assertEqual(slicer.util.findChild(self.widget, "RegionTypeSlider").value, 40)

        # A new output shows everything
        outputB = self.selectInput(b)
        self.assertEqual((self.regions.currentText, self.types.currentText), ("ALL REGIONS", "ALL TYPES"))
        self.assertEqual([self.displayedColor(outputB, value)[3] for value in (2, 515)], [255, 255])
        self.selectInput(a)
        check(outputA)
        self.outputSelector.setCurrentNode(outputB)
        self.outputSelector.setCurrentNode(outputA)
        check(outputA)

        # The panel is opened after the scene is loaded
        slicer.mrmlScene.RemoveNode(outputB)
        slicer.mrmlScene.RemoveNode(b)
        path = os.path.join(self.folder, "scene.mrb")
        self.assertTrue(slicer.util.saveScene(path))
        self.widget.setMRMLScene(None)
        slicer.mrmlScene.Clear(0)
        slicer.util.loadScene(path)
        self.createWidget()
        output = slicer.util.getNode("A_RegionType")
        self.assertEqual(self.outputSelector.currentNode(), output)
        output.GetDisplayNode().Modified()  # See test_scene
        check(output)

        # Everything is shown if the image does not have the selected region any more
        vtk_to_numpy(output.GetImageData().GetPointData().GetScalars())[:] = 1
        output.GetImageData().Modified()
        self.selectInput(slicer.util.getNode("A"))
        self.assertEqual((self.regions.currentText, self.types.currentText), ("ALL REGIONS", "ALL TYPES"))
        self.assertEqual(self.displayedColor(output, 1)[3], 255)

    def test_changesOfOutputAreKept(self):
        """ Showing an output again does not replace the changes that were made in it """
        labelMap = self.createLabelMap([2, 515], "A", (0.703125, 0.703125, 1.2345678), (-123.456789, 98.7654321, 3.3))
        output = self.selectInput(labelMap)
        path = os.path.join(self.folder, "scene.mrb")
        vtk_to_numpy(output.GetImageData().GetPointData().GetScalars())[:] = 3
        output.GetImageData().Modified()
        self.assertEqual(self.selectInput(labelMap).GetID(), output.GetID())
        self.assertEqual(self.values(output), [3])

        # The scene is loaded while the panel is open, and the panel is opened after it is loaded
        self.assertTrue(slicer.util.saveScene(path))
        slicer.mrmlScene.Clear(0)
        slicer.util.loadScene(path)
        slicer.app.processEvents()
        for _ in range(2):
            self.assertEqual([self.values(node) for node in slicer.util.getNodesByClass("vtkMRMLRegionTypeNode")], [[3]])
            self.createWidget()
            self.assertIsNotNone(self.inputSelector.currentNode())
        output = slicer.util.getNode("A_RegionType")
        labelMap = slicer.util.getNode("A")

        # The geometry and the transform of the labelmap are followed
        labelMap.SetOrigin(10., 20., 30.)
        transform = slicer.mrmlScene.AddNewNodeByClass("vtkMRMLLinearTransformNode")
        labelMap.SetAndObserveTransformNodeID(transform.GetID())
        self.selectInput(labelMap)
        self.assertEqual(output.GetOrigin(), (10., 20., 30.))
        self.assertEqual(output.GetTransformNodeID(), transform.GetID())
        self.assertEqual(self.values(output), [3])
        # The labels are copied again if those of the labelmap have changed, also when the panel was not open
        self.widget.setMRMLScene(None)
        slicer.util.arrayFromVolume(labelMap)[0, 0, 0] = 1
        slicer.util.arrayFromVolumeModified(labelMap)
        self.createWidget()
        self.selectInput(labelMap)
        self.assertEqual(self.values(output), [0, 1, 515])
        self.assertEqual(slicer.mrmlScene.GetNumberOfNodesByClass("vtkMRMLRegionTypeNode"), 1)

    def test_logic(self):
        logic = slicer.modules.regiontype.logic()
        output = self.selectInput(self.createLabelMap([2, 3]))
        logic.DisplaySelectedRegionType(output, "LeftLung", "UndefinedType", 0.)
        self.assertEqual(self.displayedColor(output, 2)[3], 0)
        self.assertEqual(self.displayedColor(output, 3)[3], 255)
        logic.DisplayAllRegionType(output, 0.)
        self.assertEqual(self.displayedColor(output, 2)[3], 255)

        # These cases print an error, and they do not change the display or crash
        errors = []
        logic.AddObserver(vtk.vtkCommand.ErrorEvent, lambda caller, event: errors.append(event))
        logic.DisplaySelectedRegionType(output, "NotARegion", "UndefinedType", 0.)
        logic.DisplaySelectedRegionType(None, "LeftLung", "UndefinedType", 0.)
        logic.DisplayAllRegionType(slicer.mrmlScene.AddNewNodeByClass("vtkMRMLRegionTypeNode"), 0.)
        self.assertEqual(len(errors), 3)
        self.assertEqual(self.displayedColor(output, 2)[3], 255)


if __name__ == "__main__":
    unittest.main()
